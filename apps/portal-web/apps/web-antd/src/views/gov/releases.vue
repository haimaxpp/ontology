<script lang="ts" setup>
import { onMounted, ref } from 'vue';

import { Page } from '@vben/common-ui';

import { Alert, Button, Card, Space, Table } from 'ant-design-vue';

import { api, ApiError } from '#/api/request';

type Member = { draftId: string; etag: number; packageKey: string };
type Validation = {
  blockPublish: boolean;
  items: { key: string; message: string; status: string }[];
  validationId: string;
};
type ReleaseSet = { createdAt: string; releaseSetId: string; releaseTag: string };

const error = ref('');
const members = ref<Member[]>([]);
const validation = ref<null | Validation>(null);
const sets = ref<ReleaseSet[]>([]);
const currentId = ref<null | string>(null);
const pointerVersion = ref(0);
const releaseTag = ref('0.1.0');

async function loadMembers() {
  const next: Member[] = [];
  for (const packageKey of ['core', 'itsm']) {
    const { payload } = await api<{ draftId: string; etag: number }>(
      `/api/v1/packages/${packageKey}/working-copy`,
    );
    next.push({ packageKey, draftId: payload.draftId, etag: payload.etag });
  }
  members.value = next;
}

async function refresh() {
  error.value = '';
  try {
    await loadMembers();
    const listed = await api<{ items: ReleaseSet[] }>('/api/v1/release-sets');
    sets.value = listed.payload.items || [];
    const current = await api<{ pointerVersion: number; releaseSetId: null | string }>(
      '/api/v1/runtime/current-release',
    );
    currentId.value = current.payload.releaseSetId;
    pointerVersion.value = current.payload.pointerVersion;
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '读取版本信息失败';
  }
}

async function validate() {
  error.value = '';
  try {
    await loadMembers();
    const { payload } = await api<Validation>('/api/v1/release-sets/validate', {
      method: 'POST',
      body: JSON.stringify({ releaseTag: releaseTag.value, members: members.value }),
    });
    validation.value = payload;
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '联合校验失败';
  }
}

async function publish() {
  if (!validation.value) return;
  error.value = '';
  try {
    await api('/api/v1/release-sets/publish', {
      method: 'POST',
      body: JSON.stringify({
        releaseTag: releaseTag.value,
        members: members.value,
        validationId: validation.value.validationId,
      }),
    });
    validation.value = null;
    await refresh();
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '发布失败';
  }
}

async function activate(releaseSetId: string) {
  error.value = '';
  try {
    await api('/api/v1/runtime/current-release', {
      method: 'PUT',
      body: JSON.stringify({
        releaseSetId,
        expectedReleaseSetId: currentId.value,
      }),
    });
    await refresh();
  } catch (caught) {
    error.value = caught instanceof ApiError ? caught.message : '激活失败';
  }
}

onMounted(refresh);
</script>

<template>
  <Page title="版本管理">
    <Alert
      v-if="error"
      :message="error"
      class="mb-4"
      show-icon
      type="error"
    />
    <Card class="mb-4" title="当前运行集合">
      <p>指针：{{ currentId || '尚未激活' }} · 代次 {{ pointerVersion }}</p>
      <p>发布不等于激活。首次激活会提交 expectedReleaseSetId=null。</p>
    </Card>
    <Card class="mb-4" title="联合校验">
      <Space class="mb-4">
        <input v-model="releaseTag" />
        <Button type="primary" @click="validate">校验 Core + ITSM</Button>
        <Button :disabled="!validation || validation.blockPublish" @click="publish">发布</Button>
      </Space>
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
    </Card>
    <Card title="已发布集合">
      <Table
        :columns="[
          { title: '标签', dataIndex: 'releaseTag' },
          { title: '集合', dataIndex: 'releaseSetId' },
          { title: '操作', key: 'action' },
        ]"
        :data-source="sets"
        :pagination="false"
        row-key="releaseSetId"
        size="small"
      >
        <template #bodyCell="{ column, record }">
          <Button
            v-if="column.key === 'action'"
            size="small"
            @click="activate(record.releaseSetId)"
          >
            {{ currentId === record.releaseSetId ? '当前运行' : '激活 / 回退' }}
          </Button>
        </template>
      </Table>
    </Card>
  </Page>
</template>
