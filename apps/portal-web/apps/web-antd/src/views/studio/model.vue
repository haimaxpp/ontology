<script lang="ts" setup>
import type { LinkType } from '#/store/studio';

import { computed, onMounted, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Checkbox, Input, Select, Space, Table } from 'ant-design-vue';

import {
  type BindingItem,
  type CatalogColumn,
  collectCatalog,
  loadCatalogTable,
  loadCatalogTables,
  loadMappingDrifts,
  loadMappings,
  loadObjectBindings,
  type MappingDrift,
  type MappingRow,
  previewMappingRequest,
} from '#/api/modules/mapping';
import { snapshotQuery } from '#/api/modules/snapshot';
import { api, ApiError } from '#/api/request';
import { useStudioStore } from '#/store';

import DriftColumnDetails from '../data/drift-column-details.vue';
import ModelTree from './ModelTree.vue';
import PackageInspector from './PackageInspector.vue';
import SampleDrawer from './SampleDrawer.vue';
import StructureExchange from './StructureExchange.vue';

import './studio.css';

const studio = useStudioStore();
const route = useRoute();
const router = useRouter();
const tab = ref(String(route.query.tab || 'properties'));
const sourceLoading = ref(false);
const propertyId = ref(typeof route.query.propertyId === 'string' ? route.query.propertyId : '');
const error = ref('');
const mappingRow = ref<MappingRow | null>(null);
const sourcePreview = ref('');
const domainChannel = ref('api');
const bindings = ref<BindingItem[]>([]);
const sourceProperties = ref<Array<{ elementId: string; label?: string; localName: string }>>([]);
const catalogTables = ref<Array<{ name: string; snapshotId: string; tableId: string }>>([]);
const catalogColumns = ref<CatalogColumn[]>([]);
const drifts = ref<MappingDrift[]>([]);
const collectionStatus = ref('');
const collecting = ref(false);
const bindForm = reactive({ columnId: '', propertyId: '', tableId: '' });
type CapabilityItem = {
  adapter?: string;
  bindTypeIds?: string[];
  elementId?: string;
  evaluator?: string;
  label?: string;
  localName?: string;
  name?: string;
  revisionId?: string;
  paramSchema?: { properties?: Record<string, unknown> };
  reasonCode?: string;
  risk?: string;
  timeoutMs?: number;
};
const functions = ref<CapabilityItem[]>([]);
const actions = ref<CapabilityItem[]>([]);
const rules = ref<CapabilityItem[]>([]);
const boundFunctions = computed(() => functions.value.filter((item) => {
  const ids = item.bindTypeIds || [];
  return !ids.length || ids.includes(selected.value?.elementId || '');
}));
const boundActions = computed(() => actions.value.filter((item) => {
  const ids = item.bindTypeIds || [];
  return !ids.length || ids.includes(selected.value?.elementId || '');
}));
const requiredProperties = computed(() => ownedProperties.value.filter((prop) => prop.required));
const objectInterfaces = computed(() => (studio.workingCopy?.interfaces || []).filter((item) =>
  (selected.value?.interfaces || []).includes(item.elementId),
));
const citations = ref<Array<{ hrefPackage: string; label: string; linkId: string; packageKey: string }>>([]);
const form = reactive({ label: '', localName: '', primaryKey: '' });
const domainForm = reactive({ label: '', maintainerKey: 'studio', packageKey: '', scope: '' });
const propertyForm = reactive({ dataType: 'string', label: '', localName: '', required: false });
const propertyEdit = reactive({ dataType: 'string', elementId: '', label: '', required: false });
const objectEdit = reactive({ definition: '', label: '', synonyms: '' });
const ruleEdit = reactive({ elementId: '', evaluator: '', label: '', reasonCode: '' });
const functionForm = reactive({ adapter: '', label: '', localName: '' });
const actionForm = reactive({ adapter: '', label: '', localName: '', risk: 'L1' });
const ruleForm = reactive({ evaluator: '', label: '', localName: '', reasonCode: '' });
const invokeKind = ref<'' | 'action' | 'function'>('');
const invokeName = ref('');
const invokeParams = reactive<Record<string, string>>({});
const invokePreview = ref<null | Record<string, unknown>>(null);
const invokeToken = ref('');
const invokeClientKey = ref('');
const invokeMessage = ref('');
const invokeFields = ref<Array<[string, string]>>([]);
const cardinality = ref('N:1');
const confirming = ref(false);
const IMPORT_DEFINITIONS: Readonly<Record<string, string>> = {
  create_action: '动作', create_business_rule: '规则', create_constraint: '约束',
  create_function: '函数', create_interface: '接口', create_link_type: '关系',
  create_object_type: '对象', create_property: '属性',
};
const importSummary = computed(() => (studio.preview?.diff ?? []).flatMap((entry, index) => {
  if (entry === null || typeof entry !== 'object' || !('after' in entry) || !('field' in entry)) return [];
  if (entry.after === null || typeof entry.after !== 'object') return [];
  const row = entry.after as Record<string, unknown>;
  const text = (key: string) => typeof row[key] === 'string' ? row[key] : '';
  return [{
    detail: [text('dataType'), text('cardinality'), text('risk'), text('adapter')].filter(Boolean).join(' · '),
    label: text('label'),
    name: [text('ownerLocalName'), text('localName')].filter(Boolean).join('.'),
    seq: index,
    type: IMPORT_DEFINITIONS[String(entry.field)] ?? '定义',
  }];
}));
const selected = computed(() => studio.selectedObject);
const objectDrifts = computed(() => {
  const tables = new Set([bindForm.tableId, ...bindings.value.map((item) => item.tableId)]);
  return drifts.value.filter((item) => item.objectTypeId
    ? item.objectTypeId === selected.value?.elementId
    : !item.tableId || tables.has(item.tableId));
});
const selectedSpace = computed(() => studio.spaces.find((item) => item.packageKey === studio.packageKey));
const showingPackage = computed(() => !studio.selectedLink && !selected.value);
const ownedProperties = computed(() => (studio.workingCopy?.properties || []).filter(
  (prop) => prop.ownerTypeId === selected.value?.elementId,
));
const focusedProperty = computed(() => ownedProperties.value.find((prop) => prop.elementId === propertyId.value));
const selectedBinding = computed(() =>
  bindings.value.find((item) => item.targetId === (bindForm.propertyId || focusedProperty.value?.elementId)),
);
const propertyRows = computed(() => ownedProperties.value.length
  ? ownedProperties.value.map((prop) => ({
    ...prop,
    column: bindingLabel(prop.elementId),
    name: prop.localName,
    required: prop.required ? '必填' : '可选',
  }))
  : (selected.value?.properties || []).map((prop) => ({ ...prop, required: prop.required ? '必填' : '可选' })),
);
const linkBindingText = ref('仅定义 · 未绑定');
const linkCardinality = ref('N:1');
const propertyTypeOptions = ['string', 'integer', 'decimal', 'boolean', 'date', 'dateTime', 'enum']
  .map((item) => ({ label: item, value: item }));
const selectedLinks = computed(() =>
  (studio.workingCopy?.linkTypes || []).filter(
    (item) => item.sourceTypeId === selected.value?.elementId || item.targetTypeId === selected.value?.elementId,
  ),
);
const canEdit = computed(() => studio.mode === 'draft' && !studio.readonlySelection);
const canVerify = computed(() => {
  const current = selected.value;
  if (!current || !['core', 'itsm'].includes(current.packageKey)) return false;
  return Boolean(studio.spaces.find((item) => item.packageKey === current.packageKey)?.activeScenarios?.length);
});

onMounted(async () => {
  try {
    await studio.loadSpaces();
    await studio.openLocation(route.query);
    await syncLocation();
    await refreshSource();
    await refreshDomainRoute();
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '读取草稿失败';
  }
});

async function syncLocation() {
  await router.replace({ query: {
    ...studio.locationQuery(),
    propertyId: focusedProperty.value?.elementId,
    tab: tab.value === 'properties' || !selected.value ? undefined : tab.value,
  } });
}

watch(
  () => [studio.workingCopy, studio.mode, studio.releaseSetId, studio.selection?.id, studio.selection?.kind],
  () => {
    if (studio.loading || route.path !== '/studio/model') return;
    void syncLocation();
    void refreshSource();
    void refreshDomainRoute();
  },
);
watch(
  () => studio.loading,
  (loading, previous) => {
    if (previous && !loading && route.path === '/studio/model') {
      void refreshSource();
      void refreshDomainRoute();
    }
  },
);
watch(tab, () => {
  if (!studio.loading && route.path === '/studio/model') void syncLocation();
});
watch(focusedProperty, () => {
  if (!studio.loading && route.path === '/studio/model') void syncLocation();
});
watch(
  [() => selected.value?.elementId, () => studio.workingCopy?.draftId, () => studio.mode],
  () => {
    bindForm.propertyId = '';
    bindForm.tableId = '';
    bindForm.columnId = '';
    catalogColumns.value = [];
  },
  { flush: 'sync' },
);
watch(selected, (object) => {
  objectEdit.label = object?.label || '';
  objectEdit.definition = object?.definition || '';
  objectEdit.synonyms = (object?.synonyms || []).join('、');
});
watch(
  () => [route.query.packageKey, route.query.elementId, route.query.kind, route.query.mode, route.query.releaseSetId, route.query.propertyId, route.query.tab],
  async () => {
    if (route.path !== '/studio/model') return;
    if (typeof route.query.tab === 'string') tab.value = route.query.tab;
    propertyId.value = typeof route.query.propertyId === 'string' ? route.query.propertyId : propertyId.value;
    if (studio.loading) return;
    const samePackage = !route.query.packageKey || route.query.packageKey === studio.packageKey;
    const sameElement = !route.query.elementId || route.query.elementId === studio.selection?.id
      || (typeof route.query.propertyId === 'string' && route.query.elementId === studio.selection?.id);
    const sameMode = (route.query.mode === 'release') === (studio.mode === 'release');
    const sameSet = studio.mode !== 'release' || !route.query.releaseSetId || route.query.releaseSetId === studio.releaseSetId;
    if (samePackage && sameElement && sameMode && sameSet) return;
    try {
      await studio.openLocation(route.query);
    } catch (error_) {
      error.value = error_ instanceof Error ? error_.message : '读取定位失败';
    }
  },
);
watch(() => studio.selectedLink?.id, async (linkId) => {
  linkBindingText.value = '仅定义 · 未绑定';
  linkCardinality.value = studio.selectedLink?.cardinality || 'N:1';
  if (!linkId) return;
  try {
    const { payload } = await api<{
      binding?: null | { resolver?: { kind?: string }; sourceKeyId?: string; targetKeyId?: string };
      readiness?: string;
    }>(`/api/v1/link-types/${linkId}/binding?${snapshotQuery(studio.mode, studio.releaseSetId)}`);
    linkBindingText.value = payload.binding
      ? `已绑定 · ${payload.binding.resolver?.kind || 'key'}`
      : '仅定义 · 未绑定';
  } catch {
    linkBindingText.value = '仅定义 · 未绑定';
  }
});
watch(() => propertyEdit.elementId, (elementId) => {
  const prop = ownedProperties.value.find((item) => item.elementId === elementId);
  propertyEdit.label = prop?.label || prop?.localName || '';
  propertyEdit.dataType = prop?.dataType || 'string';
  propertyEdit.required = Boolean(prop?.required);
});
watch(() => ruleEdit.elementId, (elementId) => {
  const rule = rules.value.find((item) => item.elementId === elementId);
  ruleEdit.label = rule?.label || rule?.localName || '';
  ruleEdit.evaluator = rule?.evaluator || '';
  ruleEdit.reasonCode = rule?.reasonCode || '';
});

let sourceGeneration = 0;
let sourcePreviewSeq = 0;
let columnSeq = 0;

async function refreshSource() {
  const generation = ++sourceGeneration;
  sourcePreviewSeq += 1;
  columnSeq += 1;
  const object = selected.value;
  const { mode, releaseSetId } = studio;
  const query = snapshotQuery(mode, releaseSetId);
  const current = () => generation === sourceGeneration && object === selected.value
    && studio.mode === mode && studio.releaseSetId === releaseSetId;
  mappingRow.value = null;
  bindings.value = [];
  sourceProperties.value = [];
  sourcePreview.value = '';
  catalogTables.value = [];
  catalogColumns.value = [];
  drifts.value = [];
  collectionStatus.value = '';
  functions.value = [];
  actions.value = [];
  rules.value = [];
  citations.value = [];
  if (!invokeKind.value) clearInvoke();
  if (!object) {
    sourceLoading.value = false;
    return;
  }
  sourceLoading.value = true;
  try {
    const bound = await loadObjectBindings(object.elementId, mode, releaseSetId);
    if (!current()) return;
    bindings.value = bound.items || [];
    sourceProperties.value = bound.properties || [];
    if (mode === 'draft') await loadDraftSources(object.packageKey, object.elementId, current);
    const [fn, act, rule] = await Promise.all([
      api<{ items: CapabilityItem[] }>(`/api/v1/packages/${object.packageKey}/functions?${query}`),
      api<{ items: CapabilityItem[] }>(`/api/v1/packages/${object.packageKey}/actions?${query}`),
      api<{ items: CapabilityItem[] }>(`/api/v1/packages/${object.packageKey}/business-rules?${query}`),
    ]);
    if (!current()) return;
    functions.value = fn.payload.items || [];
    actions.value = act.payload.items || [];
    rules.value = rule.payload.items || [];
    const references = await loadCitations(object.elementId, query);
    if (current()) citations.value = references;
  } catch (caught) {
    if (current()) error.value = caught instanceof Error ? caught.message : '读取对象定义失败';
  } finally {
    if (current()) sourceLoading.value = false;
  }
}

async function loadDraftSources(packageKey: string, elementId: string, current: () => boolean) {
  const [mapped, catalog, observed] = await Promise.all([
    loadMappings({ packageKey }), loadCatalogTables(packageKey), loadMappingDrifts(packageKey),
  ]);
  if (!current()) return;
  mappingRow.value = mapped.items.find((item) => item.typeId === elementId) ?? null;
  catalogTables.value = catalog.items || [];
  collectionStatus.value = catalog.collectionStatus;
  drifts.value = observed.items || [];
  const selectedTable = catalogTables.value.find((item) => item.tableId === bindForm.tableId);
  if (selectedTable) await refreshCatalogColumns(selectedTable.tableId, selectedTable.snapshotId);
}

async function loadCitations(selectedId: string, query: string) {
  const packages = studio.packageKey === 'core'
    ? studio.visibleSpaces.filter((item) => item.packageKey !== 'core').map((item) => item.packageKey)
    : [studio.packageKey];
  const found: Array<{ hrefPackage: string; label: string; linkId: string; packageKey: string }> = [];
  for (const packageKey of packages) {
    try {
      const { payload } = await api<{ linkTypes?: Array<{ elementId: string; label: string; localName: string; sourceTypeId: string; targetTypeId: string }> }>(
        `/api/v1/packages/${packageKey}/working-copy?${query}`,
      );
      for (const link of payload.linkTypes || []) {
        if (link.sourceTypeId === selectedId || link.targetTypeId === selectedId) {
          found.push({
            hrefPackage: packageKey,
            label: `${link.label || link.localName} · ${link.localName}`,
            linkId: link.elementId,
            packageKey,
          });
        }
      }
    } catch {
      /* 隔离包或尚未发布时跳过该域引用 */
    }
  }
  return found;
}

async function previewCurrentRequest() {
  const object = selected.value;
  const draft = studio.workingCopy;
  if (!object || !draft || studio.mode !== 'draft' || sourceLoading.value) return;
  const seq = ++sourcePreviewSeq;
  const { draftId, etag } = draft;
  const current = () => seq === sourcePreviewSeq && route.path === '/studio/model' && tab.value === 'source'
    && object === selected.value && draft === studio.workingCopy && etag === studio.workingCopy.etag;
  error.value = '';
  sourcePreview.value = '';
  try {
    const preview = await previewMappingRequest({ typeId: object.elementId, scope: 'draft', mode: 'exact', draftId, etag });
    if (current()) sourcePreview.value = preview.reason || preview.statementTemplate || preview.summary;
  } catch (caught) {
    if (current()) error.value = caught instanceof Error ? caught.message : '预览请求失败';
  }
}

async function runCollect(profile: string) {
  if (collecting.value || sourceLoading.value || !canEdit.value) return;
  const packageKey = studio.packageKey;
  const current = () => route.path === '/studio/model' && studio.mode === 'draft' && studio.packageKey === packageKey;
  error.value = '';
  collecting.value = true;
  try {
    await collectCatalog(packageKey, profile);
    if (current()) await refreshSource();
  } catch (caught) {
    if (current()) error.value = caught instanceof Error ? caught.message : '采集目录失败';
  } finally {
    collecting.value = false;
  }
}

async function changeBindTable(tableId: string) {
  bindForm.tableId = tableId;
  bindForm.columnId = '';
  const table = catalogTables.value.find((item) => item.tableId === tableId);
  if (table) await refreshCatalogColumns(table.tableId, table.snapshotId);
  else catalogColumns.value = [];
}

async function refreshCatalogColumns(tableId: string, snapshotId: string) {
  const seq = ++columnSeq;
  const object = selected.value;
  const current = () => seq === columnSeq && object === selected.value && tableId === bindForm.tableId;
  catalogColumns.value = [];
  try {
    const { columns } = await loadCatalogTable(tableId, snapshotId);
    if (!current()) return;
    catalogColumns.value = columns || [];
    if (!catalogColumns.value.some((item) => item.columnId === bindForm.columnId)) bindForm.columnId = '';
  } catch (caught) {
    if (current()) error.value = caught instanceof Error ? caught.message : '读取物理列失败';
  }
}

async function previewBinding() {
  if (!selected.value || !studio.workingCopy || !bindForm.propertyId || !bindForm.columnId) return;
  const column = catalogColumns.value.find((item) => item.columnId === bindForm.columnId);
  const table = catalogTables.value.find((item) => item.tableId === bindForm.tableId);
  if (!column || !table) return;
  error.value = '';
  try {
    await studio.requestPreview(
      `/api/v1/packages/${studio.packageKey}/drafts/${studio.workingCopy.draftId}/changes/preview`,
      {
        source: 'manual',
        operations: [{
          kind: 'put_data_binding',
          targetKind: 'property',
          targetId: bindForm.propertyId,
          ownerTypeId: selected.value.elementId,
          system: 'itsm-middle',
          path: column.name,
          mode: 'virtual',
          freshness: { kind: 'live' },
          tableId: table.tableId,
          snapshotId: table.snapshotId,
          columnId: column.columnId,
        }],
      },
    );
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '预览绑定失败';
  }
}

function proposeAddedColumn(columnName: string) {
  const localName = columnName.replace(/_([a-z])/g, (_, letter: string) => letter.toUpperCase());
  propertyForm.localName = localName;
  propertyForm.label = columnName;
  propertyForm.dataType = 'string';
  propertyForm.required = false;
  tab.value = 'properties';
}

function bindingOf(propertyId: string) {
  return bindings.value.find((item) => item.targetId === propertyId);
}

function bindingLabel(propertyId: string) {
  const bound = bindingOf(propertyId);
  const table = catalogTables.value.find((item) => item.tableId === bound?.tableId);
  return bound?.columnName ? `${table?.name || bound.tableId || ''} · ${bound.columnName}` : '未绑定';
}

async function previewObjectRoute(channel: 'api' | 'inherit' | 'sql') {
  const object = selected.value;
  const draft = studio.activeDraft;
  if (!object || !draft || !canEdit.value) return;
  error.value = '';
  sourcePreview.value = '';
  const operations = channel === 'inherit'
    ? [{ kind: 'inherit_query_route', objectTypeId: object.elementId }]
    : [{ kind: 'create_query_route', scope: 'object', objectTypeId: object.elementId, channel }];
  try {
    await studio.requestPreview(
      `/api/v1/packages/${draft.packageKey}/drafts/${draft.draftId}/changes/preview`,
      { source: 'manual', operations },
    );
    if (studio.activeDraft !== draft || selected.value?.elementId !== object.elementId || !studio.preview) return;
    const target = channel === 'inherit' ? '继承域默认' : channel === 'sql' ? '中台 SQL' : '业务 API';
    sourcePreview.value = `确认后对象路由将改为「${target}」，查询浏览仍读上线集合。`;
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '预览路由失败';
  }
}

async function refreshDomainRoute() {
  if (!studio.workingCopy || studio.mode !== 'draft') {
    domainChannel.value = 'api';
    return;
  }
  try {
    const draft = studio.activeDraft;
    const mapped = await loadMappings({ packageKey: studio.packageKey });
    if (!draft || studio.activeDraft !== draft) return;
    domainChannel.value = mapped.items.find((item) => !item.imported)?.domainChannel || 'api';
  } catch {
    domainChannel.value = 'api';
  }
}

function openMaterials() {
  void router.push({ path: '/studio/ai', query: { task: 'create', packageKey: studio.packageKey } });
}

function openScenario(scenarioKey: string) {
  void router.push({ path: '/service/verify', query: { packageKey: studio.packageKey, scenarioKey } });
}

function openCapability(localName?: string) {
  if (!localName) return;
  void router.push({
    path: '/service/verify',
    query: { packageKey: selected.value?.packageKey || studio.packageKey, capability: localName },
  });
}

function clearInvoke() {
  invokeKind.value = '';
  invokeName.value = '';
  invokePreview.value = null;
  invokeToken.value = '';
  invokeClientKey.value = '';
  invokeMessage.value = '';
  invokeFields.value = [];
  for (const key of Object.keys(invokeParams)) delete invokeParams[key];
}

function defaultInvokeParams(name: string): Record<string, string> {
  if (name === 'create_incident') return { contact: '13800000000', description: '无法连接 VPN', title: 'VPN 故障' };
  if (name === 'find_similar_resolutions') return { text: 'VPN 频繁掉线' };
  if (name === 'get_employee' || selected.value?.localName === 'Employee') return { employeeCode: '10002' };
  if (name === 'get_organization' || selected.value?.localName === 'Organization') return { orgCode: 'ORG-02' };
  if (selected.value?.primaryKey) {
    return { [selected.value.primaryKey]: selected.value.localName === 'Incident' ? 'GZ00000086' : '' };
  }
  return { ticketNo: 'GZ00000086' };
}

function openInvoke(kind: 'action' | 'function', item: CapabilityItem) {
  const name = item.localName || item.name || '';
  if (!name) return;
  clearInvoke();
  invokeKind.value = kind;
  invokeName.value = name;
  const schemaKeys = Object.keys(item.paramSchema?.properties || {});
  const defaults = defaultInvokeParams(name);
  for (const key of schemaKeys.length ? schemaKeys : Object.keys(defaults)) {
    invokeParams[key] = defaults[key] || '';
  }
}

function flattenInvoke(value: null | Record<string, unknown> | undefined) {
  if (!value) return [] as Array<[string, string]>;
  const source = value.record && typeof value.record === 'object' && value.record
    ? { ...value, ...(value.record as Record<string, unknown>) }
    : value;
  return Object.entries(source)
    .filter(([key, item]) => key !== 'record' && key !== 'confirmToken' && key !== 'token'
      && (item === null || ['boolean', 'number', 'string'].includes(typeof item)))
    .map(([key, item]) => [key, String(item)] as [string, string]);
}

async function runtimeScope(capability?: string, kind: 'action' | 'function' = 'function') {
  const packageKey = selected.value?.packageKey || studio.packageKey;
  const scenarios = selectedSpace.value?.activeScenarios || [];
  if (!canVerify.value || !scenarios.length) throw new Error('当前对象所属包还没有可验证的运行场景');
  if (capability) {
    for (const item of scenarios) {
      try {
        const { payload } = await api<{ actions?: Array<{ name: string }>; functions?: Array<{ name: string }> }>(
          `/api/v1/mcp/catalog?scenarioKey=${encodeURIComponent(item.scenarioKey)}`,
        );
        const names = (kind === 'action' ? payload.actions : payload.functions) || [];
        if (names.some((entry) => entry.name === capability)) {
          return { packageKey, scenarioKey: item.scenarioKey };
        }
      } catch {
        continue;
      }
    }
  }
  return { packageKey, scenarioKey: scenarios[0]!.scenarioKey };
}

async function invokeBoundFunction() {
  error.value = '';
  invokeMessage.value = '';
  try {
    const { packageKey, scenarioKey } = await runtimeScope(invokeName.value, 'function');
    const { payload } = await api<Record<string, unknown>>(`/api/v1/runtime/functions/${invokeName.value}/invoke`, {
      method: 'POST',
      body: JSON.stringify({ packageKey, scenarioKey, params: { ...invokeParams } }),
    });
    const data = payload.data && typeof payload.data === 'object'
      ? payload.data as Record<string, unknown>
      : payload;
    invokeFields.value = flattenInvoke(data);
    const meta = payload.meta && typeof payload.meta === 'object' ? payload.meta as Record<string, unknown> : {};
    invokeMessage.value = `只读结果 · 追踪号 ${String(meta.traceId || payload.traceId || '')}`;
  } catch (caught) {
    error.value = caught instanceof ApiError || caught instanceof Error ? caught.message : '函数调用失败';
  }
}

async function previewBoundAction() {
  error.value = '';
  invokePreview.value = null;
  invokeToken.value = '';
  invokeClientKey.value = crypto.randomUUID();
  try {
    const { packageKey, scenarioKey } = await runtimeScope(invokeName.value, 'action');
    const { payload } = await api<Record<string, unknown>>(`/api/v1/runtime/actions/${invokeName.value}/preview`, {
      method: 'POST',
      body: JSON.stringify({
        packageKey, scenarioKey, clientKey: invokeClientKey.value, params: { ...invokeParams },
      }),
    });
    invokePreview.value = payload;
    invokeToken.value = String(payload.confirmToken || payload.token || '');
    invokeFields.value = flattenInvoke(payload);
    invokeMessage.value = invokeToken.value ? '预览完成，尚未写入源系统。确认后才会提交。' : '预览未签发确认令牌';
  } catch (caught) {
    error.value = caught instanceof ApiError || caught instanceof Error ? caught.message : '动作预览失败';
  }
}

async function submitBoundAction() {
  if (!invokeToken.value) return;
  error.value = '';
  try {
    const { packageKey, scenarioKey } = await runtimeScope(invokeName.value, 'action');
    const { payload } = await api<Record<string, unknown>>(`/api/v1/runtime/actions/${invokeName.value}/submit`, {
      method: 'POST',
      body: JSON.stringify({
        packageKey, scenarioKey, clientKey: invokeClientKey.value,
        params: { ...invokeParams }, confirmToken: invokeToken.value,
      }),
    });
    invokeFields.value = flattenInvoke(payload);
    invokeMessage.value = '已提交并写入审计。未知结果不会自动重发。';
    invokeToken.value = '';
    invokePreview.value = null;
  } catch (caught) {
    error.value = caught instanceof ApiError || caught instanceof Error ? caught.message : '动作提交失败';
  }
}

async function previewCapability(kind: 'create_action' | 'create_business_rule' | 'create_function') {
  if (!selected.value || !studio.workingCopy) return;
  error.value = '';
  const operation = kind === 'create_function'
    ? {
        kind, localName: functionForm.localName, label: functionForm.label || functionForm.localName,
        sideEffect: false, adapter: functionForm.adapter || undefined,
        bindTypeIds: [selected.value.elementId],
        paramSchema: { type: 'object' }, resultSchema: { type: 'object' },
      }
    : kind === 'create_action'
      ? {
          kind, localName: actionForm.localName, label: actionForm.label || actionForm.localName,
          risk: actionForm.risk, adapter: actionForm.adapter || undefined,
          bindTypeIds: [selected.value.elementId],
          paramSchema: { type: 'object' }, resultSchema: { type: 'object' },
        }
      : {
          kind, localName: ruleForm.localName, label: ruleForm.label || ruleForm.localName,
          evaluator: ruleForm.evaluator, reasonCode: ruleForm.reasonCode || ruleForm.localName,
        };
  try {
    await studio.requestPreview(
      `/api/v1/packages/${studio.packageKey}/drafts/${studio.workingCopy.draftId}/changes/preview`,
      { source: 'manual', operations: [operation] },
    );
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '预览能力失败';
  }
}

async function previewDomainRoute() {
  if (!studio.workingCopy) return;
  error.value = '';
  try {
    await studio.requestPreview(
      `/api/v1/packages/${studio.packageKey}/drafts/${studio.workingCopy.draftId}/changes/preview`,
      {
        source: 'manual',
        operations: [{ kind: 'create_query_route', scope: 'domain', channel: domainChannel.value }],
      },
    );
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '预览域默认路由失败';
  }
}

async function switchPackage(packageKey: string) {
  error.value = '';
  propertyId.value = '';
  tab.value = 'properties';
  studio.restoreSelection({});
  if (studio.workingCopy?.packageKey === packageKey && !studio.loading) return;
  try {
    await studio.openPackage(packageKey);
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '切换包失败';
  }
}

function selectDefinition(kind: 'link' | 'object', id: string, focusId = '') {
  propertyId.value = focusId;
  tab.value = 'properties';
  studio.select(kind, id);
}

async function openCitedLink(item: { linkId: string; packageKey: string }) {
  if (item.packageKey !== studio.packageKey) await switchPackage(item.packageKey);
  if (studio.workingCopy?.packageKey === item.packageKey) selectDefinition('link', item.linkId);
}

async function openSourceDefinition() {
  const object = selected.value;
  if (!object) return;
  await switchPackage(object.packageKey);
  if (studio.workingCopy?.packageKey === object.packageKey) studio.select('object', object.elementId);
}

async function switchMode(mode: string) {
  error.value = '';
  try {
    await studio.openPackage(studio.packageKey, mode);
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '切换视图失败';
  }
}

async function createDomain() {
  error.value = '';
  const core = studio.spaces.find((item) => item.packageKey === 'core');
  if (!core) {
    error.value = '当前看不到 Core 草稿，不能新建业务域';
    return;
  }
  try {
    const created = await api<{ packageKey: string }>('/api/v1/packages', {
      method: 'POST',
      body: JSON.stringify({
        packageKey: domainForm.packageKey,
        label: domainForm.label,
        maintainerKey: domainForm.maintainerKey,
        coreDraftId: core.draftId,
        scope: domainForm.scope || undefined,
      }),
    });
    await studio.loadSpaces();
    await studio.openPackage(created.payload.packageKey);
    domainForm.packageKey = '';
    domainForm.label = '';
    domainForm.scope = '';
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '新建业务域失败';
  }
}

async function previewCreate() {
  error.value = '';
  try {
    await studio.requestPreview(`/api/v1/packages/${studio.packageKey}/object-types`, { ...form });
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '预览失败';
  }
}

async function confirmPreview() {
  if (!studio.preview?.changeSetId || confirming.value) return;
  error.value = '';
  confirming.value = true;
  try {
    const applied = (await studio.confirmPreview()) as null | {
      revisions?: Array<{ elementId: string; kind?: string }>;
    };
    if (!applied) return;
    form.localName = '';
    form.label = '';
    form.primaryKey = '';
    propertyForm.localName = '';
    propertyForm.label = '';
    const selectedId = studio.selection?.id;
    const stillVisible = studio.selection?.kind === 'link'
      ? (studio.workingCopy?.linkTypes || []).some((item) => item.elementId === selectedId)
      : (studio.workingCopy?.objectTypes || []).some((item) => item.elementId === selectedId);
    if (selectedId && !stillVisible) studio.select('object');
    const created = applied?.revisions?.find((item) =>
      item.kind === 'object_type'
      && (studio.workingCopy?.objectTypes || []).some((obj) => obj.elementId === item.elementId),
    );
    if (created?.elementId && !studio.selection) studio.select('object', created.elementId);
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '确认失败';
  } finally {
    confirming.value = false;
  }
}

async function undoLast() {
  error.value = '';
  try {
    await studio.undoLast();
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '撤销失败';
  }
}

async function previewProperty() {
  if (!selected.value) return;
  error.value = '';
  try {
    await studio.previewProperty(selected.value.elementId, { ...propertyForm });
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '预览属性失败';
  }
}

async function previewDraftChange(operation: Record<string, unknown>, fallback: string) {
  if (!studio.workingCopy) return;
  error.value = '';
  try {
    await studio.requestPreview(
      `/api/v1/packages/${studio.packageKey}/drafts/${studio.workingCopy.draftId}/changes/preview`,
      { source: 'manual', operations: [operation] },
    );
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : fallback;
  }
}

async function previewPropertyEdit() {
  const prop = ownedProperties.value.find((item) => item.elementId === propertyEdit.elementId);
  if (!prop?.revisionId) return;
  await previewDraftChange({
    kind: 'update_property',
    elementId: prop.elementId,
    baseRevisionId: prop.revisionId,
    label: propertyEdit.label,
    dataType: propertyEdit.dataType,
    required: propertyEdit.required,
  }, '预览属性修改失败');
}

async function previewObjectEdit() {
  if (!selected.value?.revisionId) return;
  await previewDraftChange({
    kind: 'update_object_type',
    elementId: selected.value.elementId,
    baseRevisionId: selected.value.revisionId,
    label: objectEdit.label,
    definition: objectEdit.definition,
    synonyms: objectEdit.synonyms.split(/[、,，]/).map((item) => item.trim()).filter(Boolean),
  }, '预览对象语义失败');
}

async function previewRuleEdit() {
  const rule = rules.value.find((item) => item.elementId === ruleEdit.elementId);
  if (!rule?.elementId || !rule.revisionId) return;
  await previewDraftChange({
    kind: 'update_business_rule',
    elementId: rule.elementId,
    baseRevisionId: rule.revisionId,
    label: ruleEdit.label,
    evaluator: ruleEdit.evaluator,
    reasonCode: ruleEdit.reasonCode || rule.localName,
  }, '预览规则修改失败');
}

async function previewCardinality(link: { elementId: string; revisionId: string }) {
  error.value = '';
  try {
    const next = studio.selectedLink?.id === link.elementId ? linkCardinality.value : cardinality.value;
    await studio.previewCardinality(link.elementId, link.revisionId, next);
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '预览基数失败';
  }
}

async function previewDelete(kind: string, elementId?: string, revisionId?: string, fallback = '预览删除失败') {
  if (!elementId || !revisionId) return;
  await previewDraftChange({ kind, elementId, baseRevisionId: revisionId }, fallback);
}

const propertyColumns = [
  { dataIndex: 'name', title: '属性' },
  { dataIndex: 'dataType', title: '类型' },
  { dataIndex: 'required', title: '必填' },
  { dataIndex: 'column', title: '物理列' },
];
</script>

<template>
  <Page title="本体模型">
    <div class="studio-toolbar">
      <span>当前包</span>
      <Select
        :value="studio.packageKey"
        style="width: 160px"
        :options="studio.visibleSpaces.map((item) => ({ label: item.label, value: item.packageKey }))"
        @change="(value) => switchPackage(String(value))"
      />
      <span v-if="studio.mode === 'release' && studio.releaseSetId">只读发布快照</span>
      <span v-if="studio.workingCopy" class="text-slate-500">
        {{ studio.mode === 'release' ? studio.releaseSetId : `草稿 ${studio.workingCopy.draftId}` }}
        · etag {{ studio.workingCopy.etag }}
      </span>
      <Button :type="studio.mode === 'draft' ? 'primary' : 'default'" @click="switchMode('draft')">草稿</Button>
      <Button :type="studio.mode === 'release' ? 'primary' : 'default'" @click="switchMode('release')">发布版</Button>
      <StructureExchange />
      <Button @click="router.push({ path: '/studio/graph', query: studio.locationQuery() })">打开关系画布</Button>
    </div>
    <Alert v-if="error || studio.error" class="mb-3" :message="error || studio.error" show-icon type="error" />
    <div class="studio-grid model-studio">
      <Card class="studio-tree" title="本体树">
        <form v-if="studio.mode === 'draft'" class="mb-3" @submit.prevent="createDomain">
          <h4>新建业务域</h4>
          <Space direction="vertical" style="width: 100%">
            <Input v-model:value="domainForm.packageKey" placeholder="packageKey" />
            <Input v-model:value="domainForm.label" placeholder="显示名" />
            <Input v-model:value="domainForm.maintainerKey" placeholder="维护方" />
            <Input v-model:value="domainForm.scope" placeholder="业务范围（选填）" />
            <Button html-type="submit">创建隔离草稿</Button>
          </Space>
        </form>
        <ModelTree @package="switchPackage" @select="selectDefinition" />
        <div v-if="studio.mode === 'draft' && !(studio.workingCopy?.objectTypes || []).length" class="mt-3">
          <p class="text-slate-500">空包可手工建模，或用材料进入 AI 任务。</p>
          <Button class="mb-2" @click="openMaterials">用材料一键建模</Button>
        </div>
        <form v-if="studio.mode === 'draft'" class="mt-3" @submit.prevent="previewCreate">
          <h4>新建对象 / 手工建第一个对象</h4>
          <Space direction="vertical" style="width: 100%">
            <Input v-model:value="form.localName" placeholder="localName" />
            <Input v-model:value="form.label" placeholder="显示名" />
            <Input v-model:value="form.primaryKey" placeholder="主键" />
            <Button html-type="submit" type="primary" :disabled="!studio.activeDraft">预览</Button>
          </Space>
        </form>
      </Card>
      <Card>
        <div v-if="studio.activeDraft && studio.preview" class="preview-box">
          <p>未确认变更，草稿尚未写入。</p>
          <template v-if="studio.preview.source === 'import'">
            <p class="mt-2 font-medium">{{ importSummary.length }} 条新增定义 · 确认后整批入稿</p>
            <ul class="my-2 max-h-52 overflow-auto" aria-label="待导入定义">
              <li v-for="item in importSummary" :key="item.seq" class="border-b px-1 py-2 last:border-b-0">
                <span class="mr-2 text-slate-500">{{ item.type }}</span>
                <strong>{{ item.name }}</strong>
                <span v-if="item.label && item.label !== item.name"> · {{ item.label }}</span>
                <small v-if="item.detail" class="ml-2">{{ item.detail }}</small>
              </li>
            </ul>
          </template>
          <pre v-else>{{ studio.preview.diff }}</pre>
          <Space>
            <Button type="primary" :loading="confirming" @click="confirmPreview">确认入稿</Button>
            <Button :disabled="confirming" @click="studio.cancelPreview()">取消</Button>
          </Space>
        </div>
        <div v-else-if="studio.canUndo" class="preview-box">
          <p>最近一次确认已写入草稿，可整批撤销。</p>
          <Button @click="undoLast">撤销上次确认</Button>
        </div>
        <p v-else-if="studio.loading" class="text-slate-500" role="status">正在读取当前包…</p>
        <p v-else class="text-slate-500">选择左侧对象或包查看检视器。跨包引用只读。</p>
      </Card>
      <Card>
        <PackageInspector
          v-if="showingPackage && selectedSpace"
          :imports="selectedSpace.imports || studio.workingCopy?.imports || []"
          :link-count="selectedSpace.counts.linkTypes"
          :object-count="selectedSpace.counts.objectTypes"
          :release="studio.mode === 'release'"
          :space="selectedSpace"
          @dependency="switchPackage"
          @materials="openMaterials"
          @verify="openScenario"
        >
          <form v-if="studio.mode === 'draft'" class="space-y-2" @submit.prevent="previewDomainRoute">
            <h4>域默认实例路由</h4>
            <Select
              v-model:value="domainChannel"
              :options="[
                { label: '业务 API', value: 'api' },
                { label: '中台 SQL', value: 'sql' },
              ]"
            />
            <Button html-type="submit">预览域默认路由</Button>
          </form>
        </PackageInspector>
        <template v-else-if="studio.selectedLink">
          <h3>{{ studio.selectedLink.label }}</h3>
          <p>{{ studio.selectedLink.localName }} · {{ studio.selectedLink.cardinality }}</p>
          <p>{{ linkBindingText }}</p>
          <Space wrap>
            <Button
v-for="nodeId in [studio.selectedLink.sourceTypeId, studio.selectedLink.targetTypeId]"
              :key="nodeId" @click="studio.select('object', nodeId)"
>
              {{ studio.canvas?.nodes.find((node) => node.id === nodeId)?.label || nodeId }}
            </Button>
          </Space>
          <Space v-if="studio.mode === 'draft' && studio.selectedLink.revisionId" class="mt-3">
            <Select
              v-model:value="linkCardinality"
              style="width: 90px"
              :options="['1:1', '1:N', 'N:1', 'N:M'].map((item) => ({ label: item, value: item }))"
            />
            <Button @click="studio.selectedLink.revisionId && previewCardinality({ elementId: studio.selectedLink.id, revisionId: studio.selectedLink.revisionId })">
              预览改基数
            </Button>
            <Button @click="previewDelete('delete_link_type', studio.selectedLink.id, studio.selectedLink.revisionId, '预览删除关系失败')">
              预览删除关系
            </Button>
          </Space>
        </template>
        <template v-else-if="selected">
          <h3>{{ selected.label || selected.localName }}</h3>
          <p class="text-slate-500">{{ selected.packageKey }} · {{ selected.localName }}</p>
          <Space class="mb-3" wrap>
            <Button
              @click="router.push({ path: '/service/query', query: { typeId: selected.elementId } })"
            >
              在查询浏览中打开
            </Button>
            <SampleDrawer
              :draft-id="studio.workingCopy?.draftId"
              :local-name="selected.localName"
              :object-type-id="selected.elementId"
              :package-key="selected.packageKey"
              :scenario-key="selectedSpace?.activeScenarios.find((item) => item.scenarioKey.includes('inquire'))?.scenarioKey || selectedSpace?.activeScenarios[0]?.scenarioKey"
            />
          </Space>
          <Alert
            v-if="studio.readonlySelection"
            class="mb-3"
            message="引自其他本体，请回到所属包修改。"
            show-icon
            type="warning"
          />
          <div class="studio-tabs">
            <button type="button" :class="{ active: tab === 'properties' }" @click="tab = 'properties'">属性</button>
            <button type="button" :class="{ active: tab === 'links' }" @click="tab = 'links'">关系</button>
            <button type="button" :class="{ active: tab === 'semantic' }" @click="tab = 'semantic'">规则</button>
            <button type="button" :class="{ active: tab === 'capability' }" @click="tab = 'capability'">动作</button>
            <button type="button" :class="{ active: tab === 'source' }" @click="tab = 'source'">数据来源</button>
          </div>
          <div v-if="tab === 'properties'">
            <p>主键 {{ selected.primaryKey }}</p>
            <p v-if="focusedProperty">当前属性 {{ focusedProperty.label || focusedProperty.localName }}</p>
            <Table
              :columns="propertyColumns"
              :data-source="propertyRows"
              :pagination="false"
              row-key="name"
              size="small"
            />
            <form v-if="canEdit" class="mt-3" @submit.prevent="previewProperty">
              <h4>新增属性</h4>
              <Space direction="vertical" style="width: 100%">
                <Input v-model:value="propertyForm.localName" placeholder="localName" />
                <Input v-model:value="propertyForm.label" placeholder="显示名" />
                <Select
                  v-model:value="propertyForm.dataType"
                  :options="propertyTypeOptions"
                />
                <Checkbox v-model:checked="propertyForm.required">必填</Checkbox>
                <Button html-type="submit">预览属性</Button>
              </Space>
            </form>
            <form v-if="canEdit && ownedProperties.length" class="mt-3" @submit.prevent="previewPropertyEdit">
              <h4>编辑属性</h4>
              <Space direction="vertical" style="width: 100%">
                <Select
                  v-model:value="propertyEdit.elementId"
                  :options="ownedProperties.map((item) => ({ label: item.label || item.localName, value: item.elementId }))"
                  placeholder="选择属性"
                />
                <Input v-model:value="propertyEdit.label" placeholder="显示名" />
                <Select v-model:value="propertyEdit.dataType" :options="propertyTypeOptions" />
                <Checkbox v-model:checked="propertyEdit.required">必填</Checkbox>
                <Button html-type="submit">预览属性修改</Button>
              </Space>
            </form>
            <Button
              v-if="canEdit && propertyEdit.elementId && ownedProperties.find((item) => item.elementId === propertyEdit.elementId)?.localName !== selected.primaryKey"
              class="mt-3"
              @click="previewDelete('delete_property', propertyEdit.elementId, ownedProperties.find((item) => item.elementId === propertyEdit.elementId)?.revisionId, '预览删除属性失败')"
            >
              预览删除属性
            </Button>
          </div>
          <div v-else-if="tab === 'links'">
            <p v-if="!selectedLinks.length && !citations.length" class="text-slate-500">当前对象还没有本包关系。</p>
            <div v-if="citations.length" class="mb-3">
              <h4>{{ studio.packageKey === 'core' ? '其他域实际引用' : '本域引用关系' }}</h4>
              <p v-for="item in citations" :key="`${item.packageKey}-${item.linkId}`">
                {{ item.packageKey }} · {{ item.label }}
                <Button type="link" @click="openCitedLink(item)">打开关系</Button>
                <Button
                  v-if="studio.readonlySelection && selected"
                  type="link"
                  @click="openSourceDefinition"
                >
                  去主数据查看源定义
                </Button>
              </p>
            </div>
            <div v-for="edge in selectedLinks" :key="edge.elementId" class="mb-3">
              <p>{{ edge.label }} · {{ edge.localName }} · {{ edge.cardinality }}</p>
              <Button
                type="link"
                @click="studio.select('object', edge.sourceTypeId === selected?.elementId ? edge.targetTypeId : edge.sourceTypeId)"
              >
                打开对端
              </Button>
              <Space v-if="canEdit">
                <Select
                  v-model:value="cardinality"
                  style="width: 90px"
                  :options="['1:1', '1:N', 'N:1', 'N:M'].map((item) => ({ label: item, value: item }))"
                />
                <Button @click="previewCardinality(edge as LinkType)">预览改基数</Button>
                <Button @click="previewDelete('delete_link_type', edge.elementId, edge.revisionId, '预览删除关系失败')">
                  预览删除关系
                </Button>
              </Space>
            </div>
          </div>
          <div v-else-if="tab === 'semantic'">
            <p>{{ selected.definition || '尚未填写定义' }}</p>
            <p>同义词 {{ (selected.synonyms || []).join('、') || '无' }}</p>
            <form v-if="canEdit" class="mb-3" @submit.prevent="previewObjectEdit">
              <h4>编辑语义</h4>
              <Space direction="vertical" style="width: 100%">
                <Input v-model:value="objectEdit.label" placeholder="显示名" />
                <Input v-model:value="objectEdit.definition" placeholder="定义" />
                <Input v-model:value="objectEdit.synonyms" placeholder="同义词，用顿号分隔" />
                <Button html-type="submit">预览语义</Button>
              </Space>
            </form>
            <Button
              v-if="canEdit && selected.revisionId"
              class="mb-3"
              @click="previewDelete('delete_object_type', selected.elementId, selected.revisionId, '预览删除对象失败')"
            >
              预览删除对象
            </Button>
            <p v-if="requiredProperties.length">必填属性 {{ requiredProperties.map((item) => item.localName).join('、') }}</p>
            <p v-else>当前没有必填属性约束。</p>
            <p v-for="item in objectInterfaces" :key="item.elementId">实现接口 {{ item.label || item.localName }}（只读）</p>
            <p v-for="item in studio.workingCopy?.constraints || []" :key="item.elementId">约束 {{ item.label }}</p>
            <p v-for="item in rules" :key="item.elementId || item.localName">
              规则 {{ item.label || item.localName }} · {{ item.evaluator || '未登记求值器' }}
              <span v-if="item.reasonCode"> · {{ item.reasonCode }}</span>
              <Button
                v-if="canEdit"
                type="link"
                @click="previewDelete('delete_business_rule', item.elementId, item.revisionId, '预览删除规则失败')"
              >
                预览删除规则
              </Button>
            </p>
            <form v-if="canEdit" class="mt-3" @submit.prevent="previewCapability('create_business_rule')">
              <h4>登记命名规则</h4>
              <Space direction="vertical" style="width: 100%">
                <Input v-model:value="ruleForm.localName" placeholder="localName" />
                <Input v-model:value="ruleForm.label" placeholder="显示名" />
                <Input v-model:value="ruleForm.evaluator" placeholder="已登记求值器，如 itsm.ticket_exists" />
                <Input v-model:value="ruleForm.reasonCode" placeholder="原因码" />
                <Button html-type="submit">预览规则</Button>
              </Space>
            </form>
            <form v-if="canEdit && rules.length" class="mt-3" @submit.prevent="previewRuleEdit">
              <h4>编辑命名规则</h4>
              <Space direction="vertical" style="width: 100%">
                <Select
                  v-model:value="ruleEdit.elementId"
                  :options="rules.map((item) => ({ label: item.label || item.localName || '', value: item.elementId || '' }))"
                  placeholder="选择规则"
                />
                <Input v-model:value="ruleEdit.label" placeholder="显示名" />
                <Input v-model:value="ruleEdit.evaluator" placeholder="已登记求值器" />
                <Input v-model:value="ruleEdit.reasonCode" placeholder="原因码" />
                <Button html-type="submit">预览规则修改</Button>
              </Space>
            </form>
          </div>
          <div v-else-if="tab === 'source'">
            <p>映射与实例路由分开保存。草稿修改须确认入稿，发布上线后查询浏览才改渠。</p>
            <p v-if="studio.mode === 'release'">以下为所选历史集合中的冻结绑定，不读取当前草稿或目录。</p>
            <p v-else-if="collecting" role="status">正在采集目录并刷新字段影响…</p>
            <p v-else-if="!collectionStatus && sourceLoading" role="status">正在读取目录状态…</p>
            <p v-else-if="collectionStatus">采集状态 {{ collectionStatus === 'uncollected' ? '未采集' : collectionStatus }}。失败或不完整采集会保留上次完整快照。</p>
            <p v-else>目录状态暂不可用。</p>
            <p v-if="mappingRow">
              草稿路由 {{ mappingRow.draftChannel }}（{{ mappingRow.inheritance === 'object' ? '对象覆盖' : '继承域默认' }}） · 上线路由 {{ mappingRow.liveChannel }} ·
              绑定 {{ mappingRow.boundCount }} / {{ mappingRow.propertyCount }}
              <span v-if="mappingRow.routeCategory === 'none'"> · 暂无 API 实例解析器</span>
            </p>
            <Space class="mb-3" wrap>
              <Button v-if="studio.mode === 'draft'" :disabled="sourceLoading" @click="previewCurrentRequest">预览请求</Button>
              <Button v-if="canEdit" @click="previewObjectRoute('api')">预览改为业务 API</Button>
              <Button v-if="canEdit" @click="previewObjectRoute('sql')">预览改为中台 SQL</Button>
              <Button v-if="canEdit && mappingRow?.inheritance === 'object'" @click="previewObjectRoute('inherit')">预览继承域默认</Button>
              <Button v-if="canEdit" :disabled="collecting || sourceLoading" @click="runCollect('baseline')">重新检测</Button>
              <Button v-if="canEdit" :disabled="collecting || sourceLoading" @click="runCollect('failed')">模拟采集失败</Button>
              <Button v-if="canEdit" :disabled="collecting || sourceLoading" @click="runCollect('drift')">模拟字段变化</Button>
            </Space>
            <Table
              class="mb-3"
              :columns="[
                { title: '属性', dataIndex: 'localName' },
                { title: '物理列', key: 'column' },
              ]"
              :data-source="sourceProperties"
              :pagination="false"
              row-key="elementId"
              size="small"
            >
              <template #bodyCell="{ column, record }">
                <span v-if="column.key === 'column'">{{ bindingLabel(record.elementId) }}</span>
                <Button
                  v-if="column.key === 'column' && canEdit && bindingOf(record.elementId)?.elementId && bindingOf(record.elementId)?.revisionId"
                  type="link"
                  @click="previewDelete('delete_data_binding', bindingOf(record.elementId)?.elementId, bindingOf(record.elementId)?.revisionId, '预览解除绑定失败')"
                >
                  预览解除绑定
                </Button>
              </template>
            </Table>
            <form v-if="canEdit" class="mb-3" @submit.prevent="previewBinding">
              <h4>编辑字段绑定 / 修复绑定</h4>
              <Space direction="vertical" style="width: 100%">
                <Select
                  v-model:value="bindForm.propertyId"
                  :options="sourceProperties.map((item) => ({ label: item.label || item.localName, value: item.elementId }))"
                  placeholder="选择属性"
                />
                <Select
                  :value="bindForm.tableId"
                  :options="catalogTables.map((item) => ({ label: item.name, value: item.tableId }))"
                  placeholder="为此对象选表"
                  @change="(value) => changeBindTable(String(value))"
                />
                <Select
                  v-model:value="bindForm.columnId"
                  :options="catalogColumns.map((item) => ({ label: `${item.name} · ${item.dataType}`, value: item.columnId }))"
                  placeholder="选择物理列"
                />
                <Button html-type="submit">预览绑定</Button>
              </Space>
            </form>
            <Button
              v-if="canEdit && selectedBinding?.elementId && selectedBinding.revisionId"
              class="mb-3"
              @click="previewDelete('delete_data_binding', selectedBinding.elementId, selectedBinding.revisionId, '预览解除绑定失败')"
            >
              预览解除绑定
            </Button>
            <div v-if="objectDrifts.length" class="mb-3">
              <h4>源端变更</h4>
              <div v-for="(item, index) in objectDrifts" :key="index" class="mb-2">
                <p>
                  {{ item.kind }}<template v-if="item.objectLocalName"> · {{ item.objectLocalName }}</template><template v-if="item.propertyName || item.columnName"> · {{ item.propertyName || item.columnName }}</template>
                  <template v-if="item.objectTypeId"> · 草稿 {{ item.draftChannel || 'api' }} · 上线 {{ item.liveChannel || 'unpublished' }}</template>
                </p>
                <DriftColumnDetails :item="item" />
                <Button
                  v-if="canEdit && item.kind === 'column_added' && item.columnName"
                  type="link"
                  @click="proposeAddedColumn(String(item.columnName))"
                >
                  登记为新属性
                </Button>
              </div>
            </div>
            <pre v-if="sourcePreview">{{ sourcePreview }}</pre>
          </div>
          <div v-else>
            <p>访问模式 {{ selected.accessMode || 'virtual' }}。界面不展示角色。</p>
            <p v-if="sourceLoading" class="text-slate-500" role="status">正在读取对象定义…</p>
            <p v-else-if="!boundFunctions.length && !boundActions.length" class="text-slate-500">当前对象还没有登记函数或动作。</p>
            <p v-if="!canVerify" class="text-slate-500">发布上线后才能在运行集合调用。隔离域不提供验证入口。</p>
            <p v-for="item in boundFunctions" :key="item.elementId || item.localName || item.name">
              函数 {{ item.label || item.localName || item.name }}
              <span v-if="item.adapter"> · {{ item.adapter }}</span>
              <span v-if="item.timeoutMs"> · {{ item.timeoutMs }}ms</span>
              <Button v-if="canVerify" type="link" @click="openInvoke('function', item)">▶ 调用</Button>
              <Button v-if="canVerify" type="link" @click="openCapability(item.localName || item.name)">去验证</Button>
              <Button
                v-if="canEdit"
                type="link"
                @click="previewDelete('delete_function', item.elementId, item.revisionId, '预览删除函数失败')"
              >
                预览删除函数
              </Button>
            </p>
            <p v-for="item in boundActions" :key="item.elementId || item.localName || item.name">
              动作 {{ item.label || item.localName || item.name }}
              <span v-if="item.risk"> · {{ item.risk }}</span>
              <span v-if="item.adapter"> · {{ item.adapter }}</span>
              <Button v-if="canVerify" type="link" @click="openInvoke('action', item)">▶ 预览</Button>
              <Button v-if="canVerify" type="link" @click="openCapability(item.localName || item.name)">去验证</Button>
              <Button
                v-if="canEdit"
                type="link"
                @click="previewDelete('delete_action', item.elementId, item.revisionId, '预览删除动作失败')"
              >
                预览删除动作
              </Button>
            </p>
            <form v-if="invokeKind" class="mb-3" @submit.prevent="invokeKind === 'function' ? invokeBoundFunction() : previewBoundAction()">
              <h4>{{ invokeKind === 'function' ? `只读调用 · ${invokeName}` : `受控动作预览 · ${invokeName}` }}</h4>
              <Space direction="vertical" style="width: 100%">
                <Input
                  v-for="key in Object.keys(invokeParams)"
                  :key="key"
                  v-model:value="invokeParams[key]"
                  :placeholder="key"
                />
                <Space>
                  <Button html-type="submit">{{ invokeKind === 'function' ? '调用' : '预览' }}</Button>
                  <Button v-if="invokeKind === 'action' && invokeToken" type="primary" @click="submitBoundAction">确认提交</Button>
                  <Button @click="clearInvoke">关闭</Button>
                </Space>
              </Space>
              <p v-if="invokeMessage">{{ invokeMessage }}</p>
              <p v-for="[key, value] in invokeFields" :key="key">{{ key }} · {{ value }}</p>
            </form>
            <form v-if="canEdit" class="mt-3" @submit.prevent="previewCapability('create_function')">
              <h4>登记只读函数</h4>
              <Space direction="vertical" style="width: 100%">
                <Input v-model:value="functionForm.localName" placeholder="localName" />
                <Input v-model:value="functionForm.label" placeholder="显示名" />
                <Input v-model:value="functionForm.adapter" placeholder="适配器，可空则按包名生成" />
                <Button html-type="submit">预览函数</Button>
              </Space>
            </form>
            <form v-if="canEdit" class="mt-3" @submit.prevent="previewCapability('create_action')">
              <h4>登记受控动作</h4>
              <Space direction="vertical" style="width: 100%">
                <Input v-model:value="actionForm.localName" placeholder="localName" />
                <Input v-model:value="actionForm.label" placeholder="显示名" />
                <Select
                  v-model:value="actionForm.risk"
                  :options="['L1', 'L2', 'L3'].map((item) => ({ label: item, value: item }))"
                />
                <Input v-model:value="actionForm.adapter" placeholder="适配器，可空则按包名生成" />
                <Button html-type="submit">预览动作</Button>
              </Space>
            </form>
            <Button
              v-if="canVerify"
              class="mt-2"
              @click="router.push({ path: '/service/verify', query: { packageKey: selected?.packageKey } })"
            >
              在运行集合中验证
            </Button>
          </div>
        </template>
        <p v-else class="text-slate-500">正在读取当前包</p>
      </Card>
    </div>
  </Page>
</template>
