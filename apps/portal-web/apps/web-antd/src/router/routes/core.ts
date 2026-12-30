import type { RouteRecordRaw } from 'vue-router';

const BasicLayout = () => import('#/layouts/basic.vue');

const fallbackNotFoundRoute: RouteRecordRaw = {
  component: () => import('#/views/_core/fallback/not-found.vue'),
  meta: {
    hideInBreadcrumb: true,
    hideInMenu: true,
    hideInTab: true,
    title: '404',
  },
  name: 'FallbackNotFound',
  path: '/:path(.*)*',
};

const coreRoutes: RouteRecordRaw[] = [
  {
    component: BasicLayout,
    meta: { hideInBreadcrumb: true, title: 'Root' },
    name: 'Root',
    path: '/',
    redirect: '/workbench',
    children: [],
  },
  {
    component: () => import('#/views/auth/login.vue'),
    meta: { hideInTab: true, title: '登录' },
    name: 'Login',
    path: '/login',
  },
  {
    component: () => import('#/views/_core/fallback/forbidden.vue'),
    meta: { hideInTab: true, title: '403' },
    name: 'Forbidden',
    path: '/403',
  },
];

export { coreRoutes, fallbackNotFoundRoute };
