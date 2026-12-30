const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const file = path.join(__dirname, '../model.js');
const M = fs.existsSync(file) ? require(file) : {};
const person = { code: '10001' };
const user = person;
const incident = 'itsm:Incident';
const sample = () => M.seed();

test('处理人编码可连接部门；同名缺码或未配置时不能沿关系查询', () => {
  assert.equal(typeof M.resolve, 'function');
  const m = sample();
  assert.match(M.resolve(m,'GZ00000086').message, /信息化部/);
  assert.match(M.resolve(m,'GZ00000087').message, /缺少.*编码/);
  assert.doesNotMatch(M.resolve(m,'GZ00000087').message, /信息化部/);
  assert.equal(M.resolve(m,'GZ00000000').reason, 'not_found');
  assert.equal(M.resolve({...m, links:[]},'GZ00000086').reason, 'unbound');
});

test('有报告人编码即可报障；催办只核对待处理状态与间隔', () => {
  assert.equal(M.rule('create',person,null,0).ok,true);
  assert.equal(M.rule('create',{code:''}).ok,false);
  const ticket = M.tickets['GZ00000086'];
  assert.equal(M.rule('urge',user,ticket).ok,true);
  assert.match(M.rule('urge',user,ticket,0).message,/等待 30/);
  assert.equal(M.rule('urge',user,{...ticket,owner:'123'}).ok,true);
  assert.equal(M.rule('urge',user,null).ok,false);
  assert.equal(M.rule('urge',user,M.tickets['GZ00000021']).ok,false);
  assert.equal(M.rule('urge',user,{...ticket,status:'未识别'}).ok,false);
  assert.match(M.rule('urge',user,ticket,12).message,/18/);
  assert.equal(M.rule('urge',user,ticket,30).ok,true);
});

test('预览绑定本人和运行集合；重复提交、到期和切版均不得写', () => {
  const token = {code:'10001',set:'v1',expires:600,used:false};
  assert.equal(M.checkToken(token,user,'v1',100),'');
  assert.equal(M.checkToken(token,user,'v2',100),'release_changed');
  assert.equal(M.checkToken(token,{code:'2'},'v1',100),'token_invalid');
  assert.equal(M.checkToken(token,user,'v1',600),'token_invalid');
  assert.equal(M.checkToken({...token,used:true},user,'v1',200),'token_reused');
});

test('变更生成新快照；撤销恢复属性和关系，已发布集合不变', () => {
  const m = sample();
  const prop = {name:'location',label:'故障地点',dataType:'string'};
  const change = M.merge(m,{packageKey:'itsm',objectTypes:[{localName:'Incident',properties:[prop]}]});
  assert.equal(change.types.find(t=>t.id===incident).properties.at(-1).label,'故障地点');
  assert.notDeepEqual(m,change);
  const history = M.record([],m,change,'测试');
  assert.deepEqual(history[0].before,sample());
  assert.deepEqual(M.record(history,change,change,'重复'),history);
  assert.deepEqual(M.merge(change,M.bundle(change)),change);
});

test('导入跨包关系按限定名解析，非法 JSON 结构、平行员工、缺端点整批拒绝', () => {
  const m=sample();
  const add={packageKey:'itsm',objectTypes:[{localName:'Service',label:'服务',primaryKey:'code',properties:[{name:'code',dataType:'string',required:true}]}],linkTypes:[{localName:'ownedBy',label:'归属',from:'itsm:Service',to:'core:Organization',cardinality:'N:1'}]};
  const next=M.merge(m,add);
  assert.equal(next.links.at(-1).to,'core:Organization');
  assert.equal(next.types.at(-1).id,'itsm:Service');
  for(const bad of [null,{}, {objectTypes:{}},{...add,packageKey:'oa'}, {...add,objectTypes:[{localName:'Employee'}]}, {...add,linkTypes:[{...add.linkTypes[0],to:'Employee'}]}, {...add,objectTypes:[{localName:'Service',label:'服务'}]}, {...add,objectTypes:[{localName:'Incident',properties:[{name:'x',dataType:'sql'}]}]}]) {
    assert.throws(()=>M.merge(m,bad));
  }
  assert.deepEqual(m,sample());
});

test('可发布需要员工与组织、有效主键、关系及必检均通过', () => {
  const m=sample();
  assert.equal(M.blocked(M.gates(m)),false);
  assert.equal(m.types.filter(t=>t.packageKey==='core').map(t=>t.localName).join(','),'Organization,Employee');
  assert.equal(M.blocked(M.gates({...m,types:m.types.filter(t=>t.id!=='core:Employee')})),true);
  assert.equal(M.blocked(M.gates({...m,links:[]})),true);
  assert.equal(M.blocked([{status:'skipped'}]),true);
  assert.equal(M.blocked(M.gates(m).filter(c=>c.key!=='registry')),true);
  assert.equal(M.blocked(M.gates(m).map(c=>c.key==='core_a'?{...c,status:'warn'}:c)),true);
  assert.equal(M.blocked([{status:'na'}]),true);
});

test('完整单号未命中不改道相似；否定意图不建单', () => {
  assert.equal(M.intent('帮我查 GZ00000000 现在的状态').kind,'exact');
  assert.equal(M.intent('不用建单 13800000000').kind,'cancel');
  assert.equal(M.intent('帮我催一下 GZ00000086').kind,'urge');
  assert.equal(M.intent('继续建单').kind,'create');
  assert.equal(M.intent('列出工单').kind,'list');
  assert.equal(M.intent('我的工单').kind,'list');
  assert.equal(M.intent('VPN 连不上').kind,'similar');
});

test('函数与动作随模型建模、打包与差量', () => {
  const m = sample();
  assert.equal(m.functions.length, 4);
  assert.equal(m.actions.length, 2);
  assert.ok(m.functions.every(f => f.target === incident && f.name && f.id === `itsm:${f.name}`));
  assert.ok(m.actions.every(a => a.target === incident && a.risk === 'L1'));
  // 打包再合并，能力不丢
  assert.deepEqual(M.merge(m, M.bundle(m)).functions, m.functions);
  assert.deepEqual(M.merge(m, M.bundle(m)).actions, m.actions);
  // 新增函数走 merge，并进入差量
  const add = { packageKey: 'itsm', objectTypes: [], linkTypes: [], functionTypes: [{ name: 'count_incidents', label: '统计工单', description: '计数', target: 'itsm:Incident', params: [], adapter: 'itsm_user', roles: ['itsm_ops'] }] };
  const next = M.merge(m, add);
  assert.equal(next.functions.length, 5);
  assert.ok(M.diff(m, next).some(e => e.id === 'itsm:count_incidents'));
  // 重名改标签、非法风险级、非法参数均整批拒绝
  assert.throws(() => M.merge(m, { packageKey: 'itsm', objectTypes: [], linkTypes: [], functionTypes: [{ name: 'get_incident', label: '改名', target: 'itsm:Incident', params: [], roles: [] }] }), /冲突/);
  assert.throws(() => M.merge(m, { packageKey: 'itsm', objectTypes: [], linkTypes: [], actionTypes: [{ name: 'x', label: 'X', target: 'itsm:Incident', params: [], roles: [], risk: 'L3' }] }), /L1/);
  assert.throws(() => M.merge(m, { packageKey: 'itsm', objectTypes: [], linkTypes: [], functionTypes: [{ name: 'bad_param', label: '坏参数', target: 'itsm:Incident', params: [['only_name']], roles: [] }] }));
});
