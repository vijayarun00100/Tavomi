export const overviewPhrases = {
  en: { first: 'Add a bank statement', records: 'Show my recurring payments' },
  ta: { first: 'வங்கி அறிக்கையைச் சேர்', records: 'மாதந்தோறும் யாருக்குப் பணம் சென்றது?' },
  hi: { first: 'बैंक स्टेटमेंट जोड़ें', records: 'हर महीने किसे पैसे दिए गए?' },
};

// Match direct file-picker commands only. Questions about a statement still go to the case.
const addStatementCommands = [
  /^(?:please )?(?:add|upload|attach) (?:(?:my|a|the|our) )?(?:bank )?(?:statement|document|file|receipt)(?: please)?$/iu,
  /^(?:ஒரு )?(?:வங்கி )?(?:அறிக்கை(?:யை(?:ச்)?)?|ஸ்டேட்மெண்ட்(?:டை)?|ஆவணத்தை|ரசீதை) (?:சேர்|சேர்க்க|சேர்க்கவும்|சேருங்கள்|பதிவேற்று|பதிவேற்றவும்)$/u,
  /^(?:एक )?(?:बैंक )?(?:स्टेटमेंट|स्टेटमेन्ट|दस्तावेज़|रसीद) (?:जोड़ें|जोड़ो|जोड़ दो|जोड़ना है|अपलोड करें|अपलोड करो)$/u,
];
export function asksToAddDocument(text) {
  const words = String(text).normalize('NFC').trim().replace(/[.!?।]+$/u, '').trim().replace(/\s+/gu, ' ');
  return addStatementCommands.some(pattern => pattern.test(words));
}

export function apiUrl(base = '', path = '') {
  const prefix = String(base || '').replace(/\/$/, '').replace(/\/api$/, '');
  return prefix + '/api/' + path;
}

export function voiceLocale(language) {
  const code = String(language || 'en').toLowerCase().split(/[-_]/)[0];
  if (code === 'ta' || code === 'tamil' || code === 'தமிழ்') return 'ta-IN';
  if (code === 'hi' || code === 'hindi' || code === 'हिन्दी') return 'hi-IN';
  return 'en-IN';
}

export async function publicConfig(apiBase) {
  const response = await fetch(apiUrl(apiBase, 'features'));
  if (!response.ok) throw new Error('Could not check the available sign-in and voice options.');
  return response.json();
}

const wisprUnavailable = 'In-app Wispr Flow is unavailable. Use the Wispr Flow keyboard or desktop app to dictate into the question field, or type your question.';

// Only web browsers define these. The native apps get null.
export function browserRecognition() {
  return globalThis.window?.SpeechRecognition || globalThis.window?.webkitSpeechRecognition || null;
}

// A speech key on the server always wins. The browser's own recognition fills in without one.
export function effectiveVoiceProvider(serverProvider) {
  return serverProvider || (browserRecognition() ? 'browser' : null);
}

export function transcriberName(provider) {
  if (provider === 'wispr') return 'Wispr Flow';
  return provider === 'browser' ? 'Your browser’s speech service' : undefined;
}

export async function wisprCaptureSettings({voiceProvider, apiBase} = {}) {
  if (voiceProvider !== undefined && voiceProvider !== 'wispr') throw new Error(wisprUnavailable);
  // Configuration can change while a workspace stays open. Check before touching the microphone.
  let config;
  try { config = await publicConfig(apiBase); } catch { throw new Error(wisprUnavailable); }
  if (config?.voiceProvider !== 'wispr') throw new Error(wisprUnavailable);
  const seconds = Math.floor(Number(config.voiceMaxSeconds));
  const stopAfterMs = Number.isFinite(seconds) && seconds >= 1
    ? Math.min(300000, seconds * 1000 - Math.min(1000, seconds * 500))
    : 300000;
  return {listening: 'Listening with Wispr Flow.', stopAfterMs};
}

export function voiceUploadPath(language) {
  return 'voice?language=' + voiceLocale(language).split('-')[0] + '&provider=wispr';
}

export function recordingError(message, status) {
  if (status === 409) return wisprUnavailable;
  return message || 'No transcript was received. Try again or type your question.';
}

export function microphoneLevel(...frames) {
  let squares = 0;
  let count = 0;
  for (const frame of frames) {
    count += frame.length;
    for (const sample of frame) squares += sample * sample;
  }
  return count ? Math.min(1, Math.sqrt(squares / count) * 4) : 0;
}

// Average input frames to retain the elapsed time when converting common 44.1 / 48 kHz microphones.
export function wavFromFrames(chunks, sampleRate) {
  const input = new Float32Array(chunks.reduce((size, chunk) => size + chunk.length, 0));
  let offset = 0;
  for (const chunk of chunks) { input.set(chunk, offset); offset += chunk.length; }
  const ratio = sampleRate / 16000;
  const size = Math.floor(input.length / ratio);
  const bytes = new ArrayBuffer(44 + size * 2);
  const view = new DataView(bytes);
  function tag(position, value) {
    for (let i = 0; i < value.length; i++) view.setUint8(position + i, value.charCodeAt(i));
  }
  tag(0, 'RIFF'); view.setUint32(4, 36 + size * 2, true); tag(8, 'WAVE');
  tag(12, 'fmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
  view.setUint16(22, 1, true); view.setUint32(24, 16000, true);
  view.setUint32(28, 32000, true); view.setUint16(32, 2, true);
  view.setUint16(34, 16, true); tag(36, 'data'); view.setUint32(40, size * 2, true);
  for (let i = 0; i < size; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.max(start + 1, Math.floor((i + 1) * ratio)));
    let total = 0;
    for (let n = start; n < end; n++) total += input[n];
    const sample = Math.max(-1, Math.min(1, total / (end - start)));
    view.setInt16(44 + i * 2, sample < 0 ? sample * 32768 : sample * 32767, true);
  }
  return bytes;
}
