import { snapshotQuery } from '#/api/modules/snapshot';
import { api } from '#/api/request';

export type MappingRow = {
  boundCount: number;
  domainChannel: 'api' | 'sql';
  draftChannel: string;
  draftId: string;
  etag: number;
  imported: boolean;
  instanceSource?: string;
  inheritance: string;
  label: string;
  liveChannel: string;
  localName: string;
  packageKey: string;
  pendingPublish: boolean;
  propertyCount: number;
  qualifiedName: string;
  routeCategory: 'api' | 'none' | 'sql';
  tables: string[];
  typeId: string;
};

export type MappingDrift = {
  blockPublish?: boolean;
  blockSqlRead?: boolean;
  candidateColumn?: string;
  columnName?: string;
  draftChannel?: string;
  fromType?: string;
  kind: string;
  liveChannel?: string;
  objectLocalName?: string;
  objectTypeId?: string;
  propertyId?: string;
  propertyName?: string;
  tableId?: string;
  toType?: string;
};

export type BindingItem = {
  columnId?: null | string;
  columnName?: null | string;
  elementId?: string;
  ownerTypeId?: null | string;
  revisionId?: string;
  snapshotId?: null | string;
  tableId?: null | string;
  targetId: string;
  targetKind?: string;
};

export type CatalogColumn = {
  columnId: string;
  comment?: string;
  dataType: string;
  name: string;
  tableId: string;
};

export async function loadMappings(params: { packageKey?: string; q?: string; route?: string }) {
  const query = new URLSearchParams();
  if (params.packageKey) query.set('packageKey', params.packageKey);
  if (params.q) query.set('q', params.q);
  if (params.route) query.set('route', params.route);
  const suffix = query.toString() ? `?${query}` : '';
  const { payload } = await api<{ items: MappingRow[]; releaseSetId: null | string }>(
    `/api/v1/data-mappings${suffix}`,
  );
  return payload;
}

export async function previewMappingRequest(body: Record<string, unknown>) {
  const { payload } = await api<{
    channel: string;
    reason?: null | string;
    statementTemplate?: null | string;
    summary: string;
  }>('/api/v1/data-mappings/request-preview', { method: 'POST', body: JSON.stringify(body) });
  return payload;
}

export async function loadMappingDrifts(packageKey: string) {
  const { payload } = await api<{ items: MappingDrift[] }>(
    `/api/v1/data-mappings/drifts?packageKey=${encodeURIComponent(packageKey)}`,
  );
  return payload;
}

export async function loadMappingConnections() {
  const { payload } = await api<{ items: { alias: string; purpose: string; scope: string; status: string }[] }>(
    '/api/v1/data-mappings/connections',
  );
  return payload;
}

export async function loadEvidence() {
  const { payload } = await api<{ items: Record<string, unknown>[] }>('/api/v1/audit/evidence');
  return payload;
}

export async function loadObjectBindings(typeId: string, mode = 'draft', releaseSetId?: null | string) {
  const { payload } = await api<{
    etag: number;
    items: BindingItem[];
    properties: Array<{ elementId: string; label?: string; localName: string }>;
  }>(`/api/v1/object-types/${typeId}/bindings?${snapshotQuery(mode, releaseSetId)}`);
  return payload;
}

export async function loadCatalogTables(packageKey: string) {
  const { payload } = await api<{
    collectionStatus: string;
    items: Array<{ comment?: string; name: string; snapshotId: string; tableId: string }>;
    snapshotId: null | string;
  }>(`/api/v1/metadata/tables?packageKey=${encodeURIComponent(packageKey)}`);
  return payload;
}

export async function loadCatalogTable(tableId: string, snapshotId: string) {
  const { payload } = await api<{ columns: CatalogColumn[]; name: string; tableId: string }>(
    `/api/v1/metadata/tables/${encodeURIComponent(tableId)}?snapshotId=${encodeURIComponent(snapshotId)}`,
  );
  return payload;
}

export async function collectCatalog(packageKey: string, profile: string) {
  const { payload } = await api<Record<string, unknown>>('/api/v1/metadata/collect', {
    method: 'POST',
    body: JSON.stringify({ packageKey, profile }),
  });
  return payload;
}

export async function previewPropertyBinding(propertyId: string, body: Record<string, unknown>) {
  const { payload } = await api<{ changeSetId: null | string; diff: unknown[]; draftId: string; etag: number }>(
    `/api/v1/properties/${propertyId}/binding`,
    { method: 'PUT', body: JSON.stringify(body) },
  );
  return payload;
}
