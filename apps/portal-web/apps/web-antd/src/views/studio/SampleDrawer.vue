<script lang="ts" setup>
import { computed, ref, watch } from 'vue';

import { Alert, Button, Drawer, Input, Space } from 'ant-design-vue';

import { api, ApiError } from '#/api/request';
import { queryExact } from '#/api/modules/query';

const props = defineProps<{
  draftId?: string;
  localName?: string;
  objectTypeId?: string;
  packageKey?: string;
  scenarioKey?: string;
}>();

const open = ref(false);
const error = ref('');
const reason = ref('');
const items = ref<Array<{ fields: Record<string, unknown>; key: string }>>([]);
const hops = ref<Array<{ key: string; message: string; status: string }>>([]);
const keyword = ref('');
const runtimeText = ref('');

const hopByKey = computed(() => Object.fromEntries(hops.value.map((item) => [item.key, item])));

async function loadSamples() {
  if (!props.objectTypeId || !props.draftId) return;
  error.value = '';
  runtimeText.value = '';
  try {
    const { payload } = await api<{
      hops?: Array<{ key: string; message: string; status: string }>;
      items: Array<{ fields: Record<string, unknown>; key: string }>;
      reason?: null | string;
    }>(`/api/v1/object-types/${props.objectTypeId}/samples?draftId=${encodeURIComponent(props.draftId)}`);
    items.value = payload.items || [];
    hops.value = payload.hops || [];
    reason.value = payload.reason || '';
    keyword.value = payload.items[0]?.key || '';
  } catch (caught) {
    items.value = [];
    hops.value = [];
    error.value = caught instanceof Error ? caught.message : '读取样例失败';
  }
}

async function show() {
  open.value = true;
  await loadSamples();
}

async function inspectRuntime() {
  runtimeText.value = '';
  error.value = '';
  if (!keyword.value.trim() || !props.localName || !props.packageKey) return;
  try {
    const current = await api<{ releaseSetId: null | string }>('/api/v1/runtime/current-release');
    if (!current.payload.releaseSetId) {
      runtimeText.value = '当前没有上线集合，运行实例只能在发布上线后核对。';
      return;
    }
    if (!props.scenarioKey) {
      runtimeText.value = '当前包没有已上线场景，不能核对运行实例。';
      return;
    }
    const payload = await queryExact({
      packageKey: props.packageKey,
      scenarioKey: props.scenarioKey,
      releaseSetId: current.payload.releaseSetId,
      type: props.localName,
      id: keyword.value.trim(),
    });
    runtimeText.value = payload.data.found
      ? `运行实例已核对 · ${String(payload.meta.channel || '')} · ${String(payload.meta.traceId || '')}`
      : '运行集合未找到该业务键';
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '核对运行实例失败';
  }
}

watch(
  () => [props.objectTypeId, props.draftId],
  () => {
    if (open.value) void loadSamples();
  },
);
</script>

<template>
  <Button :disabled="!objectTypeId || !draftId" @click="show">查看样例</Button>
  <Drawer v-model:open="open" title="样例查看" width="420">
    <Alert class="mb-3" message="这里只读隔离样例，环境标记为 sample，不能当作现场联调。" show-icon type="info" />
    <Alert v-if="error" class="mb-3" :message="error" show-icon type="error" />
    <p v-if="reason">{{ reason }}</p>
    <p v-if="!items.length && !error" class="text-slate-500">当前对象还没有可展示的隔离样例。</p>
    <div v-for="item in items" :key="item.key" class="mb-3">
      <p>
        <Button :type="keyword === item.key ? 'primary' : 'link'" @click="keyword = item.key">{{ item.key }}</Button>
        · sample
      </p>
      <p v-if="hopByKey[item.key]?.message">{{ hopByKey[item.key]?.message }}</p>
      <dl class="grid grid-cols-[minmax(6rem,auto)_1fr] gap-x-3 gap-y-1">
        <template v-for="[name, value] in Object.entries(item.fields)" :key="name">
          <dt>{{ name }}</dt>
          <dd>{{ value }}</dd>
        </template>
      </dl>
    </div>
    <Space class="mt-3" wrap>
      <Input v-model:value="keyword" placeholder="完整业务键" style="width: 180px" @press-enter="inspectRuntime" />
      <Button @click="inspectRuntime">核对运行实例</Button>
    </Space>
    <p v-if="runtimeText" class="mt-2">{{ runtimeText }}</p>
  </Drawer>
</template>
