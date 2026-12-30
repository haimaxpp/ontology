import type { Page } from '@playwright/test';

import type { RuntimeGraph } from '../src/api/modules/query';

import { expect as standardExpect, test } from '@playwright/test';

import { expectEvidenceAudit, login, openMenu } from './studio-browser-helpers';
import { bindIncidentProperties, openIncidentSource, publishSqlRoute } from './studio-incident-helpers';

const expect = standardExpect.configure({ timeout: 15_000 });
test.use({ actionTimeout: 15_000 });

async function readExact(page: Page, businessKey: string) {
  await page.getByPlaceholder('完整业务键').fill(businessKey);
  const [response] = await Promise.all([
    page.waitForResponse((item) => item.url().endsWith('/runtime/query-object')),
    page.getByRole('button', { name: /^查\s*询$/ }).click(),
  ]);
  return response;
}

async function expandEmployee(page: Page): Promise<RuntimeGraph> {
  await page.getByRole('button', { name: 'Employee · API' }).click();
  const employee = await readExact(page, '10002');
  expect(employee.ok()).toBe(true);
  expect((await employee.json()).data).toMatchObject({ id: '10002', found: true, channel: 'api' });
  const [response] = await Promise.all([
    page.waitForResponse((item) => item.url().endsWith('/runtime/instance-graph')),
    page.getByRole('button', { name: '展开 1 跳' }).click(),
  ]);
  expect(response.ok()).toBe(true);
  return response.json();
}

test('F1 从绑定、发布到字段漂移，停止 SQL 分支但保留员工组织和审计', async ({ page }) => {
  test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只在独立临时库中发布路由并模拟源字段变化');
  test.setTimeout(240_000);
  await login(page);
  await test.step('字段绑定须确认入稿，路由在上线之前不生效', () => bindIncidentProperties(page));
  await openMenu(page, '使用与接入', '查询浏览');
  await expect(page.getByRole('button', { name: 'Incident · API' })).toBeVisible();
  const activeSet = await publishSqlRoute(page);
  expect(activeSet).toBeTruthy();
  const [catalog] = await Promise.all([
    page.waitForResponse((item) => new URL(item.url()).pathname.endsWith('/runtime/object-types'), { timeout: 25_000 }),
    openMenu(page, '使用与接入', '查询浏览'),
  ]);
  expect(catalog.ok(), '返回查询浏览应重读运行目录').toBe(true);
  expect(await catalog.json()).toMatchObject({
    releaseSetId: activeSet,
    items: expect.arrayContaining([expect.objectContaining({ localName: 'Incident', channel: 'sql' })]),
  });
  await expect(page.getByRole('button', { name: 'Incident · SQL' })).toBeVisible();

  await test.step('S1：用上线映射精确查单并验证两条关联', async () => {
    await page.getByRole('button', { name: '预览请求' }).click();
    await expect(page.locator('pre').filter({ hasText: '%(ticket)s' })).toContainText('SELECT');
    const read = await readExact(page, 'GZ00000086');
    expect(read.ok()).toBe(true);
    expect((await read.json()).data).toMatchObject({
      found: true, id: 'GZ00000086', channel: 'sql', asOf: expect.any(String),
      record: { assigneeEmployeeCode: '10002' },
    });
    await expect(page.getByText('截至时间：', { exact: false })).toBeVisible();
    const healthy = await expandEmployee(page);
    expect(healthy.nodes).toEqual(expect.arrayContaining([
      expect.objectContaining({ id: 'ORG-02', channel: 'api' }),
      expect.objectContaining({ id: 'GZ00000086', channel: 'sql' }),
    ]));
  });

  await test.step('S2：采集变化后精确查单停止并保留可审计追踪号', async () => {
    await openIncidentSource(page);
    await page.getByRole('button', { name: '模拟字段变化' }).click();
    await expect(page.getByText(/column_missing · Incident · assigneeEmployeeCode/)).toBeVisible();
    await openMenu(page, '使用与接入', '查询浏览');
    await page.getByRole('button', { name: 'Incident · SQL' }).click();
    const read = await readExact(page, 'GZ00000086');
    expect(read.status()).toBe(409);
    const rejected = await read.json();
    expect(rejected).toMatchObject({ code: 'catalog_stale', details: { traceId: expect.any(String) } });
    expect(rejected).not.toHaveProperty('data');
    await expect(page.getByText('实例检视', { exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: '查看失败追踪' }).click();
    await expectEvidenceAudit(page, rejected.details.traceId, /get_incident.*catalog_stale/);
  });

  await test.step('员工组织 API 继续可用，路径和证据不泄露受阻工单', async () => {
    await openMenu(page, '使用与接入', '查询浏览');
    const partial = await expandEmployee(page);
    expect(partial.nodes.map(({ id, channel }) => [id, channel]).sort()).toEqual([['10002', 'api'], ['ORG-02', 'api']]);
    expect(partial.edges).toEqual([expect.objectContaining({ from: '10002', to: 'ORG-02' })]);
    expect(partial.stops).toEqual([expect.objectContaining({ code: 'catalog_stale', fromId: '10002' })]);
    await expect(page.getByText(/10002 → .*ORG-02/)).toBeVisible();
    await expect(page.getByText(/已停止此分支/)).toBeVisible();
    await expect(page.getByRole('button', { name: /GZ00000086/, exact: false })).toHaveCount(0);
    await page.getByRole('button', { name: '查看路径审计' }).click();
    await expectEvidenceAudit(page, partial.traceId, /instance_graph.*catalog_stale/);
  });

  await test.step('业务验证的故障单问询也停止，可以直接查到这一次失败', async () => {
    await page.goto('/#/service/verify?packageKey=itsm&scenarioKey=itsm-ops-inquire');
    const [read] = await Promise.all([
      page.waitForResponse((item) => item.url().endsWith('/runtime/instance-graph')),
      page.getByRole('button', { name: '快捷：两跳' }).click(),
    ]);
    expect(read.status()).toBe(409);
    const rejected = await read.json();
    expect(rejected.code).toBe('catalog_stale');
    await page.getByRole('button', { name: '查找此记录' }).click();
    await expectEvidenceAudit(page, rejected.details.traceId, /instance_graph.*catalog_stale/);
  });
});
