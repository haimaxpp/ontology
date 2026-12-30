<script lang="ts" setup>
import { computed, useId } from 'vue';

import { Alert, Button, Table } from 'ant-design-vue';

import type { RuntimeGraph, RuntimeType } from '#/api/modules/query';

import { layoutInstanceGraph, NODE_WIDTH } from './instance-graph-layout';

const props = defineProps<{
  graph: RuntimeGraph;
  types: RuntimeType[];
}>();
const emit = defineEmits<{
  inspect: [node: { id: string; typeId: string }];
}>();

const marker = `graph-arrow-${useId()}`;
const layout = computed(() => layoutInstanceGraph(props.graph.nodes, props.graph.edges));
const labels = computed(() => new Map(props.types.map((item) => [item.typeId, item.label])));
const channelName = (channel: string): string => channel === 'sql' ? '中台 SQL' : '业务 API';
</script>

<template>
  <Alert
    v-if="graph.truncated"
    class="mb-3"
    message="图谱已按跳数、扇出或节点上限截断"
    show-icon
    type="warning"
  />
  <div aria-label="实例关系路径" class="graph-scroll" role="region" tabindex="0">
    <div class="graph-stage" :style="{ width: `${layout.width}px`, height: `${layout.height}px` }">
      <svg aria-hidden="true" class="graph-links" :width="layout.width" :height="layout.height">
        <defs>
          <marker :id="marker" markerHeight="6" markerWidth="6" orient="auto" refX="5" refY="3">
            <path d="M0 0L6 3L0 6Z" fill="currentColor" />
          </marker>
        </defs>
        <path
          v-for="edge in layout.edges"
          :key="JSON.stringify([edge.linkTypeId, edge.source, edge.target])"
          :d="edge.path"
          fill="none"
          :marker-end="`url(#${marker})`"
          stroke="currentColor"
          stroke-width="2"
        />
      </svg>
      <button
        v-for="(node, index) in layout.nodes"
        :key="node.key"
        class="graph-node"
        :class="{ 'graph-root': index === 0 }"
        :style="{ left: `${node.x}px`, top: `${node.y}px`, width: `${NODE_WIDTH}px` }"
        type="button"
        @click="emit('inspect', node)"
      >
        <span class="graph-node-key" :title="node.id">{{ node.id }}</span>
        <span class="graph-node-meta">{{ labels.get(node.typeId) || '实例' }} · {{ channelName(node.channel) }}</span>
      </button>
    </div>
  </div>
  <div v-if="graph.stops.length" class="mt-3" aria-label="未完成的关联分支">
    <Alert
      v-for="(stop, index) in graph.stops"
      :key="`${stop.fromId}-${stop.linkTypeId}-${index}`"
      class="mb-2"
      :message="`${stop.fromId} · ${stop.message}`"
      show-icon
      type="info"
    />
  </div>
  <details class="mt-3">
    <summary class="cursor-pointer">节点与路径列表</summary>
    <ul v-if="layout.edges.length" class="my-2 space-y-1">
      <li v-for="edge in layout.edges" :key="JSON.stringify([edge.linkTypeId, edge.source, edge.target])">
        {{ edge.from }} → {{ edge.to }}
      </li>
    </ul>
    <Table
      :columns="[
        { title: '实例', dataIndex: 'id' },
        { title: '渠道', dataIndex: 'channel' },
        { title: '截至时间', dataIndex: 'asOf' },
      ]"
      :data-source="layout.nodes"
      :pagination="false"
      row-key="key"
      size="small"
    >
      <template #bodyCell="{ column, record }">
        <Button v-if="column.dataIndex === 'id'" type="link" @click="emit('inspect', { id: record.id, typeId: record.typeId })">
          {{ record.id }}
        </Button>
        <span v-else-if="column.dataIndex === 'channel'">{{ channelName(record.channel) }}</span>
      </template>
    </Table>
  </details>
</template>

<style scoped>
.graph-scroll {
  overflow: auto;
  max-height: 32rem;
  border: 1px solid hsl(var(--border));
  border-radius: 8px;
  background: hsl(var(--muted) / 0.36);
}

.graph-stage { position: relative; margin-inline: auto; }
.graph-links { position: absolute; inset: 0; color: hsl(var(--muted-foreground)); }

.graph-node {
  position: absolute;
  display: grid;
  gap: 2px;
  min-height: 56px;
  padding: 6px 10px;
  transform: translate(-50%, -50%);
  border: 1px solid hsl(var(--border));
  border-radius: 7px;
  background: hsl(var(--card));
  text-align: start;
}

.graph-root { border-width: 2px; border-color: hsl(var(--primary)); }
.graph-node:hover { border-color: hsl(var(--primary)); }
.graph-node:focus-visible, .graph-scroll:focus-visible { outline: 2px solid hsl(var(--primary)); outline-offset: 3px; }
.graph-node-key { overflow: hidden; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.graph-node-meta { color: hsl(var(--muted-foreground)); font-size: 12px; }
</style>
