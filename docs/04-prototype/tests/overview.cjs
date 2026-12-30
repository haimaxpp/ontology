const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const path=require('node:path');

async function check(page){
  const button=name=>page.getByRole('button',{name,exact:true}).first();
  const click=name=>button(name).click();
  await page.goto(pathToFileURL(path.join(__dirname,'../index.html')).href);
  await page.getByLabel('口令').fill('engineer');await click('登录');
  await page.locator('main').waitFor();

  // Overview: compact single-source strip, actionable release check, truthful list ordering.
  assert.equal(await page.locator('.source-alert-grid').count(),0,'源端告警只在待处理集中列出');
  assert.match(await page.locator('.source-center').innerText(),/当前没有待核对变化/);
  assert.match(await page.locator('.source-center').innerText(),/查看数据映射与路由/);
  assert.equal(await page.getByText('按影响排序',{exact:true}).count(),0,'不再宣称未实现的排序');
  const release=page.locator('.release-summary');
  assert.match(await release.innerText(),/尚未检查/);
  const box=await release.boundingBox();
  assert.ok(box&&box.y+box.height<=900,'发布检查位于 1440×900 首屏内');

  // Enter the AI workspace, return to Overview, and use the pending KPI: it must land on the task list.
  await click('AI 建模');await click('更新本体模型');
  await page.locator('.ai-source').waitFor();
  await page.getByRole('button',{name:'概览',exact:true}).first().click();
  await page.locator('.inventory button').filter({hasText:'待审候选'}).click();
  await page.locator('.ai-task-list').waitFor();
  assert.equal(await page.locator('.ai-source').count(),0,'待审候选 KPI 应回到 AI 任务列表');

  // Accept a batch: task state and pending KPI must agree, and release check must refresh on demand.
  await click('更新本体模型');
  await page.getByRole('checkbox',{name:/ws_order_instance/}).check();
  await click('一键生成候选');await click('预览所选变更');
  await page.getByRole('button',{name:'确认写入草稿',exact:true}).click();
  await click('AI 建模');
  const tasks=await page.locator('.ai-task-list').innerText();
  assert.doesNotMatch(tasks,/待审阅/,'可采纳候选全部入稿后不再待审阅');
  assert.match(tasks,/已入稿/);
  await click('概览');
  assert.match(await page.locator('.inventory').innerText(),/0\s*待审候选/);
  assert.match(await page.locator('.release-summary').innerText(),/1 项净变更/);
  await page.getByRole('button',{name:'执行分项检查',exact:true}).click();
  assert.match(await page.locator('.release-summary').innerText(),/样例检查通过/);
  assert.doesNotMatch(await page.locator('.release-summary').innerText(),/尚未检查/);

  // Unreleased-change KPI opens the draft review directly.
  await page.locator('.inventory button').filter({hasText:'未上线变更'}).click();
  await page.getByRole('heading',{name:'本次待发布差异'}).waitFor();
}

(async()=>{
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome'});
  try{
    const errors=[],page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'});
    page.setDefaultTimeout(5000);
    page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(/^https?:/.test(r.url())) errors.push(r.url());});
    try{await check(page);}finally{assert.deepEqual(errors,[]);}
    process.stdout.write('PASS overview landing, pending state and release check\n');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
