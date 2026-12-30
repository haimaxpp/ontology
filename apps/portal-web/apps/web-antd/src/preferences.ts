import { defineOverridesPreferences } from '@vben/preferences';

export const overridesPreferences = defineOverridesPreferences({
  app: {
    defaultHomePath: '/workbench',
    name: 'OntoCore',
  },
  copyright: {
    enable: false,
  },
  sidebar: {
    width: 232,
  },
  tabbar: {
    enable: true,
  },
  theme: {
    mode: 'light',
  },
});
