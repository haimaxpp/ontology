<script lang="ts" setup>
import { computed, onActivated, onDeactivated, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Input, Select, Space, Table, Tabs } from 'ant-design-vue';

import { ApiError } from '#/api/request';
import {
  loadEvidence,
  loadMappingConnections,
  loadMappingDrifts,
  loadMappings,
  previewMappingRequest,
  type MappingDrift,
  type MappingRow,
} from '#/api/modules/mapping';

import DriftColumnDetails from './drift-column-details.vue';

import '../portal-page.css';

const route = useRoute();
const router = useRouter();
const error = ref('');
const previewError = ref('');
const tab = ref(String(route.query.tab || 'routes'));
const packageKey = ref('itsm');
const keyword = ref('');
const channel = ref('all');
const rows = ref<MappingRow[]>([]);
const releaseSetId = ref<null | string>(null);
type RowPreview = Awaited<ReturnType<typeof previewMappingRequest>> & { qualifiedName: string };
const preview = ref<null | RowPreview>(null);
const drifts = ref<MappingDrift[]>([]);
const evidence = ref<Record<string, unknown>[]>([]);
const connections = ref<{ alias: string; purpose: string; scope: string; status: string }[]>([]);
const packageRows = ref<MappingRow[]>([]);
const loading = ref(false);
let refreshSeq = 0;
let previewSeq = 0;
let mappingReady = false;
const ownedRows = computed(() => rows.value.filter((item) => !item.imported));
const importedRows = computed(() => rows.value.filter((item) => item.imported));
const packageSummaries = computed(() => {
  const groups = new Map<string, { count: number; draftChannel: string; label: string; packageKey: string }>();
  for (const item of packageRows.value.filter((row) => !row.imported)) {
    const current = groups.get(item.packageKey) || {
      count: 0,
      draftChannel: item.domainChannel,
      label: item.packageKey === 'core' ? '主数据' : item.packageKey === 'itsm' ? '运维域' : item.packageKey,
      packageKey: item.packageKey,
    };
    groups.set(item.packageKey, { ...current, count: current.count + 1 });
  }
  return [...groups.values()];
});
const domainRows = computed(() => packageRows.value.filter((item) => !item.imported && item.packageKey === packageKey.value));
const channelCounts = computed(() => ({
  api: domainRows.value.filter((item) => item.routeCategory === 'api').length,
  sql: domainRows.value.filter((item) => item.routeCategory === 'sql').length,
  none: domainRows.value.filter((item) => item.routeCategory === 'none').length,
}));
const domainDefault = computed(() => domainRows.value[0]?.domainChannel || 'api');

function invalidatePreview() {
  previewSeq += 1;
  preview.value = null;
  previewError.value = '';
}

async function refresh() {
  const seq = ++refreshSeq;
  invalidatePreview();
  rows.value = [];
  drifts.value = [];
  error.value = '';
  loading.value = true;
  try {
    const [payload, inventory, driftPayload, evidencePayload, connectionPayload] = await Promise.all([
      loadMappings({
        packageKey: packageKey.value,
        q: keyword.value,
        route: channel.value === 'all' ? undefined : channel.value,
      }),
      loadMappings({}),
      loadMappingDrifts(packageKey.value),
      loadEvidence(),
      loadMappingConnections(),
    ]);
    if (seq !== refreshSeq) return;
    rows.value = payload.items;
    packageRows.value = inventory.items;
    releaseSetId.value = payload.releaseSetId;
    drifts.value = driftPayload.items || [];
    evidence.value = evidencePayload.items || [];
    connections.value = connectionPayload.items || [];
  } catch (caught) {
    if (seq !== refreshSeq) return;
    error.value = caught instanceof ApiError ? caught.message : '读取映射工作台失败';
  } finally {
    if (seq === refreshSeq) loading.value = false;
  }
}

async function previewRow(row: MappingRow) {
  if (loading.value || row.packageKey !== packageKey.value || tab.value !== 'routes') return;
  invalidatePreview();
  const seq = previewSeq;
  try {
    const result = await previewMappingRequest({
      typeId: row.typeId,
      scope: 'draft',
      mode: 'exact',
      draftId: row.draftId,
      etag: row.etag,
    });
    if (seq === previewSeq) preview.value = { ...result, qualifiedName: row.qualifiedName };
  } catch (caught) {
    if (seq === previewSeq) previewError.value = caught instanceof ApiError ? caught.message : '预览请求失败';
  }
}

function openSource(row: MappingRow) {
  void router.push({
    path: '/studio/model',
    query: { packageKey: row.packageKey, elementId: row.typeId, tab: 'source' },
  });
}

onMounted(async () => {
  await refresh();
  mappingReady = true;
});
onActivated(() => {
  if (mappingReady) void refresh();
});
onDeactivated(invalidatePreview);
watch(tab, invalidatePreview);
watch([packageKey, channel], refresh);
watch(
  () => route.query.tab,
  (value) => {
    if (value === 'routes' || value === 'drifts' || value === 'evidence' || value === 'connections') {
      tab.value = String(value);
    }
  },
);
</script>

<template>
  <Page title="数据映射与路由">
    <Alert
      class="mb-4"
      message="本页只读观察草稿与上线路由。维护请回到对象「数据来源」或包详情，不在总表改路由，也不展示连接地址或凭据。"
      show-icon
      type="info"
    />
    <Alert v-if="error || previewError" class="mb-4" :message="error || previewError" show-icon type="error" />
    <p v-if="loading && !releaseSetId" class="portal-empty mb-4" role="status">正在读取映射工作台…</p>
    <p v-else class="mb-4">
      当前上线集合 {{ releaseSetId || '尚未激活' }} · 对象 {{ domainRows.length }}
      · API {{ channelCounts.api }} · SQL {{ channelCounts.sql }} · 未配置 {{ channelCounts.none }}
    </p>
    <Space class="mb-3" wrap>
      <Button :type="channel === 'all' ? 'primary' : 'default'" @click="channel = 'all'">全部渠道</Button>
      <Button :type="channel === 'api' ? 'primary' : 'default'" @click="channel = 'api'">业务 API</Button>
      <Button :type="channel === 'sql' ? 'primary' : 'default'" @click="channel = 'sql'">中台 SQL</Button>
      <Button :type="channel === 'none' ? 'primary' : 'default'" @click="channel = 'none'">未配置</Button>
    </Space>
    <Tabs v-model:active-key="tab">
      <Tabs.TabPane key="routes" tab="对象路由" />
      <Tabs.TabPane key="drifts" :tab="`源端变更 (${drifts.length})`" />
      <Tabs.TabPane key="evidence" tab="调用记录" />
      <Tabs.TabPane key="connections" tab="连接登记" />
    </Tabs>
    <p v-if="loading" class="portal-empty" role="status">正在读取映射工作台…</p>
    <div v-if="tab === 'routes'" class="grid gap-4 md:grid-cols-[220px_1fr]">
      <Card title="包默认路由">
        <p v-if="!packageSummaries.length" class="portal-empty">还没有可观察的包路由。</p>
        <button
          v-for="item in packageSummaries"
          :key="item.packageKey"
          class="portal-choice"
          :class="{ 'is-active': item.packageKey === packageKey }"
          type="button"
          :aria-current="item.packageKey === packageKey ? 'true' : undefined"
          @click="packageKey = item.packageKey"
        >
          {{ item.label }} · {{ item.packageKey }} · {{ item.count }} · {{ item.draftChannel === 'sql' ? 'SQL' : 'API' }}
        </button>
      </Card>
    <Card>
      <Space class="mb-4">
        <Select
          v-model:value="packageKey"
          style="width: 160px"
          :options="[
            { label: '运维域', value: 'itsm' },
            { label: '主数据', value: 'core' },
          ]"
        />
        <Select
          v-model:value="channel"
          style="width: 160px"
          :options="[
            { label: '全部渠道', value: 'all' },
            { label: '业务 API', value: 'api' },
            { label: '中台 SQL', value: 'sql' },
            { label: '未配置', value: 'none' },
          ]"
        />
        <Input v-model:value="keyword" placeholder="搜索对象或表名" @press-enter="refresh" />
        <Button :loading="loading" @click="refresh">搜索</Button>
        <Button @click="router.push({ path: '/studio/model', query: { packageKey } })">包详情</Button>
      </Space>
      <p class="mb-3 text-slate-500">域默认路由 {{ domainDefault }}。维护请回包详情或对象数据来源。</p>
      <p v-if="!loading && !error && !ownedRows.length" class="portal-empty">当前筛选没有匹配对象。</p>
      <Table
        :columns="[
          { title: '对象', dataIndex: 'label' },
          { title: '包', dataIndex: 'packageKey' },
          { title: '引用表', key: 'tables' },
          { title: '绑定', key: 'bound' },
          { title: '草稿路由', dataIndex: 'draftChannel' },
          { title: '继承', dataIndex: 'inheritance' },
          { title: '上线路由', dataIndex: 'liveChannel' },
          { title: '状态', key: 'status' },
          { title: '操作', key: 'actions' },
        ]"
        :data-source="ownedRows"
        :pagination="false"
        row-key="typeId"
        size="small"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'tables'">{{ (record.tables || []).join('、') || '未引用' }}</template>
          <template v-else-if="column.key === 'bound'">{{ record.boundCount }} / {{ record.propertyCount }}</template>
          <template v-else-if="column.dataIndex === 'draftChannel'">
            {{ record.routeCategory === 'none' ? '未配置' : record.draftChannel }}
          </template>
          <template v-else-if="column.key === 'status'">
            {{ record.pendingPublish ? '待发布后生效' : '与上线一致' }}
          </template>
          <template v-else-if="column.key === 'actions'">
            <Button type="link" :disabled="loading" @click="previewRow(record as MappingRow)">预览请求</Button>
            <Button type="link" @click="openSource(record as MappingRow)">
              {{ record.imported ? '查看主源' : '查看绑定' }}
            </Button>
          </template>
        </template>
      </Table>
      <Alert
        v-if="preview"
        class="mt-4"
        :message="`${preview.qualifiedName} · ${preview.summary}`"
        :description="preview.statementTemplate || preview.reason || (preview.channel === 'api' ? '业务 API 精确读，不生成 SQL。' : undefined)"
        show-icon
        type="info"
      />
      <div v-if="importedRows.length" class="mt-4">
        <h4>引自上游包的对象</h4>
        <p v-for="item in importedRows" :key="item.typeId" class="mb-2">
          {{ item.label }} · {{ item.qualifiedName }} · 只读
          <Button type="link" @click="openSource(item)">查看主源</Button>
        </p>
      </div>
    </Card>
    </div>
    <Card v-else-if="tab === 'drifts'">
      <p v-if="!loading && !error && !drifts.length" class="text-slate-500">当前没有源端变更。采集失败不会被写成全量删列。</p>
      <div v-for="(item, index) in drifts" :key="index" class="mb-3">
        <p>{{ item.kind }}<template v-if="item.objectLocalName"> · {{ item.objectLocalName }}</template><template v-if="item.propertyName || item.columnName"> · {{ item.propertyName || item.columnName }}</template></p>
        <DriftColumnDetails :item="item" />
        <p>草稿路由 {{ item.draftChannel || 'api' }} · 上线路由 {{ item.liveChannel || 'unpublished' }}</p>
        <p>发布阻断 {{ item.blockPublish ? '是' : '否' }} · 查询阻断 {{ item.blockSqlRead ? '是' : '否' }}</p>
        <Button
          v-if="item.objectTypeId"
          type="link"
          @click="router.push({ path: '/studio/model', query: { packageKey: packageKey, elementId: String(item.objectTypeId), tab: 'source' } })"
        >
          去修复绑定
        </Button>
      </div>
    </Card>
    <Card v-else-if="tab === 'evidence'">
      <p v-if="!evidence.length" class="portal-empty">还没有调用记录。点一行可到操作审计定位追踪号。</p>
      <p v-else class="mb-3 text-slate-500">点一行打开对应只读证据。</p>
      <Table
        :columns="[
          { title: '时间', dataIndex: 'createdAt' },
          { title: '对象', dataIndex: 'objectId' },
          { title: '渠道', dataIndex: 'channel' },
          { title: '能力', dataIndex: 'capability' },
          { title: '结果', dataIndex: 'outcome' },
          { title: '操作者', dataIndex: 'actorId' },
          { title: '追踪号', dataIndex: 'traceId' },
        ]"
        :data-source="evidence"
        :pagination="false"
        row-key="id"
        size="small"
        :custom-row="(record: { traceId?: string }) => ({
          onClick: () => record.traceId && router.push({ path: '/gov/audit', query: { tab: 'evidence', traceId: record.traceId } }),
        })"
      />
    </Card>
    <Card v-else>
      <p v-if="!connections.length" class="portal-empty">还没有连接登记。本页不展示连接地址或凭据。</p>
      <Table
        :columns="[
          { title: '别名', dataIndex: 'alias' },
          { title: '用途', dataIndex: 'purpose' },
          { title: '范围', dataIndex: 'scope' },
          { title: '状态', dataIndex: 'status' },
        ]"
        :data-source="connections"
        :pagination="false"
        row-key="alias"
        size="small"
      />
    </Card>
  </Page>
</template>
