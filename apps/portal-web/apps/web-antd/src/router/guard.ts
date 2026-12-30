import type { Router } from 'vue-router';

import { preferences } from '@vben/preferences';
import { useAccessStore, useUserStore } from '@vben/stores';
import { startProgress, stopProgress } from '@vben/utils';

import { accessRoutes, coreRouteNames } from '#/router/routes';
import { useAuthStore } from '#/store';

import { generateAccess } from './access';

const LOGIN_PATH = '/login';

function setupCommonGuard(router: Router) {
  const loadedPaths = new Set<string>();
  router.beforeEach((to) => {
    to.meta.loaded = loadedPaths.has(to.path);
    if (!to.meta.loaded && preferences.transition.progress) void startProgress();
    return true;
  });
  router.afterEach((to) => {
    loadedPaths.add(to.path);
    if (preferences.transition.progress) void stopProgress();
  });
}

function setupAccessGuard(router: Router) {
  router.beforeEach(async (to, from) => {
    const authStore = useAuthStore();
    const accessStore = useAccessStore();
    const userStore = useUserStore();
    const session = await authStore.ensureSession();
    if (to.path === LOGIN_PATH) {
      return session ? '/workbench' : true;
    }
    if (coreRouteNames.includes(to.name as string) && to.name !== 'Root') {
      return true;
    }
    if (!session) {
      return {
        path: LOGIN_PATH,
        query: to.fullPath === '/workbench' ? {} : { redirect: encodeURIComponent(to.fullPath) },
        replace: true,
      };
    }
    if (accessStore.isAccessChecked) return true;
    const userInfo = userStore.userInfo || (await authStore.fetchUserInfo());
    const { accessibleMenus, accessibleRoutes } = await generateAccess({
      roles: userInfo.roles ?? [],
      router,
      routes: accessRoutes,
    });
    accessStore.setAccessMenus(accessibleMenus);
    accessStore.setAccessRoutes(accessibleRoutes);
    accessStore.setIsAccessChecked(true);
    const redirectPath = (from.query.redirect ?? to.fullPath) as string;
    return {
      ...router.resolve(decodeURIComponent(redirectPath)),
      replace: true,
    };
  });
}

export function createRouterGuard(router: Router) {
  setupCommonGuard(router);
  setupAccessGuard(router);
}
