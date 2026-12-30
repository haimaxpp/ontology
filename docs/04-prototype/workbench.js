/* Shared offline scenario catalog for the model inspector and verification. */
const scenarioCatalog={
  'core-directory':{pkg:'core',label:'主数据目录',intent:'按编码读取员工与组织。',examples:[
    ['员工所属部门','员工 10002 在哪个部门？','沿员工 → 组织查到部门'],['查组织','查询组织 ORG-02','按组织编码精确读取']]},
  'itsm-ops-inquire':{pkg:'itsm',label:'运维问询',intent:'精确查单、列出工单、通过历史证据给出参考，不写工单。',examples:[
    ['查处理部门','GZ00000086 的处理人在哪个部门？','两跳解析，得到信息化部'],['缺少编码','GZ00000087 的处理人在哪个部门？','缺人员编码，停止解析'],
    ['工单列表','列出工单','列出样例工单'],['相似方案','VPN 频繁掉线','只取关闭摘要，不自动建单']]},
  'itsm-self-service':{pkg:'itsm',label:'本人报障',intent:'核对报告人编码后建单；必须预览并明确确认。',examples:[
    ['我要报障','我要报障','核对报告人和三项必填字段；预览不写单']]},
  'itsm-follow-up':{pkg:'itsm',label:'原单催办',intent:'回读原单状态，按规则与间隔催办；不能新建工单。',examples:[
    ['催办故障单','催办 GZ00000086','预览原单影响，再确认模拟提交'],['检查关闭单','催办 GZ00000021','已关闭，不允许催办']]}
};

function useWorkspace(history,ui,ai){
  const {ref,computed}=Vue;
  const auditCategory=ref('business'),filter=ref(''),outcome=ref(''),auditRecord=ref(null);
  const auditCategories={business:'业务动作',governance:'治理变更',evidence:'只读证据'};
  const packageScenarios=computed(()=>Object.entries(scenarioCatalog).filter(([,scene])=>scene.pkg===ui.origin.value));
  const referenceUsages=computed(()=>{
    const target=ui.obj.value;
    if(!target) return [];
    const m=history.model.value;
    return M.referencesTo(m,target.id).map(link=>({link,source:ui.find(link.from)})).filter(({source})=>
      source&&(ui.origin.value===target.packageKey||source.packageKey===ui.origin.value));
  });
  const rows=computed(()=>history.events.value.filter(r=>r.category===auditCategory.value&&
    (!outcome.value||r.outcome===outcome.value)&&[r.fn,r.actor,r.time,r.trace,r.evidence,r.set,r.scenario,r.targetSet,r.rule].join(' ').toLowerCase().includes(filter.value.trim().toLowerCase())));
  const outcomes=computed(()=>[...new Set(history.events.value.filter(e=>e.category===auditCategory.value).map(e=>e.outcome))]);
  function chooseAudit(category,query=''){auditCategory.value=category;filter.value=query;outcome.value='';auditRecord.value=null;}
  function openAudit(trace){
    const event=history.events.value.find(row=>row.trace===trace);
    if(event){chooseAudit(event.category,trace);auditRecord.value=event;ui.go('操作审计');}
  }
  function openSetAudit(id){chooseAudit('governance',id);ui.go('操作审计');}
  function beginDomain(){
    if(history.readOnly.value||(ui.page.value==='AI 建模'&&ai.aiLoading.value)) return;
    ui.show('新建业务域',{key:'',label:'',maintainer:'',scope:''});
  }
  function saveDomain(){
    try{
      if(history.readOnly.value) throw Error('历史快照只读，请先回到草稿');
      const {key,label,maintainer,scope}=ui.form.value;
      const next=OntoModel.addDomain(history.draft.value,{key,label,maintainer,scope});
      history.change(next,`新建业务域 · ${next.packages[key].label} (${key})`);
      ui.close();
      if(ui.page.value==='AI 建模'){ai.pkg.value=key;ai.enterWorkspace(ai.taskMode.value==='new'?'new':'merge',ai.sourceKind.value);}
      else ui.openPackage(key,true);
      ui.tip('已创建隔离域草稿 · 运行集合未改变');
    }catch(e){ui.error.value=e.message;}
  }
  function openDraftElement(id){ui.switchView(null);ui.open(id);}
  function openAI(key,kind='file'){ui.switchView(null);ai.startMerge(key,kind);ui.go('AI 建模');}
  return {packageScenarios,referenceUsages,scenarioCatalog,auditCategories,auditCategory,filter,outcome,rows,outcomes,
    auditRecord,chooseAudit,openAudit,openSetAudit,beginDomain,saveDomain,openDraftElement,openAI};
}
