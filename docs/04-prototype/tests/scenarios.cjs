const assert=require('node:assert/strict');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const url=pathToFileURL(path.join(__dirname,'../index.html')).href;
function controls(page){
  const button=(name,root=page)=>root.getByRole('button',{name,exact:true}).first();
  const click=(name,root)=>button(name,root).click();
  const nav=name=>click(name,page.getByRole('navigation'));
  const text=(label,root=page)=>root.getByText(label,{exact:false}).filter({visible:true}).last().waitFor();
  const dialog=page.getByRole('dialog'), preview=page.locator('.action-box');
  const ask=async q=>{await page.getByRole('textbox',{name:'业务问题'}).fill(q);await click('发送');};
  const enterAiUpdate=async()=>{
    await nav('AI 建模');
    const update=page.getByRole('button',{name:'更新本体模型',exact:true});
    if(await update.isVisible()) await update.click();
  };
  const enterAiFile=async()=>{
    await enterAiUpdate();
    const tab=page.getByRole('button',{name:'本地文件与文本',exact:true});
    if(await tab.isVisible()) await tab.click();
  };
  const openLatestAiTask=async()=>{
    await nav('AI 建模');
    const view=page.getByRole('button',{name:/查看批次/}).first();
    if(await view.isVisible()) await view.click();
  };
  return {button,click,nav,text,dialog,preview,ask,enterAiUpdate,enterAiFile,openLatestAiTask};
}
async function versions(page){
  const {button,click,nav,text,dialog,preview,ask}=controls(page);
  await nav('关系画布');await click('处理人 N:1',page.locator('.stage'));await click('编辑关系');
  await dialog.getByLabel('关系绑定').selectOption('');await click('预览变更',dialog);await click('确认写入草稿',dialog);
  await nav('版本管理');await click('执行分项检查');await text('存在阻断项');assert.equal(await button('只发布，暂不上线').isEnabled(),false);
  await nav('业务验证');await click('查处理部门');await text('所属部门为信息化部');
  await nav('版本管理');await click('撤销最近变更');
  await nav('关系画布');await click('处理人 N:1',page.locator('.stage'));await click('删除关系');
  await click('预览变更',dialog);await click('确认写入草稿',dialog);
  await nav('版本管理');await click('执行分项检查');
  await click('定位处理人原定义',page.getByRole('region',{name:'候选分项检查'}));
  await text('只读快照');await text('itsm:assignedTo',page.locator('.inspector'));
  await nav('版本管理');await click('撤销最近变更');
  await nav('本体模型');await page.getByRole('searchbox',{name:'全局搜索'}).fill('故障单 / 标题');await page.keyboard.press('Enter');
  await page.locator('.list-row.match').getByText('title',{exact:true}).waitFor();
  await click('导入');
  const newType={localName:'Service',label:'服务目录',primaryKey:'code',properties:[{name:'code',required:true}]};
  const field=dialog.getByRole('textbox',{name:'结构 JSON'});
  await field.fill(JSON.stringify({packageKey:'itsm',objectTypes:[newType],linkTypes:[{localName:'Service',label:'歧义',from:'itsm:Incident',to:'itsm:Service',cardinality:'N:1'}]}));
  await click('预览变更',dialog);await text('限定名冲突',dialog);
  await field.fill(JSON.stringify({packageKey:'itsm',objectTypes:[newType]}));await click('预览变更',dialog);await text('服务目录',dialog);
  await field.press('Control+Enter');assert.equal(await dialog.isVisible(),true);
  await click('确认写入草稿',dialog);
  await nav('版本管理');assert.equal(await button('只发布，暂不上线').isEnabled(),false);
  await click('执行分项检查');await click('只发布，暂不上线');await text('本次待发布变更',dialog);
  assert.equal(await page.getByText('SET-033',{exact:true}).count(),0);
  await click('确认发布快照',dialog);await text('SET-033');await text('当前上线 v0.3.2');
  await page.locator('.release-set').filter({hasText:'SET-033'}).click();
  await click('查看只读模型');await text('只读快照');assert.equal(await button('导入').isEnabled(),false);
  await nav('业务验证');const exactReplies=page.locator('.answer').filter({hasText:'GZ00000086 · VPN 连上后立刻断开'});
  await ask('催办记录：GZ00000086');await exactReplies.first().waitFor();
  assert.equal(await preview.count(),0);
  await click('原单催办');await click('催办故障单');await preview.waitFor();
  await ask('查 GZ00000086 是否已解决');await text('GZ00000086 · 处理中');
  await preview.waitFor();
  await nav('版本管理');await page.locator('.release-set').filter({hasText:'SET-033'}).click();
  await click('上线此版本');await dialog.getByLabel('模拟制品缺失').check();await click('确认切换',dialog);
  await text('保留当前运行集合',dialog);await text('当前上线 v0.3.2');
  await click('取消',dialog);await nav('操作审计');await click('治理变更');
  await text('blocked',page.locator('.list-row').filter({hasText:'整体切换 · 制品缺失'}));
  await nav('业务验证');await preview.waitFor();
  assert.equal(await preview.getByRole('button',{name:'重新预览',exact:true}).isVisible(),false);
  await nav('版本管理');await page.locator('.release-set').filter({hasText:'SET-033'}).click();
  await click('上线此版本');await click('确认切换',dialog);await text('当前上线 v0.3.3');
  await page.locator('.release-set').filter({hasText:'SET-032'}).click();
  await click('切回上线');await click('确认切换',dialog);
  await nav('业务验证');await text('预览已失效',preview);await click('重新预览',preview);
  await click('确认模拟提交',preview);await text('已模拟催办');
  await click('催办故障单');await text('还需等待');
  await ask('催办 GZ00000021');await text('不可催办');
  await page.locator('.answer').filter({hasText:'不可催办'}).locator('summary').click();
  await click('查找此记录',page.locator('.answer').filter({hasText:'不可催办'}));
  await text('不可催办',page.getByRole('region',{name:'审计详情'}));
  await nav('业务验证');await ask('查 GZ00000000');await text('未转向相似检索');
}
async function actions(page){
  const {nav,click,text,ask,preview}=controls(page);
  await nav('业务验证');
  assert.equal(await page.getByLabel('模拟身份',{exact:true}).count(),0);
  await click('本人报障');await ask('催办 GZ00000086');await text('当前场景不允许催办');
  await click('我要报障');await click('预览建单');await ask('不需要建单');await text('已取消，没有提交');assert.equal(await preview.count(),0);
  await click('我要报障');await click('预览建单');
  await preview.getByRole('button',{name:'确认模拟提交'}).evaluate(el=>{el.click();el.click();});
  await text('已模拟建单');await nav('操作审计');
  assert.equal(await page.locator('.list-row').filter({hasText:'create_incident / submit'}).filter({hasText:'executed'}).count(),1);
}
async function actionEditing(page){
  const {click,nav,text,dialog}=controls(page);
  const inspector=page.locator('.inspector');
  await nav('本体模型');await click('运维域包详情');await page.locator('.tree .tree-item').filter({hasText:'故障单'}).click();
  await click('规则',inspector);
  await text('实现接口：',inspector);
  await text('形状约束 · SHACL',inspector);
  await text('必填属性（3）',inspector);
  assert.equal(await inspector.getByText('sh:NodeShape').count(),0,'规则页不再直接铺原始 SHACL');
  assert.equal(await inspector.getByText('共享接口').count(),0);
  assert.equal(await page.locator('.tree').getByText('共享接口').count(),0,'树底部不再单列共享接口');
  await click('动作',inspector);
  await text('函数只读即调即出',inspector);
  assert.equal(await inspector.getByRole('button',{name:'＋ 新增函数',exact:true}).count(),1);
  assert.equal(await inspector.getByRole('button',{name:'＋ 新增动作',exact:true}).count(),1);
  assert.equal(await inspector.locator('.list-row').getByRole('button',{name:'编辑',exact:true}).count(),6);
  await inspector.locator('.list-row').filter({hasText:'get_incident'}).getByRole('button',{name:'编辑',exact:true}).click();
  await click('预览变更',dialog);
  await dialog.locator('summary').click();
  assert.doesNotMatch(await dialog.innerText(),/itsm_ops|允许角色|"roles"/);
  await click('取消',dialog);
  // 新增函数
  await click('＋ 新增函数',inspector);
  assert.equal(await dialog.getByLabel('允许角色').count(),0);
  await dialog.getByLabel('能力标识').fill('count_incidents');
  await dialog.getByLabel('显示名').fill('统计工单');
  await dialog.getByLabel('参数').fill('ticketNo|文本|故障单号');
  await click('预览变更',dialog);await text('新增函数 · count_incidents');
  assert.doesNotMatch(await dialog.innerText(),/itsm_ops|允许角色|"roles"/);
  await click('确认写入草稿',dialog);await text('已写入草稿');
  let row=inspector.locator('.list-row').filter({hasText:'count_incidents'});await text('统计工单',row);
  // 编辑函数
  await row.getByRole('button',{name:'编辑',exact:true}).click();
  await dialog.getByLabel('显示名').fill('统计故障单');
  await click('预览变更',dialog);await click('确认写入草稿',dialog);
  row=inspector.locator('.list-row').filter({hasText:'count_incidents'});await text('统计故障单',row);
  // 删除函数
  await row.getByRole('button',{name:'删除',exact:true}).click();
  await text('从草稿删除「统计故障单」');await click('预览变更',dialog);await click('确认写入草稿',dialog);
  assert.equal(await inspector.locator('.list-row').filter({hasText:'count_incidents'}).count(),0);
  // 新增动作走预览字段（前置条件 + 风险级），再取消
  await click('＋ 新增动作',inspector);
  await dialog.getByLabel('能力标识').fill('escalate_incident');
  await dialog.getByLabel('显示名').fill('升级故障单');
  await dialog.getByLabel('前置条件').fill('对象处于可升级状态|通过');
  await dialog.getByLabel('风险级').selectOption('L2');
  await click('取消',dialog);
  assert.equal(await inspector.locator('.list-row').filter({hasText:'escalate_incident'}).count(),0);
}
async function canvas(page){
  const {nav,click,text,dialog}=controls(page);
  await nav('关系画布');const stage=page.locator('.stage');
  await page.getByLabel('画布范围').selectOption('');await click('员工',stage);
  await page.getByLabel('画布范围').selectOption('itsm');await text('引自主数据 · 只读');
  assert.equal(await page.getByRole('button',{name:'＋ 新增属性',exact:true}).count(),0);
  await page.getByLabel('画布范围').selectOption('');await click('连线建关系');await click('故障单',stage);await click('组织',stage);
  await dialog.getByLabel('发布标识').fill('aboutOrg');await dialog.getByLabel('显示名').fill('关联组织');
  await click('预览变更',dialog);await click('确认写入草稿',dialog);await text('关联组织',page.locator('.inspector'));
  await click('放大');const view=await stage.getAttribute('viewBox');await click('适应画布');assert.notEqual(await stage.getAttribute('viewBox'),view);
  const node=stage.getByRole('button',{name:'故障单',exact:true});
  const box=await node.boundingBox();const position=await node.getAttribute('transform');
  await page.mouse.move(box.x+box.width/2,box.y+box.height/2);await page.mouse.down();await page.mouse.move(box.x+box.width/2+23,box.y+box.height/2-42,{steps:4});await page.mouse.up();
  assert.notEqual(await node.getAttribute('transform'),position);
  await nav('本体模型');await text('关联组织',page.locator('.inspector'));
  await nav('关系画布');await click('连线建关系');await stage.getByRole('button',{name:'故障单',exact:true}).press('Enter');
  await text('选择目标对象',page.locator('.keybar'));
  const version=page.getByLabel('模型版本');await version.selectOption('SET-032');
  await text('只读快照');await page.getByRole('button',{name:'连线建关系',exact:true}).waitFor();
  await page.getByLabel('画布范围').selectOption('');
  await stage.getByRole('button',{name:'组织',exact:true}).press('Enter');
  assert.equal(await dialog.count(),0,'切至快照取消未完成的连线，并保持只读');
  assert.equal(await page.getByRole('button',{name:'连线建关系',exact:true}).isEnabled(),false);
  await version.selectOption('');assert.equal(await page.getByRole('button',{name:'连线建关系',exact:true}).isEnabled(),true);
}
async function onboarding(page){
  const {click,nav,text,dialog,openLatestAiTask}=controls(page);
  const menu=page.getByRole('navigation');assert.equal(await menu.getByRole('button').count(),9);
  for(const label of ['本体空间','空间与权限','实体解析','指标','自动评测']) assert.equal(await menu.getByRole('button',{name:label,exact:true}).count(),0);
  async function openItsm(){
    await nav('本体模型');await click('运维域包详情');
    await text('运行场景',page.locator('.inspector'));
  }
  await openItsm();
  await click('去验证',page.locator('.list-row').filter({hasText:'本人报障'}));await text('itsm-self-service');
  await openItsm();await click('用材料一键建模 →');
  await page.getByLabel('上传文本材料').setInputFiles({name:'domain.txt',mimeType:'text/plain',buffer:Buffer.from('故障单记录故障地点。服务目录由员工负责。')});
  await text('domain.txt');await click('一键生成候选');
  assert.equal(await page.getByLabel('目标本体').inputValue(),'itsm');
  assert.equal(await page.getByLabel('目标本体').locator('option[value=oa]').count(),0);
  await page.getByRole('checkbox',{name:'新对象 · 服务目录',exact:true}).uncheck();
  await click('预览所选变更');await text('须与对象一起写入');assert.equal(await dialog.count(),0);
  await click('选择全部可采纳');await click('预览所选变更');await click('取消',dialog);
  await nav('版本管理');await text('暂无待发布变更');
  await openLatestAiTask();await click('预览所选变更');await click('确认写入草稿',dialog);await text('批次已写入草稿');
  await click('一键生成候选');await text('已存在 · 可复用');
  await nav('版本管理');await click('撤销最近变更');await text('暂无待发布变更');
  await nav('AI 建模');await click('查看批次 #1');
  await text('可采纳');
  await click('选择全部可采纳');
  const previewButton=page.getByRole('button',{name:'预览所选变更',exact:true});
  const priorText=await page.getByRole('textbox',{name:'业务材料'}).inputValue();
  await page.getByLabel('上传文本材料').setInputFiles({name:'same-text.txt',mimeType:'text/plain',buffer:Buffer.from(priorText)});
  await text('same-text.txt');assert.equal(await previewButton.isEnabled(),false,'换了材料来源，需重新生成或明确回到旧批次');
  await page.locator('.run-history summary').click();await page.getByRole('button',{name:/批次 #1/}).click();
  await page.evaluate(()=>{
    const read=File.prototype.arrayBuffer;
    File.prototype.arrayBuffer=function(){
      File.prototype.arrayBuffer=read;
      return new Promise(resolve=>{window.finishMaterialRead=async()=>resolve(await read.call(this));});
    };
  });
  await page.getByLabel('上传文本材料').setInputFiles({name:'replacement.txt',mimeType:'text/plain',buffer:Buffer.from('补充材料')});
  await text('正在读取');assert.equal(await previewButton.isEnabled(),false);
  await click('清除材料和生成记录');
  await page.evaluate(()=>window.finishMaterialRead());
  await text('还没有建模任务');
  assert.equal(await page.getByRole('textbox',{name:'业务材料'}).count(),0);
}
async function handoffs(page){
  const {click,nav,text,dialog,enterAiFile}=controls(page);
  await click('缺码 故障单 → 处理人 GZ00000087 仅返回姓名，不能确定部门 ›');
  await page.keyboard.press('Escape');await nav('概览');await click('查看实例 →');
  assert.equal(await dialog.getByLabel('故障单号').inputValue(),'GZ00000086');
  await page.keyboard.press('Escape');await nav('业务验证');await click('主数据');await click('主数据目录');
  await nav('本体模型');await click('动作');await click('在运行集合中验证 →');await text('itsm-ops-inquire');
  await enterAiFile();await page.getByRole('textbox',{name:'业务材料'}).fill('服务目录');
  await click('一键生成候选');await click('一键生成候选');
  await click('预览所选变更');await click('确认写入草稿',dialog);await click('查看已写入的本体 →');
  await text('ServiceCatalog',page.locator('.inspector'));
  await nav('AI 建模');await click('查看批次 #1');
  await text('已存在 · 可复用');
  assert.equal(await page.getByRole('button',{name:'预览所选变更'}).isEnabled(),false);
  await nav('概览');const summary=page.locator('.space').filter({has:page.getByRole('button',{name:'运维域 itsm',exact:true})});
  const count=await summary.locator('small').first().innerText();
  await nav('版本管理');await page.locator('.release-set').first().click();await click('查看只读模型');await nav('概览');
  assert.equal(await summary.locator('small').first().innerText(),count);
}
async function domainDrafts(page){
  const {button,click,nav,text,dialog,enterAiFile}=controls(page);
  async function create(label,key){
    await click('新建业务域');
    await dialog.getByLabel('业务域名称').fill(label);
    await dialog.getByLabel('包键').fill(key);
    await dialog.getByLabel('维护方').fill('业务建模组');
    await click('创建域草稿',dialog);
  }
  await nav('本体模型');await create('OA 请假域','oa');
  await text('隔离草稿 · 未运行',page.locator('.inspector'));
  const inspector=page.locator('.inspector');
  await text('业务建模组',inspector);await text('主数据',inspector);
  assert.equal(await inspector.getByRole('heading',{name:'OA 请假域 oa'}).evaluate(el=>el===document.activeElement),true);
  assert.equal(await inspector.getByRole('button',{name:'去验证'}).count(),0);
  await click('用材料一键建模 →');assert.equal(await page.getByLabel('目标本体').inputValue(),'oa');
  await nav('本体模型');await click('手工建第一个对象');
  await dialog.getByLabel('发布标识').fill('LeaveRequest');
  await dialog.getByLabel('显示名',{exact:true}).fill('请假单');
  await dialog.getByLabel('业务主键').fill('leaveNo');
  await dialog.getByLabel('主键显示名').fill('请假单号');
  await click('预览变更',dialog);await click('确认写入草稿',dialog);await text('LeaveRequest',inspector);
  await nav('关系画布');await page.getByLabel('画布范围').selectOption('oa');
  await text('请假单',page.locator('.stage'));
  await text('隔离域',page.locator('.keybar'));
  await nav('本体模型');await click('请假单 LeaveRequest',page.locator('.tree'));
  assert.equal(await inspector.getByRole('button',{name:'查看实例'}).count(),0);
  assert.equal(await inspector.getByRole('button',{name:'查询浏览'}).count(),0);
  await click('动作',inspector);
  assert.equal(await inspector.getByRole('button',{name:'在运行集合中验证 →'}).count(),0);
  await click('规则',inspector);await text('形状约束 · SHACL',inspector);await text('必填属性（1）',inspector);await text('leaveNo',inspector);
  await enterAiFile();
  const input=page.getByRole('textbox',{name:'业务材料'});
  const material='对象：采购申请 | PurchaseRequest | requestNo | 申请单号\n关系：PurchaseRequest | requester | 申请人 | core:Employee | N:1';
  await input.fill(material);await create('采购域','procurement');
  assert.equal(await input.inputValue(),material);
  assert.equal(await page.getByLabel('目标本体').inputValue(),'procurement');
  await click('一键生成候选');assert.equal(await page.locator('.review-totals b').first().innerText(),'2');
  await click('预览所选变更');await click('确认写入草稿',dialog);await click('查看已写入的本体 →');
  await text('PurchaseRequest',inspector);
  await nav('关系画布');
  const graphScope=page.getByLabel('画布范围');
  const employee=page.locator('.stage').getByRole('button',{name:'员工',exact:true});
  assert.equal(await graphScope.inputValue(),'procurement');
  await employee.press('Enter');await text('引自主数据 · 只读',inspector);
  await click('去主数据',inspector);await nav('关系画布');
  assert.notEqual(await graphScope.inputValue(),'procurement','Core 检视器不能保持在隔离域画布');
  await graphScope.selectOption('procurement');await employee.press('Enter');
  assert.equal(await inspector.getByRole('button',{name:'＋ 新增属性'}).count(),0);
  await nav('本体模型');await create('重名域','oa');await text('包键已存在',dialog);await click('取消',dialog);
  await enterAiFile();
  const target=page.getByLabel('目标本体');
  await page.getByLabel('上传文本材料').setInputFiles({name:'procurement.md',mimeType:'text/markdown',buffer:Buffer.from(material)});
  await text('procurement.md');
  await create('重名域','oa');await text('包键已存在',dialog);await click('取消',dialog);
  assert.equal(await target.inputValue(),'procurement');
  assert.equal(await input.inputValue(),material);
  await create('资产域','asset_ops');await text('procurement.md');
  assert.equal(await target.inputValue(),'asset_ops');
  assert.equal(await input.inputValue(),material);
  assert.equal(await page.getByRole('button',{name:'预览所选变更',exact:true}).isEnabled(),false);
  await nav('版本管理');await click('撤销最近变更');
  await click('执行分项检查');await text('暂无待发布变更');
  assert.equal(await button('只发布，暂不上线').isEnabled(),false);
  await text('隔离域变更');
  await enterAiFile();await page.getByLabel('目标本体').selectOption('itsm');
  await page.getByRole('textbox',{name:'业务材料'}).fill('故障单记录故障地点。');
  await click('一键生成候选');await click('预览所选变更');await click('确认写入草稿',dialog);
  await nav('版本管理');await click('执行分项检查');
  await nav('本体模型');await create('对账域','recon');
  await nav('版本管理');await click('撤销最近变更');
  await click('只发布，暂不上线');
  assert.doesNotMatch(await dialog.innerText(),/采购域|OA 请假域/);
  await click('确认发布快照',dialog);await text('SET-033');
  await click('撤销最近变更');await text('撤销');
  await nav('本体模型');await text('请假单',page.locator('.tree'));
  assert.equal(await page.locator('.tree').getByText('采购申请',{exact:true}).count(),0);
  await nav('版本管理');await page.locator('.release-set').filter({hasText:'SET-033'}).click();await click('查看只读模型');
  assert.equal(await page.getByRole('button',{name:'新建业务域',exact:true}).isEnabled(),false);
  assert.equal(await page.locator('.tree').getByText('采购域',{exact:true}).count(),0);
  await nav('AI 建模');await text('AI 建模只在草稿中使用');
  assert.equal(await target.count(),0);assert.equal(await input.count(),0);
  await click('返回草稿');await enterAiFile();assert.equal(await input.inputValue(),'故障单记录故障地点。');
  await nav('业务验证');assert.equal(await page.getByRole('button',{name:'采购域',exact:true}).count(),0);
}
async function releaseReview(page){
  const {click,nav,text,dialog,button,enterAiFile}=controls(page);
  const review=page.getByRole('region',{name:'变更审阅'});
  const field=page.getByRole('textbox',{name:'业务材料'});
  async function accept(material){
    await enterAiFile();await field.fill(material);
    await click('一键生成候选');await click('预览所选变更');await click('确认写入草稿',dialog);
    await nav('版本管理');
  }
  await nav('版本管理');await text('基线 SET-032',review);
  await accept('故障单记录故障地点。');
  await text('故障地点',review);await text('itsm:Incident',review);
  await click('执行分项检查');await click('只发布，暂不上线');await text('基线 SET-032',dialog);
  await click('确认发布快照',dialog);await text('当前上线 v0.3.2');await text('基线 SET-033',review);
  await accept('服务目录。');await text('服务目录',review);
  assert.doesNotMatch(await review.innerText(),/故障地点/);
  await page.getByLabel('变更类型').selectOption('删除');await text('无匹配变更',review);
  await page.locator('.release-set').filter({hasText:'SET-033'}).click();await text('基线 SET-032',review);await text('故障地点',review);
  assert.doesNotMatch(await review.innerText(),/服务目录|隔离域变更/);
  await click('定位已发布定义',review);await text('只读快照');
  assert.equal(await button('导入').isEnabled(),false);
  await nav('版本管理');await click('返回待发布差异',review);
  await text('基线 SET-033',review);await text('服务目录',review);
  await click('定位草稿定义',review);await text('服务目录',page.locator('.inspector'));
  await click('规则',page.locator('.inspector'));await click('删除对象',page.locator('.inspector'));
  await click('预览变更',dialog);await click('确认写入草稿',dialog);
  await nav('版本管理');await text('暂无待发布变更',review);
  await click('执行分项检查');assert.equal(await button('只发布，暂不上线').isEnabled(),false,'净变更为空不可发布');
}
async function modelingContext(page){
  const {click,nav,text,dialog,button}=controls(page);
  await nav('AI 建模');await click('新建本体模型');
  const goal=page.getByRole('textbox',{name:'建模目标（选填）'});
  await goal.fill('核对请假单申请人');
  await click('新建业务域');
  await dialog.getByLabel('业务域名称').fill('OA 请假域');await dialog.getByLabel('包键').fill('oa');
  await dialog.getByLabel('维护方').fill('人事组');await dialog.getByLabel('业务范围（选填）').fill('员工请假与申请人识别');
  await click('创建域草稿',dialog);assert.equal(await goal.inputValue(),'核对请假单申请人');
  await click('填入示例');await text('1 份材料 → OA 请假域草稿');await click('一键生成候选');
  await text('对象 1 · 属性 1 · 关系 1');await goal.fill('另一条目标');
  assert.equal(await button('预览所选变更').isEnabled(),false);
  await click('一键生成候选');assert.equal(await button('预览所选变更').isEnabled(),true);
  await page.locator('.run-history summary').click();await page.getByRole('button',{name:/批次 #1/}).click();
  assert.equal(await goal.inputValue(),'核对请假单申请人');await click('预览所选变更');await click('确认写入草稿',dialog);
  await nav('本体模型');await click('OA 请假域包详情');
  const inspector=page.locator('.inspector');await text('员工请假与申请人识别',inspector);
  await click('员工 引自主数据',page.locator('.tree section').filter({has:button('OA 请假域包详情')}));
  await text('引自主数据 · 只读',inspector);await text('申请人',inspector.getByRole('region',{name:'本域引用'}));
  await click('去主数据',inspector);await text('OA 请假域',inspector.getByRole('region',{name:'跨域引用'}));
  await nav('版本管理');await page.locator('.release-set').first().click();await click('查看只读模型');
  await click('员工 Employee',page.locator('.tree'));
  await text('处理人',inspector.getByRole('region',{name:'跨域引用'}));
  assert.doesNotMatch(await inspector.innerText(),/OA 请假域/);
}
async function checkAccountPosition(page,width){
  const header=page.getByRole('banner');
  const account=header.locator('.account');
  await account.getByText('建模工程师',{exact:true}).waitFor({state:'visible'});
  assert.equal(await page.locator('aside .account').count(),0,'侧栏不应重复展示工作台身份');
  const search=header.getByRole('searchbox',{name:'全局搜索'});
  const [profileBox,headerBox,searchBox]=await Promise.all([account.boundingBox(),header.boundingBox(),search.boundingBox()]);
  assert.ok(profileBox&&headerBox&&searchBox,`${width}: 身份、顶栏和搜索均应可见`);
  assert.ok(profileBox.x+profileBox.width>=headerBox.x+headerBox.width-40,`${width}: 工作台身份应靠右`);
  assert.ok(searchBox.width>=120,`${width}: 全局搜索不应被挤压`);
  if(width<=440) assert.ok(searchBox.y>=profileBox.y+profileBox.height,`${width}: 搜索应在身份下方另起一行`);
  else {
    assert.ok(searchBox.x+searchBox.width<=profileBox.x,`${width}: 搜索应在身份左侧`);
    assert.ok(Math.abs(searchBox.y+searchBox.height/2-profileBox.y-profileBox.height/2)<=2,`${width}: 搜索和身份应保持同一行`);
  }
}
async function responsive(page){
  const {click,nav,dialog}=controls(page);
  for(const width of [320,375,701,768,881,1024,1051,1440,1920]){
    await page.setViewportSize({width,height:900});
    for(const title of ['概览','本体模型','关系画布','AI 建模','业务验证','版本管理','操作审计']){
      if(width<=1050) await click('打开导航');
      await nav(title);
      if(title==='版本管理') await checkAccountPosition(page,width);
      if(title==='本体模型'&&width===320){
        await click('新建业务域');
        const box=await dialog.boundingBox();
        assert.ok(box&&box.x>=0&&box.x+box.width<=width,'新建域弹窗超出窄屏');
        await dialog.getByLabel('业务域名称').fill('跨业务协同与服务申请管理示范域');
        await dialog.getByLabel('包键').fill('business_service_application');
        await dialog.getByLabel('维护方').fill('业务建模组');
        await click('创建域草稿',dialog);
      }
      const dims=await page.evaluate(()=>{const main=document.querySelector('main');return [main.clientWidth,main.scrollWidth,document.documentElement.scrollWidth]});
      assert.ok(dims[1]<=dims[0]+1&&dims[2]<=width,`${width} × ${title}: ${dims}`);
    }
    if(width===320){
      const header=page.getByRole('banner');
      await header.getByRole('searchbox',{name:'全局搜索'}).fill('故障单 / 标题');
      await header.getByRole('button',{name:/故障单 \/ 标题/}).click();
      await page.locator('.list-row.match').getByText('title',{exact:true}).waitFor();
    }
  }
}
async function main(){
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome'});
  try{
    const flows=[versions,actions,actionEditing,canvas,onboarding,handoffs,domainDrafts,releaseReview,modelingContext,responsive];
    const requested=process.argv.slice(2);
    assert.ok(requested.every(name=>flows.some(flow=>flow.name===name)),'未知的场景名称');
    for(const flow of flows.filter(f=>!requested.length||requested.includes(f.name))){
      const page=await browser.newPage({viewport:{width:1440,height:930},reducedMotion:'reduce'});
      const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
      page.on('request',r=>{if(!r.url().startsWith('file:')&&!r.url().startsWith('blob:'))errors.push(r.url());});
      await page.goto(url);page.setDefaultTimeout(4000);
      await page.getByLabel('用户名').fill('engineer');
      await page.getByLabel('口令').fill('engineer');
      await page.getByRole('button',{name:'登录',exact:true}).click();
      await page.locator('main').waitFor();
      try {await flow(page);} catch (error) {
        const main=await page.locator('main').allTextContents();
        throw new Error(`${flow.name}: ${error.message}\n${(main[0]||'未渲染主界面').trim().slice(-1800)}\n${errors.join('\n')}`,{cause:error});
      }
      assert.deepEqual(errors,[]);await page.close();
      process.stdout.write('PASS '+flow.name+'\n');
    }
  }finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
