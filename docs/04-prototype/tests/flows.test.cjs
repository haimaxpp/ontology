const {test}=require('node:test');
const assert=require('node:assert/strict');
const M=require('../model.js');
const m=M.seed();

test('同名关系不能冒充必需路径；OA 离线复用同一个员工与组织解析',()=>{
  const broken={...m,links:m.links.map(l=>l.localName==='assignedTo'?{...l,to:'core:Organization'}:l)};
  assert.equal(M.resolve(broken,'GZ00000086').reason,'unbound');
  assert.match(M.leave(m,'10001').message,/研发部/);
  assert.equal(M.leave(m,'').reason,'missing_key');
  assert.equal(M.leave({...m,links:[]},'10001').reason,'unbound');
  assert.equal(m.types.some(t=>t.packageKey==='oa'),false);
});
test('导入拒绝歧义、未知版本和非法标识，变更保留限定名',()=>{
  const t={packageKey:'itsm',localName:'Incident'};
  for(const d of [{objectTypes:[t,t]},{objectTypes:[],schemaVersion:99},{objectTypes:[{...t,localName:' Incident '}]},{objectTypes:[{...t,label:'人员'}]}]) assert.throws(()=>M.merge(m,d));
  assert.match(M.turtle(m,'owl'),/itsm:Incident.title/);
  assert.match(M.turtle(m,'owl'),/core:Organization.name/);
  assert.match(M.turtle(m,'shacl'),/sh:minCount/);
});
test('负向语句、完整单号和可信身份优先',()=>{
  for(const s of ['先别催办 GZ00000086','不需要建单','不用报修了','不要帮我建单','不用再建单了','不要提交故障']) {
    assert.equal(M.intent(s).kind,'cancel',s);
  }
  assert.equal(M.intent('请帮我建单：VPN 连不上').kind,'create');
  for(const s of ['如何提交故障？','要不要报修？','建单记录','目前不想提交故障']) {
    assert.equal(M.intent(s).kind,'similar',s);
  }
  assert.equal(M.intent('工单gz00000086').no,'GZ00000086');
  for(const s of ['查询 GZ00000086 的催办记录','查 GZ00000086 是否已解决','催办记录：GZ00000086','催办 GZ00000086 会通知谁？']) {
    assert.deepEqual(M.intent(s),{kind:'exact',no:'GZ00000086'},s);
  }
  assert.deepEqual(M.intent('请帮我催办工单 gz00000086。'),{kind:'urge',no:'GZ00000086'});
  assert.equal(M.intent('已解决。').kind,'cancel');
  assert.equal(M.rule('create',{code:'  '}).ok,false);
  const token={code:'10001',set:'A',expires:100,epoch:0};
  assert.equal(M.checkToken(token,token,'A',20,2),'release_changed');
});
test('AI 候选只取原文线索，按同一 JSON 合并，保留人员引用',()=>{
  const candidates=M.suggest('itsm','故障单记录故障地点。员工复用。服务目录由员工负责。故障单也称事件单。');
  const next=candidates.reduce((model,c)=>M.merge(model,c.data),m);
  assert.ok(next.types.find(t=>t.id==='itsm:Incident').properties.some(p=>p.name==='location'));
  assert.equal(next.types.filter(t=>t.localName==='Employee').length,1);
  assert.equal(next.links.at(-1).to,'core:Employee');
  assert.equal(M.suggest('core','无内容').length,0);
  assert.equal(M.suggest('core','员工记录办公地点。').length,1);
});
