/* ITSM catalog metadata from real tables. Modeling reads no rows; SQL preview is generated, not executed.
   Incident columns come from ws_order_instance joined with ws_incident on number. */
const SchemaReview=(()=>{
  const M=typeof module==='object'?require('./model.js'):OntoModel;
  const column=(column,name,label,type='VARCHAR(32)')=>({column,name,label,type});
  const catalog={
    itsm:[{table:'ws_order_instance',localName:'Incident',label:'故障单',columns:[
      column('number','ticketNo','故障单号'),column('short_description','title','标题','VARCHAR(200)'),
      column('status','status','处理状态','INTEGER'),column('assignment_to','assigneeEmployeeCode','处理人编码','BIGINT'),
      column('reporter_by','reporterEmployeeCode','报告人编码','BIGINT'),column('close_notes','resolution','关闭说明','TEXT'),
      column('description','description','描述','TEXT'),column('priority','priority','优先级'),
      column('assignment_group','assignmentGroupId','处理组标识','BIGINT'),column('configuration_item','configurationItemId','配置项标识','BIGINT'),
      column('category','category','分类'),column('impact','impact','影响度'),column('urgency','urgency','紧急度'),
      column('channel','channel','渠道'),column('problem_number','problemNumber','关联问题单号'),
      column('change_request_number','changeRequestNumber','关联变更单号')
    ]},{table:'sc_catalog',localName:'ServiceCatalog',label:'服务目录',columns:[
      column('sys_id','catalogId','服务目录标识','BIGINT'),column('title','name','服务目录名称','VARCHAR(200)'),column('display_name','displayName','显示名')
    ]}],
    core:[{table:'mdm.employee',localName:'Employee',label:'员工',columns:[
      column('employee_code','employeeCode','人员编码'),column('full_name','name','姓名'),column('org_code','orgCode','所属组织编码')
    ]},{table:'mdm.organization',localName:'Organization',label:'组织',columns:[
      column('org_code','orgCode','组织编码'),column('org_name','name','名称'),column('parent_code','parentOrgCode','上级组织编码')
    ]}],
    sandbox:[{table:'oa.leave_request',localName:'LeaveRequest',label:'请假单',columns:[
      column('leave_no','leaveNo','请假单号'),column('applicant_code','applicantCode','申请人编码'),column('start_on','startOn','开始日期','DATE')
    ]}]
  };
  const dataType=c=>c.type==='DATE'?'date':'string';
  function tables(pkg,version=1){
    const list=M.isReleaseMember(pkg)?catalog[pkg]:catalog.sandbox;
    return list.map(t=>{
      const rename=t.table==='ws_order_instance'?'assignment_to':t.columns[1].column;
      const columns=t.columns.map((c,i)=>{
        const base={...c,primary:i===0};
        if(version===1) return base;
        if(c.column===rename) return {...base,column:rename==='assignment_to'?'assignment_user_id':rename+'_v2'};
        return c.column==='short_description'?{...base,type:'VARCHAR(300)'}:base;
      });
      const added=t.table==='ws_order_instance'?column('watch_list','watchList','关注人'):column('updated_on','updatedOn','更新时间');
      return {...t,version,columns:version===1?columns:[...columns,added]};
    });
  }
  function propose(model,pkg,source,target=''){
    const existing=model.types.find(t=>t.packageKey===pkg&&(target?t.id===target:t.schema?.table===source.table))??
      model.types.find(t=>t.id===`${pkg}:${source.localName}`);
    const fields=source.columns.map(c=>{
      const old=existing?.schema?.fields.find(f=>f.column===c.column);
      const name=old?.name??c.name;
      const property=existing?.properties.find(p=>p.name===name);
      return {...c,name,label:property?.label??c.label,selected:!existing?.schema||!!old,
        reason:old?'已绑定':property?'复用属性':'新增属性'};
    });
    const mappings=existing?existing.properties.map(property=>{
      const bound=existing.schema?.fields.find(field=>field.name===property.name);
      const live=bound&&source.columns.find(column=>column.column===bound.column);
      const suggested=!existing.schema&&source.columns.find(column=>column.name===property.name);
      return {name:property.name,label:property.label,dataType:property.dataType,required:property.required,
        primary:property.name===existing.primaryKey,column:live?.column||suggested?.column||'',stale:!!(bound&&!live)};
    }):fields.map(field=>({name:field.name,label:field.label,dataType:dataType(field),required:field.primary,
      primary:field.primary,column:field.column,stale:false}));
    const used=new Set(mappings.map(item=>item.column).filter(Boolean));
    const extras=existing?source.columns.filter(column=>!used.has(column.column)).map(column=>({
      column:column.column,name:column.name,label:column.label,type:column.type,selected:false,primary:false
    })):[];
    return {pkg,table:source.table,version:source.version,fields,mappings,extras,
      localName:existing?.localName??source.localName,label:existing?.label??source.label};
  }
  function fieldsFromMappings(plan,source){
    if(!plan.mappings) return plan.fields;
    const used=new Set();
    const rows=[];
    for(const mapping of plan.mappings){
      if(!mapping.column) continue;
      const column=source.columns.find(item=>item.column===mapping.column);
      if(!column) throw Error('字段已不可见，请刷新目录');
      used.add(column.column);
      rows.push({...column,name:mapping.name,label:mapping.label,selected:true,primary:!!mapping.primary,reason:'复用属性'});
    }
    for(const extra of plan.extras||[]){
      if(!extra.selected||used.has(extra.column)) continue;
      const column=source.columns.find(item=>item.column===extra.column);
      if(!column) throw Error('字段已不可见，请刷新目录');
      used.add(column.column);
      rows.push({...column,name:extra.name,label:extra.label,selected:true,primary:false,reason:'新增属性'});
    }
    return source.columns.map(column=>rows.find(row=>row.column===column.column)??{...column,selected:false,name:column.name,reason:'跳过'});
  }
  function mappingRows(type,source){
    return (type?.properties||[]).map(property=>{
      const field=type.schema?.fields.find(item=>item.name===property.name);
      const live=field&&source?.columns?.find(column=>column.column===field.column);
      const status=!type.schema?'未引用':!field?'未绑定':!live?'列已失效':field.type!==live.type?'类型待核对':'已映射';
      return {name:property.name,label:property.label,dataType:property.dataType,required:property.required,
        primary:property.name===type.primaryKey,column:field?.column||'',type:live?.type||field?.type||'',status};
    });
  }
  function unusedColumns(type,source){
    if(!type?.schema||!source?.columns) return [];
    const used=new Set(type.schema.fields.map(field=>field.column));
    return source.columns.filter(column=>!used.has(column.column));
  }
  function selectedFields(plan,source,old){
    const picked=plan.fields.filter(f=>f.selected);
    const fields=picked.map(f=>{
      const c=source.columns.find(c=>c.column===f.column);
      if(!c) throw Error('字段已不可见，请刷新目录');
      return {name:f.name,column:c.column,type:c.type};
    });
    const pk=fields.find(f=>f.column===source.columns[0].column);
    if(!pk||old&&pk.name!==old.primaryKey) throw Error('必须绑定业务主键，不能替换原主键');
    for(const key of ['name','column']){
      if(new Set(fields.map(f=>f[key])).size!==fields.length) throw Error('字段或目标属性重复，请逐项核对');
    }
    if(old?.schema?.fields.some(f=>!fields.some(x=>x.name===f.name))) throw Error('原绑定缺少对应字段，请重新绑定；不会隐式删除属性');
    const properties=picked.map((f,i)=>{
      const p=old?.properties.find(p=>p.name===f.name);
      const type=dataType(fields[i]);
      if(p&&p.dataType!==type) throw Error(`属性 ${p.name} 的类型不兼容`);
      return p??{name:f.name,label:f.label,dataType:type,required:fields[i]===pk};
    });
    return {fields,properties,primaryKey:pk.name};
  }
  function apply(model,plan,latest){
    const {pkg,localName,label,table,version}=plan;
    if(!Object.hasOwn(model.packages,pkg)||latest.table!==table||latest.version!==version) throw Error('目录快照已变化，请重新预览');
    const source=tables(pkg,version).find(t=>t.table===table);
    if(!source) throw Error('表不在目标包的目录范围');
    const id=`${pkg}:${localName}`, old=model.types.find(t=>t.id===id);
    if(old?.schema&&old.schema.table!==table) throw Error('对象已绑定其他表，不可隐式覆盖');
    if(model.types.some(t=>t.packageKey===pkg&&t.schema?.table===table&&t.id!==id)) throw Error('本包已有对象引用该表，请更新原对象');
    const reserved=tables(pkg).find(t=>t.localName===localName);
    if((reserved&&reserved.table!==table)||(old&&!old.schema&&old.primaryKey!==source.columns[0].name)){
      throw Error('业务键口径不一致，请选择匹配的表；不能将其他业务编码当作本对象的主键');
    }
    const {fields,properties,primaryKey}=selectedFields(plan,source,old);
    const next=M.merge(model,{packageKey:pkg,objectTypes:[{localName,label,primaryKey,properties}]});
    const schema={table,version,fields};
    return {...next,types:next.types.map(t=>t.id===id?{...t,schema}:t)};
  }
  function issues(model,source){
    return model.types.filter(t=>t.schema?.table===source.table).flatMap(t=>{
      const changes=t.schema.fields.flatMap(f=>{
        const c=source.columns.find(c=>c.column===f.column);
        if(c?.type===f.type) return [];
        const links=model.links.filter(l=>l.from===t.id&&l.kind==='key'&&l.field===f.name);
        const impact=[`${t.localName}.${f.name}`,...links.map(l=>l.localName)];
        if(links.some(l=>l.id==='itsm:assignedTo')) impact.push('运维问询 · 处理人所属部门');
        const replacement=source.columns.find(x=>x.name===f.name);
        const detail=c?`${f.type} → ${c.type}`:`原列缺失${replacement?' · 疑似改名为 '+replacement.column:''}`;
        return [{id:t.id,column:f.column,detail,block:!c,impact:impact.join(' → ')}];
      });
      if(source.version===t.schema.version) return changes;
      const previous=tables(t.packageKey,t.schema.version).find(x=>x.table===source.table);
      const additions=source.columns.filter(c=>!previous.columns.some(x=>x.column===c.column)&&!t.schema.fields.some(f=>f.name===c.name));
      return [...changes,...additions.map(c=>({id:t.id,column:c.column,detail:'新增列 · 可选',block:false,impact:'未纳入模型，不影响现有属性'}))];
    });
  }
  function sqlReady(type){
    if(!type?.schema?.fields?.length) return false;
    const bound=new Set(type.schema.fields.map(field=>field.name));
    if(!bound.has(type.primaryKey)) return false;
    return (type.properties||[]).filter(property=>property.required).every(property=>bound.has(property.name));
  }
  function sqlMappingBlocked(type,source,failed=false){
    if(!sqlReady(type)) return true;
    if(failed||!source) return true;
    return issues({types:[type],links:[]},source).some(item=>item.block);
  }
  function resolveRoute(model,typeId){
    const type=model.types.find(item=>item.id===typeId);
    if(!type) return {key:'none',route:'未配置',inherited:true,freshness:'—',type:null};
    const domain=model.packages[type.packageKey]?.queryRoute==='sql'?'sql':'api';
    const own=type.queryRoute==='sql'||type.queryRoute==='api'?type.queryRoute:null;
    const chosen=own||domain;
    if(chosen==='sql') return {key:'sql',route:'中台 SQL',inherited:!own,freshness:'截至中台快照',type};
    if(['itsm:Incident','core:Employee','core:Organization'].includes(typeId))
      return {key:'api',route:'业务 API',inherited:!own,freshness:'业务系统当前值',type};
    return {key:'none',route:'未配置',inherited:!own,freshness:'—',type};
  }
  const INCIDENT_DETAIL_COLUMNS=new Set(['category','impact','urgency','channel','problem_number','change_request_number']);
  function incidentSqlPreview(type,mode){
    const fields=type.schema.fields.map(field=>`${INCIDENT_DETAIL_COLUMNS.has(field.column)?'i':'o'}.${field.column}`);
    const join=fields.some(field=>field.startsWith('i.'))?'\nLEFT JOIN ws_incident AS i ON i.number = o.number':'';
    const suffix=mode==='list'?'\nORDER BY o.number':' AND o.number = :ticketNo';
    return `SELECT ${fields.join(', ')}\nFROM ws_order_instance AS o${join}\nWHERE o.type = 'GZ'${suffix}\nLIMIT 20`;
  }
  function sqlPreview(type,mode='exact'){
    if(!sqlReady(type)) return '';
    if(type.id==='itsm:Incident'&&type.schema.table==='ws_order_instance') return incidentSqlPreview(type,mode);
    const columns=type.schema.fields.map(field=>field.column).join(', ');
    const pk=type.schema.fields.find(field=>field.name===type.primaryKey).column;
    const filter=mode==='list'?'WHERE /* 列表条件由平台拼接 */ 1=1':`WHERE ${pk} = :${type.primaryKey}`;
    return `SELECT ${columns}\nFROM ${type.schema.table}\n${filter}\nLIMIT 20`;
  }
  // Policy rehearsal follows the published object route and never switches channels.
  function probe(operation,route='api'){
    if(operation==='write') return {ok:false,channel:'业务 API',message:'写动作与写前核对仍走业务 API · 禁止数据库写入'};
    if(operation==='denied') return route==='sql'
      ?{ok:false,channel:'中台 SQL',message:'中台 SQL 拒绝或失败，查询已停止，不切换业务 API。'}
      :{ok:false,channel:'业务 API',message:'接口拒绝 · 不回退数据库'};
    if(operation==='exact') return route==='sql'
      ?{ok:true,channel:'中台 SQL',message:'按已发布映射查询 · GZ00000086 / 处理中 · 数据截至 2026-12-22 00:00'}
      :{ok:true,channel:'业务 API',message:'按单号查单 · 处理中'};
    return {ok:false,channel:'已阻断',message:'未登记的取数操作已拒绝'};
  }
  return {tables,propose,apply,issues,probe,dataType,sqlReady,sqlMappingBlocked,resolveRoute,sqlPreview,mappingRows,unusedColumns,fieldsFromMappings};
})();
if(typeof module==='object') module.exports=SchemaReview;
