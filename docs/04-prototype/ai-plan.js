/* The batch planner only builds a temporary model. The shared Studio dialog owns the write. */
const AiPlanner = (()=>{
  const M=typeof module==='object'?require('./model.js'):OntoModel;
  const S=typeof module==='object'?require('./schema.js'):SchemaReview;
  function order(item){
    if(item.bind) return 3;
    const types=item.data?.objectTypes;
    if(!Array.isArray(types)||!types.length) return 2;
    return types.some(t=>t?.primaryKey)?0:1;
  }
  function applyBind(model,pkg,bind,lookup){
    if(typeof lookup!=='function') throw Error('缺少当前目录快照');
    const latest=lookup(pkg,bind.table);
    if(!latest) throw Error(`${bind.table} 不在目录`);
    if(latest.failed) throw Error(`${bind.table} 采集不完整，请先重试采集`);
    if(latest.table!==bind.table||latest.version!==bind.version) throw Error('目录快照已变化，请重新生成');
    const plan=S.propose(model,pkg,latest);
    return S.apply(model,plan,latest);
  }
  function evaluateBatch(draft,pkg,items,lookup){
    const ordered=[...items].sort((a,b)=>order(a)-order(b));
    return ordered.reduce(({next,rows},item)=>{
      try{
        const {data}=item;
        if(!data||!Array.isArray(data.objectTypes)||!Array.isArray(data.linkTypes)) throw Error('候选结构不完整');
        if(data.packageKey!==pkg||data.objectTypes.some(t=>(t.packageKey??pkg)!==pkg)||data.linkTypes.some(l=>!l.from.startsWith(pkg+':'))){
          throw Error('候选不能修改其他本体包');
        }
        const merged=item.bind?applyBind(next,pkg,item.bind,lookup):M.merge(next,data);
        if(!M.diff(next,merged).length) return {next,rows:[...rows,{...item,status:'existing'}]};
        return {next:merged,rows:[...rows,{...item,status:'ready'}]};
      } catch(e){return {next,rows:[...rows,{...item,status:'blocked',reason:e.message}]};}
    },{next:draft,rows:[]});
  }
  function previewBatch(draft,pkg,items,lookup){
    if(!items.length) throw Error('请先勾选需要写入的候选');
    const result=evaluateBatch(draft,pkg,items,lookup);
    const invalid=result.rows.find(row=>row.status!=='ready');
    if(invalid) throw Error(invalid.label+'：'+(invalid.reason||'已存在，请取消勾选')+'。依赖新对象的关系须与对象一起写入。');
    return result.next;
  }
  return {evaluateBatch,previewBatch};
})();

if(typeof module==='object') module.exports=AiPlanner;
