/* Pure offline contracts for query, routing, multi-source input and reproducible checks. */
const RuntimeTools=(()=>{
  const M=typeof module==='object'?require('./model.js'):OntoModel;
  const S=typeof module==='object'?require('./schema.js'):SchemaReview;
  const MAX_LIST_ROWS=20;
  const MAX_GRAPH_HOPS=2;
  const MAX_GRAPH_FANOUT=5;
  const MAX_GRAPH_NODES=12;
  const supported=new Set(['itsm:Incident','core:Employee','core:Organization']);
  const connections=[
    {id:'META-01',name:'样例数据中台目录',kind:'建模元数据',scope:'目录表、列、注释与快照；禁止读取业务行',status:'未联调'},
    {id:'SQL-DMP',name:'样例数据中台只读查询',kind:'实例查询',scope:'按已发布映射拼接只读 SQL；独立于目录连接',status:'未联调'},
    {id:'API-ITSM',name:'ITSM 业务 API',kind:'实例查询',scope:'按单号、工单列表与历史摘要',status:'未联调'},
    {id:'API-CORE',name:'Core 主数据 API',kind:'实例查询',scope:'员工与组织的业务编码查询',status:'未联调'}
  ];
  const SQL_AS_OF='2026-12-22 00:00';
  const exactNumber=/^(?:GZ|FW|GY|BG)\d{8}$/i;
  const isTicketNo=value=>typeof value==='string'&&exactNumber.test(value);
  const isText=value=>typeof value==='string'&&!!value.trim();
  const isRecord=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
  const inquiry='itsm-ops-inquire', followUp='itsm-follow-up';
  const graphPath=['assignedTo','worksIn'];
  const urgeKey='00000000-0000-4000-8000-000000000001';
  const specs=[
    {name:'query_object',label:'对象查询',boundary:'完整工单编号走精确查询',
      args:{type:'Incident',id:'GZ00000086'},accepts:p=>p.type==='Incident'&&isTicketNo(p.id)},
    {name:'traverse_graph',label:'关系遍历',boundary:'只遍历已发布关系',
      args:{startType:'Incident',startId:'GZ00000086',relations:graphPath},
      accepts:p=>p.startType==='Incident'&&isTicketNo(p.startId)&&Array.isArray(p.relations)&&p.relations.length===graphPath.length&&graphPath.every((rel,i)=>p.relations[i]===rel)},
    {name:'semantic_search',label:'语义检索',boundary:'完整工单编号不得进入相似检索',
      args:{text:'VPN 频繁掉线'},accepts:p=>isText(p.text)&&!/(?:GZ|FW|GY|BG)\d{8}/i.test(p.text)},
    {name:'execute_action',label:'受控动作',boundary:'只校验预览输入；提交需要独立确认令牌',scenario:followUp,
      args:{action:'urge_incident',mode:'preview',params:{ticketNo:'GZ00000086'},clientKey:urgeKey},
      accepts:p=>p.action==='urge_incident'&&p.mode==='preview'&&isRecord(p.params)&&isTicketNo(p.params.ticketNo)&&p.clientKey===urgeKey},
    {name:'get_evidence',label:'证据读取',boundary:'只读，不返回确认令牌或敏感联系方式',
      args:{traceId:'TR-0001'},accepts:p=>isText(p.traceId)}
  ];
  const agentTools=specs.map(({name,label,boundary,scenario=inquiry,args})=>({name,label,boundary,
    input:JSON.stringify({scenarioKey:scenario,packageKey:'itsm',...args},null,2)}));
  const stop=(message,channel='业务 API 样例')=>({ok:false,rows:[],columns:[],message,channel});
  const missing='未提供';
  const row=(id,typeId,title,subtitle,fields,values={})=>({id,typeId,title,subtitle,fields,values});
  const tablePrefs={
    'itsm:Incident':['ticketNo','title','status','assigneeEmployeeCode','reporterEmployeeCode'],
    'core:Employee':['employeeCode','name','orgCode'],
    'core:Organization':['orgCode','name']
  };
  function ticketValue(ticket,name,id){
    const values={
      ticketNo:id,title:ticket.title,status:ticket.status,
      assigneeEmployeeCode:ticket.code||'缺失',
      reporterEmployeeCode:ticket.reporter||ticket.owner||missing,
      resolution:ticket.resolution||missing,description:ticket.description||missing,
      priority:ticket.priority||missing,assignmentGroupId:ticket.assignmentGroupId||missing,
      configurationItemId:ticket.configurationItemId||missing,category:ticket.category||missing,
      impact:ticket.impact||missing,urgency:ticket.urgency||missing,channel:ticket.channel||missing,
      problemNumber:ticket.problemNumber||missing,changeRequestNumber:ticket.changeRequestNumber||missing
    };
    return values[name]??missing;
  }
  function employeeValue(person,name){
    return ({employeeCode:person.code,name:person.name,orgCode:person.dept,status:person.status||missing,email:person.email||missing}[name]??missing);
  }
  function orgValue(id,name){
    if(name==='orgCode') return id;
    if(name==='name') return M.departments[id]||missing;
    if(name==='parentOrgCode') return missing;
    return missing;
  }
  function instanceValues(typeId,id,record){
    if(typeId==='itsm:Incident') return Object.fromEntries(['ticketNo','title','status','assigneeEmployeeCode','reporterEmployeeCode','resolution','description','priority','assignmentGroupId','configurationItemId','category','impact','urgency','channel','problemNumber','changeRequestNumber'].map(name=>[name,ticketValue(record,name,id)]));
    if(typeId==='core:Employee') return Object.fromEntries(['employeeCode','name','orgCode','status','email'].map(name=>[name,employeeValue(record,name)]));
    if(typeId==='core:Organization') return Object.fromEntries(['orgCode','name','parentOrgCode'].map(name=>[name,orgValue(id,name)]));
    return {};
  }
  function fieldsOf(model,typeId,id,record){
    const type=model.types.find(item=>item.id===typeId);
    const values=instanceValues(typeId,id,record);
    return (type?.properties||[]).map(prop=>[prop.label,values[prop.name]??missing]);
  }
  function tableColumns(model,typeId){
    const type=model.types.find(item=>item.id===typeId);
    if(!type) return [];
    const names=tablePrefs[typeId]||[type.primaryKey];
    return names.map(name=>type.properties.find(prop=>prop.name===name)).filter(Boolean).map(prop=>({name:prop.name,label:prop.label}));
  }
  function decorateRow(model,id,typeId,title,subtitle,record){
    return row(id,typeId,title,subtitle,fieldsOf(model,typeId,id,record),instanceValues(typeId,id,record));
  }
  function incidentRows(mode,options,model){
    const records=options.records??M.tickets;
    if(mode==='list') return Object.entries(records)
      .slice(0,MAX_LIST_ROWS).map(([id,ticket])=>decorateRow(model,id,'itsm:Incident',ticket.title,`${id} · ${ticket.status}`,ticket));
    const no=(options.term??'').trim().toUpperCase();
    if(!isTicketNo(no)) return stop('请输入完整工单编号；不使用片段进行相似检索。');
    const ticket=records[no];
    if(!ticket) return stop('未找到该工单，未转向相似检索。');
    return [decorateRow(model,no,'itsm:Incident',ticket.title,`${no} · ${ticket.status}`,ticket)];
  }
  function coreRows(typeId,term,model){
    if(typeId==='core:Employee'){
      const person=M.staff.find(item=>item.code===term);
      return person?[decorateRow(model,person.code,typeId,person.name,person.code,person)]:stop('未找到此人员编码。');
    }
    if(typeId==='core:Organization') return M.departments[term]?[decorateRow(model,term,typeId,M.departments[term],term,{id:term})]:stop('未找到此组织编码。');
    return stop('此对象未配置实例查询。');
  }
  function readableRoute(model,typeId,options){
    if(!model.types.some(type=>type.id===typeId)) return {...stop('当前运行集合不包含此对象。','未配置'),reason:'unsupported'};
    const resolved=S.resolveRoute(model,typeId);
    const channel=resolved.key==='sql'?'中台 SQL 样例':'业务 API 样例';
    const reject=(reason,message)=>({...stop(message,channel),reason});
    if(resolved.key==='none'||!supported.has(typeId)) return {...stop('此对象未配置实例查询；语义定义或表引用不等于运行能力。','未配置'),reason:'unsupported'};
    const denied=options.channelDenied&&(!options.deniedTypeId||options.deniedTypeId===typeId);
    if(resolved.key==='sql'){
      if(!S.sqlReady(resolved.type)) return reject('sql_unbound','中台 SQL 路由缺少主键或承诺字段绑定，查询已停止。');
      const source=typeof options.sourceOf==='function'?options.sourceOf(resolved.type)
        :S.tables(resolved.type.packageKey,options.catalogVersion||resolved.type.schema?.version||1).find(item=>item.table===resolved.type.schema?.table);
      const failed=typeof options.catalogFailed==='function'?options.catalogFailed(resolved.type):false;
      if(S.sqlMappingBlocked(resolved.type,source,failed)) return reject('sql_blocked','中台 SQL 路由的已发布映射与当前目录不一致，查询已停止，不切换业务 API。');
      if(denied||options.sqlDenied) return reject('route_denied','中台 SQL 拒绝或失败，查询已停止，不切换业务 API。');
    }else if(options.apiDenied||denied) return reject('route_denied','业务 API 拒绝或失败，查询已停止，不切换数据库。');
    return {ok:true,resolved,channel,asOf:resolved.key==='sql'?SQL_AS_OF:null};
  }
  function query(model,typeId,term,mode='exact',options={}){
    const access=readableRoute(model,typeId,options);
    if(!access.ok) return access;
    const {resolved,channel,asOf}=access;
    const clean=(term??'').trim().toUpperCase();
    if(typeId!=='itsm:Incident'&&!clean) return stop('请输入业务编码。',channel);
    const rows=typeId==='itsm:Incident'?incidentRows(mode,{...options,term},model):coreRows(typeId,clean,model);
    if(!Array.isArray(rows)) return {...rows,channel};
    return {ok:true,rows,columns:tableColumns(model,typeId),channel,asOf,sql:resolved.key==='sql'?S.sqlPreview(resolved.type,mode):'',
      message:resolved.key==='sql'?`返回 ${rows.length} 条合成样例。数据截至 ${SQL_AS_OF}。`:`返回 ${rows.length} 条合成样例。`};
  }
  function previewRequest(model,typeId,term,mode='exact',scope='live'){
    const type=model.types.find(item=>item.id===typeId);
    const resolved=S.resolveRoute(model,typeId);
    const draft=scope==='draft';
    if(!type) return {title:draft?'当前草稿不包含此对象':'当前运行集合不包含此对象',desc:draft?'映射页只预览当前草稿。':'查询只使用当前上线集合。',code:''};
    if(resolved.key==='none') return {title:'未配置实例查询',desc:'语义定义或表引用不等于运行能力。',code:'此对象没有运行实例源。'};
    if(resolved.key==='sql'){
      const sql=S.sqlPreview(resolved.type,mode);
      return {title:`平台生成的只读 SQL · ${type.label}`,desc:draft?'由当前草稿映射拼接，页面不可编辑、不可直接执行，也不接受 SQL 输入。':'由已发布映射拼接，页面不可编辑、不可直接执行，也不接受 SQL 输入。',code:sql||'缺少主键或承诺字段绑定，无法生成语句。'};
    }
    const key=type.primaryKey||'id';
    const code=mode==='list'
      ? `渠道：业务 API\n对象：${typeId}\n方式：工单列表\n上限：${MAX_LIST_ROWS}\n失败不换渠`
      : `渠道：业务 API\n对象：${typeId}\n方式：精确查询\n${key} = ${(term||'').trim()||'（待填）'}\n失败不换渠`;
    return {title:`业务 API 请求预览 · ${type.label}`,desc:draft?'按当前草稿路由预览。不展示凭据，不开放自由输入，失败不换渠。':'按当前上线路由读取。不展示凭据，不开放自由输入，失败不换渠。',code};
  }
  const nodeKey=(typeId,id)=>`${typeId}:${id}`;
  const typeLabel=(model,typeId)=>model.types.find(type=>type.id===typeId)?.label||typeId;
  function loadInstance(typeId,id,records){
    if(typeId==='itsm:Incident'){
      const ticket=records[id];
      return ticket?{id,typeId,kind:'故障单',label:ticket.title,record:ticket}:null;
    }
    if(typeId==='core:Employee'){
      const person=M.staff.find(item=>item.code===id);
      return person?{id,typeId,kind:'员工',label:person.name,record:person}:null;
    }
    if(typeId==='core:Organization') return M.departments[id]?{id,typeId,kind:'组织',label:M.departments[id],record:{id}}:null;
    return null;
  }
  function readInstance(model,typeId,id,records,options){
    const access=readableRoute(model,typeId,options);
    if(!access.ok) return access;
    const loaded=typeId!=='itsm:Incident'||isTicketNo(id)?loadInstance(typeId,id,records):null;
    if(!loaded) return {ok:false,reason:'not_found',message:typeId==='itsm:Incident'?'未找到该工单，未转向相似检索。':'未找到对应业务编码。'};
    return {ok:true,instance:{...loaded,channel:access.channel,asOf:access.asOf}};
  }
  function relatedReads(model,node,records,options){
    const found=directoryNeighbors(model,node,records);
    const reporter=node.typeId==='itsm:Incident'&&(node.record.reporter||node.record.owner);
    const items=reporter&&M.bound(model,'itsm:reportedBy')
      ?[...found.items,{typeId:'core:Employee',id:reporter,label:'报告人'}]:found.items;
    const reads=items.map(item=>({item,read:readInstance(model,item.typeId,item.id,records,options)}));
    return {
      related:reads.filter(({read})=>read.ok).map(({item,read})=>({...item,title:read.instance.label,kind:read.instance.kind})),
      relatedNotice:[...new Set([found.message,...reads.filter(({read})=>!read.ok).map(({item,read})=>`${item.label}：${read.message}`)].filter(Boolean))].join(' ')
    };
  }
  function relatedOf(model,typeId,id,options={}){
    const records=options.records??M.tickets;
    const read=readInstance(model,typeId,id,records,options);
    return read.ok?relatedReads(model,read.instance,records,options).related:[];
  }
  function inspectInstance(model,typeId,id,options={}){
    const records=options.records??M.tickets;
    const read=readInstance(model,typeId,id,records,options);
    if(!read.ok) return null;
    const loaded=read.instance;
    return {
      ...decorateRow(model,id,typeId,loaded.label,`${id} · ${loaded.kind}`,loaded.record),
      kind:loaded.kind,channel:loaded.channel,asOf:loaded.asOf,
      ...relatedReads(model,loaded,records,options)
    };
  }
  function placeGraph(nodes){
    const hops=[...new Set(nodes.map(node=>node.hop))].sort((a,b)=>a-b);
    hops.forEach(hop=>{
      const group=nodes.filter(node=>node.hop===hop);
      group.forEach((node,index)=>{
        node.x=100+hop*260;
        node.y=70+index*92;
      });
    });
    const width=Math.max(720,160+(Math.max(0,...nodes.map(node=>node.hop))*260)+140);
    const height=Math.max(200,40+Math.max(1,...hops.map(hop=>nodes.filter(node=>node.hop===hop).length))*92);
    return {width,height};
  }
  function incidentNeighbors(model,node){
    if(node.typeId==='itsm:Incident'){
      if(!M.bound(model,'itsm:assignedTo')) return {stop:'unbound',message:'关系尚未绑定，无法继续查部门',items:[]};
      if(!node.record.code) return {stop:'missing_key',message:'缺少可解析的处理人编码，无法确定部门。不按姓名推断。',items:[]};
      return {items:[{typeId:'core:Employee',id:node.record.code,label:'处理人'}]};
    }
    if(node.typeId==='core:Employee'){
      if(!M.bound(model,'core:worksIn')) return {stop:'unbound',message:'任职于未绑定',items:[]};
      if(!node.record.dept) return {stop:'missing_key',message:'缺少组织编码，无法确定部门。',items:[]};
      return {items:[{typeId:'core:Organization',id:node.record.dept,label:'任职于'}]};
    }
    return {items:[]};
  }
  function employeeOrganization(model,id,options={}){
    const records=options.records??M.tickets;
    const read=readInstance(model,'core:Employee',id,records,options);
    if(!read.ok) return read;
    const employee=read.instance, path=incidentNeighbors(model,employee);
    if(path.stop) return {employee,ok:false,reason:path.stop,message:path.message};
    const org=readInstance(model,'core:Organization',path.items[0].id,records,options);
    return org.ok?{ok:true,employee,organization:org.instance}:{...org,employee};
  }
  function directoryNeighbors(model,node,records){
    if(node.typeId==='itsm:Incident') return incidentNeighbors(model,node);
    const worksIn=M.bound(model,'core:worksIn');
    if(node.typeId==='core:Organization') return {items:worksIn?M.staff.filter(person=>person.dept===node.id)
      .map(person=>({typeId:'core:Employee',id:person.code,label:'任职员工'})):[]};
    const items=worksIn&&node.record.dept?[{typeId:'core:Organization',id:node.record.dept,label:'任职于'}]:[];
    const tickets=M.bound(model,'itsm:assignedTo')?Object.entries(records).filter(([,ticket])=>ticket.code===node.id)
      .map(([id])=>({typeId:'itsm:Incident',id,label:'处理工单'})):[];
    return {items:[...items,...tickets]};
  }
  function expandInstance(model,typeId,id,options={}){
    const records=options.records??M.tickets;
    const hops=Math.max(1,Math.min(MAX_GRAPH_HOPS,Number(options.hops)||MAX_GRAPH_HOPS));
    const fanout=Math.max(1,Number(options.fanout)||MAX_GRAPH_FANOUT);
    const nodeLimit=Math.max(2,Number(options.maxNodes)||MAX_GRAPH_NODES);
    const empty=(reason,message)=>({nodes:[],edges:[],message,reason,hops,fanout,nodeLimit,truncated:0,width:720,height:200});
    const start=readInstance(model,typeId,id,records,options);
    if(!start.ok) return empty(start.reason,start.message);
    const startNode={...start.instance,hop:0,key:nodeKey(typeId,id)};
    const nodes=[startNode],edges=[],seen=new Set([startNode.key]),stops=new Map();
    let truncated=0;
    let frontier=[startNode];
    const walk=typeId==='itsm:Incident'?incidentNeighbors:directoryNeighbors;
    for(let hop=1;hop<=hops;hop++){
      const next=[];
      for(const current of frontier){
        const found=walk(model,current,records);
        if(found.stop) stops.set(found.message,found.stop);
        const visible=found.items.filter(item=>!seen.has(nodeKey(item.typeId,item.id)));
        if(visible.length>fanout) truncated+=visible.length-fanout;
        for(const item of visible.slice(0,fanout)){
          const key=nodeKey(item.typeId,item.id);
          if(seen.has(key)) continue;
          if(nodes.length>=nodeLimit){truncated++;continue;}
          const read=readInstance(model,item.typeId,item.id,records,options);
          if(!read.ok){stops.set(`${item.label}：${read.message}`,read.reason);continue;}
          const added={...read.instance,hop,key};
          seen.add(key);nodes.push(added);next.push(added);
          edges.push({from:nodes.indexOf(current),to:nodes.length-1,label:item.label});
        }
      }
      frontier=next;
    }
    const reason=stops.values().next().value||'resolved';
    const box=placeGraph(nodes);
    let message=`从 ${typeLabel(model,typeId)} ${id} 展开 ${hops} 跳，得到 ${nodes.length} 个实例。`;
    if(stops.size) message+=` 部分路径停止：${[...stops.keys()].join(' ')}`;
    else if(typeId==='itsm:Incident'&&nodes.length===3) message=`${id} 的处理人是${nodes[1].label}，所属部门为${nodes[2].label}。`;
    else if(nodes.length===1) message=`${typeLabel(model,typeId)} ${id} 没有可继续展开的已配置实例关系。`;
    if(truncated) message+=` 已按扇出或节点上限截断 ${truncated} 条关联。`;
    return {nodes,edges,message,reason,hops,fanout,nodeLimit,truncated,...box};
  }
  function instanceGraph(model,no,records=M.tickets,options={}){
    return expandInstance(model,'itsm:Incident',no,{...options,records,hops:options.hops??MAX_GRAPH_HOPS});
  }
  function sampleTerm(typeId){
    if(typeId==='itsm:Incident') return 'GZ00000086';
    if(typeId==='core:Employee') return '10002';
    if(typeId==='core:Organization') return 'ORG-02';
    return '';
  }
  function bindingKey(type){
    if(!type) return '';
    return `${type.schema?.table||''}|${(type.schema?.fields||[]).map(field=>`${field.name}:${field.column}`).sort().join(',')}`;
  }
  function routes(model,liveModel){
    return model.types.map(type=>{
      const resolved=S.resolveRoute(model,type.id);
      const liveType=liveModel?.types.find(item=>item.id===type.id);
      const live=liveType?S.resolveRoute(liveModel,type.id):null;
      const bound=type.schema?.fields.length??0, table=type.schema?.table??'未引用';
      const liveBound=liveType?.schema?.fields.length??0;
      const changed=!!live&&(live.route!==resolved.route||bindingKey(liveType)!==bindingKey(type));
      return {id:type.id,label:type.label,pkg:type.packageKey,pkgLabel:model.packages[type.packageKey]?.label||type.packageKey,
        table,bound,total:type.properties.length,liveBound,
        route:resolved.route,routeKey:resolved.key,inherited:resolved.inherited,freshness:resolved.freshness,
        source:resolved.inherited?'继承域':'对象覆盖',override:type.queryRoute||'',
        domain:model.packages[type.packageKey]?.queryRoute||'api',
        state:type.schema?'已绑定结构':'仅语义定义',
        sqlGap:resolved.key==='sql'&&!S.sqlReady(type),
        liveRoute:live?live.route:'未上线',
        alignment:!live?'未上线':changed?'待发布后生效':'与上线一致'};
    });
  }
  function referencedTypeIds(model,pkgKey){
    const imported=new Set(model.packages[pkgKey]?.imports||[]);
    const byId=id=>model.types.find(type=>type.id===id);
    const seen=new Set(model.types.filter(type=>type.packageKey===pkgKey).map(type=>type.id));
    const queue=[...seen], found=new Set();
    while(queue.length){
      const id=queue.shift();
      (model.links||[]).forEach(link=>{
        const other=link.from===id?link.to:link.to===id?link.from:null;
        if(!other||seen.has(other)) return;
        const type=byId(other);
        if(!type) return;
        seen.add(other);
        if(imported.has(type.packageKey)){found.add(other);queue.push(other);}
        else if(type.packageKey===pkgKey) queue.push(other);
      });
    }
    return found;
  }
  function referencedRoutes(model,pkgKey,liveModel){
    const ids=referencedTypeIds(model,pkgKey);
    return routes(model,liveModel).filter(row=>ids.has(row.id)).map(row=>({...row,referenced:true}));
  }
  function domainRoutes(model){
    return Object.values(model.packages).map(pkg=>({
      key:pkg.key,label:pkg.label,route:pkg.queryRoute==='sql'?'中台 SQL':'业务 API',
      count:model.types.filter(type=>type.packageKey===pkg.key).length,
      isolated:!M.isReleaseMember(pkg.key)
    }));
  }
  function previewDraftRequest(model,typeId){
    const preview=previewRequest(model,typeId,sampleTerm(typeId),'exact','draft');
    return {...preview,desc:`按当前草稿预览。查询浏览仍使用当前上线集合，需发布并上线后才生效。${preview.desc}`};
  }
  function driftImpact(draft,liveModel,alert){
    const draftRoute=S.resolveRoute(draft,alert.id);
    const liveHas=!!liveModel?.types.some(type=>type.id===alert.id);
    const liveRoute=liveHas?S.resolveRoute(liveModel,alert.id):{key:'none',route:'未上线'};
    const publishSql=!!alert.block&&draftRoute.key==='sql';
    const querySql=!!alert.block&&liveRoute.key==='sql';
    const badge=!alert.block?'提醒':publishSql&&querySql?'阻断发布与查询':publishSql?'阻断发布':querySql?'阻断查询':'阻断';
    let note='列变化不能靠标记已处理消除。';
    if(publishSql&&querySql) note='草稿与上线都走中台 SQL。失效列会阻断新发布和对应查询。';
    else if(querySql) note=`当前上线仍走${liveRoute.route}，列变化会阻断对应查询。草稿路由是${draftRoute.route}，发布并上线后查询才会改用草稿渠道。`;
    else if(publishSql) note=`草稿已改走中台 SQL，失效列会阻断新发布。当前上线仍是${liveRoute.route}，查询浏览暂不受这份草稿影响。`;
    else if(alert.block) note=`结构引用待修复。当前上线是${liveRoute.route}，查询浏览只读取上线路由，不因草稿变化换渠。`;
    else note=`仍走业务 API 或仅作建模依据时，先核对接模影响。当前上线是${liveRoute.route}。`;
    return {badge,note,draftRoute:draftRoute.route,liveRoute:liveRoute.route,publishSql,querySql};
  }
  function tableSource(tableId,catalog){
    const table=catalog.find(item=>item.table===tableId);
    if(!table) throw Error(`${tableId} 不在目录`);
    if(table.failed) throw Error(`${tableId} 采集不完整，请先重试采集`);
    const [primary,...properties]=table.columns;
    const text=[`对象：${table.label} | ${table.localName} | ${primary.name} | ${primary.label}`,
      ...properties.map(column=>`属性：${table.localName} | ${column.name} | ${column.label} | ${S.dataType(column)}`)].join('\n');
    return {label:`${table.table} / S${table.version}`,text};
  }
  function sourceText(pkg,tables,material,catalog=S.tables(pkg),materialLabel='本地文件与文本'){
    if(!tables.length&&!material.trim()) throw Error('至少选择物理表或文本材料');
    const local=material.trim();
    const sources=[...tables.map(table=>tableSource(table,catalog)),...(local?[{label:materialLabel,text:local}]:[])];
    return {text:sources.map(source=>source.text).join('\n'),sources,
      parts:{tables:tables.length,files:local?1:0}};
  }
  function evaluate(model){
    const resolved=instanceGraph(model,'GZ00000086'), missing=instanceGraph(model,'GZ00000087');
    const cases=[
      {id:'EXACT-01',label:'完整单号精确查询',pass:R=>R.query(model,'itsm:Incident','GZ00000086','exact').rows[0]?.id==='GZ00000086',expected:'返回 GZ00000086'},
      {id:'EXACT-02',label:'不存在单号不做相似回退',pass:R=>{const result=R.query(model,'itsm:Incident','GZ00000000','exact');return !result.ok&&result.rows.length===0;},expected:'零结果并停止'},
      {id:'PATH-01',label:'处理人两跳解析',pass:()=>resolved.reason==='resolved'&&resolved.nodes.map(node=>node.id).join(' / ')==='GZ00000086 / 10002 / ORG-02'&&resolved.edges.length===2,expected:'故障单 → 员工 → 组织'},
      {id:'PATH-02',label:'缺人员编码停止推断',pass:()=>missing.reason==='missing_key'&&missing.nodes.length===1&&missing.nodes[0].id==='GZ00000087'&&!missing.edges.length,expected:'不按姓名推断'}
    ];
    return cases.map(({pass,...item})=>({...item,status:pass({query})?'pass':'fail'}));
  }
  function copyReleaseToDraft(draft,release){
    const next=M.withRelease(draft,release);
    const ids=new Set(next.types.map(type=>type.id));
    const dangling=next.links.find(link=>!ids.has(link.from)||!ids.has(link.to));
    if(dangling) throw Error(`无法复制历史：关系 ${dangling.id} 引用缺失端点 ${ids.has(dangling.from)?dangling.to:dangling.from}，请先核对依赖。`);
    return next;
  }
  function agentProbe(name,input){
    const tool=agentTools.find(item=>item.name===name);
    const spec=specs.find(item=>item.name===name);
    if(!tool) return {outcome:'rejected',message:'工具不在五个固定工具契约中。'};
    let params;
    try{params=JSON.parse(input??tool.input);}
    catch{return {outcome:'rejected',message:'示例不是有效的 JSON。'};}
    const allowed=['packageKey','scenarioKey',...Object.keys(spec.args)];
    if(!isRecord(params)||params.packageKey!=='itsm'||params.scenarioKey!==(spec.scenario??inquiry)||
      Object.keys(params).some(key=>!allowed.includes(key))||!spec.accepts(params)){
      return {outcome:'rejected',message:'示例工具入参不符合当前场景或离线检查边界。'};
    }
    if(name==='execute_action') return {outcome:'preview_required',message:'动作预览入参校验通过；未执行预览或提交。提交须另行确认并验证令牌。',tool};
    return {outcome:'validated',message:'离线契约检查通过，不代表 MCP 已连接或业务 API 已联调。',tool};
  }
  return {MAX_LIST_ROWS,MAX_GRAPH_HOPS,MAX_GRAPH_FANOUT,MAX_GRAPH_NODES,SQL_AS_OF,connections,agentTools,supported,query,previewRequest,previewDraftRequest,driftImpact,inspectInstance,relatedOf,employeeOrganization,tableColumns,instanceGraph,expandInstance,routes,referencedRoutes,domainRoutes,sampleTerm,sourceText,evaluate,agentProbe,copyReleaseToDraft,resolveRoute:S.resolveRoute,sqlPreview:S.sqlPreview,sqlReady:S.sqlReady,sqlMappingBlocked:S.sqlMappingBlocked};
})();
if(typeof module==='object') module.exports=RuntimeTools;
