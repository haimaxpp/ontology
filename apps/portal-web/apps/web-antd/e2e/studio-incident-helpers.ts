import type { Locator, Page } from '@playwright/test';

import { expect as standardExpect } from '@playwright/test';

import { openMenu } from './studio-browser-helpers';

const expect = standardExpect.configure({ timeout: 15_000 });

export async function chooseSourceOption(page: Page, form: Locator, field: number, label: RegExp): Promise<void> {
  await form.locator('.ant-select').nth(field).click();
  await page.locator('.ant-select-dropdown:visible .ant-select-item-option-content').getByText(label).click();
}

export async function openIncidentSource(page: Page): Promise<void> {
  await openMenu(page, '语义建模', '本体模型');
  await page.getByRole('button', { name: /^草\s*稿$/ }).click();
  await page.getByRole('button', { name: /· Incident$/ }).click();
  await page.getByRole('button', { name: '数据来源', exact: true }).click();
}

export async function bindIncidentProperties(page: Page): Promise<void> {
  await openIncidentSource(page);
  await page.getByRole('button', { name: '重新检测' }).click();
  await expect(page.getByText(/采集状态 complete/)).toBeVisible();
  const form = page.locator('form').filter({ hasText: '编辑字段绑定' });
  const confirm = page.getByRole('button', { name: '确认入稿', exact: true });
  const assignee = page.getByRole('row').filter({ has: page.getByRole('cell', { name: 'assigneeEmployeeCode', exact: true }) });
  await expect(assignee).toContainText('未绑定');
  await chooseSourceOption(page, form, 0, /^处理人编码$/);
  await chooseSourceOption(page, form, 1, /^ws_order_instance$/);
  await chooseSourceOption(page, form, 2, /^assignment_to · bigint$/);
  await form.getByRole('button', { name: '预览绑定' }).click();
  await expect(confirm).toBeVisible();
  await expect(assignee).toContainText('未绑定');
  await page.getByRole('button', { name: /^取\s*消$/ }).click();
  await expect(assignee).toContainText('未绑定');
  await form.getByRole('button', { name: '预览绑定' }).click();
  await confirm.click();
  await expect(assignee).toContainText('ws_order_instance · assignment_to');
  await page.reload();
  await openIncidentSource(page);
  await expect(assignee).toContainText('ws_order_instance · assignment_to');

  await chooseSourceOption(page, form, 0, /^ticketNo$/);
  await chooseSourceOption(page, form, 1, /^ws_order_instance$/);
  await chooseSourceOption(page, form, 2, /^number · varchar\(32\)$/);
  await form.getByRole('button', { name: '预览绑定' }).click();
  await confirm.click();
  const ticket = page.getByRole('row').filter({ has: page.getByRole('cell', { name: 'ticketNo', exact: true }) });
  await expect(ticket).toContainText('ws_order_instance · number');
  const route = page.locator('p').filter({ hasText: /^\s*草稿路由.*上线路由/ });
  await expect(route).toContainText('上线路由 api');
  await page.getByRole('button', { name: '预览改为中台 SQL' }).click();
  await confirm.click();
  await expect(route).toContainText('草稿路由 sql（对象覆盖）');
  await expect(route).toContainText('上线路由 api');
}

export async function publishSqlRoute(page: Page, tag = '99.2.0'): Promise<string> {
  await openMenu(page, '语义建模', '版本管理');
  await page.getByPlaceholder('发布标签').fill(tag);
  await page.getByRole('button', { name: '校验 Core + ITSM' }).click();
  await page.getByRole('button', { name: '发布并上线' }).click();
  const dialog = page.getByRole('dialog', { name: '确认发布联合版本' });
  await expect(dialog).toContainText(tag);
  const [activated] = await Promise.all([
    page.waitForResponse((item) => item.url().endsWith('/runtime/current-release') && item.request().method() === 'PUT'),
    dialog.getByRole('button', { name: '确认发布' }).click(),
  ]);
  expect(activated.ok(), '联合版本应实际激活').toBe(true);
  await expect(page.getByText(`当前上线：${tag}`, { exact: false })).toBeVisible();
  return (await activated.json()).releaseSetId;
}

