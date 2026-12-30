/* Candidate review and local material input for the AI workspace. */
function useCandidates(history,ui){
  const {ref,computed,watch}=Vue, M=OntoModel;
  const MAX_MATERIAL=12000, MAX_FILE_BYTES=4*MAX_MATERIAL, MAX_SAVED_BATCHES=12, MAX_GOAL=160;
  const pkg=ref('itsm'),material=ref(''),sourceName=ref(''),goal=ref(''),tasks=ref([]),taskId=ref(null);
  const aiView=ref('list'),taskMode=ref('merge'),listFilter=ref('all');
  const sourceKind=ref('table'),selectedTables=ref([]);
  const aiError=ref(''),aiLoading=ref(false);
  const aiPackages=computed(()=>history.draft.value.packages);
  const oaExample=[
    '对象：请假单 | LeaveRequest | leaveNo | 请假单号',
    '属性：LeaveRequest | applicantEmployeeCode | 申请人编码 | string',
    '关系：LeaveRequest | applicant | 申请人 | core:Employee | N:1'
  ].join('\n');
  const domainExample=[
    '对象：业务申请 | Request | requestNo | 申请单号',
    '属性：Request | requesterCode | 申请人编码 | string',
    '关系：Request | requester | 申请人 | core:Employee | N:1'
  ].join('\n');
  let uploadEpoch=0, batchSequence=0;
  const task=computed(()=>tasks.value.find(t=>t.id===taskId.value));
  function taskPending(t){
    const open=t.items.filter(c=>!c.review);
    if(!open.length) return 0;
    return AiPlanner.evaluateBatch(history.draft.value,t.pkg,open,catalogLookup).rows.filter(row=>row.status==='ready').length;
  }
  function taskState(t){
    if(taskPending(t)>0) return '待审阅';
    return t.items.some(c=>c.review==='accepted')?'已入稿':'已处理';
  }
  const pending=computed(()=>tasks.value.reduce((n,t)=>n+taskPending(t),0));
  const visibleTasks=computed(()=>tasks.value.filter(t=>listFilter.value==='all'||t.mode===listFilter.value));
  const catalogLookup=(pkgKey,table)=>{
    const current=history.catalog.current(pkgKey,table);
    return current&&{...current,failed:history.catalog.observation(pkgKey,table).failed};
  };
  const review=computed(()=>{
    if(!task.value) return [];
    const {items,pkg}=task.value;
    const {rows}=AiPlanner.evaluateBatch(history.draft.value,pkg,items.filter(c=>!c.review),catalogLookup);
    const results=new Map(rows.map(row=>[row.id,row]));
    return items.map(item=>item.review?{...item,status:item.review}:results.get(item.id));
  });
  const grouped=computed(()=>['ready','blocked','existing','accepted','excluded'].map(key=>({key,items:review.value.filter(c=>c.status===key)})).filter(g=>g.items.length));
  const objectGroups=computed(()=>{
    const labels=new Map(history.draft.value.types.map(type=>[type.id,type.label]));
    review.value.forEach(item=>{
      const type=item.data.objectTypes[0];
      if(type) labels.set(task.value.pkg+':'+type.localName,type.label||type.localName);
    });
    const groups=new Map();
    review.value.forEach(item=>{
      const type=item.data.objectTypes[0], link=item.data.linkTypes[0];
      const id=item.bind?task.value.pkg+':'+item.bind.localName:type?task.value.pkg+':'+type.localName:link?link.from:'other';
      const label=item.bind?(labels.get(id)||item.bind.localName):type?(type.label||type.localName):link?(labels.get(link.from)||link.from.split(':')[1]):'其他候选';
      if(!groups.has(id)) groups.set(id,{id,label,items:[]});
      groups.get(id).items.push(item);
    });
    return [...groups.values()];
  });
  const readyIds=computed(()=>review.value.filter(row=>row.status==='ready').map(row=>row.id));
  const selectedIds=computed(()=>(task.value?.selected??[]).filter(id=>readyIds.value.includes(id)));
  const acceptedTarget=computed(()=>{
    const item=review.value.find(c=>c.status==='accepted');
    if(item?.bind) return task.value.pkg+':'+item.bind.localName;
    const target=item?.data.objectTypes[0]??item?.data.linkTypes[0];
    return target?task.value.pkg+':'+target.localName:'';
  });
  const aiCounts=computed(()=>({
    ready:readyIds.value.length,
    attention:review.value.filter(c=>c.status==='blocked'||c.status==='existing').length,
    accepted:review.value.filter(c=>c.status==='accepted').length,
    existing:review.value.filter(c=>c.status==='existing').length
  }));
  const sourceLabel=computed(()=>sourceName.value||'粘贴材料');
  const availableTables=computed(()=>SchemaReview.tables(pkg.value).map(({table})=>({
    ...history.catalog.current(pkg.value,table),failed:history.catalog.observation(pkg.value,table).failed
  })));
  const selectedTableItems=computed(()=>availableTables.value.filter(t=>selectedTables.value.includes(t.table)));
  const selectedMaterialCount=computed(()=>selectedTables.value.length+(material.value.trim()?1:0));
  const sourceStamp=computed(()=>JSON.stringify({text:material.value.trim(),pkg:pkg.value,source:sourceLabel.value,goal:goal.value.trim(),
    tables:availableTables.value.filter(t=>selectedTables.value.includes(t.table)).map(({table,version,failed})=>({table,version,failed}))}));
  const hasSource=computed(()=>!!material.value.trim()||selectedTables.value.length>0);
  const isSourceChanged=computed(()=>!!task.value&&task.value.stamp!==sourceStamp.value);
  const candidateCounts=computed(()=>{
    const types=task.value?.items.flatMap(c=>c.data.objectTypes)??[];
    return {objects:types.filter(t=>t.primaryKey).length,properties:types.filter(t=>!t.primaryKey).reduce((n,t)=>n+(t.properties?.length??0),0),
      links:task.value?.items.reduce((n,c)=>n+c.data.linkTypes.length,0)??0,
      aliases:types.reduce((n,t)=>n+(t.synonyms?.length??0),0),
      binds:task.value?.items.filter(c=>c.bind).length??0};
  });
  const canPreview=computed(()=>!history.readOnly.value&&!aiLoading.value&&!isSourceChanged.value&&selectedIds.value.length>0);
  function invalidateMaterialRead(){uploadEpoch++;aiLoading.value=false;aiError.value='';}
  watch([material,pkg],invalidateMaterialRead,{flush:'sync'});
  watch(pkg,()=>{selectedTables.value=[];},{flush:'sync'});
  watch(history.readOnly,isReadOnly=>{if(isReadOnly) invalidateMaterialRead();},{flush:'sync'});
  function hasPackage(key){return Object.hasOwn(aiPackages.value,key);}
  watch(aiPackages,()=>{
    if(!hasPackage(pkg.value)) pkg.value='itsm';
    const retained=tasks.value.filter(t=>hasPackage(t.pkg));
    if(retained.length!==tasks.value.length) tasks.value=retained;
    if(taskId.value!==null&&!task.value) taskId.value=null;
  },{flush:'sync'});
  function enterWorkspace(mode=taskMode.value,kind=sourceKind.value){
    taskMode.value=mode==='new'?'new':'merge';
    const chosen=kind||'table';
    const hasChannel={table:availableTables.value.length>0,file:true};
    sourceKind.value=hasChannel[chosen]?chosen:(hasChannel.table?'table':'file');
    aiView.value='workspace';
    aiError.value='';
  }
  function removeTable(table){selectedTables.value=selectedTables.value.filter(item=>item!==table);}
  function removeTextMaterial(){material.value='';sourceName.value='';}
  function showList(){aiView.value='list';aiError.value='';}
  function startNew(){
    invalidateMaterialRead();
    const isolated=Object.keys(aiPackages.value).find(key=>!M.isReleaseMember(key));
    if(isolated) pkg.value=isolated;
    enterWorkspace('new','table');
  }
  function startMerge(key,kind='table'){
    invalidateMaterialRead();
    if(key&&hasPackage(key)) pkg.value=key;
    enterWorkspace('merge',kind);
  }
  function fillExample(){
    invalidateMaterialRead();
    sourceKind.value='file';
    material.value=M.isReleaseMember(pkg.value)?demoText[pkg.value]:pkg.value==='oa'?oaExample:domainExample;
    sourceName.value='业务材料示例';
  }
  function clearMaterials(){
    invalidateMaterialRead();taskId.value=null;tasks.value=[];material.value='';sourceName.value='';goal.value='';
    selectedTables.value=[];sourceKind.value='table';taskMode.value='merge';aiView.value='list';listFilter.value='all';
  }
  async function loadMaterial(event){
    const file=event.target.files[0];
    event.target.value='';
    if(!file) return;
    const id=++uploadEpoch;
    aiError.value='';aiLoading.value=true;
    try{
      if(!/\.(?:txt|md|csv|sql)$/i.test(file.name)||file.size>MAX_FILE_BYTES) throw Error('只读取 48,000 字节内的 UTF-8 文本：TXT、MD、CSV、SQL');
      const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
      if(id!==uploadEpoch) return;
      if(!text.trim()||text.length>MAX_MATERIAL) throw Error('材料为空或超过 12,000 字符，请拆分后重试');
      material.value=text;sourceName.value=file.name;sourceKind.value='file';
    } catch(e){if(id===uploadEpoch) aiError.value='读取失败：'+e.message+(material.value?'。仍使用原材料，未替换。':'');}
    finally{if(id===uploadEpoch) aiLoading.value=false;}
  }
  function updateTask(id,update){tasks.value=tasks.value.map(t=>t.id===id?update(t):t);}
  function openTask(t){
    invalidateMaterialRead();taskId.value=t.id;pkg.value=t.pkg;material.value=t.text;sourceName.value=t.source==='粘贴材料'?'':t.source;goal.value=t.goal;
    selectedTables.value=[...t.tables];
    enterWorkspace(t.mode||'merge',t.tables.length?'table':'file');
  }
  function analyze(){
    const text=material.value.trim(), intent=goal.value.trim();
    if(!hasSource.value||text.length>MAX_MATERIAL||history.readOnly.value||aiLoading.value||!hasPackage(pkg.value)) return;
    if(intent.length>MAX_GOAL){aiError.value='建模目标最多 160 字符';return;}
    try{
      const id=++batchSequence;
      const source=RuntimeTools.sourceText(pkg.value,selectedTables.value,text,availableTables.value,sourceLabel.value);
      if(source.text.length>MAX_MATERIAL*3) throw Error('合并材料过长，请减少物理表后重试');
      const semantic=source.sources.flatMap(({label,text})=>M.suggest(pkg.value,text).map(candidate=>({...candidate,source:label})));
      const binds=selectedTables.value.map(tableId=>{
        const table=availableTables.value.find(item=>item.table===tableId);
        return {label:`绑定结构 · ${table.label}`,quote:`${table.table} / S${table.version} · ${table.columns.length} 列，确认后写入物理引用`,
          source:`${table.table} / S${table.version}`,data:{packageKey:pkg.value,objectTypes:[],linkTypes:[]},
          bind:{table:table.table,version:table.version,localName:table.localName}};
      });
      const items=[...semantic,...binds].map((candidate,index)=>({...candidate,id:`${id}-${index}`}));
      const {rows}=AiPlanner.evaluateBatch(history.draft.value,pkg.value,items,catalogLookup);
      const nextTask={id,items,pkg:pkg.value,text,goal:intent,source:sourceLabel.value,tables:[...selectedTables.value],
        parts:source.parts,stamp:sourceStamp.value,base:history.revision.value,mode:taskMode.value,selected:rows.filter(c=>c.status==='ready').map(c=>c.id)};
      tasks.value=[nextTask,...tasks.value].slice(0,MAX_SAVED_BATCHES);openTask(nextTask);
    } catch(e){aiError.value=e.message;}
  }
  function selectCandidates(ids){if(task.value) updateTask(task.value.id,t=>({...t,selected:ids}));}
  function toggleCandidate(id,checked){const current=selectedIds.value;selectCandidates(checked?[...new Set([...current,id])]:current.filter(x=>x!==id));}
  function reviewItems(ids,state){
    const selected=new Set(ids);
    tasks.value=tasks.value.map(t=>({...t,
      items:t.items.map(c=>selected.has(c.id)?{...c,review:state}:c),
      selected:t.selected.filter(id=>!selected.has(id))}));
  }
  function previewSelected(){
    try{
      if(!canPreview.value) return;
      const {id,pkg,items}=task.value;
      const chosen=items.filter(c=>selectedIds.value.includes(c.id));
      const draft=history.draft.value;
      const next=AiPlanner.previewBatch(draft,pkg,chosen,catalogLookup);
      const ids=chosen.map(c=>c.id), initial=M.diff(draft,next)[0]?.id;
      aiError.value='';ui.show('采纳候选');
      ui.stageChange(next,`AI 批次 #${id} · ${ids.length} 项`,initial,ids,()=>reviewItems(ids,'accepted'),
        ()=>task.value?.id===id&&canPreview.value&&ids.every(candidate=>selectedIds.value.includes(candidate)));
    } catch(e){aiError.value=e.message;}
  }
  function revert(){
    const ids=history.undo(); if(ids?.length) reviewItems(ids,'');
    ui.reconcileSelection();
    ui.tip('已恢复变更前的模型');
  }
  return {pkg,material,sourceName,goal,tasks,task,grouped,objectGroups,readyIds,selectedIds,acceptedTarget,canPreview,aiCounts,candidateCounts,pending,taskPending,taskState,isSourceChanged,aiError,aiLoading,aiPackages,
    aiView,taskMode,listFilter,visibleTasks,sourceKind,selectedTables,availableTables,selectedTableItems,selectedMaterialCount,sourceStamp,hasSource,
    showList,startNew,startMerge,enterWorkspace,openTask,fillExample,clearMaterials,loadMaterial,analyze,removeTable,removeTextMaterial,selectCandidates,toggleCandidate,reviewItems,previewSelected,revert};
}
