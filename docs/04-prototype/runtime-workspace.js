/* Vue adapters for the offline query and mapping workbenches. */
function useRuntimeWorkspace(history,ui,verification){
  const {ref,computed,watch}=Vue,R=RuntimeTools;
  const queryType=ref('itsm:Incident'),queryMode=ref('exact'),queryTerm=ref('GZ00000086');
  const apiDenied=ref(false),queryResult=ref(null),selectedInstance=ref(null),instanceView=ref('table'),graphHops=ref(2);
  const queryObjectSearch=ref(''),queryPreview=ref(null),inspectNotice=ref('');
  const queryRoute=computed(()=>R.resolveRoute(history.active.value.model,queryType.value));
  const queryObjects=computed(()=>history.active.value.model.types);
  const selectedType=computed(()=>history.active.value.model.types.find(type=>type.id===queryType.value));
  const queryGroups=computed(()=>{
    const text=queryObjectSearch.value.trim().toLowerCase();
    return Object.values(history.active.value.model.packages).map(pkg=>({
      ...pkg,
      types:queryObjects.value.filter(type=>type.packageKey===pkg.key&&(!text||[type.label,type.id,type.localName].join(' ').toLowerCase().includes(text)))
    })).filter(pkg=>pkg.types.length);
  });
  const catalogOptions=()=>({
    sourceOf:item=>item?.schema?history.catalog.current(item.packageKey,item.schema.table):null,
    catalogFailed:item=>!!item?.schema&&history.catalog.observation(item.packageKey,item.schema.table).failed
  });
  const readOptions=()=>({...catalogOptions(),records:verification.sampleRecords.value,code:verification.person.value.code,
    channelDenied:apiDenied.value,deniedTypeId:queryType.value});
  const instanceGraph=computed(()=>{
    if(!selectedInstance.value) return {nodes:[],edges:[],message:'',reason:'',width:720,height:200,truncated:0};
    return R.expandInstance(history.active.value.model,selectedInstance.value.typeId,selectedInstance.value.id,
      {...readOptions(),hops:graphHops.value});
  });
  const canQueryList=computed(()=>queryType.value==='itsm:Incident');
  const canOpenGraph=computed(()=>!!selectedInstance.value&&R.supported.has(selectedInstance.value.typeId));
  const queryColumns=computed(()=>queryResult.value?.columns||R.tableColumns(history.active.value.model,queryType.value));
  function inspect(typeId,id){
    return R.inspectInstance(history.active.value.model,typeId,id,readOptions());
  }
  function routeShort(typeId){
    const key=R.resolveRoute(history.active.value.model,typeId).key;
    return key==='sql'?'SQL':key==='api'?'API':'未配置';
  }
  function clearReadResults(){
    queryResult.value=null;selectedInstance.value=null;instanceView.value='table';graphHops.value=2;queryPreview.value=null;inspectNotice.value='';
  }
  function resetQuery(){
    clearReadResults();apiDenied.value=false;
    queryTerm.value=queryType.value==='itsm:Incident'?'GZ00000086':queryType.value==='core:Employee'?'10002':queryType.value==='core:Organization'?'ORG-02':'';
  }
  watch(queryType,()=>{queryMode.value='exact';resetQuery();});
  watch(apiDenied,clearReadResults);
  watch(()=>JSON.stringify(queryObjects.value.filter(type=>type.schema&&routeShort(type.id)==='SQL').map(type=>
    history.catalog.observation(type.packageKey,type.schema.table))),clearReadResults);
  function runQuery(){
    const person=verification.person.value;
    const result=R.query(history.active.value.model,queryType.value,queryTerm.value,queryMode.value,readOptions());
    const trace=history.audit(`查询浏览 · ${queryType.value}`,result.ok?'read':'rejected',person.label,
      `${result.channel} · ${queryMode.value==='list'?'列表查询':'精确查询'} · ${result.message}${result.asOf?' · 截至 '+result.asOf:''}`,
      {category:'evidence',scenario:'查询浏览'});
    queryResult.value={...result,...trace};
    selectedInstance.value=result.rows[0]?inspect(result.rows[0].typeId,result.rows[0].id):null;
    instanceView.value='table';graphHops.value=2;queryPreview.value=null;inspectNotice.value='';
  }
  function selectInstance(item,view){
    const next=inspect(item.typeId,item.id);
    if(!next){
      inspectNotice.value='无法打开所选实例；其上线路由未返回可读结果，请重新查询。';
      return;
    }
    inspectNotice.value='';selectedInstance.value=next;instanceView.value=view;
  }
  function selectQueryRow(item){selectInstance(item,'table');}
  function openRelated(item){selectInstance(item,instanceView.value==='table'?'graph':instanceView.value);}
  function openGraph(instance){selectInstance(instance,'graph');}
  function selectGraphNode(node){selectInstance(node,'graph');}
  function clearQuery(){resetQuery();}
  function togglePreview(){
    queryPreview.value=queryPreview.value?null:R.previewRequest(history.active.value.model,queryType.value,queryTerm.value,queryMode.value);
  }
  function fillSample(typeId,term){
    if(queryType.value!==typeId) queryType.value=typeId;
    queryTerm.value=term;queryMode.value='exact';
  }
  function openQueryBrowse(typeId){
    ui.switchView(null);ui.go('查询浏览');
    if(queryType.value!==typeId) queryType.value=typeId;
    else resetQuery();
  }

  const routeTab=ref('routes'),routePkg=ref('all'),routeFilter=ref('all'),routeSearch=ref(''),routePreviewId=ref('');
  const routePreview=computed(()=>{
    if(!routePreviewId.value||!history.draft.value.types.some(type=>type.id===routePreviewId.value)) return null;
    return {typeId:routePreviewId.value,...R.previewDraftRequest(history.draft.value,routePreviewId.value)};
  });
  const draftRouteRows=computed(()=>R.routes(history.draft.value,history.active.value.model));
  const domainRouteRows=computed(()=>R.domainRoutes(history.draft.value));
  const routeCounts=computed(()=>{
    const rows=draftRouteRows.value;
    return {sql:rows.filter(row=>row.routeKey==='sql').length,api:rows.filter(row=>row.routeKey==='api').length,none:rows.filter(row=>row.routeKey==='none').length,pending:rows.filter(row=>row.alignment==='待发布后生效').length};
  });
  function matchRoute(row){
    const text=routeSearch.value.trim().toLowerCase();
    if(routeFilter.value!=='all'&&row.routeKey!==routeFilter.value) return false;
    if(!text) return true;
    return [row.label,row.id,row.table,row.pkgLabel].join(' ').toLowerCase().includes(text);
  }
  const routeRows=computed(()=>draftRouteRows.value.filter(row=>(routePkg.value==='all'||row.pkg===routePkg.value)&&matchRoute(row)));
  const referencedRouteRows=computed(()=>routePkg.value==='all'?[]:R.referencedRoutes(history.draft.value,routePkg.value,history.active.value.model).filter(matchRoute));
  const callLogs=computed(()=>history.events.value.filter(item=>item.category==='evidence'&&/查询浏览/.test(item.fn)).map(item=>{
    const typeId=item.fn.replace(/^查询浏览 · /,'');
    const parts=(item.evidence||'').split(' · ');
    return {...item,typeId,typeLabel:history.active.value.model.types.find(type=>type.id===typeId)?.label||typeId,
      channel:parts[0]||'—',mode:parts[1]||'—',result:item.outcome==='read'?'成功':'拒绝'};
  }));
  function maintainRoute(row){
    ui.switchView(null);ui.open(row.id);ui.tab.value='数据来源';routePreviewId.value='';
  }
  function maintainDomainRoute(key){
    ui.switchView(null);ui.openPackage(key);
  }
  function previewRoute(row){
    routePreviewId.value=routePreviewId.value===row.id?'':row.id;
  }
  function closeRoutePreview(){routePreviewId.value='';}
  function driftCard(alert){
    return R.driftImpact(history.draft.value,history.active.value.model,alert);
  }
  function openMapping(tab='routes'){
    resetMappingView();routeTab.value=tab;ui.go('数据映射与路由');
  }
  function resetMappingView(){
    routeTab.value='routes';routePkg.value='all';routeFilter.value='all';routeSearch.value='';routePreviewId.value='';
  }
  function openVerification(key){
    if(key)verification.scenario.value=key;
    ui.go('业务验证');
  }
  const releaseTab=ref('overview');
  function resetRuntimeResults(){resetQuery();queryObjectSearch.value='';resetMappingView();}
  watch(()=>history.active.value.id,resetRuntimeResults);
  function copyHistory(set){
    ui.switchView(null);ui.show('恢复到草稿',{id:set.id,tag:set.tag,base:history.revision.value});
  }
  return {R,queryType,queryMode,queryTerm,apiDenied,queryResult,selectedInstance,inspectNotice,instanceView,graphHops,queryObjects,queryGroups,queryObjectSearch,queryPreview,selectedType,canQueryList,canOpenGraph,queryColumns,instanceGraph,runQuery,openGraph,selectQueryRow,openRelated,selectGraphNode,clearQuery,togglePreview,fillSample,openQueryBrowse,routeShort,queryRoute,
    routeTab,routePkg,routeFilter,routeSearch,routePreview,routeRows,referencedRouteRows,routeCounts,domainRouteRows,callLogs,maintainRoute,maintainDomainRoute,previewRoute,closeRoutePreview,driftCard,openMapping,openVerification,releaseTab,copyHistory,resetRuntimeResults};
}
