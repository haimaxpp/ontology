import type { Page } from '@playwright/test';

import { expect } from '@playwright/test';

export const hasStudioCredentials = Boolean(process.env.ONTOCORE_E2E_USERNAME && process.env.ONTOCORE_E2E_PASSWORD);

export async function login(page: Page): Promise<void> {
  await page.goto('/#/login');
  await page.locator('input[autocomplete="username"]').fill(process.env.ONTOCORE_E2E_USERNAME || '');
  await page.locator('input[autocomplete="current-password"]').fill(process.env.ONTOCORE_E2E_PASSWORD || '');
  await page.getByRole('button', { name: /登\s*录/ }).click();
  await expect(page.getByRole('menuitem', { name: '概览' })).toBeVisible({ timeout: 15_000 });
}

export async function openGroup(page: Page, group: string): Promise<void> {
  await page.getByRole('menu').getByText(group, { exact: true }).click();
}

export async function openMenu(page: Page, group: string, item: string): Promise<void> {
  const entry = page.getByRole('menuitem', { name: item });
  if (!(await entry.isVisible().catch(() => false))) await openGroup(page, group);
  await entry.click();
}

export async function expectEvidenceAudit(page: Page, traceId: string, contents: RegExp): Promise<void> {
  expect(traceId).toBeTruthy();
  await expect(page).toHaveURL(/gov\/audit/);
  const audit = page.locator('[id="__vben_main_content"]');
  await expect(audit.getByRole('tab', { name: '只读证据' })).toHaveAttribute('aria-selected', 'true');
  await expect(audit.getByPlaceholder('审计关键字')).toHaveValue(traceId);
  const row = audit.getByRole('row').filter({ hasText: traceId });
  await expect(row).toHaveCount(1);
  await expect(row).toContainText(contents);
}
