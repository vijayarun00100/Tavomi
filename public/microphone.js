// The browser supplies mono Float32 samples at the actual AudioContext sample rate.
class Microphone extends AudioWorkletProcessor {
  process(inputs) {
    const samples = inputs[0]?.[0];
    if (samples?.length) {
      const frame = samples.slice();
      this.port.postMessage(frame, [frame.buffer]);
    }
    return true;
  }
}
registerProcessor('tavomi-microphone', Microphone);
