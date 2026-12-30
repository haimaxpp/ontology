<script lang="ts" setup>
import { computed, onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Input, Select, Space, Table, Tabs } from 'ant-design-vue';

import { api, ApiError } from '#/api/request';

import '../portal-page.css';

type AuditItem = Record<string, unknown> & {
  id: number;
  reasonCode?: null | string;
  stopCodes?: string[];
  traceId: string;
};

type AuditTab = 'actions' | 'evidence' | 'governance';

const OUTCOME_OPTIONS = {
  actions: [
    { label: '预览通过', value: 'preview_ok' },
    { label: '执行中', value: 'in_flight' },
    { label: '已执行', value: 'executed' },
    { label: '拒绝', value: 'rejected' },
    { label: '结果未知', value: 'unknown' },
  ],
  evidence: [
    { label: '完成', value: 'ok' },
    { label: '已列出', value: 'listed' },
    { label: '命中', value: 'found' },
    { label: '无匹配', value: 'empty' },
    { label: '部分完成', value: 'partial' },
    { label: '关联已解析', value: 'resolved' },
    { label: '关联未解析', value: 'unresolved' },
    { label: '失败', value: 'failed' },
  ],
  governance: [
    { label: '发布治理成功', value: 'ok' },
    { label: '草稿变更成功', value: 'success' },
    { label: '拒绝', value: 'rejected' },
    { label: '失败', value: 'failed' },
  ],
};

function tabFromQuery(value: unknown): AuditTab {
  return value === 'governance' || value === 'evidence' ? value : 'actions';
}

function keywordFromQuery(query: Record<string, unknown>) {
  return String(query.q || query.traceId || query.releaseSetId || '');
}

const route = useRoute();
const error = ref('');
const keyword = ref(keywordFromQuery(route.query));
const outcome = ref('');
const tab = ref(tabFromQuery(route.query.tab));
const items = ref<AuditItem[]>([]);
const nextCursor = ref<null | number>(null);
const loading = ref(false);
const selectedId = ref<null | number>(null);
const selected = computed(() => items.value.find((item) => item.id === selectedId.value) || null);
let loadVersion = 0;

function selectRow(record: AuditItem) {
  selectedId.value = record.id;
}

async function load(cursor?: number) {
  const version = ++loadVersion;
  error.value = '';
  loading.value = true;
  if (!cursor) {
    items.value = [];
    nextCursor.value = null;
    selectedId.value = null;
  }
  const query = new URLSearchParams();
  if (keyword.value) query.set('q', keyword.value);
  if (outcome.value) query.set('outcome', outcome.value);
  if (route.query.traceId && keyword.value === String(route.query.traceId)) {
    query.set('traceId', String(route.query.traceId));
  }
  if (route.query.releaseSetId && keyword.value === String(route.query.releaseSetId)) {
    query.set('releaseSetId', String(route.query.releaseSetId));
  }
  query.set('limit', '20');
  if (cursor) query.set('cursor', String(cursor));
  try {
    const { payload } = await api<{ items: AuditItem[]; nextCursor?: null | number }>(
      `/api/v1/audit/${tab.value}?${query}`,
    );
    if (version !== loadVersion) return;
    items.value = cursor ? [...items.value, ...(payload.items || [])] : payload.items || [];
    nextCursor.value = payload.nextCursor ?? null;
  } catch (caught) {
    if (version === loadVersion) error.value = caught instanceof ApiError ? caught.message : '读取审计失败';
  } finally {
    if (version === loadVersion) loading.value = false;
  }
}

function setTab(value: unknown) {
  tab.value = tabFromQuery(value);
  outcome.value = '';
  void load();
}

function setOutcome(value: unknown) {
  outcome.value = typeof value === 'string' ? value : '';
  void load();
}

watch(() => route.query, (query) => {
  if (route.path !== '/gov/audit') return;
  keyword.value = keywordFromQuery(query);
  setTab(query.tab);
});

onMounted(load);
</script>

<template>
  <Page title="操作审计">
    <Alert
      v-if="error"
      :message="error"
      show-icon
      type="error"
    />
    <Card class="mb-4">
      <Space wrap>
        <Input
          v-model:value="keyword"
          allow-clear
          placeholder="审计关键字"
          style="width: 320px"
          @press-enter="load()"
        />
        <Select
          :value="outcome || undefined"
          allow-clear
          placeholder="结果"
          style="width: 140px"
          :options="OUTCOME_OPTIONS[tab]"
          @update:value="setOutcome"
        />
        <Button type="primary" :loading="loading" @click="load()">检索</Button>
        <Button v-if="nextCursor" :disabled="loading" @click="load(nextCursor)">下一页</Button>
      </Space>
    </Card>
    <Tabs :active-key="tab" @update:active-key="setTab">
      <Tabs.TabPane key="actions" tab="业务动作" />
      <Tabs.TabPane key="governance" tab="治理变更" />
      <Tabs.TabPane key="evidence" tab="只读证据" />
    </Tabs>
    <p v-if="loading && !items.length" class="portal-empty" role="status">正在读取审计记录…</p>
    <p v-else-if="!items.length && !error" class="portal-empty">当前筛选没有匹配记录。可改关键字或结果后再查。</p>
    <Table
      :columns="[
        { title: '时间', dataIndex: 'createdAt' },
        { title: '追踪号', dataIndex: 'traceId' },
        { title: '结果', dataIndex: 'outcome' },
        { title: '能力/动作', dataIndex: tab === 'actions' ? 'action' : tab === 'evidence' ? 'capability' : 'eventType' },
        { title: '操作者', dataIndex: tab === 'actions' ? 'userId' : 'actorId' },
        { title: '集合', dataIndex: 'releaseSetId' },
        { title: '渠道', dataIndex: 'channel' },
        ...(tab !== 'governance' ? [{ title: '停止原因', dataIndex: 'reasonCode' }] : []),
      ]"
      :data-source="items"
      :pagination="false"
      row-key="id"
      :custom-row="(record: AuditItem) => ({
        onClick: () => selectRow(record),
        class: selectedId !== null && record.id === selectedId ? 'is-selected-row' : '',
      })"
    >
      <template #bodyCell="{ column, record }">
        <span v-if="column.dataIndex === 'reasonCode'">
          {{ [record.reasonCode, ...(record.stopCodes || [])].filter(Boolean).join('、') || '—' }}
        </span>
      </template>
    </Table>
    <Card v-if="selected" class="mt-4" title="选中记录">
      <p>追踪号 {{ selected.traceId }} · 结果 {{ selected.outcome || '—' }}</p>
      <p>能力/动作 {{ selected.action || selected.capability || selected.eventType || '—' }}</p>
      <p>操作者 {{ selected.userId || selected.actorId || '—' }} · 集合 {{ selected.releaseSetId || '—' }}</p>
      <p v-if="tab !== 'governance'">
        停止原因 {{ [selected.reasonCode, ...(selected.stopCodes || [])].filter(Boolean).join('、') || '—' }}
      </p>
      <p class="text-slate-500">本页只投影已登记字段，不展开原始详情。</p>
    </Card>
  </Page>
</template>
