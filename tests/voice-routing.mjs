import assert from 'node:assert/strict';
import test from 'node:test';
import {effectiveVoiceProvider, recordingError, transcriberName, voiceUploadPath, wisprCaptureSettings} from '../src/voice.js';

const guidance = /Wispr Flow keyboard or desktop app.*type your question/;

test('only Wispr has an embedded capture route in all three languages', () => {
  assert.equal(transcriberName('wispr'), 'Wispr Flow');
  for (const provider of [null, 'groq', 'sarvam', 'device', 'unknown']) {
    assert.equal(transcriberName(provider), undefined);
  }
  for (const language of ['en', 'ta', 'hi']) {
    assert.equal(voiceUploadPath(language), `voice?language=${language}&provider=wispr`);
  }
  assert.match(recordingError('Old provider', 409), guidance);
});

test('browser recognition fills in only without a server provider and when it exists', t => {
  assert.equal(effectiveVoiceProvider(null), null);
  globalThis.window = {webkitSpeechRecognition: class {}};
  t.after(() => delete globalThis.window);
  for (const missing of [null, undefined, '']) assert.equal(effectiveVoiceProvider(missing), 'browser');
  assert.equal(effectiveVoiceProvider('wispr'), 'wispr');
  assert.equal(transcriberName('browser'), 'Your browser’s speech service');
});

test('an explicitly unavailable provider is rejected before capability lookup', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', () => { throw new Error('unexpected request'); });
  for (const voiceProvider of [null, '', 'sarvam', 'groq', 'device', 'WISPR']) {
    await assert.rejects(wisprCaptureSettings({voiceProvider}), guidance);
  }
  assert.equal(fetch.mock.callCount(), 0);
});

test('a stale or unavailable server cannot authorize a new Wispr recording', async t => {
  const fetch = t.mock.method(globalThis, 'fetch');
  for (const voiceProvider of [null, undefined, 'groq', 'sarvam']) {
    fetch.mock.mockImplementation(async () => Response.json({voiceProvider}));
    await assert.rejects(wisprCaptureSettings({voiceProvider: 'wispr'}), guidance);
  }
  fetch.mock.mockImplementation(async () => { throw new Error('Offline'); });
  await assert.rejects(wisprCaptureSettings(), guidance);
  fetch.mock.mockImplementation(async () => new Response('', {status: 503}));
  await assert.rejects(wisprCaptureSettings(), guidance);
});

test('the live server confirms Wispr and its capture limit', async t => {
  let limit;
  t.mock.method(globalThis, 'fetch', async url => {
    assert.equal(url, 'https://tavomi.example/api/features');
    return Response.json({voiceProvider: 'wispr', voiceMaxSeconds: limit});
  });
  for (const [advertised, expected] of [[360, 300000], [15, 14000], [1, 500], [null, 300000]]) {
    limit = advertised;
    const settings = await wisprCaptureSettings({voiceProvider: 'wispr', apiBase: 'https://tavomi.example/api/'});
    assert.equal(settings.listening, 'Listening with Wispr Flow.');
    assert.equal(settings.stopAfterMs, expected);
  }
});
