<script setup lang="ts">
import { Button, Tag } from 'ant-design-vue';

import type { SpaceItem } from '#/store/studio';

const props = defineProps<{
  imports: string[];
  linkCount: number;
  objectCount: number;
  release: boolean;
  space: SpaceItem;
}>();
const emit = defineEmits<{
  dependency: [key: string];
  materials: [];
  verify: [scenarioKey: string];
}>();
</script>

<template>
  <section aria-labelledby="package-inspector-title" class="space-y-4">
    <header>
      <p class="text-sm text-muted-foreground">包检视器 · {{ props.space.space === 'core' ? 'Core' : 'Domain' }}</p>
      <h3 id="package-inspector-title" class="text-lg font-semibold">{{ props.space.label }}</h3>
      <p class="break-words text-sm text-muted-foreground">{{ props.space.packageKey }}</p>
    </header>
    <dl class="grid grid-cols-[5rem_1fr] gap-2 text-sm">
      <dt>维护方</dt><dd>{{ props.space.maintainerKey || '未登记' }}</dd>
      <template v-if="props.space.scope"><dt>业务范围</dt><dd>{{ props.space.scope }}</dd></template>
      <dt>依赖</dt>
      <dd>
        <span v-if="!props.imports.length">无</span>
        <Button v-for="key in props.imports" :key="key" type="link" size="small" @click="emit('dependency', key)">{{ key }}</Button>
      </dd>
      <dt>当前结构</dt><dd>{{ props.objectCount }} 个对象 · {{ props.linkCount }} 条关系</dd>
      <dt>运行状态</dt>
      <dd>
        <Tag v-if="props.space.releaseId" color="green">已上线 {{ props.space.releaseTag || '' }}</Tag>
        <Tag v-else>未运行</Tag>
      </dd>
    </dl>
    <section aria-label="当前活动场景" class="border-t pt-3">
      <h4 class="mb-2 font-semibold">当前活动场景</h4>
      <p v-if="!props.space.activeScenarios?.length" class="text-sm text-muted-foreground">暂无已上线场景。</p>
      <ul v-else class="space-y-2">
        <li v-for="item in props.space.activeScenarios" :key="item.scenarioKey">
          <strong>{{ item.title || item.scenarioKey }}</strong>
          <p v-if="item.summary" class="text-sm text-muted-foreground">{{ item.summary }}</p>
          <Button type="link" @click="emit('verify', item.scenarioKey)">去验证</Button>
        </li>
      </ul>
    </section>
    <section v-if="!props.release" class="space-y-3 border-t pt-3">
      <slot />
      <Button @click="emit('materials')">用材料一键建模</Button>
    </section>
  </section>
</template>
