/* Catalog observations have their own lifetime: undo restores mappings, never the source. */
function useCatalog(draft){
  const {shallowRef,computed}=Vue, S=SchemaReview;
  const scans=shallowRef({});
  const key=(pkg,table)=>`${pkg}:${table}`;
  const observation=(pkg,table)=>scans.value[key(pkg,table)]??{version:1,failed:false,time:'09:00'};
  function current(pkg,table){
    const scan=observation(pkg,table);
    return S.tables(pkg,scan.version).find(t=>t.table===table);
  }
  function compare(type){
    if(!type?.schema) return [];
    const {packageKey:pkg,schema:{table}}=type;
    const diff=S.issues(draft.value,current(pkg,table)).filter(row=>row.id===type.id);
    return observation(pkg,table).failed?[{id:type.id,column:table,block:true,detail:'采集不完整',impact:'保留上次完整快照，不能据此判定删列。请重新检测。'},...diff]:diff;
  }
  const alerts=computed(()=>draft.value.types.filter(t=>t.schema).flatMap(t=>{
    const issues=compare(t);
    return issues.length?[{id:t.id,pkg:t.packageKey,table:t.schema.table,block:issues.some(d=>d.block),issues}]:[];
  }));
  const gate=computed(()=>{
    const found=alerts.value.filter(a=>OntoModel.isReleaseMember(a.pkg));
    const sqlBlocked=draft.value.types.filter(type=>OntoModel.isReleaseMember(type.packageKey)&&S.resolveRoute(draft.value,type.id).key==='sql')
      .flatMap(type=>{
        const reasons=[];
        if(!S.sqlReady(type)) reasons.push(`${type.label} · SQL 路由缺少主键或承诺字段绑定`);
        const alert=found.find(item=>item.id===type.id);
        if(alert?.block) reasons.push(`${type.schema.table} · SQL 路由列变化，阻断新发布和对应查询`);
        return reasons;
      });
    const blocked=found.some(a=>a.block)||sqlBlocked.length>0;
    const reason=[...found.map(a=>`${a.table} · ${a.block?'引用待修复或重检':'有兼容变化'}`),...sqlBlocked].join('；');
    return {key:'schema_reference',label:'中台结构引用',status:blocked?'fail':found.length?'warn':'pass',reason};
  });
  function observe(type,kind){
    const {packageKey:pkg,schema:{table}}=type, previous=observation(pkg,table);
    const failed=kind==='failed',version=kind==='change'?2:previous.version;
    const time=failed?previous.time:new Date().toLocaleTimeString('zh-CN',{hour12:false});
    scans.value={...scans.value,[key(pkg,table)]:{version,failed,time}};
    return failed!==previous.failed||version!==previous.version;
  }
  return {observation,current,compare,alerts,gate,observe};
}

function useSchemaStudio(history,ui,session){
  const {ref,computed}=Vue, S=SchemaReview, catalog=history.catalog;
  const plan=ref(null),search=ref('');
  const source=computed(()=>plan.value&&catalog.current(plan.value.pkg,plan.value.table));
  const selectedObject=computed(()=>plan.value&&history.draft.value.types.find(t=>t.id===`${plan.value.pkg}:${plan.value.localName}`));
  const available=computed(()=>plan.value?S.tables(plan.value.pkg).filter(t=>
    `${t.table} ${t.label}`.toLowerCase().includes(search.value.trim().toLowerCase())):[]);
  const canMaintain=computed(()=>!history.readOnly.value&&!!session.value);
  const currentScan=computed(()=>ui.obj.value?.schema&&catalog.observation(ui.obj.value.packageKey,ui.obj.value.schema.table));
  const drift=computed(()=>history.readOnly.value?[]:catalog.compare(ui.obj.value));
  const chosen=computed(()=>plan.value?.fields.filter(f=>f.selected)??[]);
  const sourceTable=computed(()=>ui.obj.value?.schema&&catalog.current(ui.obj.value.packageKey,ui.obj.value.schema.table));
  const mappingRows=computed(()=>S.mappingRows(ui.obj.value,sourceTable.value));
  const unusedColumns=computed(()=>S.unusedColumns(ui.obj.value,sourceTable.value));
  function bindPreview(bind,pkg){
    const source=catalog.current(pkg,bind.table);
    const plan=S.propose(history.draft.value,pkg,source);
    return S.mappingRows({properties:plan.mappings.map(item=>({name:item.name,label:item.label,dataType:item.dataType,required:item.required})),
      primaryKey:plan.mappings.find(item=>item.primary)?.name,schema:{fields:plan.mappings.filter(item=>item.column).map(item=>{
        const column=source.columns.find(entry=>entry.column===item.column);
        return {name:item.name,column:item.column,type:column?.type||''};
      })}},source);
  }
  const schemaDelta=computed(()=>ui.staged.value?.items.flatMap(item=>{
    const previous=item.before?.schema?.fields??[];
    return item.after.schema.fields.map(f=>{
      const before=previous.find(p=>p.name===f.name);
      const show=p=>p?`${p.column} · ${p.type}`:'未绑定';
      return {name:f.name,before:show(before),after:show(f),added:!item.before?.properties.some(p=>p.name===f.name)};
    });
  })??[]);
  function locateSource(id){ui.switchView(null);ui.open(id);ui.tab.value='数据来源';}
  function pickTable(pkg,table,target){
    plan.value=S.propose(history.draft.value,pkg,catalog.current(pkg,table),target);
    ui.error.value='';
  }
  function startSchema(pkg,target){
    if(!canMaintain.value) return;
    const list=S.tables(pkg);
    const table=target?.schema?.table??list.find(t=>t.localName===target?.localName)?.table??list[0].table;
    search.value='';pickTable(pkg,table,target?.id);ui.show('编辑字段绑定',{target:target?.id});
  }
  function setMapping(property,column){
    if(!plan.value?.mappings) return;
    plan.value={...plan.value,
      mappings:plan.value.mappings.map(item=>item.name===property?{...item,column,stale:false}:item.column===column?{...item,column:''}:item),
      extras:(plan.value.extras||[]).map(item=>item.column===column?{...item,selected:false}:item)};
  }
  function previewSchema(){
    try{
      const {pkg,localName,table,version}=plan.value;
      const scan=catalog.observation(pkg,table);
      if(scan.failed) throw Error('本次采集不完整，请在当前目录重试采集');
      if(selectedObject.value&&plan.value.mappings) plan.value={...plan.value,fields:S.fieldsFromMappings(plan.value,source.value)};
      const next=S.apply(history.draft.value,plan.value,source.value);
      const id=`${pkg}:${localName}`;
      ui.stageChange(next,`结构绑定 · ${table} / S${version} → ${id}`,id,[],()=>locateSource(id),
        ()=>canMaintain.value&&catalog.observation(pkg,table).version===version&&!catalog.observation(pkg,table).failed);
      ui.error.value='';ui.modal.value.scrollTop=0;
    }catch(e){ui.error.value=e.message;}
  }
  function scanSchema(kind){
    const t=ui.obj.value;
    if(!canMaintain.value||ui.locked.value||!t?.schema) return;
    const changed=catalog.observe(t,kind);
    if(changed&&OntoModel.isReleaseMember(t.packageKey)) history.report.value=null;
    const outcome=currentScan.value.failed?'blocked':drift.value.length?'changed':'matched';
    history.audit(`检测表结构 · ${t.schema.table}`,outcome,session.value.name,
      `${t.id} · S${t.schema.version} → ${currentScan.value.failed?'采集不完整':'S'+currentScan.value.version} · ${drift.value.map(d=>d.column).join('、')||'一致'}`);
    ui.tip(outcome==='matched'?'结构一致 · 未修改草稿':outcome==='blocked'?'采集失败 · 已保留完整快照':'发现结构差异 · 待人工核对');
  }
  function applyRoute(next,title){
    try{history.change(next,title);ui.tip(title);ui.error.value='';}
    catch(e){ui.error.value=e.message;ui.tip(e.message);}
  }
  function setDomainRoute(pkg,route){
    if(!canMaintain.value||history.readOnly.value) return;
    const current=history.draft.value.packages[pkg];
    if(!current) return;
    const nextPkg={...current};
    if(route==='sql') nextPkg.queryRoute='sql'; else delete nextPkg.queryRoute;
    applyRoute({...history.draft.value,packages:{...history.draft.value.packages,[pkg]:nextPkg}},`域默认路由 · ${current.label} · ${route==='sql'?'中台 SQL':'业务 API'}`);
  }
  function setObjectRoute(type,route){
    if(!canMaintain.value||ui.locked.value||!type) return;
    if(route==='sql'&&!S.sqlReady(type)){ui.tip('中台 SQL 需要先绑定主键和承诺字段');return;}
    const nextType={...type};
    if(route==='sql'||route==='api') nextType.queryRoute=route; else delete nextType.queryRoute;
    applyRoute({...history.draft.value,types:history.draft.value.types.map(item=>item.id===type.id?nextType:item)},
      `实例路由 · ${type.label} · ${route==='sql'?'中台 SQL':route==='api'?'业务 API':'继承域默认'}`);
  }
  const planFailed=computed(()=>plan.value&&catalog.observation(plan.value.pkg,plan.value.table).failed);
  function retryCatalog(){
    if(!canMaintain.value||!planFailed.value) return;
    const {pkg,table}=plan.value;
    catalog.observe({packageKey:pkg,schema:{table}},'refresh');
    if(OntoModel.isReleaseMember(pkg)&&history.draft.value.types.some(t=>t.schema?.table===table)) history.report.value=null;
    history.audit(`重试采集 · ${table}`,'refreshed',session.value.name,`${pkg} / S${source.value.version}`);
    pickTable(pkg,table,ui.form.value.target);
  }
  return {S,plan,planFailed,retryCatalog,source,selectedObject,search,available,chosen,schemaDelta,canMaintain,currentScan,drift,
    mappingRows,unusedColumns,bindPreview,setMapping,schemaAlerts:catalog.alerts,locateSource,pickTable,startSchema,previewSchema,scanSchema,setDomainRoute,setObjectRoute};
}
