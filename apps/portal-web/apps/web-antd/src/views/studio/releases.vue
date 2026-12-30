<script lang="ts" setup>
import { computed, onActivated, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Input, Modal, Space, Table } from 'ant-design-vue';

import { api, ApiError } from '#/api/request';

import '../portal-page.css';

type Member = { draftId: string; etag: number; packageKey: string };
type Validation = {
  blockPublish: boolean;
  items: { key: string; message: string; status: string }[];
  validationId: string;
};
type ReleaseSet = { createdAt: string; releaseSetId: string; releaseTag: string; previouslyActive?: boolean };
type DiffItem = {
  change?: string;
  elementId?: string;
  fields?: Array<{ after: unknown; before: unknown; label: string; path: string }>;
  kind?: string;
  label?: string;
  localName?: string;
  operation?: string;
  ownerTypeId?: string;
  packageKey?: string;
};
type MemberDiff = {
  activeItems?: DiffItem[];
  baseReleaseSetId?: null | string;
  items: DiffItem[];
  packageKey: string;
};
interface RestorePreview {
  changeSetId: null | string;
  conflicts: Array<{ elementId: string; message: string }>;
  diff: DiffItem[];
  members: Member[];
  sourceReleaseSetId: string;
}
interface RestoreReceipt {
  changeSetId: string;
  members: Member[];
  releaseSetId: string;
}

const error = ref('');
const notice = ref('');
const members = ref<Member[]>([]);
const validation = ref<null | Validation>(null);
const sets = ref<ReleaseSet[]>([]);
const currentId = ref<null | string>(null);
const pointerVersion = ref(0);
const releaseTag = ref('0.1.0');
const diffItems = ref<DiffItem[]>([]);
const activeItems = ref<DiffItem[]>([]);
const reviewActiveId = ref<null | string>(null);
const baseline = ref<'active' | 'derived'>('derived');
const historyReview = ref<{ items: DiffItem[]; releaseSetId: string; releaseTag: string } | null>(null);
const historyMembers = ref<MemberDiff[]>([]);
const derivedSets = ref<Record<string, string>>({});
const operationFilter = ref('');
let reviewRequest = 0;
const shownDiff = computed(() => historyReview.value?.items ?? (baseline.value === 'active' ? activeItems.value : diffItems.value));
const filteredDiff = computed(() =>
  shownDiff.value.filter((item) => !operationFilter.value || item.operation === operationFilter.value),
);
const groupedDiff = computed(() =>
  ['core', 'itsm']
    .map((key) => ({ key, rows: filteredDiff.value.filter((item) => item.packageKey === key) }))
    .filter((group) => group.rows.length),
);
const operationLabel = (operation?: string) =>
  operation === 'added' ? '新增' : operation === 'removed' ? '删除' : operation === 'modified' ? '修改' : operation || '';
const restorePreview = ref<null | RestorePreview>(null);
const lastRestore = ref<null | RestoreReceipt>(null);
const restoreBusy = ref(false);
const publishBusy = ref(false);
const loading = ref(true);
const validating = ref(false);
const activatingId = ref('');
const operationBusy = computed(() => loading.value || validating.value || publishBusy.value || restoreBusy.value || !!activatingId.value);
const canPublish = computed(() => Boolean(validation.value && !validation.value.blockPublish && diffItems.value.length && !operationBusy.value));
type ReleaseConfirmation = {
  currentId: null | string;
  currentTag: string;
  targetTag: string;
} & (
  | { kind: 'activate'; releaseSetId: string }
  | { kind: 'publish'; activateAfter: boolean; members: Member[]; diffCount: number; validationId: string }
);
const confirmation = ref<null | ReleaseConfirmation>(null);
const router = useRouter();
const isolated = ref<string[]>([]);

const pendingSets = computed(() =>
  sets.value.filter((item) => item.releaseSetId !== currentId.value && !item.previouslyActive),
);
const currentTag = computed(() => sets.value.find((item) => item.releaseSetId === currentId.value)?.releaseTag);
watch(releaseTag, () => { validation.value = null; });

function releaseStatus(item: ReleaseSet): string {
  if (item.releaseSetId === currentId.value) return '当前上线';
  return item.previouslyActive ? '历史版本' : '已发布 · 待上线';
}

async function loadMembers() {
  const next: Member[] = [];
  for (const packageKey of ['core', 'itsm']) {
    const { payload } = await api<{ draftId: string; etag: number }>(
      `/api/v1/packages/${packageKey}/working-copy`,
    );
    next.push({ packageKey, draftId: payload.draftId, etag: payload.etag });
  }
  if (JSON.stringify(next) !== JSON.stringify(members.value)) validation.value = null;
  members.value = next;
  return next;
}

async function refresh() {
  loading.value = true;
  confirmation.value = null;
  try {
    await loadMembers();
    const listed = await api<{ items: ReleaseSet[] }>('/api/v1/release-sets');
    sets.value = listed.payload.items || [];
    const current = await api<{ pointerVersion: number; releaseSetId: null | string }>(
      '/api/v1/runtime/current-release',
    );
    currentId.value = current.payload.releaseSetId;
    pointerVersion.value = current.payload.pointerVersion;
    const spaces = await api<{ items?: Array<{ packageKey: string }> }>('/api/v1/spaces');
    isolated.value = (spaces.payload.items || [])
      .map((item) => item.packageKey)
      .filter((key) => !['core', 'itsm'].includes(key));
    const candidate = await api<{ activeReleaseSetId: null | string; members: MemberDiff[] }>(
      '/api/v1/release-sets/diff',
      { method: 'POST', body: JSON.stringify({ members: members.value }) },
    );
    reviewActiveId.value = candidate.payload.activeReleaseSetId;
    derivedSets.value = Object.fromEntries(
      candidate.payload.members
        .filter((item) => item.baseReleaseSetId)
        .map((item) => [item.packageKey, String(item.baseReleaseSetId)]),
    );
    diffItems.value = flattenDiff(candidate.payload.members, 'items');
    activeItems.value = flattenDiff(candidate.payload.members, 'activeItems');
  } catch (caught) {
    if (!error.value) error.value = caught instanceof ApiError ? caught.message : '读取版本信息失败';
  } finally {
    loading.value = false;
  }
}

function flattenDiff(rows: MemberDiff[], field: 'activeItems' | 'items'): DiffItem[] {
  return rows.flatMap((item) => (item[field] || []).map((entry) => ({ ...entry, packageKey: item.packageKey })));
}

async function inspectHistory(item: ReleaseSet) {
  const request = ++reviewRequest;
  error.value = '';
  try {
    const { payload } = await api<{ members: MemberDiff[] }>(`/api/v1/release-sets/${item.releaseSetId}/diff`);
    if (request !== reviewRequest) return;
    historyMembers.value = payload.members;
    historyReview.value = {
      items: flattenDiff(payload.members, 'items'),
      releaseSetId: item.releaseSetId,
      releaseTag: item.releaseTag,
    };
    operationFilter.value = '';
  } catch (caught) {
    if (request === reviewRequest) error.value = caught instanceof Error ? caught.message : '读取历史差异失败';
  }
}

function reviewDraft(next: 'active' | 'derived') {
  reviewRequest += 1;
  historyReview.value = null;
  historyMembers.value = [];
  baseline.value = next;
}

function locateDiff(item: DiffItem) {
  const deleted = item.operation === 'removed';
  const packageKey = item.packageKey || 'itsm';
  const query: Record<string, string> = {
    elementId: item.kind === 'property' ? item.ownerTypeId || item.elementId || '' : item.elementId || '',
    kind: item.kind === 'link_type' ? 'link' : 'object',
    packageKey,
  };
  if (item.kind === 'property' && item.elementId) {
    query.propertyId = item.elementId;
    query.tab = 'properties';
  }
  if (historyReview.value) {
    query.mode = 'release';
    query.releaseSetId = deleted
      ? historyMembers.value.find((member) => member.packageKey === packageKey)?.baseReleaseSetId || historyReview.value.releaseSetId
      : historyReview.value.releaseSetId;
  } else if (deleted) {
    const setId = baseline.value === 'active' ? reviewActiveId.value : derivedSets.value[packageKey];
    if (setId) {
      query.mode = 'release';
      query.releaseSetId = setId;
    }
  }
  void router.push({ path: '/studio/model', query });
}

async function validate() {
  if (operationBusy.value || confirmation.value) return;
  validating.value = true;
  validation.value = null;
  error.value = '';
  notice.value = '';
  const tag = releaseTag.value;
  try {
    const checkedMembers = await loadMembers();
    const { payload } = await api<Validation>('/api/v1/release-sets/validate', {
      method: 'POST',
      body: JSON.stringify({ releaseTag: tag, members: checkedMembers }),
    });
    if (releaseTag.value === tag && JSON.stringify(checkedMembers) === JSON.stringify(members.value)) {
      validation.value = payload;
    }
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '联合校验失败';
  } finally {
    validating.value = false;
  }
}

function openPublish(activateAfter: boolean) {
  if (!canPublish.value || !validation.value) return;
  confirmation.value = {
    kind: 'publish', activateAfter, targetTag: releaseTag.value, currentId: currentId.value,
    currentTag: currentTag.value || '尚未激活', validationId: validation.value.validationId,
    members: members.value.map((item) => ({ ...item })), diffCount: diffItems.value.length,
  };
}

function openActivation(target: ReleaseSet) {
  if (operationBusy.value || currentId.value === target.releaseSetId) return;
  confirmation.value = {
    kind: 'activate', releaseSetId: target.releaseSetId, targetTag: target.releaseTag,
    currentId: currentId.value, currentTag: currentTag.value || '尚未激活',
  };
}

async function confirmRelease() {
  const operation = confirmation.value;
  if (!operation || operationBusy.value) return;
  confirmation.value = null;
  if (operation.kind === 'activate') {
    await activate(operation);
  } else if (canPublish.value && operation.validationId === validation.value?.validationId) {
    await publish(operation);
  }
}

async function switchRelease(releaseSetId: string, expectedReleaseSetId: null | string) {
  await api('/api/v1/runtime/current-release', {
    method: 'PUT', body: JSON.stringify({ releaseSetId, expectedReleaseSetId }),
  });
}

async function publish(operation: Extract<ReleaseConfirmation, { kind: 'publish' }>) {
  publishBusy.value = true;
  error.value = '';
  notice.value = '';
  try {
    const published = await api<{ releaseSetId: string }>('/api/v1/release-sets/publish', {
      method: 'POST',
      body: JSON.stringify({
        releaseTag: operation.targetTag,
        members: operation.members,
        validationId: operation.validationId,
      }),
    });
    if (operation.activateAfter) {
      try {
        await switchRelease(published.payload.releaseSetId, operation.currentId);
        notice.value = '已发布并上线';
      } catch (caught) {
        notice.value = '已发布，待上线';
        error.value = caught instanceof ApiError ? caught.message : '上线失败，请核对当前运行集合';
      }
    } else {
      notice.value = '已发布，暂不上线';
    }
    validation.value = null;
    await refresh();
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '发布失败';
  } finally {
    publishBusy.value = false;
  }
}

async function activate(operation: Extract<ReleaseConfirmation, { kind: 'activate' }>) {
  activatingId.value = operation.releaseSetId;
  error.value = '';
  notice.value = '';
  try {
    await switchRelease(operation.releaseSetId, operation.currentId);
    notice.value = operation.currentId ? '已切换运行集合' : '已激活运行集合';
    await refresh();
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '激活失败';
    await refresh();
  } finally {
    activatingId.value = '';
  }
}

async function previewRestore(releaseSetId: string) {
  if (restoreBusy.value) return;
  restoreBusy.value = true;
  restorePreview.value = null;
  error.value = '';
  notice.value = '';
  try {
    await loadMembers();
    const { payload } = await api<RestorePreview>(
      `/api/v1/release-sets/${releaseSetId}/restore-preview`,
      { method: 'POST', body: JSON.stringify({ members: members.value }) },
    );
    restorePreview.value = payload;
    if (!payload.changeSetId && !payload.conflicts.length) notice.value = '当前草稿与该历史版本没有净差异';
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '恢复预览失败';
  } finally {
    restoreBusy.value = false;
  }
}

async function confirmRestore() {
  const preview = restorePreview.value;
  if (restoreBusy.value || !preview?.changeSetId) return;
  restoreBusy.value = true;
  error.value = '';
  try {
    const { payload } = await api<RestoreReceipt>(`/api/v1/release-sets/${preview.sourceReleaseSetId}/restore-confirm`, {
      method: 'POST',
      body: JSON.stringify({ changeSetId: preview.changeSetId, members: preview.members }),
    });
    notice.value = '已恢复到草稿，运行集合未改变';
    restorePreview.value = null;
    lastRestore.value = payload;
    validation.value = null;
    await refresh();
  } catch (caught) {
    restorePreview.value = null;
    error.value = caught instanceof ApiError ? caught.message : '恢复确认失败';
  } finally {
    restoreBusy.value = false;
  }
}

async function undoRestore() {
  const receipt = lastRestore.value;
  if (!receipt || restoreBusy.value) return;
  restoreBusy.value = true;
  error.value = '';
  notice.value = '';
  try {
    await api(`/api/v1/release-sets/${receipt.releaseSetId}/restore-undo`, {
      method: 'POST',
      body: JSON.stringify({ changeSetId: receipt.changeSetId, members: receipt.members }),
    });
    lastRestore.value = null;
    restorePreview.value = null;
    validation.value = null;
    notice.value = '已撤销恢复，运行集合未改变';
    await refresh();
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '撤销恢复失败';
  } finally {
    restoreBusy.value = false;
  }
}

let releasesReady = false;
onMounted(async () => {
  await refresh();
  releasesReady = true;
});
onActivated(() => {
  if (releasesReady) void refresh();
});
</script>

<template>
  <Page title="版本管理">
    <Alert v-if="error" :message="error" class="mb-4" show-icon type="error" />
    <Alert v-if="notice" :message="notice" class="mb-4" show-icon type="success" />
    <p v-if="loading" class="portal-empty" role="status">正在读取版本信息…</p>
    <div class="grid gap-4 md:grid-cols-2">
      <Card title="当前草稿 / 历史">
        <p>草稿成员：{{ members.map((item) => `${item.packageKey}@${item.etag}`).join(' · ') || '尚未读取' }}</p>
        <p>当前上线：{{ currentTag || '尚未激活' }} · 代次 {{ pointerVersion }}</p>
        <p v-if="!loading && !sets.length" class="portal-empty">还没有已发布集合。先校验并发布当前草稿。</p>
        <Table
          class="mt-4"
          :columns="[
            { title: '标签', dataIndex: 'releaseTag' },
            { title: '状态', key: 'status' },
            { title: '集合', dataIndex: 'releaseSetId' },
            { title: '操作', key: 'action' },
          ]"
          :data-source="sets"
          :pagination="false"
          row-key="releaseSetId"
          size="small"
          :custom-row="(record: ReleaseSet) => ({
            class: record.releaseSetId === historyReview?.releaseSetId || record.releaseSetId === currentId
              ? 'is-selected-row'
              : '',
            onClick: () => inspectHistory(record),
          })"
        >
          <template #bodyCell="{ column, record }">
            <span v-if="column.key === 'status'">{{ releaseStatus(record as ReleaseSet) }}</span>
            <Space v-else-if="column.key === 'action'" wrap>
              <Button
                v-if="currentId !== record.releaseSetId"
                size="small"
                :disabled="operationBusy"
                :loading="activatingId === record.releaseSetId"
                @click.stop="openActivation(record as ReleaseSet)"
              >
                {{ record.previouslyActive ? '切回此版本' : '上线此版本' }}
              </Button>
              <Button size="small" @click.stop="inspectHistory(record as ReleaseSet)">查看历史差异</Button>
              <Button size="small" :disabled="restoreBusy" @click.stop="previewRestore(record.releaseSetId)">恢复预览</Button>
              <Button
                size="small"
                @click.stop="router.push({ path: '/studio/model', query: { mode: 'release', packageKey: 'itsm', releaseSetId: record.releaseSetId } })"
              >
                查看只读模型
              </Button>
              <Button
                size="small"
                @click.stop="router.push({ path: '/gov/audit', query: { tab: 'governance', releaseSetId: record.releaseSetId } })"
              >
                按集合查审计
              </Button>
            </Space>
          </template>
        </Table>
      </Card>
      <Card title="分项检查与差异">
        <Space class="mb-4" wrap>
          <Input v-model:value="releaseTag" placeholder="发布标签" style="width: 140px" />
          <Button type="primary" :loading="validating" :disabled="operationBusy" @click="validate">校验 Core + ITSM</Button>
          <Button :disabled="!canPublish" :loading="publishBusy" @click="openPublish(true)">
            发布并上线
          </Button>
          <Button :disabled="!canPublish" :loading="publishBusy" @click="openPublish(false)">
            只发布，暂不上线
          </Button>
        </Space>
        <p v-if="!validation" class="portal-empty">先校验当前草稿，通过后才能发布。</p>
        <Table
          v-if="validation"
          :columns="[
            { title: '检查项', dataIndex: 'key' },
            { title: '状态', dataIndex: 'status' },
            { title: '说明', dataIndex: 'message' },
          ]"
          :data-source="validation.items"
          :pagination="false"
          row-key="key"
          size="small"
        />
        <Space class="mt-4" wrap>
          <Button :type="!historyReview && baseline === 'derived' ? 'primary' : 'default'" @click="reviewDraft('derived')">
            相对实际派生基线 · {{ diffItems.length }} 项待发布
          </Button>
          <Button :type="!historyReview && baseline === 'active' ? 'primary' : 'default'" :disabled="!reviewActiveId" @click="reviewDraft('active')">
            {{ reviewActiveId ? `相对当前上线 · ${activeItems.length} 项未生效` : '尚无上线基线' }}
          </Button>
        </Space>
        <Space class="mt-4" wrap>
          <Button :type="operationFilter === '' ? 'primary' : 'default'" @click="operationFilter = ''">全部</Button>
          <Button :type="operationFilter === 'added' ? 'primary' : 'default'" @click="operationFilter = 'added'">新增</Button>
          <Button :type="operationFilter === 'modified' ? 'primary' : 'default'" @click="operationFilter = 'modified'">修改</Button>
          <Button :type="operationFilter === 'removed' ? 'primary' : 'default'" @click="operationFilter = 'removed'">删除</Button>
        </Space>
        <p v-if="historyReview" class="mt-2">历史版本 {{ historyReview.releaseTag }} · {{ shownDiff.length }} 项发布变更</p>
        <p v-else-if="baseline === 'derived' && diffItems.length === 0" class="mt-2">当前没有待发布变更。</p>
        <p v-else-if="shownDiff.length && !filteredDiff.length" class="mt-2">筛选后没有匹配的变更。</p>
        <div v-for="group in groupedDiff" :key="group.key" class="mt-3">
          <h4>{{ group.key === 'core' ? '主数据' : '运维域' }}</h4>
          <Table
            class="mt-2"
            :columns="[
              { title: '变更', key: 'operation' },
              { title: '定义', dataIndex: 'label' },
              { title: '类型', dataIndex: 'kind' },
              { title: '字段变更', key: 'fields' },
              { title: '定位', key: 'locate' },
            ]"
            :data-source="group.rows"
            :pagination="false"
            row-key="elementId"
            size="small"
          >
            <template #bodyCell="{ column, record }">
              <span v-if="column.key === 'operation'">{{ operationLabel(record.operation) }}</span>
              <ul v-else-if="column.key === 'fields' && record.fields?.length">
                <li v-for="field in record.fields" :key="field.path">
                  {{ field.label }}：{{ field.before ?? '—' }} → {{ field.after ?? '—' }}
                </li>
              </ul>
              <Button v-else-if="column.key === 'locate'" type="link" @click="locateDiff(record as DiffItem)">
                定位定义
              </Button>
            </template>
          </Table>
        </div>
        <p>待上线集合：{{ pendingSets.length }}</p>
        <p v-if="isolated.length">隔离域草稿不进入联合发布：{{ isolated.join('、') }}</p>
        <p v-else>当前没有隔离域草稿。</p>
        <div v-if="restorePreview" class="mt-4">
          <p>来源 {{ restorePreview.sourceReleaseSetId }} · 恢复差异 {{ restorePreview.diff.length }} 项。确认只改草稿，不切换运行集合。</p>
          <Alert v-for="issue in restorePreview.conflicts" :key="issue.elementId" :message="issue.message" show-icon type="warning" />
          <p v-for="(item, index) in restorePreview.diff" :key="index">
            {{ item.packageKey }} · {{ item.change }} · {{ item.localName || item.elementId }}
          </p>
          <Button
            type="primary"
            :disabled="!restorePreview.changeSetId || restoreBusy"
            @click="confirmRestore"
          >
            确认恢复到草稿
          </Button>
          <Button class="ml-2" :disabled="restoreBusy" @click="restorePreview = null">取消恢复预览</Button>
        </div>
        <Button v-if="lastRestore" class="mt-4" :disabled="restoreBusy" @click="undoRestore">撤销最近一次恢复</Button>
      </Card>
    </div>
    <Modal
      :open="Boolean(confirmation)"
      :title="confirmation?.kind === 'activate' ? '确认切换运行集合' : '确认发布联合版本'"
      @cancel="confirmation = null"
    >
      <template v-if="confirmation">
        <p>联合成员：Core + ITSM</p>
        <p>当前上线：{{ confirmation.currentTag }}</p>
        <p>目标版本：{{ confirmation.targetTag }}</p>
        <template v-if="confirmation.kind === 'publish'">
          <p>草稿：{{ confirmation.members.map((item) => `${item.packageKey}@${item.etag}`).join(' · ') }} · {{ confirmation.diffCount }} 项待发布</p>
          <p>{{ confirmation.activateAfter ? '先冻结只读版本，再整组上线；上线失败可稍后重试。' : '只冻结只读版本，不改变当前运行集合。' }}</p>
        </template>
        <p v-else>仅切换上线版本，不覆盖草稿，不撤销业务操作。</p>
      </template>
      <template #footer>
        <Button @click="confirmation = null">取消</Button>
        <Button type="primary" :disabled="operationBusy" @click="confirmRelease">
          {{ confirmation?.kind === 'activate' ? '确认切换' : '确认发布' }}
        </Button>
      </template>
    </Modal>
  </Page>
</template>
