import type { UserInfo } from '@vben/types';

import type { SessionView } from '#/api/modules/auth';

import { ref } from 'vue';
import { useRouter } from 'vue-router';

import { resetAllStores, useAccessStore, useUserStore } from '@vben/stores';

import { defineStore } from 'pinia';

import { currentSession, login, logout as revokeSession } from '#/api/modules/auth';
import { clearToken, getToken, setToken } from '#/api/session';
import { useStudioStore } from '#/store/studio';

const LOGIN_PATH = '/login';

export const useAuthStore = defineStore('auth', () => {
  const accessStore = useAccessStore();
  const userStore = useUserStore();
  const router = useRouter();
  const loginLoading = ref(false);
  const session = ref<null | SessionView>();
  const sessionLoaded = ref(false);

  function applySession(value: SessionView) {
    session.value = value;
    sessionLoaded.value = true;
    if (value.token) setToken(value.token);
    const userInfo = {
      avatar: '',
      homePath: '/workbench',
      realName: value.displayName,
      roles: value.roles,
      userId: value.userId,
      username: value.displayName,
    } as UserInfo;
    userStore.setUserInfo(userInfo);
    return userInfo;
  }

  async function authLogin(params: { password: string; username: string }) {
    loginLoading.value = true;
    try {
      const value = await login(params.username, params.password);
      applySession(value);
      accessStore.setAccessCodes([]);
      accessStore.setLoginExpired(false);
      const navigationFailure = await router.push('/workbench');
      if (navigationFailure) {
        throw new Error('登录成功，但页面跳转未能完成。');
      }
      return value;
    } finally {
      loginLoading.value = false;
    }
  }

  async function ensureSession() {
    if (sessionLoaded.value) return session.value;
    if (!getToken()) {
      sessionLoaded.value = true;
      session.value = null;
      return null;
    }
    try {
      applySession(await currentSession());
      return session.value;
    } catch {
      clearToken();
      session.value = null;
      userStore.setUserInfo(null);
      return null;
    } finally {
      sessionLoaded.value = true;
    }
  }

  async function fetchUserInfo() {
    const current = await ensureSession();
    if (!current) throw new Error('AUTH_SESSION_INVALID');
    return applySession(current);
  }

  async function logout(redirect = true) {
    try {
      if (getToken()) await revokeSession();
    } catch {
      /* token may already be invalid */
    } finally {
      clearToken();
      session.value = null;
      sessionLoaded.value = false;
      useStudioStore().clearSessionState();
      resetAllStores();
      accessStore.setLoginExpired(false);
      if (redirect) await router.replace(LOGIN_PATH);
    }
  }

  function $reset() {
    loginLoading.value = false;
    session.value = null;
    sessionLoaded.value = false;
  }

  return {
    $reset,
    applySession,
    authLogin,
    ensureSession,
    fetchUserInfo,
    loginLoading,
    logout,
    session,
  };
});
