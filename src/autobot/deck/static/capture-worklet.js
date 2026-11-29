// The deck's capture worklet (DK-13). It takes the float samples Chrome
// gives at the audio context's rate, resamples them to the listener's rate
// by linear interpolation, converts them to 16-bit integers, and posts one
// listener frame at a time. It recognises nothing and keeps nothing: wake
// words and speech are the NUC's (DK-36).
//
// The arithmetic follows `autobot/deck/frames.py` step for step, which is
// the reference and what the tests run:
//
// - the position of output sample n in the input is n * rate / to, the
//   product first and the division second, never accumulated;
// - the output is left + (right - left) * share;
// - a float becomes an integer as floor(clipped * 32767 + 0.5);
// - only whole frames are posted.
//
// A change here is a change there, and the other way round.

"use strict";

// What a float sample of 1.0 becomes as a 16-bit integer.
const INT16_SCALE = 32767;

class CaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const given = (options && options.processorOptions) || {};
    // The listener's rate and frame length, as the page was served them.
    this.to = given.sampleRate;
    this.frameSamples = given.frameSamples;
    // The context's rate: a global of the worklet's scope.
    this.rate = sampleRate;
    // The frame being filled, and how much of it is.
    this.frame = new Int16Array(this.frameSamples);
    this.filled = 0;
    // The input samples seen so far, the last sample of the block before
    // this one, and the output samples made so far.
    this.seen = 0;
    this.last = 0;
    this.made = 0;
  }

  // The input sample at absolute index `index`, which is in `block` or is
  // the last sample of the block before it.
  sample(block, index) {
    const at = index - this.seen;
    return at < 0 ? this.last : block[at];
  }

  process(inputs) {
    const block = inputs[0] && inputs[0][0];
    if (!block || block.length === 0) return true;
    const end = this.seen + block.length;
    for (;;) {
      const position = (this.made * this.rate) / this.to;
      const left = Math.floor(position);
      // The right neighbour has to have arrived.
      if (left + 1 >= end) break;
      const share = position - left;
      const a = this.sample(block, left);
      const b = this.sample(block, left + 1);
      const value = a + (b - a) * share;
      const clipped = Math.min(1, Math.max(-1, value));
      this.frame[this.filled] = Math.floor(clipped * INT16_SCALE + 0.5);
      this.filled += 1;
      this.made += 1;
      if (this.filled === this.frameSamples) {
        const whole = this.frame;
        this.frame = new Int16Array(this.frameSamples);
        this.filled = 0;
        this.port.postMessage(whole.buffer, [whole.buffer]);
      }
    }
    this.last = block[block.length - 1];
    this.seen = end;
    return true;
  }
}

registerProcessor("capture", CaptureProcessor);
