const assert=require('node:assert/strict');
const test=require('node:test');
const M=require('../model.js');

const employee='core:Employee', incident='itsm:Incident', assigned='itsm:assignedTo';
const fieldsFor=(rows,id)=>rows.find(r=>r.id===id).fields;
function sandbox(model){
  return M.merge(M.addDomain(model,{key:'oa',label:'OA 请假域',maintainer:'人事组',scope:'  请假申请  '}),{
    packageKey:'oa',objectTypes:[{localName:'Leave',label:'请假单',primaryKey:'no',properties:[{name:'no',required:true}]}],
    linkTypes:[{localName:'applicant',label:'申请人',from:'oa:Leave',to:employee,cardinality:'N:1'}]
  });
}

test('compares release members by qualified ID and properties by owning type and stable name',()=>{
  const before=M.seed(), work=sandbox(before);
  const after={...work,types:work.types.map(t=>t.id!==incident?t:{...t,properties:t.properties.flatMap(p=>
    p.name==='resolution'?[]:[p.name==='status'?{...p,label:'流转状态',required:false}:p])}),links:work.links.map(l=>l.id===assigned?{...l,cardinality:'N:M',kind:'',field:''}:l)};
  const {compare}=require('../release-review.js'), rows=compare(before,after);
  assert.deepEqual(rows.map(r=>[r.packageKey,r.id,r.operation]),[['itsm',incident,'修改'],['itsm',assigned,'修改']]);
  const type=fieldsFor(rows,incident);
  assert.ok(type.some(f=>f.name==='status'&&f.before==='处理状态'&&f.after==='流转状态'));
  assert.ok(type.some(f=>f.name==='status'&&f.before===true&&f.after===false));
  assert.ok(type.some(f=>f.name==='resolution'&&f.after===null));
  const link=fieldsFor(rows,assigned);
  assert.ok(link.some(f=>f.label==='关系基数'&&f.before==='N:1'&&f.after==='N:M'));
  assert.ok(link.some(f=>f.label==='绑定字段'&&f.before==='assigneeEmployeeCode'&&f.after===null));
  assert.equal(before.links.find(l=>l.id===assigned).cardinality,'N:1');
});

test('reports exact additions and deletions while ignoring display order and irrelevant sandbox changes',()=>{
  const {compare,displayValue}=require('../release-review.js'), before=M.seed(), work=sandbox(before);
  const next={...work,types:work.types.map(t=>({...t,properties:[...t.properties].reverse(),synonyms:[...t.synonyms].reverse()})).reverse(),links:[...work.links].reverse()};
  assert.deepEqual(compare(before,next),[]);
  const added=M.merge(before,{packageKey:'itsm',objectTypes:[{localName:'Service',label:'服务',primaryKey:'code',properties:[{name:'code',required:true}]}]});
  assert.deepEqual(compare(before,added).map(r=>[r.id,r.operation]),[['itsm:Service','新增']]);
  assert.deepEqual(compare(added,before).map(r=>[r.id,r.operation]),[['itsm:Service','删除']]);
  assert.equal(compare(added,before)[0].fields.find(f=>f.label==='主键').before,'code');
  assert.deepEqual([null,false,true,['组织','部门'],'参与方'].map(displayValue),['—','否','是','组织、部门','参与方']);
  const roleOnly={...before,functions:before.functions.map(f=>f.id!=='itsm:get_incident'?f:{...f,roles:[]})};
  const roleRows=compare(before,roleOnly);
  assert.equal(roleRows.length,1);
  assert.equal(roleRows[0].id,'itsm:get_incident');
  assert.ok(roleRows[0].fields.some(f=>f.key==='roles'&&f.label==='导入兼容角色'));
});

test('keeps optional scope in the draft and derives only real cross-package references',()=>{
  const before=M.seed(), imported=M.addDomain(before,{key:'oa',label:'OA',maintainer:'人事组'}), after=sandbox(before);
  assert.equal(after.packages.oa.scope,'请假申请');
  assert.throws(()=>M.addDomain(before,{key:'bad',label:'OA',maintainer:'人事组',scope:'字'.repeat(121)}),/120/);
  assert.deepEqual(M.referencesTo(imported,employee).map(l=>l.id),['itsm:assignedTo','itsm:reportedBy']);
  assert.deepEqual(M.referencesTo(after,employee).map(l=>l.id),['itsm:assignedTo','itsm:reportedBy','oa:applicant']);
  assert.deepEqual(M.referencesTo(M.releaseModel(after),employee).map(l=>l.id),['itsm:assignedTo','itsm:reportedBy']);
  assert.deepEqual(M.referencesTo(after,'core:Organization'),[]);
});
