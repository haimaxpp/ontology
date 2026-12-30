type ReceiptMeta = {
  auditTraceId?: string;
  environment?: string;
  releaseSetId?: string;
  traceId?: string;
};

export type InvokeResult = {
  auditTab?: 'actions';
  data: Record<string, unknown>;
  meta: ReceiptMeta;
};

export type ActionRequest = {
  name: string;
  body: {
    clientKey: string;
    packageKey: string;
    params: Record<string, string>;
    releaseSetId: string;
    scenarioKey: string;
  };
};

export type ActionConfirmation = {
  name: string;
  body: ActionRequest['body'] & { confirmToken: string };
};

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function actionEnvelope(payload: unknown) {
  const envelope = asRecord(payload);
  const data = asRecord(envelope?.data);
  const meta = asRecord(envelope?.meta);
  if (!data || !meta || typeof data.outcome !== 'string') {
    throw new Error('动作回执格式不正确');
  }
  return { data, meta };
}

export function readActionReceipt(payload: unknown): InvokeResult {
  const { data, meta } = actionEnvelope(payload);
  const fields = ['environment', 'impact', 'outcome', 'reason', 'reporterCode', 'ticketNo', 'urgeCount'];
  const display = Object.fromEntries(fields.flatMap((key) => {
    const value = data[key];
    return typeof value === 'string' || typeof value === 'number' ? [[key, value]] : [];
  }));
  const missing: unknown[] = Array.isArray(data.missing) ? data.missing : [];
  return {
    auditTab: 'actions',
    data: missing.length
      ? { ...display, missing: missing.filter((item) => typeof item === 'string').join('、') }
      : display,
    meta: Object.fromEntries(['auditTraceId', 'environment', 'releaseSetId', 'traceId'].flatMap((key) => {
      const value = meta[key];
      return typeof value === 'string' ? [[key, value]] : [];
    })),
  };
}

export function readActionPreview(payload: unknown, request: ActionRequest): {
  confirmation: ActionConfirmation | null;
  receipt: InvokeResult;
} {
  const { data, meta } = actionEnvelope(payload);
  const { body, name } = request;
  const token = data.confirmToken;
  const matchesScope = meta.packageKey === body.packageKey
    && meta.releaseSetId === body.releaseSetId && meta.scenarioKey === body.scenarioKey;
  const confirmation = data.outcome === 'preview_ok' && matchesScope && typeof token === 'string' && token.trim()
    ? { name, body: { ...body, confirmToken: token } }
    : null;
  return { confirmation, receipt: readActionReceipt(payload) };
}

export function verificationAuditTarget(receipt: InvokeResult | null): {
  tab: 'actions' | 'evidence'; traceId: string;
} | null {
  if (!receipt) return null;
  if (receipt.auditTab === 'actions') {
    return receipt.meta.auditTraceId ? { tab: 'actions', traceId: receipt.meta.auditTraceId } : null;
  }
  if (receipt.data.route === 'exact' && receipt.data.hint === 'use query_object') return null;
  return receipt.meta.traceId ? { tab: 'evidence', traceId: receipt.meta.traceId } : null;
}
