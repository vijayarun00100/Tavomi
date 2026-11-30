import assert from 'node:assert/strict';
import test from 'node:test';
import {readAloud} from '../src/readAloud.js';

const PARTS = ['One.', 'Two.', 'Three.'];

async function run({fail = {}, slow, stopAfter, playFails} = {}) {
  const log = [];
  let current = true;
  await readAloud({
    fetchPart: async index => {
      log.push(`fetch ${index}`);
      if (slow === index) await new Promise(resolve => setTimeout(resolve, 50));
      if (fail[index]) throw new Error('unavailable');
      return {parts: PARTS, audio: PARTS[index]};
    },
    play: async audio => {
      if (playFails) throw new Error('blocked');
      log.push(`play ${audio}`);
      if (stopAfter === audio) current = false;
    },
    isCurrent: () => current,
    started: () => log.push('started'),
    fallback: rest => log.push(`device ${rest ?? 'everything'}`),
    done: () => log.push('done'),
    firstPartMs: 20,
  });
  return log;
}

test('each part is played while the next one is fetched', async () => {
  assert.deepEqual(await run(), [
    'fetch 0', 'fetch 1', 'started', 'play One.', 'fetch 2', 'play Two.', 'play Three.', 'done',
  ]);
});

test('a first part that fails or is slow leaves everything to the device voice', async () => {
  assert.deepEqual(await run({fail: {0: true}}), ['fetch 0', 'device everything']);
  assert.deepEqual(await run({slow: 0}), ['fetch 0', 'device everything']);
});

test('a later failure leaves only the unheard parts to the device voice', async () => {
  assert.deepEqual((await run({fail: {1: true}})).slice(-2), ['play One.', 'device Two. Three.']);
});

test('audio the browser refuses to play goes to the device voice', async () => {
  assert.equal((await run({playFails: true})).at(-1), 'device One. Two. Three.');
});

test('stopping ends it without a fallback or further playback', async () => {
  const log = await run({stopAfter: 'One.'});
  assert.equal(log.at(-1), 'play One.');
  assert.ok(!log.some(line => line.startsWith('device')));
});
