import assert from 'node:assert/strict';
import { test } from 'node:test';

import { validateStructureJson } from '../src/views/studio/structure-json.ts';

test('preserves raw JSON and its integer literals when validating upload', () => {
  const text = '{ "schemaVersion": 1, "functions": [{"paramSchema":{"maximum":9007199254740993}}] }';
  assert.equal(validateStructureJson(text), text);
});

test('rejects malformed JSON and non-object documents', () => {
  assert.throws(() => validateStructureJson('{'), /有效的结构 JSON/);
  for (const value of ['null', '[]', '42']) {
    assert.throws(() => validateStructureJson(value), /必须是对象/);
  }
});

test('enforces the UTF-8 document byte limit before parsing', () => {
  const text = `{"label":"${'测'.repeat(180_000)}"}`;
  assert.throws(() => validateStructureJson(text), /512 KiB/);
});
