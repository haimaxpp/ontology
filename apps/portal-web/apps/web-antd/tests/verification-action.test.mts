import assert from 'node:assert/strict';
import test from 'node:test';

import {
  readActionPreview,
  readActionReceipt,
  verificationAuditTarget,
} from '../src/views/service/verification-action.ts';

const request = {
  name: 'create_incident',
  body: {
    clientKey: 'preview-client-key',
    packageKey: 'itsm',
    params: { title: '样例故障' },
    releaseSetId: 'set-one',
    scenarioKey: 'itsm-self-service',
  },
};
const meta = {
  auditTraceId: 'saved-preview',
  packageKey: 'itsm',
  releaseSetId: 'set-one',
  scenarioKey: 'itsm-self-service',
};

test('successful preview keeps the exact request and separates its nested credential from the display', () => {
  const parsed = readActionPreview({
    data: { outcome: 'preview_ok', impact: '将在样例环境创建本人故障单', confirmToken: 'fixture-token' },
    meta,
  }, request);

  assert.deepEqual(parsed.confirmation, { name: request.name, body: { ...request.body, confirmToken: 'fixture-token' } });
  assert.deepEqual(parsed.receipt.data, { outcome: 'preview_ok', impact: '将在样例环境创建本人故障单' });
  assert.deepEqual(verificationAuditTarget(parsed.receipt), { tab: 'actions', traceId: 'saved-preview' });
});

test('pending or rejected preview exposes its non-sensitive outcome, never a confirmation', () => {
  for (const outcome of ['pending', 'rejected']) {
    const parsed = readActionPreview({
      data: { outcome, confirmToken: 'fixture-token', missing: ['description', 'contact'] },
      meta,
    }, request);
    assert.equal(parsed.confirmation, null);
    assert.deepEqual(parsed.receipt.data, { outcome, missing: 'description、contact' });
  }
});

test('preview refuses malformed envelopes and success from a different scope', () => {
  const success = { outcome: 'preview_ok', confirmToken: 'fixture-token' };
  assert.throws(() => readActionPreview(success, request));
  for (const field of ['packageKey', 'releaseSetId', 'scenarioKey']) {
    const parsed = readActionPreview({ data: success, meta: { ...meta, [field]: 'different' } }, request);
    assert.equal(parsed.confirmation, null);
  }
  for (const confirmToken of [undefined, 1, ' ']) {
    assert.equal(readActionPreview({ data: { ...success, confirmToken }, meta }, request).confirmation, null);
  }
});

test('Action replay links its persisted audit event; unaudited refusals and search hints do not link', () => {
  const replay = readActionReceipt({ data: { outcome: 'executed' }, meta: { traceId: 'request', auditTraceId: 'original' } });
  assert.deepEqual(verificationAuditTarget(replay), { tab: 'actions', traceId: 'original' });
  const refusal = readActionReceipt({ data: { outcome: 'rejected' }, meta: { traceId: 'request' } });
  assert.equal(verificationAuditTarget(refusal), null);
  assert.equal(verificationAuditTarget({ data: { route: 'exact', hint: 'use query_object' }, meta: { traceId: 'request' } }), null);
  assert.deepEqual(verificationAuditTarget({ data: { found: false }, meta: { traceId: 'empty-read' } }), { tab: 'evidence', traceId: 'empty-read' });
});
