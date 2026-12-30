<script setup lang="ts">
import { computed, ref, watch } from 'vue';

import { Input } from 'ant-design-vue';

import { useStudioStore } from '#/store';

import { searchModelTree } from './model-tree';

const emit = defineEmits<{
  package: [packageKey: string];
  select: [kind: 'link' | 'object', id: string, propertyId?: string];
}>();
const studio = useStudioStore();
const query = ref('');
const searching = computed(() => Boolean(query.value.trim()));
const matches = computed(() => studio.workingCopy ? searchModelTree(studio.workingCopy, query.value) : []);
watch(() => studio.packageKey, () => { query.value = ''; });
</script>

<template>
  <nav class="mb-3" aria-label="本体定义导航">
    <Input
      v-model:value="query" allow-clear aria-label="搜索当前包定义"
      class="mb-2" placeholder="搜索对象、属性或关系"
    />
    <template v-if="searching">
      <p class="mb-1 text-sm text-muted-foreground" role="status">
        {{ studio.loading ? '正在加载当前包' : `${studio.packageKey} · ${matches.length} 条匹配` }}
      </p>
      <ul class="max-h-72 overflow-auto">
        <li v-for="hit in matches" :key="hit.key">
          <button type="button" @click="emit('select', hit.kind, hit.elementId, hit.propertyId)">{{ hit.label }}</button>
        </li>
      </ul>
    </template>
    <ul v-else>
      <li v-for="item in studio.visibleSpaces" :key="item.packageKey">
        <button
          type="button" :aria-current="item.packageKey === studio.packageKey && !studio.selection ? 'true' : undefined"
          @click="emit('package', item.packageKey)"
        >
          <b>{{ item.label }}</b> <small>{{ item.packageKey }}</small>
        </button>
        <template v-if="item.packageKey === studio.packageKey">
          <ul class="border-l pl-2">
            <li v-for="object in studio.workingCopy?.objectTypes || []" :key="object.elementId">
              <button
                type="button" :class="{ active: studio.selection?.id === object.elementId }"
                @click="emit('select', 'object', object.elementId)"
              >{{ object.label }} · {{ object.localName }}</button>
            </li>
            <li v-for="object in studio.importedObjects" :key="object.id">
              <button
                type="button" :class="{ active: studio.selection?.id === object.id }"
                @click="emit('select', 'object', object.id)"
              >{{ object.label }} · 引自 {{ object.packageKey }}</button>
            </li>
          </ul>
          <details v-if="studio.workingCopy?.linkTypes?.length" class="my-2">
            <summary class="cursor-pointer px-2">关系 · {{ studio.workingCopy.linkTypes.length }}</summary>
            <ul class="border-l pl-2">
              <li v-for="link in studio.workingCopy.linkTypes" :key="link.elementId">
                <button
                  type="button" :class="{ active: studio.selection?.id === link.elementId }"
                  @click="emit('select', 'link', link.elementId)"
                >{{ link.label }} · {{ link.localName }}</button>
              </li>
            </ul>
          </details>
        </template>
      </li>
    </ul>
  </nav>
</template>
