const {test}=require('node:test');
const assert=require('node:assert/strict');
const M=require('../model.js');
const S=require('../schema.js');
const R=require('../runtime-tools.js');
const {evaluateBatch,previewBatch}=require('../ai-plan.js');
const fixture='故障单记录故障地点。服务目录由员工负责，员工引用主数据。';
const getItems=()=>M.suggest('itsm',fixture).map((item,i)=>({...item,id:String(i)}));
const lookup=(pkg,table)=>S.tables(pkg).find(item=>item.table===table);
const tableBatch=(table)=>{
  const source=R.sourceText('itsm',[table],'');
  const catalog=S.tables('itsm').find(item=>item.table===table);
  return [...M.suggest('itsm',source.text).map((item,i)=>({...item,id:'s'+i,source:source.sources[0].label})),
    {id:'bind',label:`绑定结构 · ${catalog.label}`,data:{packageKey:'itsm',objectTypes:[],linkTypes:[]},
      bind:{table,version:catalog.version,localName:catalog.localName}}];
};

test('一键选中候选产生整批差异，复用 Core 员工且不改原草稿',()=>{
  const draft=M.seed(), items=getItems();
  const result=evaluateBatch(draft,'itsm',items);
  assert.deepEqual(result.rows.map(row=>row.status),['ready','ready','ready']);
  assert.ok(result.next.links.some(link=>link.from==='itsm:ServiceCatalog'&&link.to==='core:Employee'));
  assert.equal(result.next.types.filter(type=>type.localName==='Employee').length,1);
  assert.equal(draft.types.some(type=>type.id==='itsm:ServiceCatalog'),false);
  const repeated=evaluateBatch(result.next,'itsm',items);
  assert.ok(repeated.rows.every(row=>row.status==='existing'));
});

test('关系依赖缺失或候选越包时标记阻断，不接纳此项',()=>{
  const draft=M.seed(), relation=getItems().at(-1);
  const cross={id:'core-edit',data:{packageKey:'itsm',objectTypes:[{packageKey:'core',localName:'Employee',synonyms:['不应写入']}],linkTypes:[]}};
  const result=evaluateBatch(draft,'itsm',[relation,cross]);
  assert.ok(result.rows.every(row=>row.status==='blocked'));
  assert.strictEqual(result.next,draft);
});

test('预览批次按依赖排序、拒绝空集和失败项，不提交任何局部变更',()=>{
  const draft=M.seed(), items=getItems();
  assert.throws(()=>previewBatch(draft,'itsm',[]),/勾选/);
  assert.throws(()=>previewBatch(draft,'itsm',[items[0],items.at(-1)]),/一起写入/);
  assert.throws(()=>previewBatch(draft,'itsm',[items[0],{id:'broken'}]),/候选结构不完整/);
  assert.equal(M.diff(draft,M.seed()).length,0);
  const reversed=previewBatch(draft,'itsm',[...items].reverse());
  assert.ok(reversed.links.some(link=>link.localName==='managedBy'));
  assert.throws(()=>previewBatch(reversed,'itsm',items),/已存在/);
});

test('物理表候选确认后写入语义和绑定，文档候选不绑列',()=>{
  const draft=M.seed();
  const items=tableBatch('sc_catalog');
  const preview=previewBatch(draft,'itsm',items,lookup);
  const service=preview.types.find(type=>type.id==='itsm:ServiceCatalog');
  assert.equal(service.schema.table,'sc_catalog');
  assert.equal(service.schema.fields.length,3);
  assert.equal(draft.types.some(type=>type.id==='itsm:ServiceCatalog'),false);
  const incident=previewBatch(draft,'itsm',[tableBatch('ws_order_instance').at(-1)],lookup).types.find(type=>type.id==='itsm:Incident');
  assert.equal(incident.schema.table,'ws_order_instance');
  assert.equal(incident.properties.length,M.seed().types.find(type=>type.id==='itsm:Incident').properties.length);
  const again=evaluateBatch(preview,'itsm',items,lookup);
  assert.equal(again.rows.at(-1).status,'existing');
  const textOnly=previewBatch(draft,'itsm',getItems());
  assert.equal(textOnly.types.find(type=>type.id==='itsm:ServiceCatalog').schema,undefined);
});

test('目录快照变化或采集失败时绑定候选阻断，不写入草稿',()=>{
  const draft=M.seed(), bind=tableBatch('ws_order_instance').at(-1);
  assert.equal(evaluateBatch(draft,'itsm',[bind]).rows[0].status,'blocked');
  assert.equal(evaluateBatch(draft,'itsm',[bind],(pkg,table)=>({...lookup(pkg,table),version:2})).rows[0].status,'blocked');
  assert.equal(evaluateBatch(draft,'itsm',[bind],(pkg,table)=>({...lookup(pkg,table),failed:true})).rows[0].status,'blocked');
  assert.equal(M.diff(draft,M.seed()).length,0);
});
