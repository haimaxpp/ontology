<script lang="ts" setup>
import { computed } from 'vue';
import { useRoute } from 'vue-router';

import { Page } from '@vben/common-ui';

import { Alert } from 'ant-design-vue';

const route = useRoute();
const title = computed(() => String(route.meta.title || ''));
const note = computed(() => String(route.meta.note || ''));
</script>

<template>
  <Page :title="title">
    <Alert :message="note" show-icon type="info" />
  </Page>
</template>
