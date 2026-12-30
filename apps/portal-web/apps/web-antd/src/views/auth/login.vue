<script lang="ts" setup>
import { reactive, ref } from 'vue';

import { Alert, Button, Card, Form, FormItem, Input, InputPassword } from 'ant-design-vue';

import { apiErrorMessage } from '#/api/errors';
import { useAuthStore } from '#/store';

const authStore = useAuthStore();
const model = reactive({ password: '', username: '' });
const error = ref('');

async function submit() {
  error.value = '';
  try {
    await authStore.authLogin(model);
  } catch (error_) {
    error.value = apiErrorMessage(error_, '登录失败，请检查用户名和口令。');
  }
}
</script>

<template>
  <main class="auth-page">
    <Card class="auth-card" title="OntoCore 登录">
      <Alert
        class="mb-4"
        message="本地账号密码。Harness 鉴权就绪后再替换此入口。"
        show-icon
        type="info"
      />
      <Alert v-if="error" class="mb-4" :message="error" show-icon type="error" />
      <Form :model="model" layout="vertical" @finish="submit">
        <FormItem label="用户名" required>
          <Input v-model:value="model.username" autocomplete="username" placeholder="本地账号" />
        </FormItem>
        <FormItem label="口令" required>
          <InputPassword v-model:value="model.password" autocomplete="current-password" placeholder="口令" />
        </FormItem>
        <Button :loading="authStore.loginLoading" block html-type="submit" type="primary">
          登录
        </Button>
      </Form>
    </Card>
  </main>
</template>

<style scoped>
.auth-page {
  display: grid;
  min-height: 100vh;
  padding: 24px;
  background: #f4f7fb;
  place-items: center;
}

.auth-card {
  width: min(100%, 440px);
}
</style>
