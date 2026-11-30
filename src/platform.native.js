import {NativeEventEmitter, NativeModules, PermissionsAndroid, Platform} from 'react-native';
import Clipboard from '@react-native-clipboard/clipboard';
import {pick, saveDocuments, errorCodes, isErrorWithCode, types} from '@react-native-documents/picker';
import {GoogleSignin} from '@react-native-google-signin/google-signin';
import BlobUtil from 'react-native-blob-util';
import * as Keychain from 'react-native-keychain';
import {apiUrl, wisprCaptureSettings, publicConfig, recordingError, voiceUploadPath, voiceLocale} from './voice';

const media = NativeModules.TavomiMedia;
const simulatorOrigin = Platform.OS === 'android' ? 'http://10.0.2.2:8765' : 'http://127.0.0.1:8765';
export const apiOrigin = (media?.apiOrigin || (__DEV__ ? simulatorOrigin : '')).replace(/\/$/, '');
let currentVoice;
// The native module owns one recorder. Its permission prompt can outlive the screen that opened it.
let captureRelease = Promise.resolve();
let speechEnd;
let playbackEnd;
const events = new NativeEventEmitter(media);

function finish(session, status = '', needsKeyboard = false) {
  clearTimeout(session.limit); clearInterval(session.levelTimer);
  if (currentVoice !== session) return;
  currentVoice = null;
  session.onEnd?.(status, needsKeyboard);
}

export async function startVoice(options = {}) {
  if (currentVoice) throw new Error('Voice input is already in use. Try again in a moment.');
  const session = {...options};
  currentVoice = session;
  try {
    session.settings = await wisprCaptureSettings(options);
    if (session.cancelled) return;
    if (Platform.OS === 'android') {
      const permission = await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.RECORD_AUDIO);
      if (permission !== PermissionsAndroid.RESULTS.GRANTED) throw new Error('Microphone access was denied. Allow access in Settings or type your question.');
    }
    await captureRelease;
    if (session.cancelled) return;
    session.capture = media.startCapture();
    await session.capture;
    if (session.cancelled) return;
    session.onPhase?.('listening', session.settings.listening);
    session.levelTimer = setInterval(async () => {
      try { const value = await media.level(); if (currentVoice === session && !session.cancelled) session.onLevel?.(value); } catch {}
    }, 100);
    session.limit = setTimeout(() => {
      if (currentVoice === session && !session.cancelled) void stopVoice({atLimit: true});
    }, session.settings.stopAfterMs);
  } catch (error) {
    if (!session.cancelled) finish(session, error.message || 'Voice input could not start. Try again or type.', true);
  }
}

export async function stopVoice({discard = false, atLimit = false} = {}) {
  const session = currentVoice;
  if (!session) return;

  if (discard) {
    session.discard = true;
    finish(session);
    session.upload?.cancel();
  }
  if (session.cancelled) return;
  session.cancelled = true;
  clearTimeout(session.limit); clearInterval(session.levelTimer);
  if (!session.capture) { finish(session, 'No audio was recorded. Try again or type.', true); return; }
  if (!discard) session.onPhase?.('transcribing', 'Transcribing your question…');
  const stopped = session.capture.then(() => media.stopCapture());
  captureRelease = stopped.catch(()=>{});
  if (discard) {
    // A pending iOS permission sheet can delay stopCapture. Navigation may proceed while it settles.
    void stopped.then(path => path && BlobUtil.fs.unlink(path)).catch(()=>{});
    return;
  }
  let path;
  try {
    path = await stopped;
    if (session.discard) return;
    if (!path) throw new Error('No audio was recorded.');
    const endpoint = apiUrl(session.apiBase, voiceUploadPath(session.language));
    session.upload = BlobUtil.fetch('POST', endpoint, {
      'Content-Type': 'audio/wav', ...(session.token ? {Authorization: 'Bearer ' + session.token} : {}),
    }, BlobUtil.wrap(path));
    const response = await session.upload;
    let data = {};
    try { data = await response.json(); } catch {}
    const transcript = typeof data?.text === 'string' ? data.text.trim() : '';
    if (response.info().status >= 400 || !transcript) throw new Error(recordingError(typeof data?.detail === 'string' ? data.detail : null, response.info().status));
    if (currentVoice !== session || session.discard) return;
    session.onText?.(transcript);
    finish(session, atLimit ? 'Transcript ready. Recording stopped at the time limit.' : 'Transcript ready.');
  } catch (error) {
    if (!session.discard) finish(session, error.message || 'Recording could not be transcribed.', true);
  } finally {
    if (path) await BlobUtil.fs.unlink(path).catch(() => {});
  }
}

function completion(type, requestId, onEnd) {
  return events.addListener('tavomiMedia', ({kind, message}) => {
    if (message !== requestId || (kind !== type + 'End' && kind !== type + 'Error')) return;
    if (type === 'speech') { speechEnd?.remove(); speechEnd = null; } else { playbackEnd?.remove(); playbackEnd = null; }
    onEnd?.(kind.endsWith('Error') ? new Error('Audio playback could not finish.') : undefined);
  });
}
export async function speak(text, language, onEnd, rate = 1) {
  stopSpeech(); stopRecordingPlayback();
  const id = String(Date.now()) + Math.random();
  speechEnd = completion('speech', id, onEnd);
  try { await media.speak(String(text), voiceLocale(language), id, rate); } catch (error) { speechEnd?.remove(); throw error; }
}
export function stopSpeech() { speechEnd?.remove(); speechEnd = null; media.stopSpeech(); }
export async function playRecording(url, onEnd) {
  stopSpeech(); stopRecordingPlayback();
  const id = String(Date.now()) + Math.random();
  playbackEnd = completion('playback', id, onEnd);
  try { await media.playRecording(url.startsWith('/') ? apiOrigin + url : url, id); } catch (error) { playbackEnd?.remove(); throw error; }
}
export function stopRecordingPlayback() { playbackEnd?.remove(); playbackEnd = null; media.stopRecordingPlayback(); }

const cancelled = error => isErrorWithCode(error) && error.code === errorCodes.OPERATION_CANCELED;
export async function pickDocument() {
  try {
    const docs = await pick({allowMultiSelection: true, type: [types.allFiles], mode: 'import'});
    return docs.map(doc => ({uri: doc.uri, name: doc.name || 'document', type: doc.type || 'application/octet-stream'}));
  } catch (error) { if (cancelled(error)) return null; throw error; }
}

function safeName(name) { return String(name || 'document').replace(/[/\\\u0000-\u001f]/g, '_').replace(/^\.+/, '_').slice(0, 160) || 'document'; }
async function saveTemp(name, mime, write) {
  const folder = BlobUtil.fs.dirs.CacheDir + '/tavomi-share-' + Date.now() + '-' + Math.random().toString(36).slice(2);
  const path = folder + '/' + safeName(name);
  await BlobUtil.fs.mkdir(folder);
  try {
    const actualType = await write(path);
    const result = await saveDocuments({sourceUris: ['file://' + path.split('/').map(encodeURIComponent).join('/')], mimeType: actualType || mime, copy: true, fileName: safeName(name)});
    if (result[0]?.error) throw new Error(result[0].error);
  } catch (error) { if (!cancelled(error)) throw error; }
  finally { await BlobUtil.fs.unlink(folder).catch(() => {}); }
}

export function openPrivateFile(url, token, name) {
  return saveTemp(name, 'application/octet-stream', async path => {
    const response = await BlobUtil.config({path}).fetch('GET', url, {Authorization: 'Bearer ' + token, 'Cache-Control': 'no-store'});
    if (response.info().status >= 400) throw new Error('This document could not be opened with your current access.');
    const headers = response.info().headers || {};
    return headers['Content-Type'] || headers['content-type'];
  });
}
export function exportText(text, name = 'visit-note.txt', mime = 'text/plain') { return saveTemp(name, mime, async path => { await BlobUtil.fs.writeFile(path, text, 'utf8'); }); }
export async function copyText(text) { Clipboard.setString(String(text)); }
export async function getValue(key) {
  const entry = await Keychain.getGenericPassword({service: 'com.tavomi.' + key});
  return entry ? entry.password : null;
}
export async function setValue(key, value) {
  const options = {service: 'com.tavomi.' + key, accessible: Keychain.ACCESSIBLE.WHEN_UNLOCKED_THIS_DEVICE_ONLY};
  if (value == null) return Keychain.resetGenericPassword(options);
  return Keychain.setGenericPassword('tavomi', String(value), options);
}
async function configureGoogleSignIn({googleClientId, apiBase} = {}) {
  const webClientId = googleClientId || (await publicConfig(apiBase)).googleClientId;
  if (!webClientId) throw new Error('Google sign-in is not configured on this server.');
  const iosClientId = media.googleIosClientId;
  if (Platform.OS === 'ios' && !iosClientId) throw new Error('This iOS build needs a registered Google iOS client ID.');
  GoogleSignin.configure({webClientId, ...(Platform.OS === 'ios' ? {iosClientId} : {})});
}
export async function silentGoogleIdToken(options) {
  try {
    if (!GoogleSignin.hasPreviousSignIn()) return null;
    await configureGoogleSignIn(options);
    const result = await GoogleSignin.signInSilently();
    return result.type === 'success' ? result.data?.idToken || null : null;
  } catch {
    return null;
  }
}
export async function googleIdToken(options) {
  await configureGoogleSignIn(options);
  await GoogleSignin.hasPlayServices({showPlayServicesUpdateDialog: true});
  const result = await GoogleSignin.signIn();
  if (result.type === 'cancelled') throw new Error('Google sign-in was cancelled.');
  if (!result.data?.idToken) throw new Error('Google did not return an identity token.');
  return result.data.idToken;
}
