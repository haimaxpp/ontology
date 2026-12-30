const test=require('node:test');
const assert=require('node:assert/strict');
const M=require('../model.js');
const Ai=require('../ai-plan.js');

const sample={key:'oa',label:'OA 请假域',maintainer:'人事建模组'};
const material=[
  '属性：LeaveRequest | applicantEmployeeCode | 申请人编码 | string',
  '对象：请假单 | LeaveRequest | leaveNo | 请假单号',
  '关系：LeaveRequest | applicant | 申请人 | core:Employee | N:1'
].join('\n');

test('登记新域只创建隔离包，保留原模型并拒绝重复或空输入',()=>{
  const before=M.seed(), next=M.addDomain(before,sample);
  assert.equal(Object.hasOwn(before.packages,'oa'),false);
  assert.deepEqual(next.packages.oa,{...sample,imports:['core']});
  assert.equal(next.types.length,before.types.length);
  assert.equal(M.diff(before,next)[0].id,'@package/oa');
  assert.throws(()=>M.addDomain(next,sample),/包键已存在/);
  assert.throws(()=>M.addDomain(next,{...sample,key:'OA!'}),/包键/);
  assert.throws(()=>M.addDomain(before,{...sample,maintainer:' '}),/维护方/);
});

test('域包键不能占用导出用的标准 Turtle 前缀',()=>{
  for(const key of ['owl','rdfs','sh']) assert.throws(()=>M.addDomain(M.seed(),{...sample,key}),/保留/);
});

test('新域候选只在目标域建对象、属性及 Core 引用，不进入 P1 发布',()=>{
  const before=M.addDomain(M.seed(),sample);
  const items=M.suggest('oa',material).map((c,i)=>({...c,id:i}));
  assert.equal(items.length,3);
  const next=Ai.previewBatch(before,'oa',items);
  assert.equal(before.types.some(t=>t.packageKey==='oa'),false);
  assert.ok(next.types.find(t=>t.id==='oa:LeaveRequest').properties.some(p=>p.name==='applicantEmployeeCode'));
  assert.equal(next.links.find(l=>l.id==='oa:applicant').to,'core:Employee');
  assert.deepEqual(M.releaseModel(next),M.seed());
  assert.equal(M.suggest('oa','不符合格式的材料').length,0);
  assert.throws(()=>Ai.previewBatch(before,'oa',[items.at(-1)]),/依赖/);
  assert.match(M.turtle(next,'owl'),/@prefix oa:/);
});

test('关系不能绕过 imports，导入不能隐式建新包',()=>{
  const draft=M.addDomain(M.seed(),sample);
  const object={packageKey:'oa',localName:'LeaveRequest',label:'请假单',primaryKey:'code',properties:[{name:'code',required:true}]};
  assert.throws(()=>M.merge(draft,{objectTypes:[{...object,packageKey:'unknown'}]}),/不存在/);
  assert.throws(()=>M.merge(draft,{objectTypes:[object],linkTypes:[{localName:'ref',label:'关联',from:'oa:LeaveRequest',to:'itsm:Incident',cardinality:'N:1'}]}),/依赖/);
  assert.throws(()=>M.merge(draft,{objectTypes:[{...object,localName:'Employee'}]}),/核心员工/);
});

test('发布后保留隔离草稿，恢复隔离前像不撤掉已发布成员内容',()=>{
  const before=M.addDomain(M.seed(),sample);
  const items=M.suggest('oa',material).map((c,i)=>({...c,id:i}));
  const edited=Ai.previewBatch(before,'oa',items);
  const runtime=M.merge(M.seed(),{packageKey:'itsm',objectTypes:[{localName:'Incident',synonyms:['事件台账']}]});
  const restored=M.withRelease(edited,runtime);
  assert.deepEqual(M.releaseModel(restored),runtime);
  assert.equal(restored.types.filter(t=>t.packageKey==='oa').length,1);
  const undone=M.withRelease(before,runtime);
  assert.equal(undone.types.filter(t=>t.packageKey==='oa').length,0);
  assert.deepEqual(M.releaseModel(undone),runtime);
});

test('发布后撤销不能恢复引用已移除 Core 对象的隔离关系',()=>{
  const initial=M.addDomain(M.seed(),sample);
  const before=M.merge(initial,{packageKey:'core',objectTypes:[{
    localName:'CostCenter',label:'成本中心',primaryKey:'costCode',properties:[{name:'costCode',required:true}]
  }]});
  const linkedMaterial=material.replace('core:Employee','core:CostCenter');
  const relation=Ai.previewBatch(before,'oa',M.suggest('oa',linkedMaterial).map((c,id)=>({...c,id})));
  const retained=M.rebaseSandboxHistory([{sandbox:true,before},{sandbox:true,before:relation},{sandbox:true,before}],M.seed());
  assert.equal(retained.length,1);
  assert.equal(retained[0].before.links.some(l=>l.id==='oa:applicant'),false);
  assert.equal(retained[0].release,false);
});
