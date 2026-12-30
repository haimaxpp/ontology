const test=require('node:test');
const assert=require('node:assert/strict');
const M=require('../model.js');
const R=require('../runtime-tools.js');

const options={code:'10001'};

test('query browser uses exact business API reads and never falls back to similarity',()=>{
  const model=M.seed();
  const found=R.query(model,'itsm:Incident','GZ00000086','exact',options);
  assert.equal(found.ok,true);
  assert.equal(found.rows[0].id,'GZ00000086');
  assert.equal(found.channel,'业务 API 样例');
  const missing=R.query(model,'itsm:Incident','GZ00000000','exact',options);
  assert.equal(missing.ok,false);
  assert.equal(missing.rows.length,0);
  assert.match(missing.message,/未转向相似检索/);
  const partial=R.query(model,'itsm:Incident','10086','exact',options);
  assert.equal(partial.ok,false);
  assert.match(partial.message,/完整工单编号/);
  const denied=R.query(model,'itsm:Incident','GZ00000086','exact',{...options,apiDenied:true});
  assert.equal(denied.ok,false);
  assert.match(denied.message,/不切换数据库/);
});

test('query browser finds tickets by number and only exposes configured sample objects',()=>{
  const model=M.seed();
  const found=R.query(model,'itsm:Incident','GZ00000086','exact',options);
  assert.equal(found.ok,true);
  assert.equal(found.rows[0].id,'GZ00000086');
  assert.equal(found.columns.some(col=>col.label==='标题'),true);
  assert.equal(found.rows[0].values.title,'VPN 连上后立刻断开');
  assert.equal(found.rows[0].values.assigneeEmployeeCode,'10002');
  const related=R.relatedOf(model,'itsm:Incident','GZ00000086');
  assert.deepEqual(related.map(item=>item.label+'/'+item.id),['处理人/10002','报告人/10001']);
  const preview=R.previewRequest(model,'itsm:Incident','GZ00000086');
  assert.match(preview.code,/ticketNo = GZ00000086/);
  assert.doesNotMatch(preview.code,/SELECT /);
  const unsupported=R.query(model,'itsm:ServiceRequest','FW00000001','exact',options);
  assert.equal(unsupported.ok,false);
  assert.match(unsupported.message,/未配置实例查询/);
  const staff=R.query(model,'core:Employee','10002','exact',options);
  assert.equal(staff.rows[0].title,'李四');
  assert.equal(staff.rows[0].values.name,'李四');
});

test('incident lists apply the offline page limit without role filtering',()=>{
  const records=Object.fromEntries(Array.from({length:30},(_,i)=>[`GZ${String(i+1).padStart(8,'0')}`,{title:`样例工单 ${i+1}`,status:'处理中',owner:i<5?'10003':'10001'}]));
  const result=R.query(M.seed(),'itsm:Incident','','list',{...options,records});
  assert.equal(result.rows.length,20);
  assert.equal(result.rows[0].id,'GZ00000001');
  assert.equal(result.rows.at(-1).id,'GZ00000020');
});

test('instance graph stops at a missing business key',()=>{
  const model=M.seed();
  const resolved=R.instanceGraph(model,'GZ00000086');
  assert.deepEqual(resolved.nodes.map(node=>node.id),['GZ00000086','10002','ORG-02']);
  assert.deepEqual(resolved.edges.map(edge=>edge.label),['处理人','任职于']);
  const missing=R.instanceGraph(model,'GZ00000087');
  assert.equal(missing.nodes.length,1);
  assert.match(missing.message,/不按姓名推断/);
});

test('query browse expands the selected instance instead of loading a full graph',()=>{
  const model=M.seed();
  const oneHop=R.instanceGraph(model,'GZ00000086',M.tickets,{hops:1});
  assert.deepEqual(oneHop.nodes.map(node=>node.id),['GZ00000086','10002']);
  const employeeHop=R.expandInstance(model,'core:Employee','10002',{hops:1});
  assert.deepEqual(employeeHop.nodes.map(node=>node.id),['10002','ORG-02','GZ00000086']);
  const employee=R.expandInstance(model,'core:Employee','10002',{hops:2});
  assert.equal(employee.reason,'resolved');
  assert.equal(employee.nodes.some(node=>node.id==='ORG-02'),true);
  assert.equal(employee.nodes.some(node=>node.id==='GZ00000086'),true);
  const org=R.expandInstance(model,'core:Organization','ORG-02',{hops:1,fanout:1});
  assert.equal(org.nodes.length,2);
  assert.equal(org.truncated,1);
  assert.match(org.message,/截断/);
  const catalog=R.expandInstance(model,'itsm:KnowledgeArticle','KB-01');
  assert.equal(catalog.nodes.length,0);
  assert.match(catalog.message,/未配置实例查询/);
});

test('route inventory is derived from the model and contains no SQL fallback',()=>{
  const seed=M.seed();
  const rows=R.routes(seed,seed);
  const incident=rows.find(row=>row.id==='itsm:Incident');
  assert.equal(incident.bound,0);
  assert.equal(incident.total,16);
  assert.equal(incident.route,'业务 API');
  assert.equal(incident.source,'继承域');
  assert.equal(incident.alignment,'与上线一致');
  const sqlDraft={...seed,types:seed.types.map(type=>type.id==='itsm:Incident'?{...type,queryRoute:'sql'}:type)};
  assert.equal(R.routes(sqlDraft,seed).find(row=>row.id==='itsm:Incident').alignment,'待发布后生效');
  const S=require('../schema.js');
  const bound=S.apply(seed,S.propose(seed,'itsm',S.tables('itsm')[0]),S.tables('itsm')[0]);
  assert.equal(R.routes(bound,seed).find(row=>row.id==='itsm:Incident').alignment,'待发布后生效');
  const liveSql={...bound,types:bound.types.map(type=>type.id==='itsm:Incident'?{...type,queryRoute:'sql'}:type)};
  const draftApi={...liveSql,types:liveSql.types.map(type=>type.id==='itsm:Incident'?{...type,queryRoute:'api'}:type)};
  assert.equal(R.driftImpact(sqlDraft,seed,{id:'itsm:Incident',block:true}).badge,'阻断发布');
  assert.equal(R.driftImpact(draftApi,liveSql,{id:'itsm:Incident',block:true}).badge,'阻断查询');
  assert.match(R.driftImpact(draftApi,liveSql,{id:'itsm:Incident',block:true}).note,/当前上线仍走中台 SQL/);
  const refs=R.referencedRoutes(seed,'itsm',seed).map(row=>row.id);
  assert.deepEqual(refs.sort(),['core:Employee','core:Organization']);
  const preview=R.previewDraftRequest(seed,'itsm:Incident');
  assert.match(preview.desc,/当前上线集合/);
  assert.match(preview.desc,/当前草稿路由/);
  assert.doesNotMatch(preview.desc,/按当前上线路由读取/);
  assert.match(preview.code,/ticketNo = GZ00000086/);
  assert.equal(R.connections.every(item=>item.status==='未联调'),true);
  assert.equal(JSON.stringify(R.connections).includes('已连接'),false);
  assert.equal(R.connections.some(item=>item.id==='SQL-DMP'),true);
});

test('published SQL route uses mapped read-only query and never switches channels',()=>{
  const S=require('../schema.js');
  const seed=M.seed();
  const table=S.tables('itsm')[0];
  const bound=S.apply(seed,S.propose(seed,'itsm',table),table);
  const sqlModel={...bound,types:bound.types.map(type=>type.id==='itsm:Incident'?{...type,queryRoute:'sql'}:type)};
  const found=R.query(sqlModel,'itsm:Incident','GZ00000086','exact',options);
  assert.equal(found.ok,true);
  assert.equal(found.channel,'中台 SQL 样例');
  assert.equal(found.asOf,'2026-12-22 00:00');
  assert.match(found.sql,/FROM ws_order_instance AS o/);
  assert.match(found.sql,/LEFT JOIN ws_incident AS i ON i\.number = o\.number/);
  assert.match(found.sql,/\bi\.category\b/);
  assert.doesNotMatch(found.sql,/\bo\.category\b/);
  assert.match(found.sql,/WHERE o\.type = 'GZ' AND o\.number = :ticketNo/);
  const list=R.query(sqlModel,'itsm:Incident','','list',options);
  assert.match(list.sql,/WHERE o\.type = 'GZ'\nORDER BY o\.number\nLIMIT 20/);
  assert.doesNotMatch(found.sql,/GZ00000086/);
  const denied=R.query(sqlModel,'itsm:Incident','GZ00000086','exact',{...options,channelDenied:true});
  assert.equal(denied.ok,false);
  assert.match(denied.message,/不切换业务 API/);
  const apiDenied=R.query(M.seed(),'itsm:Incident','GZ00000086','exact',{...options,apiDenied:true});
  assert.match(apiDenied.message,/不切换数据库/);
  const unbound=R.query({...M.seed(),types:M.seed().types.map(type=>type.id==='itsm:Incident'?{...type,queryRoute:'sql'}:type)},
    'itsm:Incident','GZ00000086','exact',options);
  assert.equal(unbound.ok,false);
  assert.match(unbound.message,/缺少主键/);
  const drifted=R.query(sqlModel,'itsm:Incident','GZ00000086','exact',{...options,catalogVersion:2});
  assert.equal(drifted.ok,false);
  assert.match(drifted.message,/不切换业务 API/);
  const apiStill=R.query(bound,'itsm:Incident','GZ00000086','exact',{...options,catalogVersion:2});
  assert.equal(apiStill.ok,true);
  assert.equal(apiStill.channel,'业务 API 样例');
});

function incidentSqlModel(){
  const S=require('../schema.js');
  const seed=M.seed(), table=S.tables('itsm')[0];
  const bound=S.apply(seed,S.propose(seed,'itsm',table),table);
  return {...bound,types:bound.types.map(type=>type.id==='itsm:Incident'?{...type,queryRoute:'sql'}:type)};
}

test('branch routing keeps the readable organization and stops the drifted work order',()=>{
  const model=incidentSqlModel(), drift={...options,catalogVersion:2,hops:2};
  assert.equal(R.query(model,'itsm:Incident','GZ00000086','exact',drift).ok,false);
  const graph=R.expandInstance(model,'core:Employee','10002',drift);
  assert.deepEqual(graph.nodes.map(node=>node.id),['10002','ORG-02','10003']);
  assert.equal(graph.edges.length,2);
  assert.match(graph.message,/处理工单.*不切换业务 API/);
  assert.doesNotMatch(graph.message,/GZ00000086/);
  assert.equal(R.expandInstance(model,'core:Organization','ORG-02',drift).nodes.some(node=>node.typeId==='itsm:Incident'),false);
});

test('related reads omit blocked targets and never inspect them directly',()=>{
  const model=incidentSqlModel(), drift={...options,catalogVersion:2};
  const employee=R.inspectInstance(model,'core:Employee','10002',drift);
  assert.deepEqual(employee.related.map(item=>item.id),['ORG-02']);
  assert.match(employee.relatedNotice,/处理工单.*不切换业务 API/);
  assert.equal(R.inspectInstance(model,'itsm:Incident','GZ00000086',drift),null);
  assert.deepEqual(R.relatedOf(model,'itsm:Incident','GZ00000086',drift),[]);
});

test('branch routing can follow the first published edge before an unbound second hop',()=>{
  const seed=M.seed(), model={...seed,links:seed.links.filter(link=>link.id!=='core:worksIn')};
  const graph=R.instanceGraph(model,'GZ00000086');
  assert.deepEqual(graph.nodes.map(node=>node.id),['GZ00000086','10002']);
  assert.equal(graph.reason,'unbound');
  assert.match(graph.message,/任职于未绑定/);
  assert.deepEqual(R.relatedOf(model,'core:Organization','ORG-02'),[]);
});

test('related reads stop at the organization route without looking up its sample name',()=>{
  const routeDenied={channelDenied:true,deniedTypeId:'core:Organization'};
  const graph=R.instanceGraph(M.seed(),'GZ00000086',M.tickets,routeDenied);
  assert.deepEqual(graph.nodes.map(node=>node.id),['GZ00000086','10002']);
  assert.match(graph.message,/任职于.*不切换数据库/);
  assert.doesNotMatch(graph.message,/信息化部/);
  assert.doesNotMatch(R.query(M.seed(),'core:Employee','10002','exact',routeDenied).rows[0].subtitle,/信息化部/);
  const read=R.employeeOrganization(M.seed(),'10002',routeDenied);
  assert.equal(read.employee.label,'李四');
  assert.equal(read.organization,undefined);
  assert.match(read.message,/不切换数据库/);
});

test('multi-source input combines synthetic schema and local text without instance rows',()=>{
  const source=R.sourceText('itsm',['sc_catalog'],'故障单记录故障地点。');
  assert.match(source.text,/对象：服务目录/);
  assert.match(source.text,/属性：ServiceCatalog/);
  assert.match(source.text,/故障单记录故障地点/);
  assert.doesNotMatch(source.text,/GZ00000086/);
  assert.equal(source.sources.length,2);
  assert.deepEqual(source.parts,{tables:1,files:1});
  assert.throws(()=>R.sourceText('itsm',['ops.unknown'],''),/不在目录/);
  assert.throws(()=>R.sourceText('itsm',[],''),/至少选择/);
});

test('evaluation reports reproducible cases instead of fabricated scores',()=>{
  const rows=R.evaluate(M.seed());
  assert.equal(rows.length,4);
  assert.equal(rows.every(row=>row.status==='pass'),true);
  assert.equal(Object.hasOwn(rows[0],'score'),false);
  const broken={...M.seed(),links:M.seed().links.filter(link=>link.id!=='itsm:assignedTo')};
  assert.deepEqual(R.evaluate(broken).filter(row=>row.status==='fail').map(row=>row.id),['PATH-01','PATH-02']);
});

test('agent catalog keeps five tools and executes no action during contract probes',()=>{
  assert.deepEqual(R.agentTools.map(tool=>tool.name),['query_object','traverse_graph','semantic_search','execute_action','get_evidence']);
  const action=R.agentProbe('execute_action');
  assert.equal(action.outcome,'preview_required');
  assert.match(action.message,/预览/);
  for(const tool of R.agentTools){
    const input=JSON.parse(tool.input);
    assert.equal(input.packageKey,'itsm');
    assert.equal(typeof input.scenarioKey,'string');
    assert.notEqual(R.agentProbe(tool.name).outcome,'rejected');
  }
  assert.deepEqual(JSON.parse(R.agentTools[0].input),{scenarioKey:'itsm-ops-inquire',packageKey:'itsm',type:'Incident',id:'GZ00000086'});
  assert.equal(R.agentProbe('query_object','{"type":"Incident"}').outcome,'rejected');
  const submit={...JSON.parse(R.agentTools[3].input),mode:'submit'};
  assert.equal(R.agentProbe('execute_action',JSON.stringify(submit)).outcome,'rejected');
  assert.equal(R.agentProbe('unknown').outcome,'rejected');
});

test('copies joint history while preserving the isolated draft and rejects missing dependencies',()=>{
  const original=M.seed(), release=M.releaseModel(original);
  const domain=M.addDomain(original,{key:'demo',label:'样例域',maintainer:'演示'});
  const newCore=M.merge(domain,{packageKey:'core',objectTypes:[{localName:'CostCenter',label:'成本中心',primaryKey:'centerCode',properties:[{name:'centerCode',label:'成本编码',dataType:'string',required:true}]}]});
  const copied=R.copyReleaseToDraft(newCore,release);
  assert.deepEqual(M.releaseModel(copied),release);
  assert.deepEqual(M.sandboxModel(copied),M.sandboxModel(newCore));
  assert.equal(newCore.types.some(type=>type.id==='core:CostCenter'),true);
  const dependent=M.merge(newCore,{packageKey:'demo',objectTypes:[{localName:'Request',label:'申请单',primaryKey:'requestNo',properties:[{name:'requestNo',label:'申请单号',dataType:'string',required:true}]}],
    linkTypes:[{localName:'allocatedTo',label:'分配至',from:'demo:Request',to:'core:CostCenter',cardinality:'N:1'}]});
  assert.throws(()=>R.copyReleaseToDraft(dependent,release),/demo:allocatedTo.*core:CostCenter/);
});
