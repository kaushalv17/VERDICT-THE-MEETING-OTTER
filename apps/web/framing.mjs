// PCM16, 16 kHz. Caller must verify actual AudioContext.sampleRate.
export function encodeFrame(channel, sequence, captureMs, samples) {
  if (![0, 1].includes(channel) || !Number.isInteger(sequence) || sequence < 0 || sequence > 0xffffffff ||
      !Number.isInteger(captureMs) || captureMs < 0 || captureMs > 0xffffffff ||
      !samples.length || samples.length > 3200) throw new RangeError('Invalid audio frame');
  const out = new ArrayBuffer(9 + samples.length * 2);
  const view = new DataView(out);
  view.setUint8(0, channel);
  view.setUint32(1, sequence, true);
  view.setUint32(5, captureMs, true);
  for (let i = 0; i < samples.length; i++) {
    const sample = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(9 + i * 2, sample < 0 ? Math.round(sample * 32768) : Math.round(sample * 32767), true);
  }
  return out;
}
