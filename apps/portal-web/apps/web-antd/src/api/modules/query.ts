import { api } from '#/api/request';

export type RuntimeType = {
  channel: string;
  label: string;
  localName: string;
  packageKey: string;
  primaryKey: string;
  readModes: string[];
  typeId: string;
};

export async function loadRuntimeTypes(scenarioKey: string, packageKey = 'itsm') {
  const { payload } = await api<{ items: RuntimeType[]; releaseSetId: string }>(
    `/api/v1/runtime/object-types?packageKey=${encodeURIComponent(packageKey)}&scenarioKey=${encodeURIComponent(scenarioKey)}`,
  );
  return payload;
}

export type SampleFault = 'api' | 'sql';

async function postRuntime<T>(operation: string, body: Record<string, unknown>, fault?: SampleFault): Promise<T> {
  const { payload } = await api<T>(`/api/v1/runtime/${operation}`, {
    method: 'POST',
    body: JSON.stringify(body),
    headers: fault ? { 'X-OntoCore-Sample-Fault': fault } : undefined,
  });
  return payload;
}

export async function queryExact(body: Record<string, unknown>, fault?: SampleFault) {
  return postRuntime<{ data: Record<string, unknown>; meta: Record<string, unknown> }>('query-object', body, fault);
}

export type RuntimeList = {
  asOf?: null | string;
  channel: string;
  items: { fields?: Record<string, unknown>; id: string; status?: string; title?: string }[];
  nextCursor: null | string;
  releaseSetId: string;
  traceId: string;
};

export function listInstances(body: Record<string, unknown>, fault?: SampleFault): Promise<RuntimeList> {
  return postRuntime<RuntimeList>('instance-lists', body, fault);
}

export function previewRuntimeRequest(body: {
  mode: 'exact' | 'list'; releaseSetId: string; scenarioKey: string; typeId: string;
}) {
  return postRuntime<{ statementTemplate: null | string; summary: string }>('request-preview', body);
}

export type RuntimeGraph = {
  edges: { from: string; linkTypeId: string; to: string }[];
  nodes: {
    asOf?: null | string;
    channel: string;
    fields: Record<string, unknown>;
    id: string;
    typeId: string;
  }[];
  releaseSetId: string;
  stops: { code: string; fromId: string; linkTypeId: string; message: string }[];
  traceId: string;
  truncated: boolean;
};

export function loadInstanceGraph(body: Record<string, unknown>, fault?: SampleFault): Promise<RuntimeGraph> {
  return postRuntime<RuntimeGraph>('instance-graph', body, fault);
}
