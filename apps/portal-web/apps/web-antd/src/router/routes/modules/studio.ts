import type { RouteRecordRaw } from 'vue-router';

const routes: RouteRecordRaw[] = [
  {
    meta: { icon: 'lucide:layout-dashboard', order: -100, title: '工作台' },
    name: 'GroupWorkbench',
    path: '/group/workbench',
    redirect: '/workbench',
    children: [
      {
        component: () => import('#/views/workbench/index.vue'),
        meta: { affixTab: true, icon: 'lucide:layout-dashboard', keepAlive: true, order: -100, title: '概览' },
        name: 'Workbench',
        path: '/workbench',
      },
    ],
  },
  {
    meta: { icon: 'lucide:boxes', order: -90, title: '语义建模' },
    name: 'GroupStudio',
    path: '/group/studio',
    redirect: '/studio/model',
    children: [
      {
        component: () => import('#/views/studio/model.vue'),
        meta: { fullPathKey: false, icon: 'lucide:boxes', keepAlive: true, order: -90, title: '本体模型' },
        name: 'StudioModel',
        path: '/studio/model',
      },
      {
        component: () => import('#/views/studio/graph.vue'),
        meta: { fullPathKey: false, icon: 'lucide:share-2', keepAlive: true, order: -80, title: '关系画布' },
        name: 'StudioGraph',
        path: '/studio/graph',
      },
      {
        component: () => import('#/views/studio/ai.vue'),
        meta: { fullPathKey: false, icon: 'lucide:sparkles', keepAlive: true, order: -70, title: 'AI 建模' },
        name: 'StudioAi',
        path: '/studio/ai',
      },
      {
        component: () => import('#/views/studio/releases.vue'),
        meta: { fullPathKey: false, icon: 'lucide:git-branch', keepAlive: true, order: -50, title: '版本管理' },
        name: 'StudioReleases',
        path: '/studio/releases',
      },
    ],
  },
  {
    meta: { icon: 'lucide:unplug', order: -60, title: '使用与接入' },
    name: 'GroupAccess',
    path: '/group/access',
    redirect: '/service/query',
    children: [
      {
        component: () => import('#/views/service/query.vue'),
        meta: { fullPathKey: false, icon: 'lucide:search', keepAlive: true, order: -65, title: '查询浏览' },
        name: 'ServiceQuery',
        path: '/service/query',
      },
      {
        component: () => import('#/views/data/mapping.vue'),
        meta: { fullPathKey: false, icon: 'lucide:table-2', keepAlive: true, order: -62, title: '数据映射与路由' },
        name: 'DataMapping',
        path: '/data/mapping',
      },
      {
        component: () => import('#/views/service/verify.vue'),
        meta: { fullPathKey: false, icon: 'lucide:flask-conical', keepAlive: true, order: -60, title: '业务验证' },
        name: 'ServiceVerify',
        path: '/service/verify',
      },
    ],
  },
  {
    meta: { icon: 'lucide:scroll-text', order: -40, title: '治理' },
    name: 'GroupGov',
    path: '/group/gov',
    redirect: '/gov/audit',
    children: [
      {
        component: () => import('#/views/gov/audit.vue'),
        meta: { fullPathKey: false, icon: 'lucide:scroll-text', keepAlive: true, order: -40, title: '操作审计' },
        name: 'GovAudit',
        path: '/gov/audit',
      },
    ],
  },
  {
    path: '/gov/releases',
    redirect: '/studio/releases',
    meta: { hideInMenu: true, title: '版本与发布' },
    name: 'GovReleases',
  },
  {
    path: '/settings/spaces',
    redirect: '/studio/model',
    meta: { hideInMenu: true, title: '本体空间' },
    name: 'SettingsSpaces',
  },
  {
    component: () => import('#/views/studio/placeholder.vue'),
    path: '/data/resolution',
    meta: { hideInMenu: true, title: '地址解析', note: '本期不设入口。' },
    name: 'DataResolution',
  },
  {
    component: () => import('#/views/studio/placeholder.vue'),
    path: '/data/metrics',
    meta: { hideInMenu: true, title: '指标', note: '本期不设入口。' },
    name: 'DataMetrics',
  },
  {
    component: () => import('#/views/studio/placeholder.vue'),
    path: '/gov/eval',
    meta: { hideInMenu: true, title: '自动评测', note: '本期不设入口。' },
    name: 'GovEval',
  },
];

export default routes;
