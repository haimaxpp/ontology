<script lang="ts" setup>
import type { MappingDrift } from '#/api/modules/mapping';

defineProps<{ item: MappingDrift }>();
</script>

<template>
  <p v-if="item.tableId" class="break-words text-slate-500">
    物理来源 <code>{{ item.tableId }}</code>
    <template v-if="item.columnName">
      · <code>{{ item.columnName }}<template v-if="item.candidateColumn"> → {{ item.candidateColumn }}</template></code>
    </template>
    <template v-if="item.candidateColumn">（疑似改名，未自动替换）</template>
    <template v-if="item.fromType && item.toType"> · <code>{{ item.fromType }} → {{ item.toType }}</code></template>
  </p>
</template>
