<script lang="ts" setup>
import { Graph } from '@antv/x6';
import { Page } from '@vben/common-ui';
import { Alert, Button, Card, Input, Select, Space } from 'ant-design-vue';
import { onActivated, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';

import { snapshotQuery } from '#/api/modules/snapshot';
import { api } from '#/api/request';
import { useStudioStore } from '#/store';

import SampleDrawer from './SampleDrawer.vue';
import './studio.css';
import '../portal-page.css';

const studio = useStudioStore();
const route = useRoute();
const router = useRouter();
const host = ref<HTMLElement | null>(null);
const error = ref('');
const linking = ref(false);
const onlySelected = ref(false);
const linkSource = ref<null | string>(null);
const linkForm = ref({ cardinality: 'N:1', label: '', localName: '' });
const selectedCardinality = ref('N:1');
const linkBindingText = ref('仅定义 · 未绑定');
type Citation = { label: string; linkId: string; packageKey: string };
const citations = ref<Citation[]>([]);
let graph: Graph | undefined;
let layoutQueue = Promise.resolve();

const pending = new Map<string, { x: number; y: number }>();

function placed(node: { id: string; position?: { x: number; y: number } }, index: number) {
  const saved = pending.get(node.id) ?? studio.workingCopy?.layout?.nodes?.[node.id];
  if (saved) return saved;
  if (node.position?.x || node.position?.y) return node.position;
  return { x: 80 + (index % 4) * 160, y: 80 + Math.floor(index / 4) * 160 };
}

function relatedIds() {
  if (!onlySelected.value || !studio.selection || !studio.canvas) return null;
  if (studio.selection.kind === 'object') {
    const id = studio.selection.id;
    const ids = new Set([id]);
    for (const edge of studio.canvas.edges) {
      if (edge.sourceTypeId === id || edge.targetTypeId === id) {
        ids.add(edge.sourceTypeId);
        ids.add(edge.targetTypeId);
      }
    }
    return ids;
  }
  const edge = studio.canvas.edges.find((item) => item.id === studio.selection?.id);
  return edge ? new Set([edge.sourceTypeId, edge.targetTypeId]) : null;
}

function visibleEdges() {
  const edges = studio.canvas?.edges || [];
  if (!onlySelected.value || !studio.selection) return edges;
  if (studio.selection.kind === 'link') return edges.filter((item) => item.id === studio.selection?.id);
  return edges.filter(
    (item) => item.sourceTypeId === studio.selection?.id || item.targetTypeId === studio.selection?.id,
  );
}

function render() {
  if (!graph) return;
  if (!studio.canvas) {
    graph.clearCells();
    return;
  }
  const keep = relatedIds();
  graph.clearCells();
  graph.addNodes(
    studio.canvas.nodes.map((node, index) => ({
      id: node.id,
      shape: 'circle',
      width: 72,
      height: 72,
      ...placed(node, index),
      label: `${node.label}\n${node.localName}`,
      attrs: {
        body: {
          fill: node.packageKey === studio.packageKey ? '#dbeafe' : '#f1f5f9',
          stroke: '#1d4ed8',
          opacity: keep && !keep.has(node.id) ? 0.25 : 1,
        },
        label: { fontSize: 11 },
      },
      data: node,
    })),
  );
  for (const edge of visibleEdges()) {
    graph.addEdge({
      id: edge.id,
      source: edge.sourceTypeId,
      target: edge.targetTypeId,
      labels: [{ attrs: { text: { text: `${edge.label} · ${edge.cardinality}` } } }],
      attrs: { line: { stroke: '#334155' } },
      data: edge,
    });
  }
}

function saveMove(id: string, position: { x: number; y: number }) {
  const draft = studio.activeDraft;
  if (!draft || !studio.canvas?.nodes.some((item) => item.id === id)) return;
  // node:moved fires on drop. Capture this edit before any selection/filter redraw.
  pending.set(id, position);
  layoutQueue = layoutQueue.then(async () => {
    try {
      const { payload } = await api<{ draftId: string; layout: typeof draft.layout }>(
        `/api/v1/packages/${draft.packageKey}/canvas/layout`,
        {
          body: JSON.stringify({ nodes: [{ id, position }] }),
          headers: { 'If-Match': String(draft.etag) },
          method: 'PATCH',
        },
      );
      if (studio.activeDraft !== draft) return;
      if (payload.draftId !== draft.draftId) throw new Error('当前草稿已切换，请刷新画布');
      draft.layout = payload.layout;
    } catch (error_) {
      if (studio.activeDraft === draft) {
        error.value = error_ instanceof Error ? error_.message : '保存布局失败';
      }
    } finally {
      if (pending.get(id) === position) {
        pending.delete(id);
        if (studio.activeDraft === draft && !draft.layout?.nodes?.[id]) render();
      }
    }
  });
}

watch(() => studio.viewVersion, () => pending.clear(), { flush: 'sync' });

async function openCurrent(packageKey = studio.packageKey, mode = studio.mode) {
  error.value = '';
  linking.value = false;
  linkSource.value = null;
  try {
    await studio.loadSpaces();
    await studio.openPackage(packageKey, mode);
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '读取画布失败';
  }
}

function fitCanvas() {
  graph?.zoomToFit({ maxScale: 1, padding: 40 });
}

onMounted(async () => {
  try {
    await studio.loadSpaces();
    await studio.openLocation(route.query);
    await router.replace({ query: studio.locationQuery() });
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : '读取画布失败';
  }
  if (!host.value) return;
  graph?.dispose();
  host.value.replaceChildren();
  graph = new Graph({
    container: host.value,
    interacting: { nodeMovable: () => studio.mode === 'draft' },
    grid: true,
    mousewheel: { enabled: true },
    panning: true,
  });
  graph.on('node:click', ({ node }) => {
    studio.select('object', node.id);
    if (!linking.value || studio.mode !== 'draft') return;
    if (!linkSource.value) {
      linkSource.value = node.id;
      return;
    }
    if (linkSource.value === node.id) return;
    void previewLink(linkSource.value, node.id);
  });
  graph.on('edge:click', ({ edge }) => studio.select('link', edge.id));
  graph.on('node:moved', ({ node }) => {
    const { x, y } = node.position();
    saveMove(node.id, { x, y });
  });
  render();
  fitCanvas();
});

watch(() => [studio.canvas, studio.selection, onlySelected.value], () => {
  render();
});
watch(
  () => [route.query.packageKey, route.query.elementId, route.query.kind, route.query.mode, route.query.releaseSetId],
  async () => {
    if (route.path !== '/studio/graph' || studio.loading) return;
    if (Object.entries(studio.locationQuery()).every(([key, value]) => route.query[key] === value)) return;
    try {
      await studio.openLocation(route.query);
    } catch (caught) {
      error.value = caught instanceof Error ? caught.message : '读取画布失败';
    }
  },
);
onActivated(() => {
  render();
  fitCanvas();
});

watch(
  () => [studio.workingCopy, studio.mode, studio.releaseSetId, studio.selection?.id, studio.selection?.kind],
  () => {
    if (!studio.loading && route.path === '/studio/graph') void router.replace({ query: studio.locationQuery() });
  },
);

watch(() => studio.selectedLink?.cardinality, (value) => {
  if (value) selectedCardinality.value = value;
});

watch(() => studio.selectedLink?.id, async (linkId) => {
  linkBindingText.value = '仅定义 · 未绑定';
  if (!linkId) return;
  try {
    const { payload } = await api<{
      binding?: { resolver?: { kind?: string } } | null;
    }>(`/api/v1/link-types/${linkId}/binding?${snapshotQuery(studio.mode, studio.releaseSetId)}`);
    linkBindingText.value = payload.binding
      ? `已绑定 · ${payload.binding.resolver?.kind || 'key'}`
      : '仅定义 · 未绑定';
  } catch {
    linkBindingText.value = '仅定义 · 未绑定';
  }
});

async function previewLink(sourceTypeId: string, targetTypeId: string) {
  error.value = '';
  try {
    await studio.requestPreview(`/api/v1/packages/${studio.packageKey}/link-types`, {
      cardinality: linkForm.value.cardinality,
      label: linkForm.value.label,
      localName: linkForm.value.localName,
      sourceTypeId,
      targetTypeId,
    });
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '预览关系失败';
  }
}

async function confirmPreview() {
  if (!studio.preview?.changeSetId) return;
  error.value = '';
  try {
    await studio.confirmPreview();
    linking.value = false;
    linkSource.value = null;
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '确认失败';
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

async function previewSelectedCardinality() {
  const link = studio.selectedLink;
  if (!link?.revisionId) {
    error.value = '当前关系缺少修订号，无法改基数';
    return;
  }
  error.value = '';
  try {
    await studio.previewCardinality(link.id, link.revisionId, selectedCardinality.value);
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '预览基数失败';
  }
}

async function previewSelectedDelete() {
  const link = studio.selectedLink;
  const draft = studio.workingCopy;
  if (!link?.revisionId || !draft) {
    error.value = '当前关系缺少修订号，无法删除';
    return;
  }
  error.value = '';
  try {
    await studio.requestPreview(
      `/api/v1/packages/${studio.packageKey}/drafts/${draft.draftId}/changes/preview`,
      {
        source: 'manual',
        operations: [{ kind: 'delete_link_type', elementId: link.id, baseRevisionId: link.revisionId }],
      },
    );
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : '预览删除关系失败';
  }
}

async function openCitation(item: Citation) {
  if (studio.loading) return;
  if (item.packageKey === studio.packageKey) {
    studio.select('link', item.linkId);
    return;
  }
  linking.value = false;
  linkSource.value = null;
  error.value = '';
  await router.replace({ query: {
    ...studio.locationQuery(), packageKey: item.packageKey, kind: 'link', elementId: item.linkId,
  } });
}

async function loadCitations() {
  citations.value = [];
  const selected = studio.selectedObject;
  if (!selected) return;
  const selectedId = selected.elementId;
  const packages = studio.packageKey === 'core'
    ? studio.visibleSpaces.filter((item) => item.packageKey !== 'core').map((item) => item.packageKey)
    : [studio.packageKey];
  const found: Citation[] = [];
  const query = snapshotQuery(studio.mode, studio.releaseSetId);
  const viewVersion = studio.viewVersion;
  for (const packageKey of packages) {
    try {
      const { payload } = await api<{ linkTypes?: Array<{ elementId: string; label: string; localName: string; sourceTypeId: string; targetTypeId: string }> }>(
        `/api/v1/packages/${packageKey}/working-copy?${query}`,
      );
      for (const link of payload.linkTypes || []) {
        if (link.sourceTypeId === selectedId || link.targetTypeId === selectedId) {
          found.push({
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
  if (studio.viewVersion === viewVersion && studio.selectedObject?.elementId === selectedId) citations.value = found;
}

watch(
  () => [studio.packageKey, studio.mode, studio.releaseSetId, studio.selectedObject?.elementId, studio.loading],
  () => {
    if (!studio.loading && route.path === '/studio/graph') void loadCitations();
  },
);

onBeforeUnmount(() => {
  pending.clear();
  graph?.dispose();
  graph = undefined;
});
</script>

<template>
  <Page title="关系画布">
    <div class="studio-toolbar">
      <span>当前包</span>
      <Select
        :value="studio.packageKey"
        style="width: 160px"
        :options="studio.visibleSpaces.map((item) => ({ label: item.label, value: item.packageKey }))"
        @change="(value) => openCurrent(String(value), studio.mode)"
      />
      <Button :type="studio.mode === 'draft' ? 'primary' : 'default'" @click="openCurrent(studio.packageKey, 'draft')">草稿</Button>
      <Button :type="studio.mode === 'release' ? 'primary' : 'default'" @click="openCurrent(studio.packageKey, 'release')">发布版</Button>
      <span v-if="studio.releaseSetId">只读发布快照 · {{ studio.releaseSetId }}</span>
      <Button @click="fitCanvas">适应画布</Button>
      <Button @click="onlySelected = !onlySelected">{{ onlySelected ? '显示全部连线' : '仅看选中连线' }}</Button>
      <Button v-if="studio.mode === 'draft'" @click="linking = !linking; linkSource = null">
        {{ linking ? '取消连线' : '连线建关系' }}
      </Button>
      <template v-if="linking && studio.mode === 'draft'">
        <Input v-model:value="linkForm.localName" placeholder="关系 localName" style="width: 160px" />
        <Input v-model:value="linkForm.label" placeholder="显示名" style="width: 140px" />
        <Select
          v-model:value="linkForm.cardinality"
          style="width: 90px"
          :options="['1:1', '1:N', 'N:1', 'N:M'].map((item) => ({ label: item, value: item }))"
        />
        <span class="text-slate-500">{{ linkSource ? '再点目标对象' : '先点源对象' }}</span>
      </template>
    </div>
    <Alert v-if="error || studio.error" class="mb-3" :message="error || studio.error" show-icon type="error" />
    <div v-if="studio.activeDraft && studio.preview" class="preview-box">
      <p>未确认变更，草稿尚未写入。</p>
      <pre>{{ studio.preview.diff }}</pre>
      <Space>
        <Button type="primary" @click="confirmPreview">确认入稿</Button>
        <Button @click="studio.cancelPreview()">取消</Button>
      </Space>
    </div>
    <div v-else-if="studio.canUndo" class="preview-box">
      <p>最近一次确认已写入草稿，可整批撤销。</p>
      <Button @click="undoLast">撤销上次确认</Button>
    </div>
    <div class="studio-grid graph-studio">
      <div ref="host" class="graph-wrap"></div>
      <Card>
        <template v-if="studio.selectedLink">
          <h3>{{ studio.selectedLink.label }}</h3>
          <p>{{ studio.selectedLink.localName }} · {{ studio.selectedLink.cardinality }}</p>
          <p>{{ linkBindingText }}</p>
          <Space wrap class="mb-3">
            <Button
              v-for="nodeId in [studio.selectedLink.sourceTypeId, studio.selectedLink.targetTypeId]"
              :key="nodeId"
              @click="studio.select('object', nodeId)"
            >
              {{ studio.canvas?.nodes.find((node) => node.id === nodeId)?.label || nodeId }}
            </Button>
          </Space>
          <Space v-if="studio.mode === 'draft'">
            <Select
              v-model:value="selectedCardinality"
              style="width: 90px"
              :options="['1:1', '1:N', 'N:1', 'N:M'].map((item) => ({ label: item, value: item }))"
            />
            <Button @click="previewSelectedCardinality">预览改基数</Button>
            <Button @click="previewSelectedDelete">预览删除关系</Button>
          </Space>
          <Button class="mt-3" @click="router.push({ path: '/studio/model', query: studio.locationQuery() })">
            在本体模型中打开
          </Button>
        </template>
        <template v-else-if="studio.selectedObject">
          <h3>{{ studio.selectedObject.label || studio.selectedObject.localName }}</h3>
          <p class="text-slate-500">{{ studio.selectedObject.packageKey }} · {{ studio.selectedObject.localName }}</p>
          <p v-if="studio.readonlySelection">引自主数据或其他本体，只读。</p>
          <Space class="mb-3" wrap>
            <Button @click="router.push({ path: '/studio/model', query: studio.locationQuery() })">
              在本体模型中打开
            </Button>
            <SampleDrawer
              :draft-id="studio.workingCopy?.draftId"
              :local-name="studio.selectedObject.localName"
              :object-type-id="studio.selectedObject.elementId"
              :package-key="studio.selectedObject.packageKey"
              :scenario-key="studio.spaces.find((item) => item.packageKey === studio.selectedObject?.packageKey)?.activeScenarios[0]?.scenarioKey"
            />
          </Space>
          <div v-if="citations.length" class="mt-3">
            <p>{{ studio.packageKey === 'core' ? '其他域实际引用' : '本域引用关系' }}</p>
            <p v-for="item in citations" :key="`${item.packageKey}-${item.linkId}`">
              {{ item.packageKey }} · {{ item.label }}
              <Button type="link" :disabled="studio.loading" @click="openCitation(item)">打开关系</Button>
            </p>
          </div>
        </template>
        <p v-else-if="studio.loading" class="portal-empty" role="status">正在读取当前包画布…</p>
        <p v-else-if="!(studio.canvas?.nodes || []).length" class="portal-empty">当前包还没有可展示的对象。可先在本体模型里新建。</p>
        <p v-else class="text-slate-500">点选圆点或连线查看定义。草稿态可连线建关系。</p>
      </Card>
    </div>
  </Page>
</template>
