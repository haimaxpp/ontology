/* Classic scripts keep the workshop usable directly from file://. */
const {createApp,ref,shallowRef,computed,watch,nextTick}=Vue;
const M=OntoModel;
const nav=[['工作台','概览'],['语义建模','本体模型','关系画布','AI 建模','版本管理'],['使用与接入','查询浏览','数据映射与路由','业务验证'],['治理','操作审计']];
const icons={
  '概览':'M3 3h7v10H3z M14 3h7v6h-7z M3 17h7v4H3z M14 13h7v8h-7z',
  '本体模型':'M12 3 2 8l10 5 10-5z M2 12l10 5 10-5 M2 16l10 5 10-5',
  '关系画布':'M9 5a3 3 0 1 0 6 0a3 3 0 1 0-6 0M2 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0M16 18a3 3 0 1 0 6 0a3 3 0 1 0-6 0M10 8l-4 7M14 8l4 7M8 18h8',
  'AI 建模':'M10 4Q10 12 2 13Q10 14 10 22Q11 14 18 13Q11 12 10 4ZM18 2v6M15 5h6',
  '查询浏览':'M3 5h18v14H3z M3 10h18 M9 10v9 M6 7h2 M13 7h4',
  '数据映射与路由':'M8 3v5m8-5v5M5 8h14v4a7 7 0 0 1-14 0z M12 19v3',
  '业务验证':'M3 4h18v13H9l-6 4z M8 10l3 3 5-6',
  '版本管理':'M5 6a2 2 0 1 0 4 0a2 2 0 1 0-4 0M5 18a2 2 0 1 0 4 0a2 2 0 1 0-4 0M15 6a2 2 0 1 0 4 0a2 2 0 1 0-4 0M7 8v8 M17 8q0 5-10 6',
  '操作审计':'M5 2h14v20H5z M9 8h6 M9 12h6 M9 16h4'
};
const incident='itsm:Incident';
  const menus=['属性','关系','规则','动作','数据来源'];
const demoText={itsm:'故障单记录故障地点和严重程度。故障单也称事件单。\n服务目录以服务目录标识识别，由员工负责。服务目录由员工负责，员工引用主数据。',core:'员工记录办公地点。每个组织可以维护组织简称。'};
const statusNames={pass:'通过',fail:'阻断',warn:'提醒',na:'不适用'};
const packageMark=key=>M.isReleaseMember(key)?key:'draft-domain';
const describe=(type)=>type.id===incident?'进行中虚拟读 · 仅投影已解决或关闭且有处理说明的摘要':
  ['core:Organization','core:Employee'].includes(type.id)?'虚拟读 · 主数据样例':'仅定义 · 暂无实例源';
function useHistory() {
  const baseline=M.seed(), draft=shallowRef(baseline), changes=shallowRef([]), revision=ref(1);
  const sets=shallowRef([{id:'SET-032',tag:'0.3.2',model:baseline,notes:['初始样例']}]);
  const active=shallowRef(sets.value[0]), viewing=shallowRef(null), epoch=ref(0), events=ref([]);
  const model=computed(()=>viewing.value?.model??draft.value), readOnly=computed(()=>!!viewing.value);
  const publishRevision=ref(1), releaseDraft=computed(()=>M.releaseModel(draft.value));
  const releaseBase=computed(()=>sets.value[0]);
  const releaseDelta=computed(()=>ReleaseReview.compare(releaseBase.value.model,releaseDraft.value));
  const liveDelta=computed(()=>ReleaseReview.compare(active.value.model,releaseDraft.value));
  const sandboxChanges=computed(()=>changes.value.filter(c=>c.sandbox));
  const catalog=useCatalog(draft);
  const gates=computed(()=>[...M.gates(releaseDraft.value),catalog.gate.value]), report=ref(null);
  const canPublish=computed(()=>releaseDelta.value.length>0&&report.value===publishRevision.value&&!M.blocked(gates.value));
  const nextTag=computed(()=>'0.3.'+(sets.value.length+2));
  const activeIndex=computed(()=>sets.value.findIndex(set=>set.id===active.value.id));
  const pendingLive=computed(()=>sets.value.find((set,index)=>set.id!==active.value.id&&index<activeIndex.value)||null);
  function setRole(set){
    const index=sets.value.findIndex(item=>item.id===set.id);
    if(set.id===active.value.id) return '当前上线';
    return index<activeIndex.value?'待上线':'历史';
  }
  function audit(fn,outcome,actor='建模工程师',evidence='草稿 '+revision.value,detail={}) {
    const trace={trace:'TR-'+String(events.value.length+1).padStart(4,'0'),time:new Date().toLocaleTimeString('zh-CN',{hour12:false}),set:active.value.id};
    events.value=[{...trace,fn,outcome,actor,evidence,category:'governance',...detail},...events.value];
    return trace;
  }
  function advance(changesRelease){
    revision.value++;
    if(changesRelease){publishRevision.value++;report.value=null;}
  }
  function change(next,title,aiIds=[]) {
    if(readOnly.value) throw Error('历史快照只读，请先回到草稿');
    const release=M.diff(releaseDraft.value,M.releaseModel(next)).length>0;
    const sandbox=M.diff(M.sandboxModel(draft.value),M.sandboxModel(next)).length>0;
    if(!release&&!sandbox) throw Error('内容已存在，没有新增变更');
    changes.value=[{before:draft.value,title,aiIds,release,sandbox},...changes.value];
    draft.value=next;advance(release);
    audit(title,'draft');
  }
  function undo(){
    const item=changes.value[0]; if(!item) return;
    draft.value=item.before; changes.value=changes.value.slice(1);advance(item.release);
    audit('撤销 · '+item.title,'undo');
    return item.aiIds;
  }
  function publish(){
    if(!canPublish.value) return;
    const snapshot={id:'SET-'+String(32+sets.value.length).padStart(3,'0'),tag:nextTag.value,model:releaseDraft.value,
      baseId:releaseBase.value.id,delta:releaseDelta.value,notes:releaseDelta.value.map(row=>`${row.operation} · ${row.label}`)};
    const retained=M.rebaseSandboxHistory(sandboxChanges.value,snapshot.model);
    const discarded=sandboxChanges.value.length-retained.length;
    sets.value=[snapshot,...sets.value];changes.value=retained;report.value=null;
    audit('联合发布 '+snapshot.tag,'published','发布审核人',snapshot.id,{targetSet:snapshot.id});
    return discarded;
  }
  function activate(setId,missingArtifact){
    const set=sets.value.find(item=>item.id===setId);
    if(!set||set===active.value) throw Error('集合不可切换，请重新选择');
    const transition=active.value.id+' → '+set.id;
    if(missingArtifact){
      audit('整体切换 · 制品缺失','blocked','发布审核人',transition,{targetSet:set.id});
      throw Error('制品检查未通过，保留当前运行集合。');
    }
    active.value=set; epoch.value++;
    audit('整体切换','activated','发布审核人',transition,{targetSet:set.id});
  }
  window.addEventListener('beforeunload',e=>{if(revision.value>1){e.preventDefault();e.returnValue='';}});
  function validate(){report.value=publishRevision.value;audit('联合检查',M.blocked(gates.value)?'blocked':'validated');}
  return {catalog,validate,draft,changes,releaseBase,releaseDelta,liveDelta,releaseDraft,sandboxChanges,revision,publishRevision,sets,active,activeIndex,pendingLive,setRole,viewing,epoch,events,model,readOnly,gates,report,canPublish,nextTag,audit,change,undo,publish,activate};
}
function useStudio(history) {
  const {model,readOnly,viewing,draft,change,revision}=history;
  const fileText=ref(''), staged=shallowRef(null),format=ref('model'),loading=ref(false);
  let importEpoch=0;
  const page=ref('概览'),drawer=ref(false),tab=ref('属性'),query=ref(''),treeQuery=ref('');
  const selected=ref(incident),origin=ref('itsm'),highlight=ref('');
  const find=id=>model.value.types.find(t=>t.id===id);
  const obj=computed(()=>find(selected.value));
  const link=computed(()=>model.value.links.find(l=>l.id===selected.value));
  const belongsToReference=(id,context)=>!!id&&!!context&&id.split(':')[0]!==context;
  const locked=computed(()=>readOnly.value||belongsToReference(selected.value,origin.value));
  const neighbors=computed(()=>model.value.links.filter(l=>[l.from,l.to].includes(selected.value)));
  const functions=computed(()=>(model.value.functions??[]).filter(f=>f.target===selected.value));
  const actions=computed(()=>(model.value.actions??[]).filter(a=>a.target===selected.value));
  const objectVerifyKey=computed(()=>{
    const current=obj.value;
    if(!current||!M.isReleaseMember(current.packageKey)) return '';
    return current.packageKey==='core'?'core-directory':'itsm-ops-inquire';
  });
  function packageGroups(current){
    return Object.values(current.packages).map(pkg=>{
      const links=current.links.filter(l=>l.from.startsWith(pkg.key+':'));
      const types=current.types.filter(t=>t.packageKey===pkg.key);
      const refs=current.types.filter(t=>t.packageKey!==pkg.key&&links.some(l=>l.to===t.id));
      return {...pkg,links,types,refs};
    });
  }
  const groups=computed(()=>packageGroups(model.value)), draftGroups=computed(()=>packageGroups(draft.value));
  const packageDetail=computed(()=>groups.value.find(g=>g.key===origin.value)), packageHeading=ref(null);
  function select(id,from=id.split(':')[0]) {
    selected.value=id; origin.value=from||id.split(':')[0]; tab.value='属性';highlight.value='';
  }
  function go(name){
    page.value=name; drawer.value=false; query.value=''; graph.source.value=null;
    if(name==='关系画布') {
      if(origin.value&&!M.isReleaseMember(origin.value)&&Object.hasOwn(model.value.packages,origin.value)) graph.setScope(origin.value);
      else if(!graph.dots.value.some(t=>t.id===selected.value)&&!graph.edges.value.some(l=>l.id===selected.value)) graph.setScope('');
      if(origin.value==='core'&&graph.scope.value&&graph.scope.value!=='core') graph.setScope('core');
    }
    nextTick(()=>document.querySelector('main').scrollTop=0);
  }
  function open(id,from,field='') {
    select(id,from);treeQuery.value='';highlight.value=field;go('本体模型');
    if(field) nextTick(()=>document.querySelector('.match')?.scrollIntoView({block:'center'}));
  }
  function openPackage(key,focusHeading=false){
    select('',key);treeQuery.value='';go('本体模型');
    if(focusHeading) nextTick(()=>packageHeading.value?.focus());
  }
  function reconcileSelection(){
    if(!Object.hasOwn(model.value.packages,origin.value)) select(incident);
    else if(selected.value&&!obj.value&&!link.value) select('',origin.value);
  }
  function switchView(snapshot){graph.source.value=null;graph.stop();viewing.value=snapshot;reconcileSelection();}
  function match(t,text=treeQuery.value){return [t.id,t.label,t.name,...(t.synonyms??[])].join(' ').toLowerCase().includes(text.trim().toLowerCase());}
  const hits=computed(()=>[...model.value.types,...model.value.links,...model.value.types.flatMap(t=>t.properties.map(p=>({...p,id:t.id,label:t.label+' / '+p.label})))].filter(t=>match(t,query.value)).slice(0,12));
  const graph=useGraph(model,selected,select,startLink,readOnly);
  const modal=ref(null), mode=ref(''), form=ref({}), error=ref(''),notice=ref('');
  const sampleNo=ref('GZ00000086'), sampleCode=ref('10002'), sampleOrg=ref('ORG-02');
  const resolved=computed(()=>M.resolve(model.value,sampleNo.value));
  const staff=computed(()=>M.staff.find(p=>p.code===sampleCode.value));
  let timer;
  function tip(text){notice.value=text;clearTimeout(timer);timer=setTimeout(()=>notice.value='',3000);}
  function show(name,values={}){
    invalidateFile();staged.value=null;error.value='';mode.value=name;form.value={...values};
    nextTick(()=>{if(!modal.value.open) modal.value.showModal();});
  }
  function resetModal(){invalidateFile();mode.value='';staged.value=null;error.value='';}
  function close(){modal.value.close();resetModal();}
  function startLink(from,to){show('新增关系',{from,to,cardinality:'N:1'});}
  function editProp(p){show(p?'编辑属性':'新增属性',p??{dataType:'string',required:false});}
  function capabilityPayload(f,kind,editing){
    const target=editing?f.target:selected.value;
    const pkg=target.split(':')[0];
    const params=(f.paramsText||'').split(/\r?\n/).map(v=>v.trim()).filter(Boolean).map(line=>{
      const [n,ty='文本',l]=line.split(/[|｜]/).map(v=>v.trim());
      return [n,ty,l||n];
    });
    const roles=editing?(Array.isArray(f.roles)?f.roles:[]):[];
    const item={id:editing?f.id:`${pkg}:${f.name}`,packageKey:pkg,name:f.name,label:f.label.trim(),description:(f.description||'').trim(),target,params,roles,adapter:(f.adapter||'').trim()};
    if(kind==='action'){
      item.guard=(f.guardText||'').split(/\r?\n/).map(v=>v.trim()).filter(Boolean).map(line=>{
        const [cond,verdict='通过']=line.split(/[|｜]/).map(v=>v.trim());
        return [cond,verdict||'通过'];
      });
      item.risk=f.risk||'L1';
    }
    return item;
  }
  function replaceType(newType){return {...model.value,types:model.value.types.map(t=>t===obj.value?newType:t)};}
  function without(target){
    const m=model.value,t=obj.value;
    if(target==='删除关系') return {...m,links:m.links.filter(l=>l!==link.value)};
    if(target==='删除属性') return replaceType({...t,properties:t.properties.filter(p=>p.name!==form.value.name)});
    if(neighbors.value.length||M.seed().types.some(v=>v.id===selected.value)) throw Error('被关系、能力或基线门禁引用，不可删除');
    return {...m,types:m.types.filter(v=>v!==t)};
  }
  function editModel(action,f) {
    const m=model.value,t=obj.value;
    const field=t?.schema?.fields.find(p=>p.name===f.name);
    if(field&&(action==='删除属性'||action==='编辑属性'&&SchemaReview.dataType(field)!==f.dataType)){
      throw Error('属性已引用中台列，不能直接删除或更改为不兼容的类型。请先核对数据来源。');
    }
    if(['新增函数','编辑函数','删除函数','新增动作','编辑动作','删除动作'].includes(action)){
      const kind=action.includes('函数')?'function':'action';
      const list=kind==='function'?(m.functions??[]):(m.actions??[]);
      if(action.startsWith('删除')) return kind==='function'?{...m,functions:list.filter(x=>x.id!==f.id)}:{...m,actions:list.filter(x=>x.id!==f.id)};
      const item=capabilityPayload(f,kind,action.startsWith('编辑'));
      if(action.startsWith('新增')&&list.some(x=>x.id===item.id)) throw Error('能力标识已存在');
      const next=action.startsWith('新增')?[...list,item]:list.map(x=>x.id===f.id?item:x);
      return kind==='function'?{...m,functions:next}:{...m,actions:next};
    }
    if(action.startsWith('删除')) return without(action);
    if(action==='新增对象') {
      const item={...f,properties:[{name:f.primaryKey,label:f.pkLabel,required:true}]};
      if(find(f.packageKey+':'+f.localName)) throw Error('标识已存在');
      return M.merge(m,{objectTypes:[item]});
    }
    if(action==='新增关系') return M.merge(m,{objectTypes:[],linkTypes:[f]});
    if(!f.label?.trim()) throw Error('请输入显示名');
    if(action==='编辑关系') return {...m,links:m.links.map(l=>l!==link.value?l:{...l,label:f.label.trim(),cardinality:f.cardinality,kind:f.kind,field:f.field})};
    if(action==='编辑语义') return replaceType({...t,label:f.label.trim(),definition:f.definition.trim(),synonyms:[...new Set(f.aliases.split(/[,，、]/).map(v=>v.trim()).filter(Boolean))]});
    const properties=t.properties.filter(p=>action!=='编辑属性'||p.name!==f.name);
    if(action==='新增属性'&&properties.some(p=>p.name===f.name)) throw Error('属性名已存在');
    if(action==='编辑属性') return replaceType({...t,properties:t.properties.map(p=>p.name===f.name?{...f,label:f.label.trim()}:p)});
    return M.merge(m,{objectTypes:[{packageKey:t.packageKey,localName:t.localName,properties:[f]}]});
  }
  function save(){
    try {
      const f=form.value,action=mode.value;
      if(staged.value) return;
      if(action==='导入结构') return importFile();
      if(action==='确认联合发布'||action==='确认发布并上线') {
        if(!history.canPublish.value||f.base!==history.publishRevision.value) throw Error('草稿或报告已变化，请返回重新检查。');
        const discarded=history.publish();
        if(action==='确认发布并上线') history.activate(history.sets.value[0].id);
        close();
        const published=action==='确认发布并上线'?`已发布并上线 v${history.active.value.tag}`:'已生成快照，尚未上线';
        tip(discarded?`${published} · ${discarded} 条旧撤销记录因 Core 端点变更不再可用`:published);return;
      }
      if(action==='切换运行集合') {history.activate(f.id,f.missingArtifact===true);close();return;}
      if(action==='恢复到草稿') {
        const snapshot=history.sets.value.find(set=>set.id===f.id);
        if(!snapshot||f.base!==revision.value) throw Error('历史集合或当前草稿已变化，请重新选择');
        const next=RuntimeTools.copyReleaseToDraft(draft.value,snapshot.model);
        stageChange(next,`复制历史 · ${snapshot.id} / v${snapshot.tag} → 新草稿`,incident);return;
      }
      if(locked.value&&action!=='新增对象'&&action!=='新增关系') throw Error('引用对象只读');
      const next=editModel(action,f);
      M.merge(next,M.bundle(next));
      const target=f.name||f.localName||link.value?.localName||obj.value?.localName;
      const selection=action==='新增对象'?f.packageKey+':'+f.localName:action==='新增关系'?next.links.at(-1).id:selected.value;
      stageChange(next,[action,target,f.label].filter(Boolean).join(' · '),selection);
    } catch(e){error.value=e.message;}
  }
  function stageChange(next,title,selection,aiIds=[],done=null,checkInput=null) {
    if(readOnly.value) throw Error('历史快照只读，请先回到草稿');
    const items=M.diff(draft.value,next);
    if(!items.length) throw Error('内容已存在，没有新增变更');
    staged.value={next,items,base:revision.value,selection,title,aiIds,done,checkInput};
  }
  function confirmChange() {
    if(!staged.value) return;
    try {
      const {next,title,selection,base,aiIds,done,checkInput}=staged.value;
      if(base!==revision.value) throw Error('草稿已变化，请取消后重新预览');
      if(checkInput&&!checkInput()) throw Error('候选输入已变化，请取消后重新生成或打开原批次');
      change(next,title,aiIds);
      if(selection&&selection!==selected.value) select(selection);
      reconcileSelection();
      close();done?.();tip('已写入草稿 · 运行集合未改变');
    } catch(e){error.value=e.message;}
  }
  const exported=computed(()=>format.value==='model'?JSON.stringify(M.bundle(model.value),null,2):M.turtle(model.value,format.value));
  function invalidateFile(){importEpoch++;loading.value=false;}
  watch(fileText,()=>{invalidateFile();staged.value=null;error.value='';},{flush:'sync'});
  async function loadFile(e) {
    const file=e.target.files[0]; if(!file) return;
    staged.value=null;fileText.value='';error.value='';
    const id=++importEpoch;loading.value=true;
    try {
      if(file.size>524288) throw Error('仅接受 512 KiB 以内的 JSON');
      const text=await file.text();
      if(importEpoch===id&&mode.value==='导入结构') fileText.value=text;
    } catch(e){if(importEpoch===id) error.value=e.message;}
    finally {if(importEpoch===id) loading.value=false;}
  }
  function importFile(){
    if(loading.value) return;
    if(new Blob([fileText.value]).size>524288) throw Error('文件超过 512 KiB');
    const next=M.merge(draft.value,JSON.parse(fileText.value));
    const items=M.diff(draft.value,next);
    stageChange(next,'导入 · '+items.map(t=>t.label).join('、'),items[0]?.id);
  }
  function download(){
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([exported.value],{type:'text/plain;charset=utf-8'}));
    a.download='ontocore-sample-'+format.value+(format.value==='model'?'.json':'.ttl');
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  }
  function openAction(kind, cap){
    const {name,label,description:desc,params,guard}=cap;
    if(kind==='function'){
      show('动作操作', {kind,name,label,desc,stage:'done', result: name+'("'+sampleNo.value+'") → 已关闭 · 只读，无副作用（样例）'});
      return;
    }
    show('动作操作', {kind,name,label,desc,stage:'preview',params,guard,token:''});
  }
  function previewDump(item){
    const omit=value=>{
      if(!value||typeof value!=='object'||Array.isArray(value)) return value;
      const {roles,...rest}=value;
      return rest;
    };
    return JSON.stringify({before:omit(item.before),after:omit(item.after)},null,2);
  }
  function addCapability(kind){
    const isFunction=kind==='function';
    show(isFunction?'新增函数':'新增动作',{name:'',label:'',description:'',target:selected.value,paramsText:'',guardText:'',adapter:'itsm_user',roles:[],risk:'L1'});
  }
  function editCapability(kind,cap){
    show(kind==='function'?'编辑函数':'编辑动作',{...cap,paramsText:(cap.params||[]).map(p=>p.join('|')).join('\n'),guardText:(cap.guard||[]).map(g=>g.join('|')).join('\n')});
  }
  function submitPreview(){ form.value={...form.value, stage:'confirm'}; }
  function confirmAction(){
    const token='CT-'+String(Math.random()).slice(2,10).toUpperCase();
    form.value={...form.value, stage:'done', token};
    tip('已提交 · confirmToken '+token+' 已签发 · 已审计');
  }
  return {page,drawer,tab,query,treeQuery,selected,origin,highlight,find,obj,link,locked,neighbors,groups,draftGroups,packageDetail,packageHeading,select,go,open,openPackage,reconcileSelection,switchView,match,hits,...graph,
    modal,mode,form,error,notice,sampleNo,sampleCode,sampleOrg,resolved,staff,tip,show,close,resetModal,startLink,editProp,functions,actions,objectVerifyKey,previewDump,addCapability,editCapability,save,fileText,staged,stageChange,confirmChange,format,exported,loadFile,loading,download,openAction,submitPreview,confirmAction};
}
const demoAccounts={
  engineer:{password:'engineer',name:'建模工程师',code:'10001'},
  zhangsan:{password:'zhangsan',name:'张三',code:'10001'},
  wangwu:{password:'wangwu',name:'王五',code:'10003'}
};
createApp({setup(){
  const history=useHistory(),ui=useStudio(history),ai=useCandidates(history,ui);
  const session=ref(null), loginName=ref('engineer'), loginSecret=ref(''), loginError=ref('');
  const verification=useVerification(history.active,history.epoch,history.audit,session,history.catalog);
  const workspace=useWorkspace(history,ui,ai), review=useReleaseReview(history,ui);
  const runtime=useRuntimeWorkspace(history,ui,verification);
  function showAiTasks(){ui.go('AI 建模');ai.showList();}
  function openNav(item){if(item==='AI 建模'){showAiTasks();return;}if(item==='数据映射与路由'){runtime.openMapping('routes');return;}ui.go(item);}
  function openReleaseReview(){ui.go('版本管理');review.chooseReview();}
  function checkRelease(){review.chooseReview();history.validate();}
  function openKpi(where){
    ui.switchView(null);
    if(where==='AI 建模'){showAiTasks();return;}
    if(where==='版本管理'){openReleaseReview();return;}
    ui.go(where);
  }
  function login(){
    const account=demoAccounts[loginName.value.trim()];
    if(!account||account.password!==loginSecret.value){loginError.value='用户名或口令不正确。';return;}
    session.value={username:loginName.value.trim(),name:account.name,code:account.code};
    loginSecret.value='';loginError.value='';
  }
  const schema=Vue.reactive(useSchemaStudio(history,ui,session));
  function logout(){
    verification.resetVerificationSession();runtime.resetRuntimeResults();ai.clearMaterials();
    ui.resetModal();ui.fileText.value='';ui.page.value='概览';
    session.value=null;loginSecret.value='';loginError.value='';
  }
  return {M,schema,nav,icons,menus,statusNames,describe,incident,packageMark,session,loginName,loginSecret,loginError,login,logout,showAiTasks,openNav,openReleaseReview,checkRelease,openKpi,...history,...ui,...ai,...verification,...workspace,...review,...runtime};
}}).mount('#app');
