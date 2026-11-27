// Exercise the actual visual bars and AudioWorklet. All samples are synthesized in memory.
const assert = require("node:assert/strict");

async function watchBars(page, stimulus, duration = 1200) {
  return page.getByTestId("voice-level-meter").evaluate(
    async (meter, { stimulus, duration }) => {
      const bars = [
        ...meter.querySelectorAll('[data-testid="voice-level-bar"]'),
      ];
      if (bars.length !== 11)
        throw new Error(
          "Expected eleven visible history bars; found " + bars.length,
        );
      if (typeof stimulus === "number") {
        const { context, gain } = window.qaTone;
        gain.gain.setValueAtTime(stimulus, context.currentTime);
      }
      const samples = [];
      const end = performance.now() + duration;
      do {
        await new Promise(requestAnimationFrame);
        samples.push(bars.map((bar) => bar.getBoundingClientRect().height));
      } while (performance.now() < end);
      return samples;
    },
    { stimulus, duration },
  );
}

function assertRest(samples, label) {
  const heights = samples.flat();
  assert.ok(
    Math.min(...heights) >= 2 && Math.max(...heights) <= 3.5,
    label +
      ": expected resting dots between 2 and 3.5px; observed " +
      Math.min(...heights) +
      " to " +
      Math.max(...heights),
  );
  assert.ok(
    Math.max(...heights) - Math.min(...heights) < 0.25,
    label + ": silent bars moved.",
  );
}

function provideGeneratedMicrophone() {
  window.qaMicRequests = 0;
  window.qaRecognizers = 0;
  window.SpeechRecognition = window.webkitSpeechRecognition = class {
    constructor() {
      window.qaRecognizers++;
      throw new Error("Unexpected browser recognition");
    }
  };

  Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
    configurable: true,
    value: async ({ audio }) => {
      window.qaMicRequests++;
      if (!audio) throw new Error("Expected an audio request.");
      if (window.qaDenyMic)
        throw new DOMException(
          "Test denied microphone access",
          "NotAllowedError",
        );
      if (window.qaHoldStart)
        await new Promise((resolve) => {
          window.qaStartCapture = resolve;
        });
      if (window.qaTone) await window.qaTone.context.close();
      const context = new AudioContext();
      const oscillator = context.createOscillator();
      oscillator.frequency.value = 500;
      const gain = context.createGain();
      gain.gain.value = 0;
      const destination = context.createMediaStreamDestination();
      oscillator.connect(gain).connect(destination);
      oscillator.start();
      await context.resume();
      window.qaTone = { context, gain, stream: destination.stream };
      return destination.stream;
    },
  });
}

function assertRecordedLevels(wav) {
  assert.equal(wav.toString("ascii", 0, 4), "RIFF");
  assert.equal(wav.toString("ascii", 8, 12), "WAVE");
  assert.equal(wav.readUInt16LE(20), 1, "PCM encoding");
  assert.equal(wav.readUInt16LE(22), 1, "Mono");
  assert.equal(wav.readUInt32LE(24), 16000);
  assert.equal(wav.readUInt16LE(34), 16);
  const samplesPerWindow = 800;
  const rms = [];
  for (
    let offset = 44;
    offset + samplesPerWindow * 2 <= wav.length;
    offset += samplesPerWindow * 2
  ) {
    let energy = 0;
    for (let index = 0; index < samplesPerWindow; index++) {
      const sample = wav.readInt16LE(offset + index * 2) / 32768;
      energy += sample * sample;
    }
    rms.push(Math.sqrt(energy / samplesPerWindow));
  }
  const quiet = rms.findIndex((value) => value > 0.015 && value < 0.045);
  const loud = rms.findIndex((value) => value > 0.28);
  assert.ok(
    rms[0] < 0.0001 &&
      quiet > 0 &&
      loud > quiet &&
      rms.slice(loud + 1).some((value) => value < 0.0001),
    "The local WAV must contain the generated silence, quiet tone, loud tone and return to silence in order.",
  );
}

async function verifyPcmLevels(page, reduced = false) {
  if (reduced) {
    assertRest(await watchBars(page, 0.55), "Reduced motion during loud audio");
    return;
  }
  assertRest(await watchBars(page, 0), "PCM silence");
  const quiet = await watchBars(page, 0.04);
  const loud = await watchBars(page, 0.55);
  assert.ok(
    quiet.some((frame) => frame.at(-1) > frame[0] + 1),
    "Quiet audio should enter at the right edge of the history.",
  );
  const quietHeight = Math.max(...quiet.at(-1));
  const loudHeight = Math.max(...loud.at(-1));
  assert.ok(
    quietHeight > 4 && loudHeight >= quietHeight + 2,
    "The meter must distinguish quiet from loud; observed " +
      quietHeight +
      " and " +
      loudHeight +
      "px.",
  );
  await watchBars(page, 0);
  assertRest(await watchBars(page, null, 400), "PCM after the tone stops");
  console.log(
    "PCM levels at " +
      page.viewportSize().width +
      "px: quiet " +
      quietHeight.toFixed(1) +
      "px, loud " +
      loudHeight.toFixed(1) +
      "px.",
  );
}

module.exports = {
  provideGeneratedMicrophone,
  verifyPcmLevels,
  assertRecordedLevels,
};
