<script lang="ts" setup>
import { onActivated, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card } from 'ant-design-vue';

import { api, ApiError } from '#/api/request';
import { useStudioStore } from '#/store';

import '../portal-page.css';

type Summary = {
  blockingDrifts?: number;
  checkStatus?: string;
  draftCount: number;
  draftDiffCount?: number;
  driftCount?: number;
  failedChecks?: number;
  linkCount?: number;
  objectCount?: number;
  pendingCandidates: number;
  pointerVersion: number;
  releaseHref?: string;
  releaseSetId: null | string;
  releaseTag: null | string;
  todos: { href: string; id: string; title: string }[];
};

const CHECK_ONLY_TAG = '0.0.0';
const validation = ref<null | { blockPublish: boolean; items: { key: string; message: string; status: string }[] }>(null);
const checking = ref(false);

const studio = useStudioStore();
const router = useRouter();
const error = ref('');
const summary = ref<null | Summary>(null);
const loading = ref(true);

async function loadSummary() {
  loading.value = true;
  try {
    await studio.loadSpaces();
    const { payload } = await api<Summary>('/api/v1/workbench/summary');
    summary.value = payload;
  } catch (error_) {
    error.value = error_ instanceof ApiError || error_ instanceof Error ? error_.message : '读取包摘要失败';
  } finally {
    loading.value = false;
  }
}

onMounted(loadSummary);
onActivated(() => {
  if (summary.value) void loadSummary();
});

function open(packageKey: string) {
  studio.packageKey = packageKey;
  void router.push({ path: '/studio/model', query: { packageKey } });
}

async function runChecks() {
  if (checking.value) return;
  checking.value = true;
  error.value = '';
  validation.value = null;
  try {
    const members = await Promise.all(['core', 'itsm'].map(async (packageKey) => {
      const { payload } = await api<{ draftId: string; etag: number }>(`/api/v1/packages/${packageKey}/working-copy`);
      return { packageKey, draftId: payload.draftId, etag: payload.etag };
    }));
    const { payload } = await api<{ blockPublish: boolean; items: { key: string; message: string; status: string }[] }>(
      '/api/v1/release-sets/validate',
      { method: 'POST', body: JSON.stringify({ releaseTag: CHECK_ONLY_TAG, members }) },
    );
    validation.value = payload;
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '执行分项检查失败';
  } finally {
    checking.value = false;
  }
}

function checkLabel() {
  if (validation.value) return validation.value.blockPublish ? '有阻断项' : '样例检查通过';
  if (summary.value?.checkStatus === 'blocked') return '有阻断项';
  if (summary.value?.checkStatus === 'sample_pass') return '样例检查通过';
  return '尚未检查';
}
</script>

<template>
  <Page title="概览">
    <p class="portal-lead">按「建模 → 映射核对 → 联合发布 → 查询/验证 → 审计追溯」推进。草稿差异、待审候选和当前上线集合分开显示。</p>
    <Alert v-if="error" class="mb-4" :message="error" show-icon type="error" />
    <p v-if="loading" class="portal-empty" role="status">正在读取概览…</p>
    <div v-if="summary" class="mb-4 grid gap-4 md:grid-cols-4">
      <Card class="portal-kpi" title="草稿" @click="router.push('/studio/model')">
        <p>对象 {{ summary.objectCount || 0 }} · 关系 {{ summary.linkCount || 0 }} · 草稿包 {{ summary.draftCount }}</p>
        <p>相对当前上线差异 {{ summary.draftDiffCount ?? 0 }}</p>
        <Button type="link" @click.stop="router.push('/studio/model')">打开本体模型</Button>
      </Card>
      <Card class="portal-kpi" title="待审候选" @click="router.push('/studio/ai')">
        <p>{{ summary.pendingCandidates }}</p>
        <Button type="link" @click.stop="router.push('/studio/ai')">打开 AI 任务</Button>
      </Card>
      <Card class="portal-kpi" title="源端变更" @click="router.push({ path: '/data/mapping', query: { tab: 'drifts' } })">
        <p>发现 {{ summary.driftCount || 0 }} · 阻断 {{ summary.blockingDrifts || summary.failedChecks || 0 }}</p>
        <Button type="link" @click.stop="router.push({ path: '/data/mapping', query: { tab: 'drifts' } })">打开源端变更</Button>
      </Card>
      <Card class="portal-kpi" title="当前上线集合" @click="router.push(summary.releaseHref || '/studio/releases')">
        <p>{{ summary.releaseTag || '尚未激活' }}</p>
        <small v-if="summary.releaseSetId">{{ summary.releaseSetId }}</small>
        <Button type="link" @click.stop="router.push(summary.releaseHref || '/studio/releases')">打开版本管理</Button>
      </Card>
    </div>
    <Card v-if="summary" class="mb-4" title="发布检查">
      <p>{{ checkLabel() }}。检查结果不会随草稿自动刷新。</p>
      <Button class="mb-3" :loading="checking" :disabled="checking" @click="runChecks">执行分项检查</Button>
      <p v-if="checking" class="portal-empty" role="status">正在执行分项检查…</p>
      <p v-else-if="validation && !validation.items.length" class="portal-empty">本次检查没有返回分项结果。</p>
      <p v-for="item in validation?.items || []" :key="item.key" class="mb-1">
        <span :class="item.status === 'fail' ? 'text-red-600' : 'text-slate-700'">
          {{ item.key }} · {{ item.status }} · {{ item.message }}
        </span>
        <Button
          v-if="item.status === 'fail'"
          type="link"
          @click="router.push(item.key.includes('bind') || item.message.includes('目录') || item.message.includes('绑定') ? { path: '/data/mapping', query: { tab: 'drifts' } } : '/studio/releases')"
        >
          去处理
        </Button>
      </p>
    </Card>
    <Card v-if="summary" class="mb-4" title="待办">
      <p v-if="!summary.todos.length" class="portal-empty">当前没有待办。</p>
      <p v-for="todo in summary.todos" :key="todo.id" class="mt-2">
        <Button
          type="link"
          @click="router.push(todo.id === 'missing-assignee' ? { path: '/service/query', query: { ticket: 'GZ00000087' } } : todo.href)"
        >
          {{ todo.title }}
        </Button>
      </p>
    </Card>
    <p v-if="!loading && !studio.spaces.length" class="portal-empty">还没有可见的本体包。</p>
    <Card v-for="item in studio.spaces" :key="item.packageKey" class="mb-4" :title="`${item.label} · ${item.packageKey}`">
      <p>空间 {{ item.space }} · 草稿 {{ item.draftId }} · 对象 {{ item.counts.objectTypes }} · 关系 {{ item.counts.linkTypes }}</p>
      <p class="text-slate-500">发布 {{ item.releaseId || '尚未发布' }} · 场景 {{ item.activeScenarios.length }}</p>
      <Button type="primary" @click="open(item.packageKey)">打开本体模型</Button>
      <Button
        v-if="item.releaseId"
        class="ml-2"
        @click="router.push({ path: '/service/verify', query: { packageKey: item.packageKey } })"
      >
        去验证
      </Button>
    </Card>
  </Page>
</template>
