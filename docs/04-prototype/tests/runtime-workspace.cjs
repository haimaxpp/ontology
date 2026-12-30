const assert=require('node:assert/strict');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const url=pathToFileURL(path.join(__dirname,'../index.html')).href;
async function capture(page,name){
  if(process.env.CAPTURE_RUNTIME!=='1')return;
  await page.evaluate(()=>{document.querySelector('main').scrollTop=0;window.scrollTo(0,0);});
  const toast=page.locator('.toast');
  if(await toast.count())await toast.waitFor({state:'hidden'});
  await page.screenshot({path:path.join(__dirname,'screenshots',name),fullPage:true});
}

async function check(page){
  await page.goto(url);
  await page.getByLabel('用户名').fill('engineer');
  await page.getByLabel('口令').fill('engineer');
  await page.getByRole('button',{name:'登录',exact:true}).click();
  const nav=name=>page.getByRole('navigation').getByRole('button',{name,exact:true}).click();
  const click=(name,root=page)=>root.getByRole('button',{name,exact:true}).first().click();
  const text=(value,root=page)=>root.getByText(value,{exact:false}).first().waitFor();
  assert.equal(await page.getByRole('navigation').getByRole('button').count(),9);

  await nav('查询浏览');
  await text('主数据',page.locator('.query-objects'));
  await text('运维域',page.locator('.query-objects'));
  await page.getByLabel('搜索运行对象').fill('员工');
  await page.getByRole('button',{name:/员工.*core:Employee/}).waitFor();
  assert.equal(await page.getByRole('button',{name:/故障单.*itsm:Incident/}).count(),0);
  await page.getByLabel('搜索运行对象').fill('');
  await click('预览请求');
  await text('ticketNo = GZ00000086',page.locator('.query-preview'));
  assert.equal(await page.locator('main textarea, main input[aria-label*="SQL"]').count(),0);
  await page.getByLabel('实例查询条件').fill('GZ00000086');
  await click('执行查询');
  await text('VPN 连上后立刻断开',page.locator('.query-results'));
  await text('处理人编码',page.locator('.query-table'));
  await text('李四',page.locator('.query-inspect'));
  await click('打开关系图谱');
  assert.equal(await page.locator('.instance-graph .instance-node').count(),3);
  await capture(page,'runtime-query-1440.png');
  await page.locator('.query-related button').filter({hasText:'处理人'}).click();
  await text('10002',page.locator('.query-inspect'));
  await page.getByRole('button',{name:/故障单.*itsm:Incident/}).click();
  await page.getByLabel('实例查询条件').fill('GZ00000086');
  await click('执行查询');
  assert.equal(await page.getByLabel('模拟身份',{exact:true}).count(),0);
  await page.getByLabel('实例查询条件').fill('10086');
  await click('执行查询');
  await text('完整工单编号');
  await page.getByLabel('模拟 API 拒绝').check();
  await page.getByLabel('实例查询条件').fill('GZ00000086');
  await click('执行查询');
  await text('不切换数据库');
  await page.getByLabel('模拟 API 拒绝').uncheck();
  await page.getByLabel('实例查询条件').fill('GZ00000087');
  await click('执行查询');await click('打开关系图谱');
  await text('不按姓名推断');
  await page.getByLabel('查询方式').selectOption('list');await click('执行查询');
  await text('VPN 连上后立刻断开',page.locator('.query-results'));
  await page.getByRole('button',{name:/员工.*core:Employee/}).click();
  assert.equal(await page.getByLabel('实例查询条件').isEnabled(),true,'切换到员工后应恢复精确查询');
  await page.getByLabel('实例查询条件').fill('10002');await click('执行查询');
  await text('李四',page.locator('.query-results'));
  await click('打开关系图谱');
  await text('任职于');
  assert.match(await page.locator('.instance-graph').getAttribute('viewBox')||'',/^0 0 \d+ \d+$/,'实例图谱必须绑定 viewBox，避免第二行节点被裁切');
  assert.ok(await page.locator('.instance-graph .instance-node').count()>=2,'员工图谱应从当前人员展开任职组织');
  await click('关系路径');
  await text('任职于');
  await click('实例图谱');
  await page.getByLabel('展开跳数').selectOption('1');
  assert.equal(await page.locator('.instance-graph .instance-node').count(),3,'员工 1 跳应包含人员、组织和可见工单');
  await page.getByRole('button',{name:/组织.*core:Organization/}).click();
  await page.getByLabel('实例查询条件').fill('ORG-02');await click('执行查询');await click('打开关系图谱');
  await text('任职员工');
  assert.ok(await page.locator('.instance-graph .instance-node').count()>=2,'组织图谱应从当前组织展开任职员工');

  await nav('概览');
  await text('SQL 路由对象的列变化会阻断新发布和对应查询');
  await nav('数据映射与路由');
  assert.equal(await page.getByRole('button',{name:'对象路由',exact:true}).getAttribute('aria-pressed'),'true');
  await text('故障单',page.locator('.mapping-layout'));
  await text('0 / 16');
  await text('主数据');await text('运维域');
  await capture(page,'runtime-integration-1440.png');
  await page.getByLabel('搜索对象或表').fill('员工');
  await text('core:Employee',page.locator('.route-table'));
  assert.equal(await page.locator('.route-row').filter({hasText:'itsm:Incident'}).count(),0);
  await nav('查询浏览');await nav('数据映射与路由');
  assert.equal(await page.getByLabel('搜索对象或表').inputValue(),'','再次进入映射页应清空上次搜索');
  await page.getByRole('button',{name:'运维域',exact:true}).click();
  await text('引自 主数据');
  await click('未配置');
  await text('服务请求',page.locator('.route-table'));
  assert.equal(await page.locator('.route-row').filter({hasText:'itsm:Incident'}).count(),0);
  await click('全部');
  await page.getByRole('button',{name:'全部对象',exact:true}).click();
  await click('预览 故障单 请求',page.locator('.route-row').filter({hasText:'itsm:Incident'}).first());
  await text('ticketNo = GZ00000086',page.locator('.route-preview'));
  assert.match(await page.locator('.route-preview').innerText(),/当前上线集合/);
  assert.doesNotMatch(await page.locator('main').innerText(),/SQL 回退/);
  assert.equal(await page.locator('main textarea, main input[aria-label*="SQL"]').count(),0);
  assert.equal(await page.locator('.mapping-layout select').count(),0,'对象路由表不能直接改渠道');
  await click('源端变更');
  assert.equal(await page.getByRole('button',{name:/已处理|标记已处理/}).count(),0);
  await click('调用记录');
  await page.getByRole('button',{name:/^TR-/}).first().click();
  await page.getByRole('heading',{name:'操作审计'}).waitFor();
  await nav('数据映射与路由');
  await page.getByRole('button',{name:'运维域包详情',exact:true}).click();
  await text('域默认实例路由');
  await nav('数据映射与路由');
  await click('连接登记');
  await text('META-01');await text('SQL-DMP');await text('未联调');
  await click('对象路由');
  await click('查看 故障单 绑定',page.locator('.route-row').filter({hasText:'itsm:Incident'}).first());
  await page.getByRole('region',{name:'对象数据来源'}).waitFor();
  await click('为此对象选表');
  await page.getByRole('dialog').getByRole('button',{name:'预览绑定',exact:true}).waitFor();
  await click('预览绑定');await click('确认写入草稿');
  await page.locator('.inspector').getByText('number',{exact:false}).first().waitFor();
  await nav('数据映射与路由');
  await text('16 / 16',page.locator('.route-row').filter({hasText:'itsm:Incident'}));
  await text('待发布后生效',page.locator('.route-row').filter({hasText:'itsm:Incident'}));
  await click('查看 故障单 绑定',page.locator('.route-row').filter({hasText:'itsm:Incident'}).first());
  await page.getByLabel('对象实例路由').selectOption('sql');
  await page.getByLabel('平台生成的只读 SQL').waitFor();
  await text('FROM ws_order_instance');
  await nav('数据映射与路由');
  await text('待发布后生效',page.locator('.route-row').filter({hasText:'itsm:Incident'}));
  await click('预览 故障单 请求',page.locator('.route-row').filter({hasText:'itsm:Incident'}).first());
  await text('FROM ws_order_instance',page.locator('.route-preview'));
  await nav('查询浏览');await page.getByLabel('实例查询条件').fill('GZ00000086');await click('执行查询');
  await text('业务 API 样例');
  await nav('版本管理');await click('撤销最近变更');await click('撤销最近变更');
  await nav('数据映射与路由');
  await click('预览 故障单 请求',page.locator('.route-row').filter({hasText:'itsm:Incident'}).first());
  assert.doesNotMatch(await page.locator('.route-preview').innerText(),/FROM ws_order_instance/);
  await text('ticketNo = GZ00000086',page.locator('.route-preview'));

  await nav('AI 建模');
  await click('更新本体模型');
  assert.equal(await page.locator('.source-cards button').count(),2,'两个材料来源以常驻卡片展示');
  assert.equal(await page.getByRole('button',{name:'知识库文档',exact:true}).count(),0,'不提供知识库文档渠道');
  const titleHeights=await page.locator('.source-cards button strong').evaluateAll(els=>els.map(e=>e.getBoundingClientRect().height));
  assert.ok(titleHeights.every(h=>h<24),'来源卡片标题应保持单行，不折行');
  await click('数据中台物理表');
  await page.getByRole('checkbox',{name:/sc_catalog/}).check();
  assert.equal(new Set(await page.locator('.source-cards button').evaluateAll(els=>els.map(e=>Math.round(e.getBoundingClientRect().top)))).size,1,'来源卡片应排成一排，不折行');
  assert.match(await page.getByRole('button',{name:'数据中台物理表',exact:true}).innerText(),/已选 1 · 可选 \d+/);
  assert.equal(await page.getByRole('button',{name:'移除物理表 sc_catalog',exact:true}).count(),1,'切换渠道后保留物理表已选，摘要显示可移除标签');
  await click('本地文件与文本');
  assert.match(await page.getByRole('button',{name:'数据中台物理表',exact:true}).innerText(),/已选 1 · 可选 \d+/,'切换渠道后物理表已选计数保留');
  await click('填入示例');
  await text('物理表 1');
  assert.match(await page.getByRole('button',{name:'本地文件与文本',exact:true}).innerText(),/已填 \d+ 字符/);
  await click('移除文本材料');
  await text('粘贴或上传');
  assert.equal(await page.getByRole('button',{name:'移除文本材料',exact:true}).count(),0,'摘要标签可逐项移除已选材料');
  await click('填入示例');
  await click('一键生成候选');
  await text('新对象 · 服务目录');
  await text('绑定结构 · 服务目录');
  assert.equal(await page.getByText('新对象 · 服务请求',{exact:true}).count(),0,'不再包含知识库文档候选');
  assert.equal(await page.getByText('新增属性 · 故障地点',{exact:true}).count(),1,'结构化来源不应忽略本地文本');
  await text('原文依据与结构');
  await capture(page,'runtime-ai-multisource-1440.png');

  await nav('业务验证');
  await page.getByRole('heading',{name:'选择业务域',exact:true}).waitFor();
  assert.equal(await page.getByRole('button',{name:'Agent 联调',exact:true}).count(),0);
  assert.equal(await page.getByRole('button',{name:'评价记录',exact:true}).count(),0);
  assert.equal(await page.getByRole('button',{name:'业务场景',exact:true}).count(),0);
  await click('主数据');await text('主数据目录');
  await click('员工所属部门');await text('任职于');
  await click('运维域');await click('查处理部门');await text('信息化部');
  await nav('本体模型');
  await page.locator('.inspector').getByRole('button',{name:'查询浏览',exact:true}).click();
  await page.getByRole('heading',{name:'故障单 · 实例查询'}).waitFor();
  await nav('本体模型');await click('动作');
  assert.doesNotMatch(await page.locator('.inspector').innerText(),/itsm_ops|未限定角色|允许角色/);
  await click('在运行集合中验证 →');
  await page.getByRole('heading',{name:'选择业务域',exact:true}).waitFor();
  await text('itsm-ops-inquire');
  assert.doesNotMatch(await page.locator('main').innerText(),/%|\d+\s*分/);
  await nav('本体模型');await click('员工 Employee',page.locator('.tree'));await click('动作');
  await click('在运行集合中验证 →');
  await text('core-directory');
  await nav('本体模型');await click('服务请求 ServiceRequest',page.locator('.tree'));await click('动作');
  await click('在运行集合中验证 →');
  await text('itsm-ops-inquire');

  await nav('AI 建模');await click('更新本体模型');await click('填入示例');await click('一键生成候选');
  await click('预览所选变更');await click('确认写入草稿');
  await nav('版本管理');await click('执行分项检查');await click('只发布，暂不上线');await click('确认发布快照');
  await page.locator('.release-set').filter({hasText:'SET-033'}).click();await click('上线此版本');await click('确认切换');
  await nav('业务验证');
  await text('SET-033');
  assert.equal(await page.getByRole('button',{name:'评价记录',exact:true}).count(),0,'业务验证不再提供评价页签');
  await nav('版本管理');
  await page.locator('.release-set').filter({hasText:'SET-032'}).click();
  await click('切回上线');await click('确认切换');
  await click('恢复到草稿');
  await text('历史快照只读');
  await click('预览恢复差异');
  const copyDialog=page.getByRole('dialog');
  assert.equal(await copyDialog.getByRole('button',{name:'确认写入草稿',exact:true}).count(),1,await copyDialog.innerText());
  await click('确认写入草稿');
  await text('当前上线 v0.3.2');
  await page.locator('.version-pick').filter({hasText:'当前草稿'}).click();
  assert.match(await page.locator('.release-log').textContent(),/复制历史/);
  await click('执行分项检查');
  await text('样例检查通过',page.getByRole('region',{name:'候选分项检查'}));
  await page.locator('.release-set').filter({hasText:'SET-033'}).click();
  await page.getByRole('heading',{name:'待上线 · v0.3.3'}).waitFor();
  await click('返回待发布差异');
  await click('撤销最近变更');
  await text('待上线 · v0.3.3',page.getByRole('region',{name:'候选分项检查'}));
  await text('快照已保存，当前上线仍是 v0.3.2');
}

async function branchRouting(page){
  await page.goto(url);
  const click=name=>page.getByRole('button',{name,exact:true}).first().click();
  await page.getByLabel('口令').fill('engineer');await click('登录');await click('本体模型');
  await click('数据来源');await click('为此对象选表');await click('预览绑定');await click('确认写入草稿');
  await page.getByLabel('对象实例路由').selectOption('sql');
  await click('版本管理');await click('执行分项检查');await click('发布并上线');
  await page.getByRole('dialog').getByRole('button',{name:'确认发布并上线',exact:true}).click();
  const inspect=page.getByRole('complementary',{name:'实例检视'});
  await click('查询浏览');
  await page.getByRole('button',{name:/员工.*core:Employee/}).click();await click('执行查询');
  await inspect.getByRole('button',{name:/处理工单.*GZ00000086/}).click();
  assert.match(await inspect.innerText(),/数据截至 2026-12-22 00:00/);
  await click('本体模型');await click('数据来源');await click('模拟字段变化');
  await click('查询浏览');await page.getByRole('button',{name:/故障单.*itsm:Incident/}).click();await click('执行查询');
  assert.match(await page.getByRole('status').filter({hasText:'不切换业务 API'}).innerText(),/已发布映射与当前目录不一致/);
  await page.getByRole('button',{name:/员工.*core:Employee/}).click();await click('执行查询');
  assert.match(await inspect.innerText(),/处理工单.*不切换业务 API/);
  assert.match(await inspect.innerText(),/ORG-02/);
  assert.doesNotMatch(await inspect.innerText(),/GZ00000086|VPN 连上后立刻断开/);
  await click('打开关系图谱');await page.getByLabel('展开跳数').selectOption('1');
  assert.equal(await page.locator('.instance-graph .instance-node').count(),2);
  assert.match(await page.locator('.query-results').innerText(),/部分路径停止.*不切换业务 API/);
  await click('业务验证');await click('查处理部门');
  assert.match(await page.locator('main').innerText(),/已发布映射与当前目录不一致/);
  assert.doesNotMatch(await page.locator('main').innerText(),/所属部门为信息化部/);
}

async function sessionPrivacy(page){
  await page.goto(url);
  const click=name=>page.getByRole('button',{name,exact:true}).click();
  async function login(username){
    await page.getByLabel('用户名').fill(username);
    await page.getByLabel('口令').fill(username);
    await click('登录');
  }
  await login('zhangsan');
  await click('查询浏览');await click('执行查询');
  assert.equal(await page.locator('.query-results').count(),1);
  await click('AI 建模');await click('更新本体模型');await click('本地文件与文本');
  await page.getByLabel('上传文本材料').setInputFiles({
    name:'sample.txt',mimeType:'text/plain',buffer:Buffer.from('故障单记录故障地点。')
  });
  await click('一键生成候选');
  await page.getByText('新增属性 · 故障地点',{exact:true}).first().waitFor();
  await click('业务验证');await click('本人报障');await click('我要报障');await click('预览建单');
  await page.getByRole('button',{name:'确认模拟提交',exact:true}).waitFor();
  await click('退出');await login('engineer');
  await click('查询浏览');
  assert.equal(await page.locator('.query-results').count(),0,'新会话不保留实例结果');
  await click('AI 建模');
  await page.getByText('还没有建模任务',{exact:true}).waitFor();
  await click('更新本体模型');await click('本地文件与文本');
  assert.equal(await page.getByLabel('业务材料').inputValue(),'','新会话不保留上传材料');
  assert.equal(await page.getByText('新增属性 · 故障地点',{exact:true}).count(),0,'新会话不保留候选');
  await click('业务验证');await click('本人报障');
  assert.equal(await page.getByRole('button',{name:'确认模拟提交',exact:true}).count(),0,'新会话没有待确认动作');
  assert.equal(await page.getByText('预览已生成，等待本人确认。',{exact:true}).count(),0,'新会话不保留业务对话');
  await click('我要报障');await click('预览建单');await click('确认模拟提交');
  await page.getByText(/已模拟建单 GZ20000003/).first().waitFor();
  await click('查询浏览');
  await page.getByLabel('实例查询条件').fill('GZ20000003');await click('执行查询');
  await page.locator('.query-results').getByText('VPN 连接异常',{exact:true}).first().waitFor();
  await click('打开关系图谱');
  assert.equal(await page.locator('.instance-node').count(),1,'未派单的样例只显示工单节点');
}

async function responsive(page){
  for(const width of [320,375,768,1024,1440,1920]){
    await page.setViewportSize({width,height:900});
    for(const name of ['查询浏览','数据映射与路由']){
      const menu=page.getByRole('button',{name:'打开导航',exact:true});
      if(await menu.isVisible())await menu.click();
      await page.getByRole('navigation').getByRole('button',{name,exact:true}).click();
      if(name==='查询浏览'){
        await page.getByRole('button',{name:/故障单.*itsm:Incident/}).click();
        await page.getByLabel('实例查询条件').fill('GZ00000086');
        await page.getByRole('button',{name:'执行查询',exact:true}).click();
        await page.getByRole('button',{name:'打开关系图谱',exact:true}).click();
        if(width<=375)assert.ok(await page.locator('.graph-scroll').evaluate(el=>el.scrollWidth>el.clientWidth),`${width}: 图谱有自己的滚动区`);
      }else{
        await page.getByRole('button',{name:'对象路由',exact:true}).click();
        await page.locator('.mapping-layout').waitFor();
      }
      const dimensions=await page.evaluate(()=>{
        const main=document.querySelector('main');
        return {page:document.documentElement.scrollWidth,viewport:innerWidth,main:main.scrollWidth,content:main.clientWidth};
      });
      assert.ok(dimensions.page<=dimensions.viewport,`${width} / ${name}: 整页不应横向溢出 (${dimensions.page} > ${dimensions.viewport})`);
      assert.ok(dimensions.main<=dimensions.content+1,`${width} / ${name}: 工作区不应横向溢出 (${dimensions.main} > ${dimensions.content})`);
    }
  }
}

async function main(){
  const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome'});
  try{
    const page=await browser.newPage({viewport:{width:1440,height:960},reducedMotion:'reduce'});
    page.setDefaultTimeout(4000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    page.on('console',message=>{if(message.type()==='error')errors.push(message.text());});
    page.on('request',request=>{if(/^https?:/.test(request.url()))errors.push(request.url());});
    try{await check(page);await responsive(page);await page.setViewportSize({width:1440,height:960});await sessionPrivacy(page);await branchRouting(page);}finally{assert.deepEqual(errors,[]);}
    process.stdout.write('PASS runtime workspace, branch routing, multi-source AI, domain verification and history flows\n');
  }finally{await browser.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
