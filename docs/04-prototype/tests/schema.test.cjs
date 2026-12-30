const test=require('node:test');
const assert=require('node:assert/strict');
const M=require('../model');
const review=require('../release-review');
const S=require('../schema');
const seed=M.seed();
const ticket=m=>m.types.find(t=>t.id==='itsm:Incident');
const table=S.tables('itsm')[0];
const form=S.propose(seed,'itsm',table);
const bound=S.apply(seed,form,table);

test('reference is a reviewable change but never a resolver or a portable grant',()=>{
  assert.equal(ticket(seed).schema,undefined);
  assert.deepEqual(ticket(bound).properties,ticket(seed).properties);
  assert.equal(ticket(bound).schema.fields.find(f=>f.name==='ticketNo').column,'number');
  assert.equal(review.compare(seed,bound)[0].fields.some(f=>f.name==='ticketNo'),true);
  assert.equal(M.diff(bound,S.apply(bound,S.propose(bound,'itsm',table),table)).length,0);
  assert.deepEqual(M.bundle(bound),M.bundle(seed));
  assert.equal(ticket(M.merge(seed,{objectTypes:[ticket(bound)]})).schema,undefined);
  assert.deepEqual(M.resolve(bound,'GZ00000086'),M.resolve(seed,'GZ00000086'));
});

test('new domain creates a keyed object and only selected columns, outside the joint release',()=>{
  const m=M.addDomain(seed,{key:'oa',label:'请假域',maintainer:'人事'});
  const source=S.tables('oa')[0], plan=S.propose(m,'oa',source);
  const next=S.apply(m,{...plan,fields:plan.fields.slice(0,2)},source);
  assert.equal(next.types.at(-1).properties.length,2);
  assert.equal(next.types.at(-1).schema.fields.length,2);
  assert.deepEqual(review.compare(seed,next),[]);
  assert.throws(()=>S.apply(m,{...plan,fields:plan.fields.slice(1)},source),/主键/);
  assert.throws(()=>S.apply(m,{...plan,pkg:'core'},source),/范围/);
});

test('a new snapshot never silently changes bindings; remap and additive column are separate decisions',()=>{
  const changed=S.tables('itsm',2)[0];
  const diff=S.issues(bound,changed);
  assert.ok(diff.some(d=>d.block&&d.impact.includes('assignedTo')));
  assert.ok(diff.some(d=>!d.block&&d.column==='watch_list'));
  assert.ok(diff.some(d=>d.detail.includes('VARCHAR')));
  assert.throws(()=>S.apply(bound,form,changed),/快照/);
  const repair=S.propose(bound,'itsm',changed);
  assert.equal(repair.mappings.find(row=>row.name==='assigneeEmployeeCode').stale,true);
  assert.equal(repair.mappings.find(row=>row.name==='assigneeEmployeeCode').column,'');
  assert.throws(()=>S.apply(bound,repair,changed),/重新绑定/);
  const fixed=S.apply(bound,{...repair,fields:repair.fields.map(f=>({...f,selected:f.column!=='watch_list'}))},changed);
  assert.equal(S.issues(fixed,changed).length,0);
  assert.equal(ticket(fixed).properties.some(p=>p.name==='watchList'),false);
  assert.equal(ticket(bound).schema.version,1);
  assert.ok(review.compare(bound,fixed)[0].fields.some(f=>f.name==='assigneeEmployeeCode'));
});

test('key conflicts, duplicate targets, incompatible fields and unknown columns fail closed',()=>{
  const patch=(i,change)=>S.apply(seed,{...form,fields:form.fields.map((f,j)=>i===j?{...f,...change}:f)},table);
  assert.throws(()=>patch(0,{name:'newId'}),/主键/);
  assert.throws(()=>patch(1,{name:'ticketNo'}),/重复/);
  assert.throws(()=>patch(1,{column:'unknown'}),/字段/);
  assert.throws(()=>patch(1,{name:'invalid name'}),/标识/);
  assert.throws(()=>S.apply(seed,{...form,fields:[]},table),/主键/);
  assert.throws(()=>S.apply(seed,{...form,localName:'Employee'},table),/核心/);
  const other=S.tables('itsm')[1];
  assert.throws(()=>S.apply(bound,{...S.propose(bound,'itsm',other),localName:'Incident'},other),/已绑定/);
});

test('a selected object cannot silently repurpose a different business key',()=>{
  const other=S.tables('itsm')[1];
  const plan=S.propose(seed,'itsm',other,'itsm:Incident');
  assert.throws(()=>S.apply(seed,plan,other),/业务键/);
  assert.throws(()=>S.apply(seed,{...form,localName:'ServiceCatalog'},table),/业务键/);
  const incompatible={...seed,types:seed.types.map(t=>t.id!=='itsm:Incident'?t:{...t,properties:t.properties.map(p=>p.name==='title'?{...p,dataType:'integer'}:p)})};
  assert.throws(()=>S.apply(incompatible,form,table),/类型不兼容/);
});

test('API failure never switches channels; SQL route stays on mapped read-only query',()=>{
  assert.equal(S.probe('exact','api').channel,'业务 API');
  assert.equal(S.probe('denied','api').ok,false);
  assert.match(S.probe('denied','api').message,/不回退数据库/);
  assert.equal(S.probe('exact','sql').channel,'中台 SQL');
  assert.match(S.probe('denied','sql').message,/不切换业务 API/);
  assert.equal(S.probe('write','sql').ok,false);
  assert.equal(S.probe('other','api').ok,false);
  assert.equal(S.resolveRoute(bound,'itsm:Incident').route,'业务 API');
  assert.match(S.sqlPreview(ticket(bound)),/SELECT .*number/);
  assert.equal(S.sqlReady(ticket(bound)),true);
  assert.equal(S.sqlMappingBlocked(ticket(bound),S.tables('itsm',2)[0]),true);
  assert.equal(S.sqlMappingBlocked(ticket(bound),table),false);
  assert.equal(S.mappingRows(ticket(bound),table).every(row=>row.status==='已映射'),true);
  const remapped=S.fieldsFromMappings({...S.propose(bound,'itsm',S.tables('itsm',2)[0]),
    mappings:S.propose(bound,'itsm',S.tables('itsm',2)[0]).mappings.map(row=>row.name==='assigneeEmployeeCode'?{...row,column:'assignment_user_id',stale:false}:row)},S.tables('itsm',2)[0]);
  assert.equal(remapped.find(field=>field.name==='assigneeEmployeeCode').column,'assignment_user_id');
});
