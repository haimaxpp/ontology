import { defineConfig } from '@playwright/test';

const isolated = process.env.ONTOCORE_E2E_ISOLATED === '1';

export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.spec.ts',
  timeout: 45_000,
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5177',
    channel: process.env.PLAYWRIGHT_CHANNEL === 'msedge' ? 'msedge' : 'chrome',
    headless: true,
    viewport: { width: 1440, height: 900 },
    screenshot: 'only-on-failure',
    // Login requests contain the password and subsequent requests carry a Bearer token.
    trace: 'off',
  },
  webServer: {
    command: isolated ? 'pnpm dev:isolated' : 'pnpm dev',
    url: 'http://127.0.0.1:5177/#/login',
    reuseExistingServer: !isolated,
    timeout: 120_000,
  },
});
