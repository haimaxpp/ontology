<script lang="ts" setup>
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Checkbox, Input, Space, Table } from 'ant-design-vue';

import { ApiError } from '#/api/request';
import {
  listInstances,
  loadInstanceGraph,
  loadRuntimeTypes,
  previewRuntimeRequest,
  queryExact,
  type RuntimeGraph,
  type RuntimeList,
  type RuntimeType,
  type SampleFault,
} from '#/api/modules/query';

import InstanceGraph from './instance-graph.vue';
import '../portal-page.css';

const route = useRoute();
const router = useRouter();
const error = ref('');
const scenarioKey = ref('itsm-ops-inquire');
const types = ref<RuntimeType[]>([]);
const releaseSetId = ref('');
const selectedTypeId = ref('');
const keyword = ref('GZ00000086');
const rows = ref<RuntimeList['items']>([]);
const listReceipt = ref<Pick<RuntimeList, 'asOf' | 'channel' | 'releaseSetId' | 'traceId'> | null>(null);
const nextCursor = ref<null | string>(null);
const detail = ref<Record<string, unknown> | null>(null);
const traceId = ref('');
const failureTraceId = ref('');
const graph = ref<null | RuntimeGraph>(null);
const requestSeq = ref(0);
const previewText = ref('');
let previewSeq = 0;
const simulateReadFailure = ref(false);
const objectQuery = ref('');
const resultView = ref<'fields' | 'graph' | 'path'>('fields');
const searching = ref(false);
let searchSeq = 0;
const graphLoading = ref(false);
const previewing = ref(false);
const catalogLoading = ref(false);
const queryBusy = computed(() => searching.value || catalogLoading.value);
let catalogSeq = 0;
const searched = ref(false);
const selectedRowId = computed(() => (detail.value?.found ? String(detail.value.id || '') : ''));
const inspected = computed(() => Boolean(detail.value?.found));
const related = computed(() => {
  const record = (detail.value?.record as Record<string, unknown>) || {};
  const assignee = record.assigneeCode || record.assigneeEmployeeCode;
  const reporter = record.reporterCode || record.reporterEmployeeCode;
  const coreTypeId = (localName: string) =>
    types.value.find((item) => item.packageKey === 'core' && item.localName === localName)?.typeId || '';
  const chips = [
    assignee ? { label: `处理人 ${assignee}`, id: String(assignee), typeId: coreTypeId('Employee') } : null,
    reporter ? { label: `报告人 ${reporter}`, id: String(reporter), typeId: coreTypeId('Employee') } : null,
    record.orgCode && selected.value?.packageKey === 'core' && selected.value.localName === 'Employee'
      ? { label: `组织 ${record.orgCode}`, id: String(record.orgCode), typeId: coreTypeId('Organization') }
      : null,
  ].filter((item) => item !== null);
  const seen = new Set(chips.map((item) => `${item.typeId}:${item.id}`));
  for (const node of graph.value?.nodes || []) {
    const type = types.value.find((item) => item.typeId === node.typeId);
    if (!type || (node.typeId === selectedTypeId.value && node.id === detail.value?.id)) continue;
    const key = `${node.typeId}:${node.id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    chips.push({ label: `${type.label} ${node.id}`, id: node.id, typeId: node.typeId });
  }
  return chips;
});

const selected = computed(() => types.value.find((item) => item.typeId === selectedTypeId.value) || null);
const previewMode = computed(() => selected.value?.readModes.includes('list') && !keyword.value.trim() ? 'list' : 'exact');
const listRows = computed(() => rows.value.map((row) => ({
  ...row,
  ...(row.fields || {}),
  status: row.status ?? row.fields?.status,
  title: row.title ?? row.fields?.summary,
})));
const listColumns = computed(() => {
  const extra = new Set<string>();
  for (const row of rows.value) {
    for (const key of Object.keys(row.fields || {})) {
      if (key !== 'status' && key !== 'summary' && key !== selected.value?.primaryKey) {
        extra.add(key);
      }
    }
  }
  return [
    { title: '业务键', dataIndex: 'id' },
    { title: '摘要', dataIndex: 'title' },
    { title: '状态', dataIndex: 'status' },
    ...[...extra].sort().map((key) => ({ title: key, dataIndex: key })),
  ];
});
const fields = computed(() => Object.entries((detail.value?.record as Record<string, unknown>) || {}));
const grouped = computed(() => {
  const groups = new Map<string, RuntimeType[]>();
  const needle = objectQuery.value.trim().toLowerCase();
  for (const item of types.value) {
    if (needle && !`${item.label} ${item.localName}`.toLowerCase().includes(needle)) continue;
    const key = item.packageKey === 'core' ? '主数据' : item.packageKey === 'itsm' ? '运维域' : item.packageKey;
    groups.set(key, [...(groups.get(key) || []), item]);
  }
  return [...groups.entries()];
});
const channelLabel = (channel: string) => (channel === 'sql' ? 'SQL' : channel === 'none' ? '未配置' : 'API');
const pathRows = computed(() =>
  (graph.value?.edges || []).map((edge) => {
    const from = graph.value?.nodes.find((node) => node.id === edge.from);
    const to = graph.value?.nodes.find((node) => node.id === edge.to);
    const fromType = types.value.find((item) => item.typeId === from?.typeId)?.label || '实例';
    const toType = types.value.find((item) => item.typeId === to?.typeId)?.label || '实例';
    return `${fromType} ${edge.from} → ${edge.linkTypeId} → ${toType} ${edge.to}`;
  }),
);

function openEvidenceAudit(id: string) {
  if (id) void router.push({ path: '/gov/audit', query: { tab: 'evidence', traceId: id } });
}

function discardResults() {
  requestSeq.value += 1;
  searchSeq += 1;
  searching.value = false;
  rows.value = [];
  listReceipt.value = null;
  nextCursor.value = null;
  detail.value = null;
  graph.value = null;
  graphLoading.value = false;
  traceId.value = '';
  failureTraceId.value = '';
  error.value = '';
  searched.value = false;
}

async function showRequestError(caught: unknown, fallback: string) {
  if (caught instanceof ApiError && caught.code === 'release_changed') {
    await refreshCatalog('运行集合已切换，请重新执行本次查询或预览。');
    return;
  }
  const trace = caught instanceof ApiError ? caught.details.traceId : null;
  failureTraceId.value = typeof trace === 'string' ? trace : '';
  error.value = caught instanceof ApiError ? caught.message : fallback;
}

function clearRequestPreview() {
  previewSeq += 1;
  previewText.value = '';
  previewing.value = false;
}

async function refreshCatalog(message = '', onlyIfChanged = false) {
  if (!onlyIfChanged) {
    discardResults();
    clearRequestPreview();
  }
  const seq = ++catalogSeq;
  catalogLoading.value = true;
  try {
    const payload = await loadRuntimeTypes(scenarioKey.value, '');
    if (seq !== catalogSeq) return;
    const sameSet = onlyIfChanged && releaseSetId.value === payload.releaseSetId;
    if (!sameSet && onlyIfChanged) {
      discardResults();
      clearRequestPreview();
    }
    types.value = payload.items;
    releaseSetId.value = payload.releaseSetId;
    if (sameSet && selected.value) return;
    const fromRoute = String(route.query.typeId || '');
    selectedTypeId.value =
      payload.items.find((item) => item.typeId === fromRoute)?.typeId ||
      payload.items.find((item) => item.typeId === selectedTypeId.value)?.typeId ||
      payload.items.find((item) => item.localName === 'Incident')?.typeId ||
      payload.items[0]?.typeId ||
      '';
    if (route.query.ticket) keyword.value = String(route.query.ticket);
    error.value = message;
  } catch (caught) {
    if (seq !== catalogSeq) return;
    discardResults();
    clearRequestPreview();
    types.value = [];
    releaseSetId.value = '';
    error.value = caught instanceof ApiError ? caught.message : '读取运行对象失败';
  } finally {
    if (seq === catalogSeq) catalogLoading.value = false;
  }
}

function sampleFaultFor(channel: string): SampleFault | undefined {
  return simulateReadFailure.value && (channel === 'api' || channel === 'sql') ? channel : undefined;
}

async function previewRequest() {
  const activeType = selected.value;
  if (!activeType || previewing.value || catalogLoading.value) return;
  const seq = ++previewSeq;
  error.value = '';
  failureTraceId.value = '';
  previewText.value = '';
  previewing.value = true;
  try {
    const payload = await previewRuntimeRequest({
      typeId: activeType.typeId,
      mode: previewMode.value,
      releaseSetId: releaseSetId.value,
      scenarioKey: scenarioKey.value,
    });
    if (seq !== previewSeq) return;
    previewText.value = payload.statementTemplate || payload.summary;
  } catch (caught) {
    if (seq !== previewSeq) return;
    await showRequestError(caught, '预览请求失败');
  } finally {
    if (seq === previewSeq) previewing.value = false;
  }
}

async function openRelated(id: string, target?: RuntimeType) {
  if (catalogLoading.value) return;
  if (!target?.readModes.includes('exact')) {
    requestSeq.value += 1;
    failureTraceId.value = '';
    error.value = '关联对象当前不可读';
    return;
  }
  await readExact(target, id, true);
}

async function search(cursor?: string) {
  if (queryBusy.value) return;
  const activeType = selected.value;
  if (!activeType) {
    error.value = '请先选择运行对象';
    return;
  }
  if (!cursor) discardResults();
  const key = keyword.value.trim();
  const listMode = Boolean(cursor || (!key && activeType.readModes.includes('list')));
  if (!activeType.readModes.includes(listMode ? 'list' : 'exact')) {
    error.value = '该对象未开放此查询方式';
    return;
  }
  const seq = ++searchSeq;
  searching.value = true;
  searched.value = true;
  try {
    if (listMode) await readList(activeType, cursor);
    else if (key) await readExact(activeType, key);
    else error.value = '请输入完整业务键';
  } finally {
    if (seq === searchSeq) searching.value = false;
  }
}

async function readList(activeType: RuntimeType, cursor?: string) {
  error.value = '';
  failureTraceId.value = '';
  const seq = ++requestSeq.value;
  try {
    const listed = await listInstances({
      packageKey: activeType.packageKey,
      scenarioKey: scenarioKey.value,
      releaseSetId: releaseSetId.value,
      typeId: activeType.typeId,
      limit: 20,
      cursor,
    }, sampleFaultFor(activeType.channel));
    if (seq !== requestSeq.value) return;
    const { items, nextCursor: cursorAfter, ...receipt } = listed;
    rows.value = cursor ? [...rows.value, ...items] : items;
    nextCursor.value = cursorAfter;
    listReceipt.value = receipt;
  } catch (caught) {
    if (seq === requestSeq.value) await showRequestError(caught, '查询失败');
  }
}

async function readExact(activeType: RuntimeType, key: string, isRelated = false) {
  error.value = '';
  failureTraceId.value = '';
  const seq = ++requestSeq.value;
  try {
    const payload = await queryExact({
      packageKey: activeType.packageKey,
      scenarioKey: scenarioKey.value,
      releaseSetId: releaseSetId.value,
      type: activeType.localName,
      id: key,
    }, sampleFaultFor(activeType.channel));
    if (seq !== requestSeq.value) return;
    const resultTrace = String(payload.meta?.traceId || '');
    if (!payload.data.found) {
      failureTraceId.value = resultTrace;
      error.value = isRelated ? '关联对象当前不可读或未找到' : '未找到该业务键对应实例';
      return;
    }
    if (isRelated) {
      if (selectedTypeId.value === activeType.typeId) discardResults();
      else selectedTypeId.value = activeType.typeId;
      keyword.value = key;
      resultView.value = 'fields';
    }
    detail.value = payload.data;
    traceId.value = resultTrace;
    rows.value = [{
      id: String(payload.data.id),
      title: String((payload.data.record as Record<string, unknown> | undefined)?.summary || payload.data.id),
    }];
  } catch (caught) {
    if (seq === requestSeq.value) await showRequestError(caught, '查询失败');
  }
}

async function searchFor(key: string) {
  if (queryBusy.value || !selected.value) return;
  keyword.value = key;
  await search();
}

async function inspectGraphNode(node: { id: string; typeId: string }) {
  await openRelated(node.id, types.value.find((item) => item.typeId === node.typeId));
}

async function expandGraph(hops: number) {
  if (catalogLoading.value || !selected.value || !detail.value?.found || !detail.value.id) return;
  graph.value = null;
  failureTraceId.value = '';
  error.value = '';
  const seq = ++requestSeq.value;
  graphLoading.value = true;
  try {
    const payload = await loadInstanceGraph({
      packageKey: selected.value.packageKey,
      scenarioKey: scenarioKey.value,
      releaseSetId: releaseSetId.value,
      start: { typeId: selected.value.typeId, id: detail.value.id },
      hops,
    }, sampleFaultFor(selected.value.channel));
    if (seq !== requestSeq.value) return;
    graph.value = payload;
  } catch (caught) {
    if (seq !== requestSeq.value) return;
    await showRequestError(caught, '图谱展开失败');
  } finally {
    if (seq === requestSeq.value) graphLoading.value = false;
  }
}

onMounted(() => refreshCatalog());
// Vben can cache a tab after it mounts, without firing its initial activation hook.
watch(() => route.path, (path) => {
  if (path === '/service/query') void refreshCatalog('', true);
});
watch([selectedTypeId, scenarioKey, releaseSetId, previewMode], clearRequestPreview, { flush: 'sync' });
watch(selectedTypeId, () => {
  discardResults();
  keyword.value = selected.value?.localName === 'Incident' ? 'GZ00000086' : '';
}, { flush: 'sync' });
watch(
  () => route.query.typeId,
  (value) => {
    if (value && String(value) !== selectedTypeId.value) selectedTypeId.value = String(value);
  },
);
watch(
  () => route.query.ticket,
  (value) => {
    if (typeof value === 'string' && value) keyword.value = value;
  },
);
</script>

<template>
  <Page title="查询浏览">
    <Alert
      class="mb-4"
      message="本页只读取当前上线集合。不提供自由 SQL，也不能选择渠道。"
      show-icon
      type="info"
    />
    <Alert v-if="error" :message="error" class="mb-4" show-icon type="error">
      <template v-if="failureTraceId" #description>
        追踪号 {{ failureTraceId }}
        <Button type="link" @click="openEvidenceAudit(failureTraceId)">
          查看失败追踪
        </Button>
      </template>
    </Alert>
    <div class="portal-split query-split" :class="{ 'has-inspect': inspected }">
      <Card title="运行对象">
        <Input v-model:value="objectQuery" class="mb-3" placeholder="搜索运行对象" />
        <p v-if="catalogLoading" class="portal-empty" role="status">正在加载目录…</p>
        <p v-else-if="!types.length" class="portal-empty">当前集合没有可读运行对象。</p>
        <p v-else-if="!grouped.length" class="portal-empty">没有匹配的运行对象。</p>
        <div v-for="[group, items] in grouped" :key="group" class="mb-3">
          <p class="mb-1 text-slate-500">{{ group }}</p>
          <button
            v-for="item in items"
            :key="item.typeId"
            class="portal-choice"
            :class="{ 'is-active': item.typeId === selectedTypeId }"
            type="button"
            :aria-current="item.typeId === selectedTypeId ? 'true' : undefined"
            @click="selectedTypeId = item.typeId"
          >
            {{ item.label }} · {{ channelLabel(item.channel) }}
          </button>
        </div>
      </Card>
      <div class="min-w-0">
        <Card class="mb-4" title="实例查询">
          <Space wrap>
            <Input v-model:value="keyword" placeholder="完整业务键" @press-enter="search()" />
            <Button type="primary" :disabled="searching || catalogLoading || !selected" :loading="searching" @click="search()">查询</Button>
            <Button :disabled="previewing || catalogLoading || !selected" :loading="previewing" @click="previewRequest">预览请求</Button>
            <Checkbox v-model:checked="simulateReadFailure" :disabled="!selected?.readModes.length">
              {{ selected?.channel === 'sql' ? '模拟中台 SQL 拒绝' : '模拟 API 拒绝' }}
            </Checkbox>
            <Button
              v-if="selected?.readModes.includes('list')"
              :disabled="queryBusy"
              @click="searchFor('')"
            >
              列出故障单
            </Button>
            <Button v-if="nextCursor" :disabled="queryBusy" @click="search(nextCursor)">下一页</Button>
            <Button v-if="selected?.localName === 'Incident'" :disabled="queryBusy" @click="searchFor('GZ00000086')">样例 GZ00000086</Button>
            <Button v-if="selected?.localName === 'Incident'" :disabled="queryBusy" @click="searchFor('GZ00000087')">样例 GZ00000087</Button>
            <Button v-if="selected?.localName === 'Employee'" :disabled="queryBusy" @click="searchFor('10002')">样例 10002</Button>
            <Button v-if="selected?.localName === 'Organization'" :disabled="queryBusy" @click="searchFor('ORG-02')">样例 ORG-02</Button>
          </Space>
          <p v-if="selected" class="mt-3 text-slate-500">
            当前对象 {{ selected.label }} · {{ channelLabel(selected.channel) }}
            <span v-if="releaseSetId"> · 集合 {{ releaseSetId }}</span>
          </p>
          <pre v-if="previewText" class="mt-3">{{ previewText }}</pre>
          <p v-if="selected && !selected.readModes.length" class="mt-3 text-slate-500">暂无实例源，查询会说明拒绝原因。</p>
          <p v-if="listReceipt" class="mt-3">
            最近读取页：{{ channelLabel(listReceipt.channel) }} · 集合 {{ listReceipt.releaseSetId }}
            <span v-if="listReceipt.asOf"> · 截至 {{ listReceipt.asOf }}</span>
            · 追踪号 {{ listReceipt.traceId }}
            <Button type="link" @click="openEvidenceAudit(listReceipt.traceId)">查看列表审计</Button>
          </p>
          <p v-if="searching" class="portal-empty mt-3" role="status">正在查询当前上线集合…</p>
          <p v-else-if="searched && !listRows.length && !detail?.found && !error" class="portal-empty mt-3">
            没有可展示的实例。请改用完整业务键，或列出当前对象。
          </p>
          <Table
            v-else
            class="mt-4"
            :columns="listColumns"
            :data-source="listRows"
            :pagination="false"
            row-key="id"
            size="small"
            :custom-row="(record: { id: string }) => ({
              onClick: () => searchFor(record.id),
              class: record.id === selectedRowId ? 'is-selected-row' : '',
            })"
          />
        </Card>
        <Card v-if="graphLoading" class="mb-4" title="关系展开">
          <p class="portal-empty" role="status">正在展开关联实例…</p>
        </Card>
        <Card v-if="graph && resultView === 'path'" class="mb-4" title="关系路径">
          <template #extra>
            <Button type="link" @click="openEvidenceAudit(graph.traceId)">查看路径审计</Button>
          </template>
          <p v-if="graph.truncated" role="status">关联结果已按扇出或节点上限截断。</p>
          <p v-for="row in pathRows" :key="row">{{ row }}</p>
          <p v-for="(stop, index) in graph.stops" :key="index">{{ stop.fromId }} · {{ stop.message }}</p>
        </Card>
        <Card v-if="graph && resultView === 'graph'" title="局部图谱">
          <template #extra>
            <Button type="link" @click="openEvidenceAudit(graph.traceId)">查看图谱审计</Button>
          </template>
          <InstanceGraph :graph="graph" :types="types" @inspect="inspectGraphNode" />
        </Card>
      </div>
      <Card v-if="inspected && detail" class="mb-4" title="实例检视">
        <p>渠道：{{ detail.channel }} · 集合 {{ releaseSetId }}</p>
        <p v-if="detail.asOf">截至时间：{{ detail.asOf }}</p>
        <p v-if="traceId">
          追踪号 {{ traceId }}
          <Button type="link" @click="openEvidenceAudit(traceId)">
            在审计中定位
          </Button>
        </p>
        <dl class="my-3 grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-4 gap-y-2">
          <template v-for="[label, value] in fields" :key="label">
            <dt class="font-medium">{{ label }}</dt>
            <dd class="break-words">{{ value }}</dd>
          </template>
        </dl>
        <Space class="mb-3" wrap>
          <Button v-for="item in related" :key="item.label" @click="inspectGraphNode(item)">{{ item.label }}</Button>
        </Space>
        <Space wrap>
          <Button :type="resultView === 'fields' ? 'primary' : 'default'" @click="resultView = 'fields'">属性表格</Button>
          <Button :type="resultView === 'path' ? 'primary' : 'default'" :loading="graphLoading" @click="expandGraph(1); resultView = 'path'">展开 1 跳</Button>
          <Button :type="resultView === 'graph' ? 'primary' : 'default'" :loading="graphLoading" @click="expandGraph(2); resultView = 'graph'">展开 2 跳</Button>
        </Space>
      </Card>
    </div>
  </Page>
</template>
