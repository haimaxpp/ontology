import type { Locator, Page } from '@playwright/test';

import { expect, test } from '@playwright/test';

import { expectEvidenceAudit, hasStudioCredentials, login, openGroup, openMenu } from './studio-browser-helpers';

async function prepareProperty(page: Page): Promise<void> {
  await openMenu(page, '语义建模', '本体模型');
  await page.getByRole('button', { name: /· Incident$/ }).click();
  const create = page.locator('form').filter({ hasText: '新增属性' });
  await create.getByPlaceholder('localName').fill('studioGapNote');
  await create.getByPlaceholder('显示名').fill('联验备注');
}

async function position(node: Locator): Promise<{ x: number; y: number }> {
  // Read X6 model coordinates, not pixels affected by zoomToFit/viewport changes.
  return node.evaluate((cell: SVGGElement) => {
    const matrix = cell.transform.baseVal.getItem(0).matrix;
    return { x: matrix.e, y: matrix.f };
  });
}

test.describe('P1-04 Studio 浏览器回归', () => {
  test.skip(!hasStudioCredentials, '需要本机环境变量 ONTOCORE_E2E_USERNAME / ONTOCORE_E2E_PASSWORD');
  test.beforeEach(async ({ page }) => login(page));

  test('预览属性，未确认不写入，发布版保持只读', async ({ page }) => {
    await prepareProperty(page);
    await expect(page.getByRole('button', { name: '预览属性', exact: true })).toHaveCount(1);
    await page.getByRole('button', { name: '预览属性', exact: true }).click();
    await expect(page.getByText('未确认变更，草稿尚未写入。')).toBeVisible();
    await page.getByRole('button', { name: /取\s*消/ }).click();
    await expect(page.getByText('studioGapNote')).toHaveCount(0);
    await page.getByRole('button', { name: '发布版' }).click();
    await expect(page.getByRole('button', { name: '预览属性', exact: true })).toHaveCount(0);
    await expect(page.getByRole('button', { name: '预览属性修改' })).toHaveCount(0);
    await expect(page.getByText('发布快照尚未提供')).toHaveCount(0);
  });

  test('对象检视器可预览语义修改并在动作页只读调用', async ({ page }) => {
    await openMenu(page, '语义建模', '本体模型');
    await page.getByRole('button', { name: /· Incident$/ }).click();
    await expect(page.getByRole('heading', { name: '编辑属性' })).toBeVisible();
    await page.getByRole('button', { name: '规则' }).click();
    await expect(page.getByRole('heading', { name: '编辑语义' })).toBeVisible();
    await page.getByPlaceholder('定义').fill('已登记故障事件');
    await page.getByRole('button', { name: '预览语义' }).click();
    await expect(page.getByText('未确认变更，草稿尚未写入。')).toBeVisible();
    await page.getByRole('button', { name: /取\s*消/ }).click();
    await page.getByRole('button', { name: '动作' }).click();
    await expect(page.getByText('正在读取对象定义…')).toBeHidden({ timeout: 15_000 });
    await expect(page.getByText('函数 get_incident')).toBeVisible();
    await expect(page.getByRole('button', { name: '▶ 调用' }).first()).toBeVisible();
    await page.getByRole('button', { name: '▶ 调用' }).first().click();
    await page.getByPlaceholder('ticketNo').fill('GZ00000086');
    await page.getByRole('button', { name: '调 用', exact: true }).click();
    await expect(page.getByText(/只读结果 · 追踪号/)).toBeVisible();
    await expect(page.getByText(/ticketNo · GZ00000086/)).toBeVisible();
  });

  test('结构 JSON 在草稿中整批确认，发布版不显示导入', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只在临时隔离草稿库中导入结构');
    await openMenu(page, '语义建模', '本体模型');
    await expect(page.getByRole('button', { name: '导出结构 JSON' })).toBeVisible();
    await page.getByRole('button', { name: '导入结构 JSON' }).click();
    const editor = page.getByRole('textbox', { name: '结构 JSON 内容' });
    const preview = page.getByRole('button', { name: '预览导入' });
    const upload = page.locator('input[type="file"]');
    const document = `{
      "schemaVersion": 1,
      "packageKey": "itsm",
      "objectTypes": [{"localName":"ReviewBulletin"},{"localName":"ReviewTopic"}],
      "linkTypes": [{"localName":"reviewTopic","sourceRef":"ReviewBulletin","targetRef":"ReviewTopic","cardinality":"N:1"}],
      "functions": [{"localName":"readReviewBulletin","adapter":"itsm.readReviewBulletin","sideEffect":false,
        "paramSchema":{"type":"integer","maximum":9007199254740993}}]
    }`;
    await editor.fill(document);
    await upload.setInputFiles({ name: 'invalid.json', mimeType: 'application/json', buffer: Buffer.from('{') });
    await expect(page.getByText('请提供有效的结构 JSON')).toBeVisible();
    await expect(editor).toHaveValue('');
    await expect(preview).toBeDisabled();
    await upload.setInputFiles({ name: 'structure.json', mimeType: 'application/json', buffer: Buffer.from(document) });
    await expect(editor).toHaveValue(document);
    const posted = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith('/itsm/import'));
    await preview.click();
    expect((await posted).postData()).toBe(document);
    await expect(page.getByText('未确认变更，草稿尚未写入。')).toBeVisible();
    await expect(page.getByRole('button', { name: /· ReviewBulletin$/ })).toHaveCount(0);
    await page.getByRole('button', { name: '确认入稿' }).click();
    await expect(page.getByRole('button', { name: /· ReviewBulletin$/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /· ReviewTopic$/ })).toBeVisible();
    await page.getByRole('button', { name: '导出结构 JSON' }).click();
    const download = page.waitForEvent('download');
    await page.getByRole('button', { name: '下 载', exact: true }).click();
    const body = await (await download).createReadStream();
    const chunks: Buffer[] = [];
    for await (const chunk of body) chunks.push(chunk);
    expect(Buffer.concat(chunks).toString('utf8')).toMatch(/"maximum"\s*:\s*9007199254740993/);
    await page.getByRole('button', { name: '撤销上次确认' }).click();
    await expect(page.getByRole('button', { name: /· ReviewBulletin$/ })).toHaveCount(0);
    await page.getByRole('button', { name: '发布版' }).click();
    await expect(page.getByRole('button', { name: '导入结构 JSON' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: '导出结构 JSON' })).toBeVisible();
  });

  test('切到发布版后丢弃迟到的草稿预览', async ({ page }) => {
    await prepareProperty(page);
    const pending = Promise.withResolvers<void>();
    const release = Promise.withResolvers<void>();
    const confirmations: string[] = [];
    page.on('request', (request) => {
      if (request.url().endsWith('/confirm')) confirmations.push(request.url());
    });
    await page.route('**/object-types/*/properties', async (route) => {
      const response = await route.fetch();
      pending.resolve();
      await release.promise;
      await route.fulfill({ response });
    });
    await expect(page.getByRole('button', { name: '预览属性', exact: true })).toHaveCount(1);
    await page.getByRole('button', { name: '预览属性', exact: true }).click();
    await pending.promise;
    await page.getByRole('button', { name: '发布版' }).click();
    await expect(page.getByRole('button', { name: '预览属性', exact: true })).toHaveCount(0);
    const delivered = page.waitForResponse('**/object-types/*/properties');
    release.resolve();
    const response = await delivered;
    expect(response.ok()).toBeTruthy();
    await response.finished();
    await page.evaluate(() => new Promise<void>((resolve) => {
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
    }));
    await expect(page.getByRole('button', { name: '确认入稿' })).toHaveCount(0);
    expect(confirmations).toEqual([]);
  });

  test('真实拖动后立即重绘，刷新按同一稳定 ID 读回布局', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只允许在临时隔离草稿库中移动节点');
    const canvasUrl = '**/packages/itsm/canvas?mode=draft';
    const loading = page.waitForResponse(canvasUrl);
    await openMenu(page, '语义建模', '关系画布');
    const initial = await (await loading).json();
    const id = initial.nodes.find((node: { localName: string }) => node.localName === 'Incident').id;
    const node = page.locator(`.x6-node[data-cell-id="${id}"]`);
    await expect(node).toBeVisible();
    const before = await position(node);
    const bounds = await node.locator('circle').first().boundingBox();
    if (!bounds) throw new Error('画布节点没有可拖动的圆形');
    const x = bounds.x + bounds.width / 2;
    const y = bounds.y + bounds.height / 4;
    const saving = page.waitForResponse('**/packages/itsm/canvas/layout', { timeout: 10_000 });
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + 42, y + 65, { steps: 8 });
    await page.mouse.up();
    const moved = await position(node);
    expect(moved).not.toEqual(before);
    await page.getByRole('button', { name: '仅看选中连线' }).click();
    const saved = await saving;
    expect(saved.request().method()).toBe('PATCH');
    expect(saved.ok()).toBeTruthy();
    const payload = await saved.json();
    expect(payload.draftId).toBe(initial.draftId);
    expect(payload.etag).toBe(initial.etag);
    expect(payload.layout.nodes[id]).toEqual(moved);
    const reloading = page.waitForResponse(canvasUrl);
    await page.reload();
    const restored = await (await reloading).json();
    expect(restored.nodes.find((item: { id: string }) => item.id === id).position).toEqual(moved);
    await expect(node).toBeVisible();
    expect(await position(node)).toEqual(moved);
  });

  test('九入口可见，旧地址兼容跳转，未接页显示未就绪', async ({ page }) => {
    const grouped = [
      ['工作台', ['概览']],
      ['语义建模', ['本体模型', '关系画布', 'AI 建模', '版本管理']],
      ['使用与接入', ['查询浏览', '数据映射与路由', '业务验证']],
      ['治理', ['操作审计']],
    ] as const;
    for (const [group, items] of grouped) {
      await openGroup(page, group);
      for (const name of items) {
        await expect(page.getByRole('menuitem', { name })).toBeVisible();
      }
    }
    await expect(page.getByRole('menuitem', { name: '版本与发布' })).toHaveCount(0);
    await expect(page.getByRole('menuitem', { name: '地址解析' })).toHaveCount(0);
    await expect(page.getByRole('menuitem', { name: '指标' })).toHaveCount(0);
    await expect(page.getByRole('menuitem', { name: '自动评测' })).toHaveCount(0);
    await page.goto('/#/gov/releases');
    await expect(page).toHaveURL(/studio\/releases/);
    await expect(page.locator('[id="__vben_main_content"]').getByText('版本管理', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: '发布并上线' })).toBeVisible();
    await expect(page.getByRole('button', { name: '只发布，暂不上线' })).toBeVisible();
    await page.goto('/#/settings/spaces');
    await expect(page).toHaveURL(/studio\/model/);
    await openMenu(page, '使用与接入', '查询浏览');
    await expect(page.getByText('本页只读取当前上线集合。不提供自由 SQL，也不能选择渠道。')).toBeVisible();
    await openMenu(page, '使用与接入', '数据映射与路由');
    await expect(page.getByText('本页只读观察草稿与上线路由。维护请回到对象「数据来源」或包详情，不在总表改路由，也不展示连接地址或凭据。')).toBeVisible();
  });

  test('AI 建模可按物理表生成服务目录并确认入稿', async ({ page }) => {
    await openMenu(page, '语义建模', 'AI 建模');
    await expect(page.getByText('任务列表')).toBeVisible();
    await page.getByRole('button', { name: '更新本体模型' }).click();
    await page.getByRole('button', { name: '采集样例目录' }).click();
    await expect(page.getByText(/数据中台物理表 \d+\/[1-9]/)).toBeVisible();
    await page.getByRole('button', { name: '选择物理表' }).click();
    await page.getByRole('checkbox', { name: /sc_catalog/ }).check();
    await page.getByRole('button', { name: '一键生成候选' }).click();
    await expect(page.getByText('object_type · 服务目录').first()).toBeVisible();
    await expect(page.getByText('目录依据：sc_catalog → sys_id', { exact: true })).toBeVisible();
    await expect(page.getByText('绑定：catalogId → sys_id', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: '预览入稿' }).click();
    await expect(page.getByText('未确认预览')).toBeVisible();
    await page.getByPlaceholder(/目标说明/).fill('校对样例目录字段');
    await expect(page.getByText('未确认预览')).toHaveCount(0);
    await page.getByRole('button', { name: '一键生成候选' }).click();
    await page.getByRole('button', { name: '预览入稿' }).click();
    await page.getByRole('button', { name: '确认入稿' }).click();
    await page.getByRole('button', { name: '查看已写入定义' }).click();
    await expect(page).toHaveURL(/studio\/model.*elementId=/);
    await expect(page.getByRole('button', { name: /· ServiceCatalog$/ })).toBeVisible();
  });

  test('数据映射可预览请求并跳到对象数据来源', async ({ page }) => {
    await openMenu(page, '使用与接入', '数据映射与路由');
    await expect(page.getByRole('tab', { name: '对象路由' })).toBeVisible();
    await page.getByRole('row', { name: /Incident/ }).getByRole('button', { name: '预览请求' }).click();
    await expect(page.getByText(/草稿范围按|查询浏览仍只使用当前上线集合/)).toBeVisible();
    await page.getByRole('row', { name: /Incident/ }).getByRole('button', { name: '查看绑定' }).click();
    await expect(page).toHaveURL(/studio\/model/);
    await expect(page.getByRole('button', { name: '数据来源' })).toBeVisible();
    await page.getByRole('button', { name: '数据来源' }).click();
    await expect(page.getByText('映射与实例路由分开保存。草稿修改须确认入稿，发布上线后查询浏览才改渠。')).toBeVisible();
    await openMenu(page, '使用与接入', '数据映射与路由');
    await expect(page.getByText(/当前上线集合 .+ · 对象 [1-9]/)).toBeVisible();
    await page.getByRole('tab', { name: /源端变更/ }).click();
    await page.getByRole('tab', { name: '调用记录' }).click();
    await page.getByRole('tab', { name: '连接登记' }).click();
    await expect(page.getByText('itsm-catalog')).toBeVisible();
    await expect(page.getByText('未联调').first()).toBeVisible();
  });

  test('对象路由覆盖可确认并清除，查询浏览仍用原上线渠道', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只在临时隔离草稿库中改路由');
    await openMenu(page, '语义建模', '本体模型');
    await page.getByRole('button', { name: /· Incident$/ }).click();
    await page.getByRole('button', { name: '数据来源' }).click();
    const status = page.locator('p').filter({ hasText: /^\s*草稿路由.*上线路由/ });
    await expect(status).toContainText('上线路由 api');
    const confirm = page.getByRole('button', { name: '确认入稿' });
    await page.getByRole('button', { name: '预览改为中台 SQL' }).click();
    await expect(status).toContainText('继承域默认');
    await confirm.click();
    await expect(status).toContainText('草稿路由 sql（对象覆盖）', { timeout: 15_000 });
    await expect(status).toContainText('上线路由 api');
    await page.getByRole('button', { name: '预览继承域默认' }).click();
    await confirm.click();
    await expect(status).toContainText('草稿路由 api（继承域默认）', { timeout: 15_000 });
    await expect(status).toContainText('上线路由 api');
  });

  test('概览与业务验证可按 GZ 样例核对并跳到审计', async ({ page }) => {
    await openMenu(page, '工作台', '概览');
    await expect(page.getByText('当前上线集合')).toBeVisible();
    await expect(page.getByRole('button', { name: '打开版本管理' })).toBeVisible({ timeout: 15_000 });
    await page.getByRole('button', { name: '执行分项检查' }).click();
    await expect(page.getByText(/^core_a ·/)).toBeVisible();
    await openMenu(page, '使用与接入', '业务验证');
    await expect(page.getByText('只验证已上线业务域')).toBeVisible();
    await expect(page.getByText('当前登录人')).toBeVisible();
    await page.getByRole('button', { name: '快捷：精确命中' }).click();
    await expect(page.getByText('GZ00000086').first()).toBeVisible();
    await page.getByRole('button', { name: '快捷：不存在不降级' }).click();
    await expect(page.getByText(/"found": false|未找到|found/).first()).toBeVisible();
    await page.getByRole('button', { name: '快捷：两跳' }).click();
    await expect(page.getByText('10002').first()).toBeVisible();
    const [partial] = await Promise.all([
      page.waitForResponse((res) => {
        if (!res.url().endsWith('/runtime/instance-graph') || !res.ok()) return false;
        const body = res.request().postDataJSON() as { start?: { id?: string } };
        return body.start?.id === 'GZ00000087';
      }),
      page.getByRole('button', { name: '快捷：缺码停' }).click(),
    ]);
    await expect(page.getByText('missing_key').first()).toBeVisible();
    await page.getByRole('button', { name: '查找此记录' }).click();
    await expectEvidenceAudit(page, (await partial.json()).traceId, /instance_graph.*missing_key/);
  });

  test('业务验证丢弃迟到的动作预览并只确认当前回执', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '仅在本机隔离样例中验证确认写');
    await page.goto('/#/service/verify?packageKey=itsm&scenarioKey=itsm-follow-up&capability=urge_incident');
    const preview = page.getByRole('button', { name: '预览动作' });
    const confirm = page.getByRole('button', { name: '确认提交' });
    const ticket = page.getByPlaceholder('原单号');
    await expect(preview).toBeEnabled();
    await expect(confirm).toBeDisabled();

    const previewPath = '**/api/v1/runtime/actions/urge_incident/preview';
    const captured = Promise.withResolvers<void>();
    const release = Promise.withResolvers<void>();
    await page.route(previewPath, async (route) => {
      const response = await route.fetch();
      captured.resolve();
      await release.promise;
      await route.fulfill({ response });
    }, { times: 1 });
    await preview.click();
    try {
      await captured.promise;
      await ticket.fill('GZ00000087');
    } finally {
      release.resolve();
    }
    await expect(preview).toBeEnabled();
    await expect(confirm).toBeDisabled();

    await ticket.fill('GZ00000086');
    const freshResponse = page.waitForResponse((response) => response.url().endsWith('/urge_incident/preview'));
    await preview.click();
    const previewed = await (await freshResponse).json();
    expect(previewed.data.outcome).toBe('preview_ok');
    await expect(confirm).toBeEnabled();
    await expect(page.getByText('confirmToken', { exact: true })).toHaveCount(0);

    const submitResponse = page.waitForResponse((response) => response.url().endsWith('/urge_incident/submit'));
    await confirm.click();
    const submitted = await submitResponse;
    const receipt = await submitted.json();
    expect(receipt.data.outcome).toBe('executed');
    const submittedBody = submitted.request().postDataJSON();
    const previewBody = (await freshResponse).request().postDataJSON();
    for (const field of ['clientKey', 'packageKey', 'params', 'scenarioKey']) {
      expect(submittedBody[field]).toEqual(previewBody[field]);
    }
    expect(submittedBody.releaseSetId).toBe(previewed.meta.releaseSetId);
    await expect(confirm).toBeDisabled();
    await page.getByRole('button', { name: '查找此记录' }).click();
    await expect(page.getByRole('tab', { name: '业务动作' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByPlaceholder('审计关键字')).toHaveValue(receipt.meta.auditTraceId);
    await expect(page.getByRole('row').filter({ hasText: receipt.meta.auditTraceId })).toHaveCount(2);
  });

  test('已关闭工单不能催办且拒绝可按追踪号查到', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '仅在本机隔离样例验证动作拒绝');
    await page.goto('/#/service/verify?packageKey=itsm&scenarioKey=itsm-follow-up&capability=urge_incident');
    const preview = page.getByRole('button', { name: '预览动作' });
    await expect(preview).toBeEnabled();
    await page.getByPlaceholder('原单号').fill('GZ00000021');
    const [response] = await Promise.all([
      page.waitForResponse((item) => item.url().endsWith('/urge_incident/preview')),
      preview.click(),
    ]);
    const receipt = await response.json();
    expect(receipt.data).toMatchObject({ outcome: 'rejected', reason: 'incident_closed' });
    expect(receipt.data).not.toHaveProperty('confirmToken');
    expect(receipt.meta.auditTraceId).toBeTruthy();
    await expect(page.getByText('工单已关闭，不能催办。')).toBeVisible();
    await expect(page.getByRole('button', { name: '确认提交' })).toBeDisabled();

    await page.getByRole('button', { name: '查找此记录' }).click();
    await expect(page.getByRole('tab', { name: '业务动作' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByPlaceholder('审计关键字')).toHaveValue(receipt.meta.auditTraceId);
    const row = page.getByRole('row').filter({ hasText: receipt.meta.auditTraceId });
    await expect(row).toHaveCount(1);
    await expect(row.getByText('incident_closed', { exact: true })).toBeVisible();
  });

  test('查询浏览按完整单号检视并展开局部图谱', async ({ page }) => {
    await openMenu(page, '使用与接入', '查询浏览');
    await expect(page.getByText('运行对象')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Incident · API' })).toBeVisible();
    await page.getByRole('button', { name: '预览请求' }).click();
    await expect(page.getByText(/按已上线的 api 通道.*预览不会执行请求/)).toBeVisible();
    const [listed] = await Promise.all([
      page.waitForResponse((res) => res.url().endsWith('/runtime/instance-lists') && res.ok()),
      page.getByRole('button', { name: '列出故障单' }).click(),
    ]);
    await expect(page.getByRole('columnheader', { name: '业务键' })).toBeVisible();
    await expect(page.getByText(/GZ0000008/).first()).toBeVisible();
    await page.getByRole('button', { name: '查看列表审计' }).click();
    await expectEvidenceAudit(page, (await listed.json()).traceId, /listed.*query_incidents/);
    await openMenu(page, '使用与接入', '查询浏览');
    await page.getByPlaceholder('完整业务键').fill('GZ00000086');
    const simulate = page.getByRole('checkbox', { name: '模拟 API 拒绝' });
    await simulate.check();
    const [failure] = await Promise.all([
      page.waitForResponse((res) => res.url().endsWith('/runtime/query-object') && res.status() === 502),
      page.getByRole('button', { name: /^查\s*询$/ }).click(),
    ]);
    await expect(page.getByText('模拟业务 API 拒绝，未改走其他渠道')).toBeVisible();
    await expect(page.getByRole('button', { name: '查看列表审计' })).toHaveCount(0);
    await page.getByRole('button', { name: '查看失败追踪' }).click();
    await expectEvidenceAudit(page, (await failure.json()).details.traceId, /get_incident.*adapter_error/);
    await openMenu(page, '使用与接入', '查询浏览');
    await simulate.uncheck();
    await page.getByPlaceholder('完整业务键').fill('GZ00000086');
    await page.getByRole('button', { name: /^查\s*询$/ }).click();
    await expect(page.getByRole('button', { name: '在审计中定位' })).toBeVisible();
    const [oneHop] = await Promise.all([
      page.waitForResponse((res) => res.url().endsWith('/runtime/instance-graph') && res.ok()),
      page.getByRole('button', { name: '展开 1 跳' }).click(),
    ]);
    await page.getByRole('button', { name: '查看路径审计' }).click();
    await expectEvidenceAudit(page, (await oneHop.json()).traceId, /instance_graph/);
    await openMenu(page, '使用与接入', '查询浏览');
    await page.getByPlaceholder('完整业务键').fill('GZ00000086');
    await page.getByRole('button', { name: /^查\s*询$/ }).click();
    await page.getByRole('button', { name: '展开 2 跳' }).click();
    const graph = page.getByRole('region', { name: '实例关系路径' });
    await expect(graph.getByRole('button', { name: /ORG-02/ })).toBeVisible();
    await graph.getByRole('button', { name: /10002/ }).click();
    await expect(page.getByPlaceholder('完整业务键')).toHaveValue('10002');
    await expect(page.getByText('employeeCode', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Incident · API' }).click();
    await page.getByPlaceholder('完整业务键').fill('GZ00000087');
    await page.getByRole('button', { name: /查\s*询/ }).click();
    await expect(page.getByText('GZ00000087').first()).toBeVisible();
    await page.getByRole('button', { name: '展开 2 跳' }).click();
    await expect(page.getByText('关系未绑定或缺少稳定业务键', { exact: false }).first()).toBeVisible();
    await page.getByPlaceholder('完整业务键').fill('000086');
    await page.getByRole('button', { name: /查\s*询/ }).click();
    await expect(page.getByText('请输入完整单号')).toBeVisible();
    await openMenu(page, '语义建模', '本体模型');
    await page.getByRole('button', { name: /· Incident$/ }).click();
    await page.getByRole('button', { name: '在查询浏览中打开' }).click();
    await expect(page).toHaveURL(/service\/query/);
    await expect(page.getByText('本页只读取当前上线集合。不提供自由 SQL，也不能选择渠道。')).toBeVisible();
  });

  test('版本管理打开只读集合，刷新及画布跳转保留集合', async ({ page }) => {
    await openMenu(page, '语义建模', '版本管理');
    await page.getByRole('button', { name: '查看只读模型' }).first().click();
    await expect(page).toHaveURL(/studio\/model.*releaseSetId=/);
    const pinned = new URLSearchParams(new URL(page.url()).hash.split('?')[1]).get('releaseSetId');
    expect(pinned).toBeTruthy();
    await page.reload();
    await expect(page.getByText('只读发布快照', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: '预览属性', exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: '打开关系画布' }).click();
    await expect(page).toHaveURL(/studio\/graph.*releaseSetId=/);
    expect(new URLSearchParams(new URL(page.url()).hash.split('?')[1]).get('releaseSetId')).toBe(pinned);
  });

  test('Core 画布可打开其他包的引用并保持发布集合只读', async ({ page }) => {
    await openMenu(page, '语义建模', '版本管理');
    await page.getByRole('button', { name: '查看只读模型' }).first().click();
    await expect(page).toHaveURL(/releaseSetId=/);
    const query = new URLSearchParams(new URL(page.url()).hash.split('?')[1]);
    const setId = query.get('releaseSetId');
    expect(setId).toBeTruthy();
    await page.goto(`/#/studio/graph?packageKey=core&mode=release&releaseSetId=${setId}`);
    const employeeLabel = page.getByText('Employee', { exact: true });
    const employee = page.locator('.x6-node').filter({ has: employeeLabel });
    await expect(employee).toHaveCount(1, { timeout: 15_000 });
    await employee.getByText('Employee', { exact: true }).first().click();
    await page.locator('p').filter({ hasText: '· assignedTo' }).getByRole('button', { name: '打开关系' }).click();
    await expect(page).toHaveURL(/packageKey=itsm/);
    await expect(page.getByText(/assignedTo · [1N]:[1NM]/)).toBeVisible();
    expect(new URLSearchParams(new URL(page.url()).hash.split('?')[1]).get('releaseSetId')).toBe(setId);
    await expect(page.getByRole('button', { name: '预览改基数' })).toHaveCount(0);
  });

  test('本地文本文件建模可取消预览、确认和整批撤销', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只在临时隔离草稿库中修改模型');
    await page.goto('/#/studio/ai?packageKey=itsm&task=create');
    const lines = [
      '对象：浏览器请假单 | ReviewLeave | leaveNo | 请假单号',
      '关系：ReviewLeave | leaveApplicant | 申请人 | core:Employee | N:1',
      '同义词：ReviewLeave | 请假申请',
    ];
    await page.locator('input[type=file]').setInputFiles({
      name: 'model.txt', mimeType: 'text/plain', buffer: Buffer.from(lines.join('\n')),
    });
    await expect(page.getByPlaceholder('粘贴已批准的建模材料')).toHaveValue(lines.join('\n'));
    await page.getByRole('button', { name: '一键生成候选' }).click();
    await expect(page.getByText(`原文片段：${lines[1]}`, { exact: true })).toBeVisible();
    await page.getByRole('button', { name: '预览入稿' }).click();
    await expect(page.getByText('未确认预览', { exact: true })).toBeVisible();
    await page.getByRole('button', { name: /取\s*消/, exact: true }).click();
    await expect(page.getByRole('button', { name: '查看已写入定义' })).toHaveCount(0);
    await page.getByRole('button', { name: '预览入稿' }).click();
    await page.getByRole('button', { name: '确认入稿' }).click();
    await expect(page.getByRole('button', { name: '查看已写入定义' })).toBeVisible();
    await page.getByRole('button', { name: '撤销本次采纳' }).click();
    await expect(page.getByText('已撤销本次采纳，仅影响草稿。')).toBeVisible();
    await expect(page.getByRole('button', { name: '查看已写入定义' })).toHaveCount(0);
    await openMenu(page, '语义建模', '本体模型');
    await expect(page.getByRole('button', { name: /· Incident$/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /· ReviewLeave$/ })).toHaveCount(0);
  });

  test('从版本跳到治理审计时沿用集合筛选', async ({ page }) => {
    await openMenu(page, '语义建模', '版本管理');
    await page.getByRole('button', { name: '按集合查审计' }).first().click();
    await expect(page).toHaveURL(/gov\/audit.*releaseSetId=/);
    await expect(page.getByRole('tab', { name: '治理变更' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('cell', { name: 'release.publish', exact: true }).first()).toBeVisible();
  });

  test('模型页选择对象后，画布与刷新保持同一定位', async ({ page }) => {
    await openMenu(page, '语义建模', '本体模型');
    await page.getByRole('button', { name: /· Incident$/ }).click();
    await expect(page.getByRole('heading', { name: /Incident|故障/ })).toHaveCount(1);
    await expect(page.getByRole('heading', { name: /Incident|故障/ })).toBeVisible();
    await expect(page.getByRole('columnheader', { name: '物理列' })).toBeVisible();
    await page.getByRole('button', { name: '查看样例' }).click();
    await expect(page.getByText('样例查看')).toBeVisible();
    await expect(page.getByText('GZ00000086').first()).toBeVisible();
    await expect(page.getByText(/缺少稳定处理人编码，停止跳转/)).toBeVisible();
    await page.keyboard.press('Escape');
    await openMenu(page, '语义建模', '关系画布');
    await expect(page.getByText('itsm · Incident')).toBeVisible({ timeout: 15_000 });
    await expect(page).toHaveURL(/elementId=/);
    await page.reload();
    await expect(page.getByText('itsm · Incident')).toBeVisible({ timeout: 15_000 });
  });

  test('草稿可确认删除未引用对象', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只在临时隔离草稿库中删除对象');
    await openMenu(page, '语义建模', '本体模型');
    await expect(page.getByRole('button', { name: /· Incident$/ })).toBeVisible();
    const create = page.locator('form').filter({ hasText: '新建对象' });
    await create.getByPlaceholder('localName').fill('ReviewGone');
    await create.getByPlaceholder('显示名').fill('评审删除');
    await create.getByPlaceholder('主键').fill('goneNo');
    await create.getByRole('button', { name: '预 览', exact: true }).click();
    await expect(page.getByText('未确认变更，草稿尚未写入。')).toBeVisible();
    await page.getByRole('button', { name: '确认入稿' }).click();
    await page.getByRole('button', { name: /· ReviewGone$/ }).click();
    await page.getByRole('button', { name: '规则' }).click();
    await page.getByRole('button', { name: '预览删除对象' }).click();
    await expect(page.getByText('未确认变更，草稿尚未写入。')).toBeVisible();
    await expect(page.getByRole('button', { name: /· ReviewGone$/ })).toBeVisible();
    await page.getByRole('button', { name: '确认入稿' }).click();
    await expect(page.getByRole('button', { name: /· ReviewGone$/ })).toHaveCount(0);
  });

  test('版本审阅可筛选变更并定位定义', async ({ page }) => {
    await openMenu(page, '语义建模', '版本管理');
    await expect(page.getByText(/当前上线：/)).toBeVisible();
    await expect(page.getByRole('button', { name: /相对当前上线|尚无上线基线/ })).toBeVisible();
    await expect(page.getByRole('button', { name: /新\s*增/ })).toBeVisible();
    await page.getByRole('button', { name: /新\s*增/ }).click();
    const locate = page.getByRole('button', { name: '定位定义' }).first();
    if (await locate.count()) {
      await locate.click();
      await expect(page).toHaveURL(/studio\/model/);
    } else {
      await expect(page.getByText(/没有待发布变更|筛选后没有匹配的变更/)).toBeVisible();
    }
  });

  test('版本只发布不切换，确认上线后恢复和撤销不改变运行指针', async ({ page }) => {
    test.skip(process.env.ONTOCORE_E2E_ISOLATED !== '1', '只在临时隔离库中发布和恢复');
    test.setTimeout(110_000);
    await prepareProperty(page);
    await page.getByRole('button', { name: '预览属性', exact: true }).click();
    await page.getByRole('button', { name: '确认入稿' }).click();
    await expect(page.getByRole('cell', { name: 'studioGapNote', exact: true })).toBeVisible({ timeout: 15_000 });
    const [current] = await Promise.all([
      page.waitForResponse((item) => item.url().endsWith('/runtime/current-release'), { timeout: 20_000 }),
      openMenu(page, '语义建模', '版本管理'),
    ]);
    expect(current.ok(), '版本管理应能读取夹具中已激活的集合').toBe(true);
    expect(await current.json()).toMatchObject({ pointerVersion: 1, releaseSetId: expect.any(String) });
    const active = page.locator('p').filter({ hasText: /^当前上线：/ });
    await expect(active).toContainText(/代次 [1-9]/, { timeout: 20_000 });
    const initial = await active.textContent();
    const tag = '99.1.0';
    await page.getByPlaceholder('发布标签').fill(tag);
    const [checked] = await Promise.all([
      page.waitForResponse((response) => response.request().method() === 'POST' && response.url().endsWith('/release-sets/validate')),
      page.getByRole('button', { name: '校验 Core + ITSM' }).click(),
    ]);
    expect(checked.ok()).toBe(true);
    expect(await checked.json()).toMatchObject({ blockPublish: false });
    await page.getByRole('button', { name: '只发布，暂不上线' }).click();
    let dialog = page.getByRole('dialog', { name: '确认发布联合版本' });
    await expect(dialog).toContainText(tag);
    const [published] = await Promise.all([
      page.waitForResponse((item) => item.url().endsWith('/release-sets/publish')),
      dialog.getByRole('button', { name: '确认发布' }).click(),
    ]);
    expect(published.ok()).toBe(true);
    const row = page.getByRole('row').filter({ has: page.getByRole('cell', { name: tag, exact: true }) });
    await expect(row).toContainText('已发布 · 待上线', { timeout: 20_000 });
    await expect(active).toHaveText(initial || '');
    await row.getByRole('button', { name: '上线此版本' }).click();
    dialog = page.getByRole('dialog', { name: '确认切换运行集合' });
    await expect(dialog).toContainText(tag);
    await dialog.getByRole('button', { name: '确认切换' }).click();
    await expect(active).toContainText(tag);
    const activated = await active.textContent();

    await openMenu(page, '语义建模', '本体模型');
    await page.getByRole('button', { name: /^草\s*稿$/ }).click();
    await page.getByRole('button', { name: /· Incident$/ }).click();
    const form = page.locator('form').filter({ hasText: '新增属性' });
    await form.getByPlaceholder('localName').fill('reviewRestoreNote');
    await form.getByPlaceholder('显示名').fill('恢复验收备注');
    await page.getByRole('button', { name: '预览属性', exact: true }).click();
    await page.getByRole('button', { name: '确认入稿' }).click();
    await expect(page.getByRole('cell', { name: 'reviewRestoreNote', exact: true })).toBeVisible();

    await openMenu(page, '语义建模', '版本管理');
    await expect(page.getByRole('status').filter({ hasText: '正在读取版本信息' })).toHaveCount(0, { timeout: 20_000 });
    await expect(active).toHaveText(activated || '');
    const [restore] = await Promise.all([
      page.waitForResponse((item) => item.url().includes('/restore-preview')),
      row.getByRole('button', { name: '恢复预览' }).click(),
    ]);
    expect(restore.ok(), '已有草稿差异应能恢复已发布历史').toBe(true);
    expect(await restore.json()).toMatchObject({ changeSetId: expect.any(String), conflicts: [] });
    await expect(page.getByText(/确认只改草稿，不切换运行集合/)).toBeVisible();
    await page.getByRole('button', { name: '确认恢复到草稿' }).click();
    await page.getByRole('button', { name: '撤销最近一次恢复' }).click();
    await expect(page.getByRole('button', { name: '撤销最近一次恢复' })).toHaveCount(0);
    await expect(active).toHaveText(activated || '');
  });

  test('窄屏模型工作台无横向溢出', async ({ page }) => {
    await openMenu(page, '语义建模', '本体模型');
    await page.getByRole('button', { name: /· Incident$/ }).click();
    await expect(page.getByRole('heading', { name: '编辑属性' })).toBeVisible();
    await page.setViewportSize({ width: 768, height: 900 });
    const dimensions = await page.evaluate(() => ({
      viewport: window.innerWidth,
      document: document.documentElement.scrollWidth,
      main: document.querySelector('[id="__vben_main_content"]')?.scrollWidth,
    }));
    expect(dimensions.document).toBeLessThanOrEqual(768);
    expect(dimensions.main).toBeLessThanOrEqual(768);
  });

  test('跨包引用只读，退出后清掉检视状态', async ({ page }) => {
    await openMenu(page, '语义建模', '本体模型');
    await page.getByRole('button', { name: /引自 core/ }).click();
    await expect(page.getByText('引自其他本体，请回到所属包修改。')).toHaveCount(1);
    await expect(page.getByText('引自其他本体，请回到所属包修改。')).toBeVisible();
    await expect(page.getByRole('button', { name: '预览属性', exact: true })).toHaveCount(0);
    await page.getByRole('button', { name: /· Incident$/ }).click();
    await page.keyboard.press('Alt+q');
    await expect(page.getByText('是否退出登录？')).toBeVisible();
    await page.getByRole('button', { name: /确\s*认/ }).click();
    await expect(page.locator('input[autocomplete="username"]')).toBeVisible({ timeout: 15_000 });
    await login(page);
    await openMenu(page, '语义建模', '本体模型');
    await expect(page.getByText('包检视器')).toBeVisible();
    await expect(page.getByText('引自其他本体，请回到所属包修改。')).toHaveCount(0);
  });
});
