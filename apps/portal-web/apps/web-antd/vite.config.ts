import { defineConfig } from '@vben/vite-config';

export default defineConfig(async () => {
  return {
    application: {},
    vite: {
      resolve: {
        dedupe: ['vue-router'],
      },
      server: {
        host: '127.0.0.1',
        port: 5177,
        proxy: {
          '/api': 'http://127.0.0.1:8787',
          '/health': 'http://127.0.0.1:8787',
          '/mcp': 'http://127.0.0.1:8787',
        },
        strictPort: true,
      },
    },
  };
}, 'application');
