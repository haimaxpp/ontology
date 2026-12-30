const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const path=require('node:path');

async function check(page){
  const button=name=>page.getByRole('button',{name,exact:true}).first();
  const click=name=>button(name).click();
  const dialog=page.getByRole('dialog');
  const has=async (area,pattern)=>assert.match(await area.innerText(),pattern);
  const shot=async name=>{
    if(process.env.CAPTURE_SCHEMA!=='1') return;
    await page.locator('.toast').waitFor({state:'hidden',timeout:7000});
    await page.screenshot({path:path.join(__dirname,`screenshots/schema-${name}-1440.png`)});
  };
  const enterAiTables=async()=>{
    await click('AI 建模');
    const update=page.getByRole('button',{name:'更新本体模型',exact:true});
    if(await update.isVisible()) await update.click();
    const tab=page.getByRole('button',{name:'数据中台物理表',exact:true});
    if(await tab.isVisible()) await tab.click();
  };
  await page.goto(pathToFileURL(path.join(__dirname,'../index.html')).href);
  await page.getByLabel('口令').fill('engineer');await click('登录');await click('本体模型');
  await click('数据来源');await has(page.locator('.inspector'),/字段映射/);await has(page.locator('.inspector'),/未绑定/);
  assert.equal(await button('取数策略演练').count(),0,'不再提供取数策略演练入口');
  await click('为此对象选表');await has(dialog,/ws_order_instance/);await has(dialog,/属性与物理列/);
  await dialog.getByText('查看连接范围',{exact:true}).click();
  await has(dialog,/业务行读取 · 禁止/);await has(dialog,/仅元数据/);
  await dialog.getByText('查看连接范围',{exact:true}).click();
  await shot('binding');
  for(const width of [320,375,768,1024,1440,1920]){
    await page.setViewportSize({width,height:930});
    assert.ok(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1),`mapping width ${width}`);
  }
  await page.setViewportSize({width:1440,height:930});
  await click('取消');await click('数据来源');
  await has(page.locator('.inspector'),/未引用中台表/);
  await enterAiTables();
  await page.getByRole('checkbox',{name:/ws_order_instance/}).check();
  await click('一键生成候选');await click('预览所选变更');await click('取消');
  await click('本体模型');await click('数据来源');await has(page.locator('.inspector'),/未引用中台表/);
  await enterAiTables();await click('预览所选变更');await click('确认写入草稿');
  await click('查看已写入的本体 →');await click('数据来源');
  await has(page.locator('.inspector'),/assignment_to/);await has(page.locator('.inspector'),/已映射/);
  await click('编辑字段绑定');await dialog.getByLabel('assigneeEmployeeCode 对应物理列').waitFor();await click('取消');
  await click('版本管理');await click('执行分项检查');assert.ok(await button('只发布，暂不上线').isEnabled());
  await click('本体模型');await click('模拟采集失败');await has(page.locator('.inspector'),/保留上次完整快照/);
  await click('版本管理');await click('撤销最近变更');await click('本体模型');await click('数据来源');
  await click('为此对象选表');await click('重试采集');await click('预览绑定');await click('确认写入草稿');
  await enterAiTables();
  await page.getByRole('checkbox',{name:/ws_order_instance/}).check();
  await click('一键生成候选');
  await click('本体模型');await click('模拟字段变化');await has(page.locator('.inspector'),/assignedTo/);await has(page.locator('.inspector'),/列已失效/);await shot('drift');
  await click('概览');
  assert.equal(await page.locator('.source-alert-grid').count(),0,'源端告警不在两个区域重复');
  assert.match(await page.locator('.source-center').innerText(),/发现 1 项目录观测变化 · 1 项阻断/);
  assert.equal(await page.locator('.tasks button').filter({hasText:'ws_order_instance'}).count(),1,'结构告警在待处理只列一次');
  await page.getByRole('button',{name:'执行分项检查',exact:true}).click();
  assert.match(await page.locator('.release-summary').innerText(),/有阻断项/);
  await click('AI 建模');await click('更新本体模型');await has(page.locator('.source-picker'),/S2/);
  assert.ok(await button('预览所选变更').isDisabled());
  await page.getByText(/当前列表仍属于原批次/).waitFor();
  await click('一键生成候选');
  await page.getByText('新增属性 · 关注人',{exact:true}).waitFor();
  await click('清除材料和生成记录');
  await click('版本管理');await click('执行分项检查');assert.ok(await button('只发布，暂不上线').isDisabled());
  await click('概览');await page.locator('.tasks button').filter({hasText:'ws_order_instance'}).click();
  await click('修复绑定');await has(dialog,/对应已有属性 assigneeEmployeeCode/);await click('预览绑定');await has(dialog,/重新绑定/);
  await dialog.getByLabel('assigneeEmployeeCode 对应物理列').selectOption('assignment_user_id');await click('预览绑定');await click('确认写入草稿');
  await has(page.locator('.inspector'),/结构一致/);
  await page.keyboard.press('Escape');await click('查看实例');await has(dialog,/业务 API/);await page.keyboard.press('Escape');
  await click('版本管理');await click('撤销最近变更');await click('执行分项检查');assert.ok(await button('只发布，暂不上线').isDisabled());
  await click('本体模型');await click('数据来源');await click('修复绑定');await dialog.getByLabel('assigneeEmployeeCode 对应物理列').selectOption('assignment_user_id');
  await click('预览绑定');await click('确认写入草稿');await click('版本管理');await click('执行分项检查');
  await click('只发布，暂不上线');await click('确认发布快照');await click('本体模型');
  await page.getByLabel('模型版本').selectOption('SET-033');await click('数据来源');
  await has(page.locator('.inspector'),/assignment_user_id/);assert.equal(await button('模拟字段变化').count(),0);
  await click('返回草稿');await click('AI 建模');await click('更新本体模型');
  await page.getByLabel('目标本体').selectOption('itsm');
  await page.getByRole('checkbox',{name:/sc_catalog/}).check();
  await click('一键生成候选');await click('预览所选变更');await click('确认写入草稿');
  await click('查看已写入的本体 →');await click('数据来源');
  await has(page.locator('.inspector'),/sc_catalog/);await has(page.locator('.inspector'),/暂无实例源/);
  await click('操作审计');await click('治理变更');await has(page.locator('main'),/检测表结构/);
}
(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome'});
  try{
    const errors=[],page=await browser.newPage({viewport:{width:1440,height:930},reducedMotion:'reduce'});
    page.setDefaultTimeout(4000);
    page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(/^https?:/.test(r.url())) errors.push(r.url());});
    try{await check(page);}finally{assert.deepEqual(errors,[]);}
    process.stdout.write('PASS offline schema, drift, release and AI flows\n');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
