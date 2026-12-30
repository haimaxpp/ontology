const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const path = require('node:path');
const url = pathToFileURL(path.join(__dirname,'../index.html')).href;

async function check(page) {
  await page.goto(url);
  await page.getByLabel('用户名').fill('engineer');
  await page.getByLabel('口令').fill('engineer');
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await page.locator('main').waitFor();
  const button = name => page.getByRole('button',{name,exact:true}).first();
  const click = name => button(name).click();
  const has = async text => page.getByText(text,{exact:false}).first().waitFor();
  assert.match(await page.locator('body').innerText(), /离线模拟/);
  await click('本体模型');
  await click('查看实例');
  await has('信息化部');
  await page.locator('dialog select').first().selectOption('GZ00000087');
  assert.match(await page.locator('dialog').innerText(), /缺少.*编码/);
  await page.keyboard.press('Escape');
  await click('关系画布');
  await page.locator('svg .node').first().waitFor();
  await click('AI 建模');
  await click('更新本体模型');
  await click('填入示例');
  await click('一键生成候选');
  await has('复用核心员工');
  await click('预览所选变更');
  const batch=page.getByRole('dialog');
  await batch.getByText('负责人',{exact:false}).first().waitFor();
  await batch.getByRole('button',{name:'确认写入草稿',exact:true}).click();
  await has('批次已写入草稿');
  assert.equal(await page.getByText('绑定结构',{exact:false}).count(),0,'文本示例不应生成物理绑定候选');
  await click('本体模型');
  await has('故障地点');
  await click('版本管理');
  await click('撤销最近变更');
  await has('暂无待发布变更');
  await click('业务验证');
  await click('查处理部门');
  await has('信息化部');
  await click('本人报障');
  await click('我要报障');
  await click('预览建单');
  await click('确认模拟提交');
  await has('已模拟建单');
  const receipt=page.locator('.answer').filter({hasText:'已模拟建单'});
  await receipt.locator('summary').click();
  await receipt.getByRole('button',{name:'查找此记录',exact:true}).click();
  await page.locator('.list-row').filter({hasText:'create_incident / submit'}).getByText('executed',{exact:true}).waitFor();
}
async function main(){
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome'});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:930},reducedMotion:'reduce'});
    page.setDefaultTimeout(3500);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',msg=>{ if(msg.type()==='error') errors.push(msg.text()); });
    page.on('request',r=>{if(/^https?:/.test(r.url())) errors.push(r.url());});
    try { await check(page); } finally {assert.deepEqual(errors,[]);}
    process.stdout.write('PASS offline studio, model and action flows\n');
  } finally { await browser.close(); }
}
main().catch(err=>{console.error(err); process.exitCode=1;});
