import type { Locator, Page, Response } from '@playwright/test';

import { expect as standardExpect, test } from '@playwright/test';

import { login, openMenu } from './studio-browser-helpers';
import {
  bindIncidentProperties,
  chooseSourceOption,
  openIncidentSource,
  publishSqlRoute,
} from './studio-incident-helpers';

const expect = standardExpect.configure({ timeout: 20_000 });
const REPAIR_TAG = '99.3.0';
const ASSIGNEE = /^assigneeEmployeeCode$/;

interface Pointer {
  pointerVersion: number;
  releaseSetId: string;
}

interface CatalogState {
  collectionStatus: string;
  snapshotId: string;
}

function isResponse(item: Response, method: string, path: string): boolean {
  return item.request().method() === method && new URL(item.url()).pathname.endsWith(path);
}

async function collect(
  page: Page, model: Locator, button: string, profile: string, status: string,
): Promise<CatalogState> {
  const written = page.waitForResponse((item) => isResponse(item, 'POST', '/metadata/collect')).then(async (response) => {
    expect(response.request().postDataJSON()).toEqual({ packageKey: 'itsm', profile });
    expect(response.ok(), `采集 ${profile} HTTP ${response.status()}`).toBe(true);
    const observation = await response.json() as CatalogState;
    expect(observation).toMatchObject({ collectionStatus: status, snapshotId: expect.any(String) });
    return observation;
  });
  const refreshed = page.waitForResponse(async (item) => {
    const url = new URL(item.url());
    if (!isResponse(item, 'GET', '/metadata/tables') || url.searchParams.get('packageKey') !== 'itsm' || !item.ok()) return false;
    const [catalog, observation] = await Promise.all([item.json(), written]);
    return catalog.collectionStatus === status && catalog.snapshotId === observation.snapshotId;
  });
  const [catalog] = await Promise.all([
    written,
    refreshed,
    model.getByRole('button', { name: button, exact: true }).click(),
  ]);
  await expect(model.getByText(`采集状态 ${status}。`, { exact: false })).toBeVisible();
  return catalog;
}

async function openVersion(page: Page): Promise<Pointer> {
  const [response] = await Promise.all([
    page.waitForResponse((item) => isResponse(item, 'GET', '/runtime/current-release')),
    openMenu(page, '语义建模', '版本管理'),
  ]);
  expect(response.ok()).toBe(true);
  const { pointerVersion, releaseSetId } = await response.json();
  return { pointerVersion, releaseSetId };
}

async function expectGate(page: Page, blocked: boolean): Promise<void> {
  await page.getByPlaceholder('发布标签').fill(REPAIR_TAG);
  const [response] = await Promise.all([
    page.waitForResponse((item) => isResponse(item, 'POST', '/release-sets/validate')),
    page.getByRole('button', { name: '校验 Core + ITSM' }).click(),
  ]);
  expect(response.ok()).toBe(true);
  const report = await response.json();
  expect(report.blockPublish, JSON.stringify(report.items)).toBe(blocked);
  if (blocked) {
    expect(report.items).toContainEqual(expect.objectContaining({ key: 'schema_reference', status: 'fail' }));
    await expect(page.getByRole('button', { name: '发布并上线' })).toBeDisabled();
  }
}

async function repair(page: Page, model: Locator, assignee: Locator): Promise<void> {
  const form = model.locator('form').filter({ hasText: '编辑字段绑定' });
  await chooseSourceOption(page, form, 0, /^处理人编码$/);
  await chooseSourceOption(page, form, 1, /^ws_order_instance$/);
  await chooseSourceOption(page, form, 2, /^assignment_user_id · bigint$/);
  await form.getByRole('button', { name: '预览绑定' }).click();
  const confirm = model.getByRole('button', { name: '确认入稿', exact: true });
  await expect(confirm).toBeVisible();
  await expect(assignee).toContainText('ws_order_instance · assignment_to');
  await confirm.click();
  await expect(assignee).toContainText('ws_order_instance · assignment_user_id');
}

async function openRepairFromInventory(page: Page): Promise<void> {
  await openMenu(page, '使用与接入', '数据映射与路由');
  await page.getByRole('tab', { name: /源端变更/ }).click();
  const drift = page.locator('div.mb-3').filter({
    has: page.locator('p').filter({ hasText: /^rename_candidate · Incident · assigneeEmployeeCode$/ }),
  }).filter({ has: page.getByRole('button', { name: '去修复绑定' }) });
  await expect(drift).toContainText(/assignment_to.*assignment_user_id/);
  await expect(drift).toContainText('疑似改名，未自动替换');
  await expect(drift).toContainText('发布阻断 是 · 查询阻断 是');
  await drift.getByRole('button', { name: '去修复绑定' }).click();
  await expect(page).toHaveURL(/studio\/model.*tab=source/);
}

async function expectRecoveredRead(page: Page, activeSet: string): Promise<void> {
  const [catalog] = await Promise.all([
    page.waitForResponse((item) => isResponse(item, 'GET', '/runtime/object-types')),
    openMenu(page, '使用与接入', '查询浏览'),
  ]);
  expect(catalog.ok()).toBe(true);
  expect((await catalog.json()).releaseSetId).toBe(activeSet);
  await page.getByRole('button', { name: 'Incident · SQL' }).click();
  await page.getByPlaceholder('完整业务键').fill('GZ00000086');
  const [read] = await Promise.all([
    page.waitForResponse((item) => isResponse(item, 'POST', '/runtime/query-object')),
    page.getByRole('button', { name: /^查\s*询$/ }).click(),
  ]);
  expect(read.ok()).toBe(true);
  expect((await read.json()).data).toMatchObject({
    id: 'GZ00000086', found: true, channel: 'sql', record: { assigneeEmployeeCode: '10002' },
  });
  const recovered = page.getByRole('row').filter({
    has: page.getByRole('cell', { name: 'GZ00000086', exact: true }),
  });
  await expect(recovered).toHaveCount(1);
  await expect(recovered).toBeVisible();
}

test('C 从失效绑定到人工核对重绑、确认、撤销与重新发布', async ({ page }) => {
  test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只在独立临时库中修改绑定和运行集合');
  test.setTimeout(330_000);
  await login(page);
  await bindIncidentProperties(page);
  const activeSet = await publishSqlRoute(page);
  const model = page.locator('.model-studio');
  const assignee = model.getByRole('row').filter({ has: page.getByRole('cell', { name: ASSIGNEE }) });
  const missing = model.locator('p').filter({ hasText: /^column_missing · Incident · / });

  await test.step('失败不替换完整快照，只有完整 S2 产生删列和改名候选', async () => {
    await openIncidentSource(page);
    await expect(model.getByText(/采集状态 complete/)).toBeVisible();
    const baseline = await collect(page, model, '重新检测', 'baseline', 'complete');
    const failed = await collect(page, model, '模拟采集失败', 'failed', 'failed');
    expect(failed.snapshotId).toBe(baseline.snapshotId);
    await expect(model.getByText('collection_incomplete', { exact: true })).toBeVisible();
    await expect(missing).toHaveCount(0);
    const restored = await collect(page, model, '重新检测', 'baseline', 'complete');
    const changed = await collect(page, model, '模拟字段变化', 'drift', 'complete');
    expect(changed.snapshotId).not.toBe(restored.snapshotId);
    await expect(missing).toBeVisible();
  });

  const before = await openVersion(page);
  expect(before.releaseSetId).toBe(activeSet);
  await expectGate(page, true);

  await test.step('核对候选并确认、撤销、复验原绑定，不触碰上线指针', async () => {
    await openRepairFromInventory(page);
    await expect(model.getByText('assignment_to → assignment_user_id', { exact: true })).toBeVisible();
    await expect(assignee).toContainText('ws_order_instance · assignment_to');
    const added = model.locator('div.mb-2').filter({ hasText: /^column_added · watch_list/ });
    await added.getByRole('button', { name: '登记为新属性' }).click();
    await expect(model.locator('form').filter({ hasText: '新增属性' }).getByPlaceholder('localName')).toHaveValue('watchList');
    await model.getByRole('button', { name: '数据来源', exact: true }).click();
    await expect(model.getByRole('cell', { name: 'watchList', exact: true })).toHaveCount(0);
    await repair(page, model, assignee);
    await model.getByRole('button', { name: '撤销上次确认' }).click();
    await expect(assignee).toContainText('ws_order_instance · assignment_to');
    await expect(missing).toBeVisible();
    expect(await openVersion(page)).toEqual(before);
    await expectGate(page, true);
  });

  await test.step('再次确认、校验、激活，查询用新绑定恢复', async () => {
    await openIncidentSource(page);
    await repair(page, model, assignee);
    expect(await openVersion(page)).toEqual(before);
    const repairedSet = await publishSqlRoute(page, REPAIR_TAG);
    expect(repairedSet).not.toBe(activeSet);
    await expectRecoveredRead(page, repairedSet);
  });
});
