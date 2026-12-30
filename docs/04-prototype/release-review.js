/* Read-only structural review for the two offline release members. */
const ReleaseReview=(()=>{
  const M=typeof module==='object'?require('./model.js'):OntoModel;
  const typeFields={label:'显示名',primaryKey:'主键',definition:'语义定义',synonyms:'同义词',queryRoute:'实例路由'};
  const linkFields={label:'显示名',from:'起点',to:'终点',cardinality:'关系基数',kind:'绑定方式',field:'绑定字段'};
  const propertyFields={label:'显示名',dataType:'数据类型',required:'必填'};
  const capabilityFields={label:'显示名',description:'描述',adapter:'适配器',roles:'导入兼容角色',risk:'风险级',target:'绑定对象'};
  const normalize=value=>Array.isArray(value)?[...new Set(value)].sort():value===''||value===undefined?null:value;
  function changes(before,after,labels,name){
    return Object.entries(labels).flatMap(([key,label])=>{
      const old=normalize(before?.[key]), next=normalize(after?.[key]);
      return JSON.stringify(old)===JSON.stringify(next)?[]:[{key,label,name,before:old,after:next}];
    });
  }
  function paired(a,b,key){
    const old=new Map(a.map(v=>[v[key],v])), next=new Map(b.map(v=>[v[key],v]));
    return [...new Set([...old.keys(),...next.keys()])].map(id=>[old.get(id),next.get(id)]);
  }
  function properties(before,after){
    const attributes=paired(before?.properties??[],after?.properties??[],'name').flatMap(([a,b])=>
      changes(a,b,propertyFields,(b??a).name));
    const source=changes(before?.schema,after?.schema,{table:'中台表',version:'结构快照'});
    const columns=paired(before?.schema?.fields??[],after?.schema?.fields??[],'name').flatMap(([a,b])=>
      changes(a,b,{column:'物理列',type:'列类型'},(b??a).name));
    return [...attributes,...source,...columns];
  }
  function rows(before,after,kind,labels,extra=()=>[]){
    return paired(before,after,'id').flatMap(([a,b])=>{
      const fields=[...changes(a,b,labels),...extra(a,b)];
      if(!fields.length) return [];
      const {id,label}=(b??a);
      return [{id,label,packageKey:id.split(':')[0],kind,operation:a?(b?'修改':'删除'):'新增',fields}];
    });
  }
  function compare(before,after){
    const a=M.releaseModel(before), b=M.releaseModel(after);
    const types=rows(a.types,b.types,'对象',typeFields,properties).map(row=>{
      const beforeRefs=M.referencesTo(a,row.id), afterRefs=M.referencesTo(b,row.id);
      const references=paired(beforeRefs,afterRefs,'id').map(([old,next])=>next??old);
      return {...row,references};
    });
    const packages=paired(Object.values(a.packages??{}),Object.values(b.packages??{}),'key').flatMap(([old,next])=>{
      const fields=changes(old,next,{queryRoute:'域默认路由'});
      if(!fields.length) return [];
      const item=next??old;
      return [{id:'@package/'+item.key,label:item.label,packageKey:item.key,kind:'包',operation:old?(next?'修改':'删除'):'新增',fields}];
    });
    return [...packages,...types,...rows(a.links,b.links,'关系',linkFields),
      ...rows(a.functions??[],b.functions??[],'函数',capabilityFields),...rows(a.actions??[],b.actions??[],'动作',capabilityFields)];
  }
  function displayValue(value){
    if(Array.isArray(value)) return value.join('、')||'—';
    if(typeof value==='boolean') return value?'是':'否';
    return value??'—';
  }
  return {compare,displayValue};
})();
if(typeof module==='object') module.exports=ReleaseReview;

function useReleaseReview(history,ui){
  const {ref,computed,nextTick}=Vue;
  const reviewedId=ref(''), operationFilter=ref(''), releaseHeading=ref(null);
  const reviewedSet=computed(()=>history.sets.value.find(s=>s.id===reviewedId.value));
  const reviewBase=computed(()=>reviewedSet.value?history.sets.value.find(s=>s.id===reviewedSet.value.baseId):history.releaseBase.value);
  const reviewRows=computed(()=>reviewedSet.value?(reviewedSet.value.delta??[]):history.releaseDelta.value);
  const reviewGroups=computed(()=>['core','itsm'].map(key=>({key,rows:reviewRows.value.filter(row=>
    row.packageKey===key&&(!operationFilter.value||row.operation===operationFilter.value))})).filter(group=>group.rows.length));
  function chooseReview(id=''){
    reviewedId.value=id;operationFilter.value='';
    nextTick(()=>releaseHeading.value?.focus());
  }
  function locateReview(row){
    const snapshot=row.operation==='删除'?reviewBase.value:reviewedSet.value;
    ui.switchView(snapshot??null);ui.open(row.id);
  }
  const gateLocations=computed(()=>{
    const model=history.releaseDraft.value, base=history.releaseBase.value.model;
    return ['itsm:assignedTo','core:worksIn'].filter(id=>!OntoModel.bound(model,id)).flatMap(id=>{
      const current=model.links.find(l=>l.id===id), original=base.links.find(l=>l.id===id);
      return current||original?[{id,label:(current??original).label,missing:!current}]:[];
    });
  });
  function locateGate(item){ui.switchView(item.missing?history.releaseBase.value:null);ui.open(item.id);}
  return {reviewedSet,reviewBase,reviewRows,reviewGroups,operationFilter,releaseHeading,chooseReview,locateReview,gateLocations,locateGate,displayValue:ReleaseReview.displayValue};
}
