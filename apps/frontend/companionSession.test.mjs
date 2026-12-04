import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

test('opening a new invitation does not reuse a previous participant session', () => {
  const values = new Map([['verdict_companion_session', 'previous-meeting-token']]);
  const elements = new Map();
  let requests = 0;
  const context = {
    location: { hash: '#new-invitation', pathname: '/' },
    history: { replaceState() {} },
    sessionStorage: { getItem: key => values.get(key), removeItem: key => values.delete(key), setItem: (key, value) => values.set(key, value) },
    document: { getElementById: id => { if (!elements.has(id)) elements.set(id, { addEventListener() {} }); return elements.get(id); } },
    fetch: () => { requests++; throw Error('A previous session must not be used'); },
    setInterval() { throw Error('A previous session must not be polled'); }, clearInterval() {},
  };
  vm.runInNewContext(readFileSync(new URL('../companion/companion.js', import.meta.url), 'utf8'), context);
  assert.equal(values.has('verdict_companion_session'), false);
  assert.equal(requests, 0);
});
