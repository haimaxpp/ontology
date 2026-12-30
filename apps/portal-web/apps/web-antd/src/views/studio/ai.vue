<script lang="ts" setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Checkbox, Input, Select, Space } from 'ant-design-vue';

import { api } from '#/api/request';
import { useStudioStore } from '#/store';

import '../portal-page.css';

type CatalogTable = { comment?: string; name: string; snapshotId: string; tableId: string };
type Candidate = {
  acceptability?: string;
  candidateId: string;
  dependsOnCandidateIds: string[];
  kind: string;
  status: string;
  payload: {
    bindingPlan?: { fields?: Array<{ columnName?: string; property?: string }> };
    label?: string;
    localName?: string;
    ownerLocalName?: string;
  };
  sourceSpan: {
    columnId?: string;
    quote?: string;
    sourceKind?: 'catalog_table' | 'text';
    tableId?: string;
    tableName?: string;
  };
};
type Batch = {
  baseEtag: number;
  batchId: string;
  candidates: Candidate[];
  draftId: string;
  packageKey: string;
  sourceRef?: { snapshotIds?: string[]; tableIds?: string[]; textLength?: number };
  status: string;
};
type AppliedDefinition = { elementId: string; kind: 'link' | 'object'; packageKey: string };
const MAX_MATERIAL_LENGTH = 8000;
const MATERIAL_EXAMPLE = [
  '对象：请假单 | LeaveRequest | leaveNo | 请假单号',
  '属性：LeaveRequest | applicantEmployeeCode | 申请人编码 | string',
  '关系：LeaveRequest | applicant | 申请人 | core:Employee | N:1',
  '同义词：LeaveRequest | 请假申请',
].join('\n');
type TaskItem = {
  batchId: string;
  candidateCount: number;
  createdAt?: string;
  goal?: string;
  packageKey: string;
  pendingCount: number;
  status: string;
  taskKind: string;
};

const studio = useStudioStore();
const route = useRoute();
const router = useRouter();
const busy = ref<'collect' | 'confirm' | 'create' | 'generate' | 'open' | 'preview' | 'reject' | 'undo' | null>(null);
const appliedDefinition = ref<AppliedDefinition | null>(null);
const appliedReceipt = ref<null | { batchId: string; changeSetId: string }>(null);
const notice = ref('');
const canUndoCandidate = computed(() => studio.canUndo && studio.lastAppliedChangeSetId === appliedReceipt.value?.changeSetId);
let inputVersion = 0;
let tableRequest = 0;
let fileRequest = 0;
const error = ref('');
const text = ref('');
const goal = ref('');
const view = ref<'list' | 'task'>('list');
const filter = ref<'all' | 'create' | 'update'>('all');
const taskKind = ref<'create' | 'update'>('update');
const channel = ref<'catalog_table' | 'text'>('catalog_table');
const tables = ref<CatalogTable[]>([]);
const selectedTables = ref<string[]>([]);
const batch = ref<Batch | null>(null);
const tasks = ref<TaskItem[]>([]);
const selectedCandidates = ref<string[]>([]);
const snapshotId = ref('');
const fileName = ref('');
const domainForm = reactive({ label: '', maintainerKey: 'studio', packageKey: '', scope: '' });
const coreDraftId = computed(() => studio.spaces.find((item) => item.packageKey === 'core')?.draftId || '');
const tableOptions = computed(() => tables.value.map((item) => ({
  label: `${item.name}${item.comment ? ` · ${item.comment}` : ''}`,
  value: item.tableId,
})));
const visibleTasks = computed(() =>
  tasks.value.filter((item) => filter.value === 'all' || item.taskKind === filter.value),
);
const groupedCandidates = computed(() => {
  const groups = new Map<string, Candidate[]>();
  for (const item of batch.value?.candidates || []) {
    const key = item.payload.ownerLocalName || item.payload.localName || item.kind;
    groups.set(key, [...(groups.get(key) || []), item]);
  }
  return [...groups.entries()];
});

const isReviewable = computed(() => batch.value?.status === 'ready' || batch.value?.status === 'pending_review');
const isCurrentBatch = computed(() => {
  const current = batch.value;
  const draft = studio.activeDraft;
  return Boolean(current && draft && isReviewable.value && current.draftId === draft.draftId && current.baseEtag === draft.etag);
});
const canPreview = computed(() => {
  const current = batch.value;
  if (!current || !isCurrentBatch.value || !selectedCandidates.value.length) return false;
  const selected = new Set(selectedCandidates.value);
  const available = new Set(current.candidates.filter((item) => item.status === 'accepted').map((item) => item.candidateId));
  return current.candidates.filter((item) => selected.has(item.candidateId)).every((item) =>
    selectable(item) && item.dependsOnCandidateIds.every((dependency) => selected.has(dependency) || available.has(dependency)),
  );
});

function selectable(item: Candidate) {
  return item.status === 'pending' && ['existing', 'ready'].includes(item.acceptability || '');
}

function clearCandidates() {
  inputVersion += 1;
  batch.value = null;
  selectedCandidates.value = [];
  appliedDefinition.value = null;
  appliedReceipt.value = null;
  notice.value = '';
  studio.cancelPreview();
}

async function loadTables() {
  const packageKey = studio.packageKey;
  const request = ++tableRequest;
  const { payload } = await api<{ collectionStatus: string; items: CatalogTable[]; snapshotId: null | string }>(
    `/api/v1/metadata/tables?packageKey=${encodeURIComponent(packageKey)}`,
  );
  if (request !== tableRequest || packageKey !== studio.packageKey) return;
  tables.value = payload.items || [];
  snapshotId.value = payload.collectionStatus === 'complete' ? payload.snapshotId || '' : '';
  if (busy.value !== 'collect' && (!tables.value.length || !snapshotId.value) && channel.value === 'catalog_table') {
    channel.value = 'text';
  }
}

async function loadTasks() {
  const { payload } = await api<{ items: TaskItem[] }>('/api/v1/ai/modeling/candidates');
  tasks.value = payload.items || [];
}

function openTask(kind: 'create' | 'update', fromMaterial = false) {
  taskKind.value = kind;
  view.value = 'task';
  channel.value = fromMaterial || kind === 'create' || !snapshotId.value || !tables.value.length
    ? 'text'
    : 'catalog_table';
}

async function openBatch(item: TaskItem) {
  if (busy.value || studio.loading) return;
  busy.value = 'open';
  error.value = '';
  clearCandidates();
  try {
    await studio.openPackage(item.packageKey, 'draft');
    await loadTables();
    openTask(item.taskKind === 'create' ? 'create' : 'update');
    const version = inputVersion;
    const { payload } = await api<Batch>(`/api/v1/ai/modeling/candidates/${item.batchId}`);
    if (version !== inputVersion || payload.packageKey !== studio.packageKey) return;
    const source = payload.sourceRef;
    text.value = '';
    fileName.value = '';
    goal.value = item.goal || '';
    selectedTables.value = source?.snapshotIds?.includes(snapshotId.value)
      ? tables.value.filter((table) => source.tableIds?.includes(table.tableId)).map((table) => table.tableId)
      : [];
    batch.value = payload;
    selectAcceptable();
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '读取任务失败';
  } finally {
    busy.value = null;
  }
}

onMounted(async () => {
  try {
    await studio.loadSpaces();
    const fromQuery = String(route.query.packageKey || '');
    if (fromQuery) studio.packageKey = fromQuery;
    await studio.openPackage(studio.packageKey, 'draft');
    await loadTables();
    await loadTasks();
    const task = String(route.query.task || '');
    if (task === 'update' || task === 'create') {
      openTask(task, task === 'create');
    }
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '读取草稿失败';
  }
});

watch([goal, text, selectedTables, snapshotId, taskKind], clearCandidates, { flush: 'sync' });
watch(selectedCandidates, () => studio.cancelPreview(), { flush: 'sync' });
watch(() => studio.packageKey, () => {
  tableRequest += 1;
  fileRequest += 1;
  tables.value = [];
  snapshotId.value = '';
  selectedTables.value = [];
  clearCandidates();
}, { flush: 'sync' });
watch(
  () => [route.query.packageKey, route.query.task],
  async ([packageKey, task]) => {
    if (route.path !== '/studio/ai') return;
    const fromQuery = String(packageKey || '');
    if (fromQuery && fromQuery !== studio.packageKey) {
      studio.packageKey = fromQuery;
      await studio.openPackage(fromQuery, 'draft');
      await loadTables();
      await loadTasks();
    }
    if (task === 'update' || task === 'create') openTask(task, task === 'create');
  },
);
onBeforeUnmount(() => {
  tableRequest += 1;
  fileRequest += 1;
  clearCandidates();
});

async function changePackage(packageKey: string) {
  if (busy.value) return;
  busy.value = 'open';
  error.value = '';
  try {
    await studio.openPackage(packageKey, 'draft');
    await loadTables();
    if (taskKind.value === 'update' && tables.value.length && snapshotId.value) channel.value = 'catalog_table';
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '读取目标草稿失败';
  } finally {
    busy.value = null;
  }
}

async function createDomain() {
  if (busy.value) return;
  busy.value = 'create';
  error.value = '';
  try {
    const created = await api<{ packageKey: string }>('/api/v1/packages', {
      method: 'POST',
      body: JSON.stringify({
        packageKey: domainForm.packageKey,
        label: domainForm.label,
        maintainerKey: domainForm.maintainerKey,
        coreDraftId: coreDraftId.value,
        scope: domainForm.scope || undefined,
      }),
    });
    await studio.loadSpaces();
    await studio.openPackage(created.payload.packageKey, 'draft');
    await loadTables();
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '新建业务域失败';
  } finally {
    busy.value = null;
  }
}

async function collectCatalog() {
  if (busy.value || !studio.activeDraft) return;
  busy.value = 'collect';
  error.value = '';
  clearCandidates();
  try {
    await api('/api/v1/metadata/collect', {
      method: 'POST',
      body: JSON.stringify({ packageKey: studio.packageKey, profile: 'baseline' }),
    });
    await loadTables();
    if (tables.value.length && snapshotId.value) channel.value = 'catalog_table';
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '采集目录失败';
  } finally {
    busy.value = null;
  }
}

async function generate() {
  const draft = studio.activeDraft;
  if (!draft || busy.value) return;
  error.value = '';
  clearCandidates();
  if (selectedTables.value.length && !snapshotId.value) {
    error.value = '目录尚未完整采集，请刷新目录后重选物理表';
    return;
  }
  const sources = [
    ...selectedTables.value.map((tableId) => ({ kind: 'catalog_table', tableId, snapshotId: snapshotId.value })),
    ...(text.value.trim() ? [{ kind: 'text', text: text.value }] : []),
  ];
  if (!sources.length) {
    error.value = '请至少选择物理表或填写文本材料';
    return;
  }
  const version = inputVersion;
  busy.value = 'generate';
  try {
    const { payload } = await api<Batch>('/api/v1/ai/modeling/candidates', {
      method: 'POST',
      headers: { 'If-Match': String(draft.etag) },
      body: JSON.stringify({
        packageKey: draft.packageKey,
        draftId: draft.draftId,
        taskKind: taskKind.value,
        goal: goal.value || undefined,
        sources,
      }),
    });
    if (version === inputVersion && studio.activeDraft === draft) {
      batch.value = payload;
      selectAcceptable();
    }
    await loadTasks();
  } catch (caught) {
    if (version === inputVersion) error.value = caught instanceof Error ? caught.message : '生成候选失败';
  } finally {
    busy.value = null;
  }
}

async function acceptSelected() {
  if (!batch.value || busy.value || !canPreview.value) return;
  busy.value = 'preview';
  error.value = '';
  try {
    await studio.requestPreview('/api/v1/ai/modeling/candidates/accept', {
      batchId: batch.value.batchId,
      candidateIds: selectedCandidates.value,
    });
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '采纳预览失败';
  } finally {
    busy.value = null;
  }
}

async function rejectCandidate(item: Candidate) {
  const current = batch.value;
  const draft = studio.activeDraft;
  if (!current || !draft || busy.value || !isCurrentBatch.value || item.status !== 'pending') return;
  const version = inputVersion;
  const path = `/api/v1/ai/modeling/candidates/${current.batchId}`;
  busy.value = 'reject';
  error.value = '';
  studio.cancelPreview();
  try {
    await api(`${path}/items/${item.candidateId}`, {
      body: JSON.stringify({ status: 'rejected' }),
      headers: { 'If-Match': String(draft.etag) },
      method: 'PATCH',
    });
    const { payload } = await api<Batch>(path);
    if (inputVersion !== version || studio.activeDraft !== draft) return;
    batch.value = payload;
    const ready = new Set(payload.candidates.filter(selectable).map((entry) => entry.candidateId));
    selectedCandidates.value = selectedCandidates.value.filter((id) => ready.has(id));
    await loadTasks();
  } catch (caught) {
    if (inputVersion === version) error.value = caught instanceof Error ? caught.message : '拒绝候选失败';
  } finally {
    busy.value = null;
  }
}

function findAppliedDefinition(revisions: unknown): AppliedDefinition | null {
  const draft = studio.activeDraft;
  if (!draft || !Array.isArray(revisions)) return null;
  const changed = new Set(revisions.flatMap((item: unknown) =>
    item && typeof item === 'object' && 'elementId' in item && typeof item.elementId === 'string'
      ? [item.elementId] : [],
  ));
  const object = draft.objectTypes.find((item) => changed.has(item.elementId));
  const relation = draft.linkTypes?.find((item) => changed.has(item.elementId));
  const property = draft.properties?.find((item) => changed.has(item.elementId));
  const elementId = object?.elementId || relation?.elementId || property?.ownerTypeId;
  if (!elementId) return null;
  return { elementId, kind: !object && relation ? 'link' : 'object', packageKey: draft.packageKey };
}

async function confirmPreview() {
  if (busy.value || !canPreview.value || !studio.preview) return;
  busy.value = 'confirm';
  error.value = '';
  const version = inputVersion;
  try {
    const applied = await studio.confirmPreview();
    if (!applied || version !== inputVersion) return;
    appliedDefinition.value = findAppliedDefinition(applied.revisions);
    const batchId = batch.value?.batchId;
    const changeSetId = studio.lastAppliedChangeSetId;
    appliedReceipt.value = batchId && changeSetId ? { batchId, changeSetId } : null;
    batch.value = null;
    selectedCandidates.value = [];
    if (batchId) {
      const { payload } = await api<Batch>(`/api/v1/ai/modeling/candidates/${batchId}`);
      if (version === inputVersion) batch.value = payload;
    }
    await loadTasks();
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '确认失败';
  } finally {
    busy.value = null;
  }
}

async function undoCandidate() {
  const receipt = appliedReceipt.value;
  if (!receipt || !canUndoCandidate.value || busy.value) return;
  const version = inputVersion;
  busy.value = 'undo';
  error.value = '';
  try {
    await studio.undoLast();
    if (inputVersion !== version) return;
    appliedReceipt.value = null;
    appliedDefinition.value = null;
    notice.value = '已撤销本次采纳，仅影响草稿。';
    const { payload } = await api<Batch>(`/api/v1/ai/modeling/candidates/${receipt.batchId}`);
    if (inputVersion === version) {
      batch.value = payload;
      selectedCandidates.value = [];
    }
    await loadTasks();
  } catch (caught) {
    if (inputVersion === version) error.value = caught instanceof Error ? caught.message : '撤销候选变更失败';
  } finally {
    busy.value = null;
  }
}

async function openAppliedDefinition() {
  if (!appliedDefinition.value) return;
  await router.push({ path: '/studio/model', query: { ...appliedDefinition.value, mode: 'draft' } });
}

async function readLocalFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  const request = ++fileRequest;
  clearCandidates();
  const version = inputVersion;
  try {
    if (file.size > MAX_MATERIAL_LENGTH * 4) throw new Error('材料超过 8000 字限制');
    const content = await file.text();
    if (request !== fileRequest || version !== inputVersion) return;
    if ([...content].length > MAX_MATERIAL_LENGTH) throw new Error('材料超过 8000 字限制');
    fileName.value = file.name;
    text.value = content;
  } catch (caught) {
    if (request === fileRequest && version === inputVersion) {
      error.value = caught instanceof Error ? caught.message : '读取本地材料失败';
    }
  } finally {
    if (request === fileRequest) input.value = '';
  }
}

function selectAcceptable() {
  selectedCandidates.value = isReviewable.value
    ? batch.value?.candidates.filter(selectable).map((item) => item.candidateId) || []
    : [];
}

function sourceEvidence(span: Candidate['sourceSpan']): string {
  if (span.tableId) {
    const table = span.tableName || span.tableId;
    return `目录依据：${span.columnId && span.quote ? `${table} → ${span.quote}` : table}`;
  }
  if (span.sourceKind === 'text') {
    return span.quote ? `原文片段：${span.quote}` : '未提供可核对的原文位置';
  }
  return span.quote ? `历史批次摘要（未核对）：${span.quote}` : '无来源摘要';
}

function bindingText(item: Candidate): string {
  const fields = item.payload.bindingPlan?.fields || [];
  return fields.flatMap(({ columnName, property }) => {
    if (!columnName) return [];
    const logicalName = property || (item.kind === 'property' ? item.payload.localName : '');
    return [logicalName ? `${logicalName} → ${columnName}` : columnName];
  }).join('；');
}
</script>

<template>
  <Page title="AI 建模">
    <Alert v-if="error" class="mb-4" :message="error" show-icon type="error" />
    <Alert v-else-if="notice" class="mb-4" :message="notice" show-icon type="success" />
    <Card v-if="view === 'list'" class="mb-4" title="任务列表">
      <Space class="mb-3">
        <Button :type="filter === 'all' ? 'primary' : 'default'" @click="filter = 'all'">全部</Button>
        <Button :type="filter === 'create' ? 'primary' : 'default'" @click="filter = 'create'">新建</Button>
        <Button :type="filter === 'update' ? 'primary' : 'default'" @click="filter = 'update'">更新</Button>
        <Button type="primary" @click="openTask('create')">新建本体模型</Button>
        <Button type="primary" @click="openTask('update')">更新本体模型</Button>
      </Space>
      <p v-if="!visibleTasks.length" class="portal-empty">还没有建模任务。新建或更新后会留在此列表。</p>
      <button
        v-for="item in visibleTasks"
        :key="item.batchId"
        class="portal-choice"
        type="button"
        :disabled="Boolean(busy)"
        @click="openBatch(item)"
      >
        {{ item.packageKey }} · {{ item.taskKind === 'create' ? '新建' : '更新' }} · 待审 {{ item.pendingCount }} / {{ item.candidateCount }}
        <span v-if="item.status === 'stale'"> · 已过期</span>
        <span v-else-if="item.status === 'completed'"> · 已处理</span>
      </button>
    </Card>
    <template v-else>
      <Button class="mb-3" :disabled="Boolean(busy)" @click="() => { clearCandidates(); view = 'list'; }">返回任务列表</Button>
      <Button v-if="appliedDefinition" class="mb-3 ml-2" type="link" @click="openAppliedDefinition">查看已写入定义</Button>
      <Button v-if="canUndoCandidate" class="mb-3 ml-2" :disabled="Boolean(busy)" :loading="busy === 'undo'" @click="undoCandidate">撤销本次采纳</Button>
      <Card class="mb-4" title="目标包">
        <Space>
          <Select
            :value="studio.packageKey"
            style="width: 180px"
            :options="studio.spaces.map((item) => ({ label: item.label, value: item.packageKey }))"
            :disabled="Boolean(busy) || studio.loading"
            @change="(value) => changePackage(String(value))"
          />
          <span>草稿 etag {{ studio.workingCopy?.etag || '无' }} · {{ taskKind === 'create' ? '新建' : '更新' }}</span>
        </Space>
        <form class="mt-3" @submit.prevent="createDomain">
          <Space>
            <Input v-model:value="domainForm.packageKey" placeholder="新包键" />
            <Input v-model:value="domainForm.label" placeholder="显示名" />
            <Input v-model:value="domainForm.maintainerKey" placeholder="维护方" />
            <Button html-type="submit" :disabled="Boolean(busy)" :loading="busy === 'create'">新建业务域并保留材料</Button>
          </Space>
        </form>
      </Card>
      <div class="portal-split ai-split">
        <Card class="mb-4" title="材料">
          <div class="mb-3 grid gap-3 md:grid-cols-2">
            <Card size="small" :title="`数据中台物理表 ${selectedTables.length}/${tables.length}`">
              <Button :type="channel === 'catalog_table' ? 'primary' : 'default'" @click="channel = 'catalog_table'">
                选择物理表
              </Button>
            </Card>
            <Card size="small" :title="text.trim() ? `本地文件与文本 · ${text.trim().length} 字` : '本地文件与文本 · 未填'">
              <Button :type="channel === 'text' ? 'primary' : 'default'" @click="channel = 'text'">填写文本</Button>
            </Card>
          </div>
          <Space class="mb-3">
            <Button :disabled="Boolean(busy) || !studio.activeDraft" :loading="busy === 'collect'" @click="collectCatalog">采集样例目录</Button>
          </Space>
          <div v-if="channel === 'catalog_table'">
            <p v-if="!tables.length || !snapshotId" class="portal-empty">当前包没有完整的可选目录，可采集目录或使用本地文本。</p>
            <Checkbox.Group v-else v-model:value="selectedTables" :disabled="busy === 'confirm'" :options="tableOptions" />
          </div>
          <div v-else>
            <p class="mb-2">每行填写一条对象、属性、关系或同义词定义，字段用 <code>|</code> 分隔。</p>
            <Button v-if="!text.trim()" class="mb-2" :disabled="Boolean(busy)" @click="text = MATERIAL_EXAMPLE">填入示例</Button>
            <Input.TextArea v-model:value="text" :disabled="busy === 'confirm'" :rows="8" placeholder="粘贴已批准的建模材料" />
            <input class="mt-2" type="file" :disabled="busy === 'confirm'" accept=".txt,.md,.csv,.sql,text/plain" @change="readLocalFile" />
            <p v-if="fileName" class="text-slate-500">已在本地读取 {{ fileName }}；点击生成才会向建模接口提交文本。</p>
          </div>
          <p class="mt-2">物理表 {{ selectedTables.length }} / 文本 {{ text.trim() ? 1 : 0 }} → {{ studio.packageKey }}</p>
          <Input v-model:value="goal" class="mt-3" :disabled="busy === 'confirm'" :maxlength="160" placeholder="目标说明（选填，最多 160 字）" />
          <Button class="mt-3" type="primary" :disabled="Boolean(busy) || !studio.activeDraft" :loading="busy === 'generate'" @click="generate">一键生成候选</Button>
          <p class="mt-2 text-slate-500">表和文本均使用本地规则，可同时提交；不调用外部模型、不执行材料中的代码。历史任务仅保留候选及来源片段，不恢复全文。</p>
        </Card>
        <div>
          <Card v-if="batch" class="mb-4" title="候选">
            <Alert v-if="batch.status === 'stale'" class="mb-3" message="材料或草稿已变化，请重新生成候选。" show-icon type="warning" />
            <p v-if="!batch.candidates.length" class="portal-empty">本批没有候选。请调整材料后重新生成。</p>
            <div v-for="[group, items] in groupedCandidates" :key="group" class="mb-3">
              <h4>{{ group }}</h4>
              <div v-for="item in items" :key="item.candidateId" class="mb-2">
                <Checkbox
                  :checked="selectedCandidates.includes(item.candidateId)"
                  :disabled="Boolean(busy) || !isCurrentBatch || !selectable(item)"
                  @change="(event) => {
                    const checked = Boolean((event.target as HTMLInputElement).checked);
                    selectedCandidates = checked
                      ? [...selectedCandidates, item.candidateId]
                      : selectedCandidates.filter((id) => id !== item.candidateId);
                  }"
                >
                  {{ item.kind }} · {{ item.payload.label || item.payload.localName }}
                  <span v-if="item.acceptability === 'blocked_dependency'"> · 缺少可采纳的依赖</span>
                  <span v-else-if="item.acceptability"> · {{ item.acceptability }}</span>
                </Checkbox>
                <Button
                  v-if="item.status === 'pending' && isCurrentBatch"
                  size="small" type="link" :disabled="Boolean(busy)" @click="rejectCandidate(item)"
                >拒绝</Button>
                <p class="text-slate-500">{{ sourceEvidence(item.sourceSpan) }}</p>
                <p v-if="bindingText(item)" class="text-slate-500">绑定：{{ bindingText(item) }}</p>
              </div>
            </div>
            <Space>
              <Button :disabled="Boolean(busy) || !isReviewable" @click="selectAcceptable">选择全部可采纳项</Button>
              <Button type="primary" :disabled="Boolean(busy) || !canPreview" :loading="busy === 'preview'" @click="acceptSelected">预览入稿</Button>
            </Space>
          </Card>
          <p v-else class="portal-empty">生成候选后，右侧会列出可核对的对象、属性和绑定。</p>
          <Card v-if="studio.preview" title="未确认预览">
            <pre>{{ studio.preview.diff }}</pre>
            <Space>
              <Button type="primary" :disabled="Boolean(busy) || !canPreview" :loading="busy === 'confirm'" @click="confirmPreview">确认入稿</Button>
              <Button :disabled="busy === 'confirm'" @click="studio.cancelPreview()">取消</Button>
            </Space>
          </Card>
        </div>
      </div>
    </template>
  </Page>
</template>
