import {test} from 'node:test';
import assert from 'node:assert/strict';
import {encodeFrame} from './framing.mjs';

test('encodes protocol header and clipped samples in little endian', () => {
  const frame = new DataView(encodeFrame(1, 258, 300, [-2, 0, 2]));
  assert.equal(frame.getUint8(0), 1);
  assert.equal(frame.getUint32(1, true), 258);
  assert.equal(frame.getUint32(5, true), 300);
  assert.equal(frame.getInt16(9, true), -32768);
  assert.equal(frame.getInt16(13, true), 32767);
});
test('rejects unsupported channels and oversized frames', () => {
  assert.throws(() => encodeFrame(2, 0, 0, [0]), RangeError);
  assert.throws(() => encodeFrame(0, 0, 0, new Float32Array(3201)), RangeError);
});
