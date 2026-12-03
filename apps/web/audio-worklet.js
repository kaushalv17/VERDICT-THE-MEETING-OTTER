/* Capture mono samples from the browser's actual audio clock. */
class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = [];
    this.firstFrame = null;
    this.stopped = false;
    this.port.onmessage = ({data}) => {
      if (data === 'flush') {
        this.stopped = true;
        this.emit();
        this.port.postMessage({type: 'flushed'});
      }
    };
  }
  emit() {
    if (!this.buffer.length) return;
    const samples = new Float32Array(this.buffer);
    this.port.postMessage({type: 'samples', firstFrame: this.firstFrame, samples}, [samples.buffer]);
    this.buffer = [];
    this.firstFrame = null;
  }
  process(inputs) {
    if (this.stopped) return false;
    const channels = inputs[0];
    if (!channels || !channels.length) return true;
    const length = channels[0].length;
    for (let i = 0; i < length; i++) {
      if (this.firstFrame === null) this.firstFrame = currentFrame + i;
      let sample = 0;
      for (const channel of channels) sample += channel[i] || 0;
      this.buffer.push(sample / channels.length);
      if (this.buffer.length >= Math.round(sampleRate / 10)) this.emit();
    }
    return true;
  }
}
registerProcessor('verdict-capture', CaptureProcessor);
