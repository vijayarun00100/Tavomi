import {apiUrl, browserRecognition, wisprCaptureSettings, microphoneLevel, publicConfig, recordingError, voiceUploadPath, voiceLocale, wavFromFrames} from './voice';

export const apiOrigin = (import.meta.env.VITE_TAVOMI_API_URL || '').replace(/\/$/, '');

let currentVoice;
let playback;
let identityLibrary;

const microphoneDenied = 'Microphone access was denied. Allow it in your browser or type your question.';
const noSpeech = 'No speech was heard. Try again or type your question.';
const recognitionErrors = {
  'not-allowed': microphoneDenied,
  'service-not-allowed': microphoneDenied,
  'no-speech': noSpeech,
  network: 'Browser speech recognition needs an internet connection. Type your question.',
};

function messageOf(error) {
  return error?.name === 'NotAllowedError' ? microphoneDenied : error?.message || 'Voice input could not start.';
}

function finish(session, status = '', needsKeyboard = false) {
  clearTimeout(session.limit);
  if (currentVoice !== session) return;
  currentVoice = null;
  session.onEnd?.(status, needsKeyboard);
}

const meterIntervalMs = 50;

async function releaseMicrophone(session) {
  session.worklet?.disconnect();
  session.source?.disconnect();
  session.gain?.disconnect();
  session.stream?.getTracks().forEach(track => track.stop());
  if (session.audio && session.audio.state !== 'closed') await session.audio.close();
}

// The browser records and transcribes by itself. Only the final words reach the question box.
function startRecognition(session) {
  try {
    const Recognition = browserRecognition();
    const recognition = session.recognition = new Recognition();
    recognition.lang = voiceLocale(session.language);
    recognition.interimResults = true;
    recognition.continuous = false;
    let transcript = '';
    recognition.onstart = () => {
      if (currentVoice === session) session.onPhase?.('listening', 'Listening with your browser’s speech recognition.');
    };
    recognition.onresult = ({results}) => {
      transcript = Array.from(results).filter(result => result.isFinal).map(result => result[0].transcript).join(' ').replace(/\s+/g, ' ').trim();
    };
    recognition.onerror = ({error}) => {
      if (error !== 'aborted') finish(session, recognitionErrors[error] || 'Voice input could not start. Try again or type.', true);
    };
    recognition.onend = () => {
      if (currentVoice !== session) return;
      if (!transcript) return finish(session, noSpeech, true);
      session.onText?.(transcript);
      finish(session, 'Transcript ready.');
    };
    recognition.start();
  } catch (error) {
    finish(session, messageOf(error), true);
  }
}

export async function startVoice(options = {}) {
  if (currentVoice) throw new Error('Voice input is already in use. Try again in a moment.');
  const session = {...options, chunks: [], cancelled: false};
  currentVoice = session;
  if (options.voiceProvider === 'browser') return startRecognition(session);
  try {
    session.settings = await wisprCaptureSettings(options);
    if (session.cancelled) return;
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('Microphone capture needs HTTPS or localhost. Use keyboard dictation or type.');
    session.stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true}});
    if (session.cancelled) return releaseMicrophone(session);
    const Audio = window.AudioContext || window.webkitAudioContext;
    session.audio = new Audio();
    await session.audio.audioWorklet.addModule(import.meta.env.BASE_URL + 'microphone.js');
    if (session.cancelled) return;
    session.worklet = new AudioWorkletNode(session.audio, 'tavomi-microphone');
    session.source = session.audio.createMediaStreamSource(session.stream);
    session.gain = session.audio.createGain();
    session.gain.gain.value = 0;
    const meterFrames = [];
    let meterSamples = 0;
    const windowSize = session.audio.sampleRate * meterIntervalMs / 1000;
    session.worklet.port.onmessage = ({data}) => {
      if (session.cancelled) return;
      session.chunks.push(data);
      if (!session.onLevel || !session.recording) return;
      meterFrames.push(data);
      meterSamples += data.length;
      if (meterSamples >= windowSize) {
        session.onLevel(microphoneLevel(...meterFrames));
        meterFrames.length = 0;
        meterSamples = 0;
      }
    };
    session.source.connect(session.worklet).connect(session.gain).connect(session.audio.destination);
    await session.audio.resume();
    if (session.cancelled) return;
    session.recording = true;
    session.onPhase?.('listening', session.settings.listening);
    session.limit = setTimeout(() => {
      if (currentVoice === session && !session.cancelled) void stopVoice({atLimit: true});
    }, session.settings.stopAfterMs);
  } catch (error) {
    await releaseMicrophone(session).catch(()=>{});
    if (!session.cancelled) finish(session, messageOf(error), true);
  }
}

export async function stopVoice({discard = false, atLimit = false} = {}) {
  const session = currentVoice;
  if (!session) return;
  if (session.voiceProvider === 'browser') {
    if (!discard) return session.recognition?.stop();
    finish(session);
    return session.recognition?.abort();
  }
  if (discard) {
    session.discard = true;
    const alreadyStopping = session.cancelled;
    session.cancelled = true;
    finish(session);
    session.abortUpload?.abort();
    if (!alreadyStopping) await releaseMicrophone(session);
    return;
  }
  if (session.cancelled) return;
  clearTimeout(session.limit);
  session.cancelled = true;
  const rate = session.audio?.sampleRate;
  session.onPhase?.('transcribing', 'Transcribing your question…');
  try {
    await releaseMicrophone(session);
    if (session.discard) return;
    if (!session.recording || !session.chunks.length) throw new Error('No audio was recorded. Try again or type.');
    const endpoint = apiUrl(session.apiBase, voiceUploadPath(session.language));
    session.abortUpload = new AbortController();
    const response = await fetch(endpoint, {
      signal: session.abortUpload.signal,
      method: 'POST',
      headers: {'Content-Type': 'audio/wav', ...(session.token ? {Authorization: 'Bearer ' + session.token} : {})},
      body: wavFromFrames(session.chunks, rate),
    });
    const data = await response.json().catch(() => ({}));
    const transcript = typeof data?.text === 'string' ? data.text.trim() : '';
    if (!response.ok || !transcript) throw new Error(recordingError(typeof data?.detail === 'string' ? data.detail : null, response.status));
    if (currentVoice !== session || session.discard) return;
    session.onText?.(transcript);
    finish(session, atLimit ? 'Transcript ready. Recording stopped at the time limit.' : 'Transcript ready.');
  } catch (error) {
    if (!session.discard) finish(session, messageOf(error), true);
  }
}

export async function speak(text, language, onEnd, rate = 1) {
  stopRecordingPlayback();
  const synth = window.speechSynthesis;
  if (!synth) throw new Error('Spoken answers are unavailable in this browser.');
  const locale = voiceLocale(language);
  let voices = synth.getVoices();
  if (!voices.length) {
    await new Promise(resolve => {
      const done = () => { clearTimeout(timer); synth.removeEventListener('voiceschanged', done); resolve(); };
      const timer = setTimeout(done, 500);
      synth.addEventListener('voiceschanged', done);
    });
    voices = synth.getVoices();
  }
  const voice = voices.find(item => item.lang.toLowerCase() === locale.toLowerCase()) || voices.find(item => item.lang.split('-')[0] === locale.split('-')[0]);
  if (!voice) throw new Error('This device has no speech voice installed for the selected language.');
  synth.cancel();
  const utterance = new SpeechSynthesisUtterance(String(text));
  utterance.lang = locale;
  utterance.voice = voice;
  utterance.rate = rate;
  utterance.onend = () => onEnd?.();
  utterance.onerror = event => { if (event.error !== 'interrupted' && event.error !== 'canceled') onEnd?.(new Error('Speech playback could not finish.')); };
  synth.speak(utterance);
}
export function stopSpeech() { window.speechSynthesis?.cancel(); }
export async function playRecording(url, onEnd, rate = 1) {
  stopSpeech();
  stopRecordingPlayback();
  playback = new Audio(url.startsWith('/') ? apiOrigin + url : url);
  playback.playbackRate = rate;
  playback.onended = () => onEnd?.();
  playback.onerror = () => onEnd?.(new Error('This recording could not be played.'));
  await playback.play();
}
export function stopRecordingPlayback() {
  if (playback) { playback.onended = null; playback.onerror = null; playback.pause(); playback.removeAttribute('src'); playback.load(); playback = null; }
}

export async function pickDocument() {
  return new Promise(resolve => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.pdf,.csv,.tsv,.xls,.xlsx,.xlsm,.ods,.doc,.docx,.odt,.pptx,.zip,.txt,.md,.json,.xml,.ofx,.eml,.html,.rtf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.heic,.heif';
    input.multiple = true;
    input.onchange = () => resolve(Array.from(input.files || []));
    input.oncancel = () => resolve(null);
    input.click();
  });
}

function download(blob, name) {
  const link = document.createElement('a');
  const url = URL.createObjectURL(blob);
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
export async function openPrivateFile(url, token, name) {
  const res = await fetch(url, {headers: {Authorization: 'Bearer ' + token}, cache: 'no-store'});
  if (!res.ok) throw new Error('This document could not be opened with your current access.');
  download(await res.blob(), name || 'document');
}
export async function exportText(text, name = 'visit-note.txt', mime = 'text/plain') {
  download(new Blob([text], {type: mime + ';charset=utf-8'}), name);
}
export function copyText(text) { return navigator.clipboard.writeText(text); }
export async function getValue(key) { return localStorage.getItem('tavomi:' + key); }
export async function setValue(key, value) {
  const name = 'tavomi:' + key;
  if (value == null) localStorage.removeItem(name); else localStorage.setItem(name, value);
}

export function loadGoogle() {
  if (window.google?.accounts?.id) return Promise.resolve();
  if (!identityLibrary) identityLibrary = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.onload = resolve;
    script.onerror = () => { identityLibrary = null; reject(new Error('Google sign-in could not load. Check your connection and try again.')); };
    document.head.appendChild(script);
  });
  return identityLibrary;
}

export async function silentGoogleIdToken() { return null; }

export async function googleIdToken({googleClientId, apiBase} = {}) {
  const clientId = googleClientId || import.meta.env.VITE_GOOGLE_CLIENT_ID || (await publicConfig(apiBase)).googleClientId;
  if (!clientId) throw new Error('Google sign-in is not configured on this server.');
  await loadGoogle();
  return new Promise((resolve, reject) => {
    const dialog = document.createElement('dialog');
    dialog.style.cssText = 'border:1px solid #ddd;border-radius:16px;padding:24px;font-family:system-ui';
    dialog.setAttribute('aria-label', 'Sign in to Tavomi');
    const heading = document.createElement('h2');
    heading.textContent = 'Sign in to Tavomi';
    const target = document.createElement('div');
    const cancel = document.createElement('button');
    cancel.textContent = 'Cancel';
    cancel.style.cssText = 'margin-top:16px;padding:8px 12px';
    const close = () => { dialog.close(); dialog.remove(); };
    const abort = () => { close(); reject(new Error('Google sign-in was cancelled.')); };
    dialog.addEventListener('cancel', e => { e.preventDefault(); abort(); });
    cancel.onclick = abort;
    dialog.append(heading, target, cancel);
    document.body.appendChild(dialog);
    dialog.showModal();
    window.google.accounts.id.initialize({client_id: clientId, callback: response => {
      close();
      if (response.credential) resolve(response.credential); else reject(new Error('Google did not return an identity token.'));
    }});
    window.google.accounts.id.renderButton(target, {theme: 'outline', size: 'large', text: 'signin_with'});
  });
}
