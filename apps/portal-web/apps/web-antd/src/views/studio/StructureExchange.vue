<script lang="ts" setup>
import { ref, watch } from 'vue';

import { Alert, Button, Input, Modal, Select, Space } from 'ant-design-vue';

import { snapshotQuery } from '#/api/modules/snapshot';
import { apiText } from '#/api/request';
import { useStudioStore } from '#/store';

import { MAX_STRUCTURE_BYTES, validateStructureJson } from './structure-json';
const FORMATS = [
  { label: '结构 JSON', value: 'model' },
  { label: 'OWL（只读派生）', value: 'owl' },
  { label: 'SHACL（只读派生）', value: 'shacl' },
];
const SCOPES = [
  { label: '所有可见包', value: 'visible' },
  { label: '当前包', value: 'package' },
];
const TextArea = Input.TextArea;
const studio = useStudioStore();
const importOpen = ref(false);
const exportOpen = ref(false);
const importText = ref('');
const importError = ref('');
const exportError = ref('');
const reading = ref(false);
const previewing = ref(false);
const downloading = ref(false);
const format = ref('model');
const scope = ref('visible');
const editorEpoch = ref(0);
let readVersion = 0;

function openImport(): void {
  studio.cancelPreview();
  importText.value = '';
  importError.value = '';
  importOpen.value = true;
}

function closeImport(): void {
  if (previewing.value) studio.cancelPreview();
  readVersion += 1;
  reading.value = false;
  importOpen.value = false;
}

watch(() => studio.activeDraft, closeImport);

async function readFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  const version = ++readVersion;
  reading.value = false;
  importError.value = '';
  importText.value = '';
  editorEpoch.value += 1;
  try {
    if (!/\.json$/i.test(file.name)) throw new Error('请选择 .json 结构文件');
    if (file.size > MAX_STRUCTURE_BYTES) throw new Error('结构文件最多 512 KiB');
    reading.value = true;
    const text = validateStructureJson(await file.text());
    if (version === readVersion && importOpen.value) importText.value = text;
  } catch (error) {
    if (version === readVersion) {
      importText.value = '';
      importError.value = error instanceof Error ? error.message : '无法读取结构文件';
    }
  } finally {
    if (version === readVersion) reading.value = false;
  }
}

async function previewImport(): Promise<void> {
  const draft = studio.activeDraft;
  if (!draft || previewing.value || reading.value) return;
  importError.value = '';
  previewing.value = true;
  try {
    await studio.requestPreview(`/api/v1/packages/${draft.packageKey}/import`, validateStructureJson(importText.value));
    if (studio.preview?.source === 'import' && studio.activeDraft === draft) importOpen.value = false;
  } catch (error) {
    if (importOpen.value && studio.activeDraft === draft) {
      importError.value = error instanceof Error ? error.message : '预览导入失败';
    }
  } finally {
    previewing.value = false;
  }
}

function saveFile(body: string, filename: string, type: string): void {
  const url = URL.createObjectURL(new Blob([body], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function download(): Promise<void> {
  if (downloading.value || !studio.workingCopy) return;
  const { mode, packageKey, releaseSetId } = studio;
  const requestedFormat = format.value;
  const query = new URLSearchParams(snapshotQuery(mode, releaseSetId));
  query.set('format', requestedFormat);
  const isJson = requestedFormat === 'model';
  const isVisible = isJson && scope.value === 'visible';
  query.set('scope', isVisible ? 'visible' : 'package');
  const path = `/api/v1/packages/${packageKey}/export?${query}`;
  const extension = requestedFormat === 'owl' ? 'owl' : 'ttl';
  const filename = `${isVisible ? 'ontocore' : packageKey}-${releaseSetId || mode}`;
  downloading.value = true;
  exportError.value = '';
  try {
    const body = await apiText(path);
    saveFile(body, `${filename}.${isJson ? 'json' : extension}`, isJson ? 'application/json' : 'text/turtle');
    exportOpen.value = false;
  } catch (error) {
    exportError.value = error instanceof Error ? error.message : '导出失败';
  } finally {
    downloading.value = false;
  }
}
</script>

<template>
  <Button v-if="studio.activeDraft" :disabled="previewing" @click="openImport">导入结构 JSON</Button>
  <Button :disabled="studio.loading || !studio.workingCopy" @click="exportError = ''; exportOpen = true">
    导出结构 JSON
  </Button>
  <Modal :open="importOpen" title="导入结构 · 核对目标包" :footer="null" @cancel="closeImport">
    <p class="mb-3">目标：<strong>{{ studio.activeDraft?.packageKey }}</strong> · 草稿 #{{ studio.activeDraft?.etag }}</p>
    <p class="mb-3">仅向该包新增定义。文件最多 512 KiB，重名或引用无效会整批拒绝。预览不会写入。</p>
    <label class="mb-3 block">
      <span class="mr-2">选择 JSON 文件</span>
      <input :disabled="previewing" type="file" accept=".json,application/json" @change="readFile" />
    </label>
    <TextArea
      :key="editorEpoch"
      v-model:value="importText"
      aria-label="结构 JSON 内容"
      placeholder="或粘贴结构 JSON"
      :disabled="reading || previewing"
      :rows="7"
    />
    <Alert v-if="importError" class="mt-3" :message="importError" type="error" show-icon />
    <Button
      class="mt-3" type="primary" :disabled="!importText.trim() || reading" :loading="previewing"
      @click="previewImport"
    >预览导入</Button>
  </Modal>
  <Modal :open="exportOpen" title="导出本体结构" :footer="null" :closable="!downloading" @cancel="!downloading && (exportOpen = false)">
    <p class="mb-3">{{ studio.mode === 'release' ? '只读发布快照' : '当前工作草稿' }} · {{ studio.packageKey }}</p>
    <p class="mb-3">包含模型结构与能力声明，不包含物理绑定、实例路由或业务实例。</p>
    <Space wrap>
      <Select v-model:value="format" aria-label="导出格式" :options="FORMATS" :disabled="downloading" style="width: 180px" />
      <Select
        v-if="format === 'model'" v-model:value="scope" aria-label="导出范围"
        :options="SCOPES" :disabled="downloading" style="width: 150px"
      />
      <Button type="primary" :loading="downloading" @click="download">下载</Button>
    </Space>
    <Alert v-if="exportError" class="mt-3" :message="exportError" type="error" show-icon />
  </Modal>
</template>
