/* Synthetic, in-memory scenarios. Login is a local demo session, not a role model. */
function useVerification(active, epoch, audit, session, catalog) {
  const {ref,computed,nextTick,watch}=Vue, M=OntoModel;
  const person=computed(()=>{
    const account=session.value;
    if(!account) return {label:'未登录',code:'',name:''};
    return {label:account.name,code:account.code||'10001',name:account.name};
  });
  const scenario=ref('itsm-ops-inquire'), scene=computed(()=>scenarioCatalog[scenario.value]);
  const domain=computed(()=>scene.value.pkg), prompt=ref(''), conversations=ref({}), log=ref(null);
  const liveVerifyDomains=computed(()=>Object.values(active.value.model.packages).filter(pkg=>M.isReleaseMember(pkg.key)&&Object.values(scenarioCatalog).some(item=>item.pkg===pkg.key)).map(pkg=>({
    key:pkg.key,label:pkg.label,count:Object.values(scenarioCatalog).filter(item=>item.pkg===pkg.key).length
  })));
  const domainScenarios=computed(()=>Object.entries(scenarioCatalog).filter(([,item])=>item.pkg===domain.value));
  function selectVerifyDomain(pkg){
    if(domain.value===pkg) return;
    const first=Object.entries(scenarioCatalog).find(([,item])=>item.pkg===pkg);
    if(first) scenario.value=first[0];
  }
  const threads=computed(()=>scenario.value);
  const messages=computed(()=>conversations.value[threads.value]??[]);
  const draftReport=ref(null), preview=ref(null), records=ref(M.tickets), lastUrge=ref({});
  const previewStale=computed(()=>!!preview.value&&preview.value.epoch!==epoch.value);

  function bottom(){nextTick(()=>{if(log.value) log.value.scrollTop=log.value.scrollHeight;});}
  watch(threads,()=>{dismiss(); prompt.value=''; bottom();},{flush:'sync'});
  function respond(question,answer,fn,evidence,rule='',steps=[],outcome='read') {
    const category=/^(?:create|urge)_incident/.test(fn)?'business':'evidence';
    if(/^(get_|query_incidents)/.test(fn)) evidence=`${evidence} · ${fn==='get_incident'&&scenario.value==='itsm-follow-up'?'业务 API 样例':readChannel(fn)}`;
    const trace=audit(fn,outcome,person.value.label,evidence,{category,scenario:scenario.value,rule});
    const entry={question,answer,fn,evidence,rule,steps,outcome,domain:domain.value,scenario:scenario.value,...trace};
    conversations.value={...conversations.value,[threads.value]:[...messages.value,entry]};
    bottom();
  }
  const catalogOptions=()=>({
    sourceOf:type=>type?.schema&&catalog?catalog.current(type.packageKey,type.schema.table):null,
    catalogFailed:type=>!!(type?.schema&&catalog?.observation(type.packageKey,type.schema.table).failed)
  });
  function readChannel(fn){
    const typeId=/employee/.test(fn)?'core:Employee':/organization/.test(fn)?'core:Organization':'itsm:Incident';
    const resolved=RuntimeTools.resolveRoute(active.value.model,typeId);
    if(resolved.key==='sql') return `中台 SQL 样例 · 截至 ${RuntimeTools.SQL_AS_OF}`;
    return '业务 API 样例';
  }
  const readOptions=()=>({code:person.value.code,records:records.value,...catalogOptions()});
  const evidenceStep=(label,node)=>[label,node.label,node.id,node.channel,node.asOf?`数据截至 ${node.asOf}`:''].filter(Boolean);
  function readByRoute(typeId,term,mode='exact'){
    return RuntimeTools.query(active.value.model,typeId,term,mode,readOptions());
  }
  function verifyEmployee(q,code){
    const read=RuntimeTools.employeeOrganization(active.value.model,code,readOptions());
    const steps=read.employee?[evidenceStep('员工',read.employee)]:[];
    const evidence=`Employee / ${code}`;
    if(!read.ok){
      const prefix=read.employee?`${read.employee.label} · ${code}。` : '';
      return respond(q,prefix+read.message,'get_employee → worksIn',evidence,read.reason,steps,'rejected');
    }
    return respond(q,`${read.employee.label} · ${code}，任职于${read.organization.label}。`,
      'get_employee → worksIn',evidence,'worksIn',[...steps,evidenceStep('任职于',read.organization)]);
  }
  function core(q) {
    if(/故障|催|建单|报障|(?:GZ|FW|GY|BG)\d{8}/i.test(q)) return respond(q,'请切换到运维域查询工单。','范围检查','Core');
    const code=q.match(/\d{5}/)?.[0];
    if(code) return verifyEmployee(q,code);
    const org=q.match(/ORG-\d+/i)?.[0].toUpperCase();
    if(org){
      const found=readByRoute('core:Organization',org);
      if(!found.ok) return respond(q,found.message,'get_organization',`Organization / ${org} · ${found.channel}`,'',[],'rejected');
      return respond(q,found.rows[0].title,'get_organization',`Organization / ${org}`);
    }
    respond(q,'请提供人员编码或组织编码，不根据姓名推断身份。','范围检查','Core');
  }
  function exact(q,no) {
    if(/部门|组织|处理人/.test(q)){
      const graph=RuntimeTools.instanceGraph(active.value.model,no,records.value,readOptions());
      const steps=graph.nodes.map((node,index)=>evidenceStep(graph.edges[index-1]?.label||node.kind,node));
      return respond(q,graph.message,'get_incident → traverse_graph',no,'assignedTo → worksIn · '+graph.reason,steps,
        graph.reason==='resolved'?'read':'rejected');
    }
    const found=readByRoute('itsm:Incident',no);
    if(!found.ok) return respond(q,found.message,'get_incident',`${no} · ${found.channel}`,'exact',[],'rejected');
    const {values}=found.rows[0];
    const description=values.description==='未提供'?'':`\n${values.description}`;
    const asOf=found.asOf?` · 数据截至 ${found.asOf}`:'';
    respond(q,`${no} · ${values.title} · ${values.status}${description}${asOf}`,'get_incident',no,`exact · ${found.channel}${asOf}`);
  }
  function ask(text,example=false) {
    const q=text.trim(); if(!q) return;
    prompt.value='';
    const {kind,no}=M.intent(q);
    if(kind==='cancel') {dismiss();return respond(q,'已取消，没有提交。','取消','用户指令','',[],'cancelled');}
    if(/报销|合同|发票|请假|付款/.test(q)) return respond(q,'当前场景不涵盖此问题，财务与 OA 未上线。','范围检查','Scenario');
    if(domain.value==='core') return core(q);
    if(kind==='create') {
      if(scenario.value!=='itsm-self-service') return respond(q,'当前场景不允许建单，请切换到本人报障。','create_incident / gate','场景范围','',[],'rejected');
      if(draftReport.value||preview.value) return respond(q,'请先处理下方待确认操作，或选择取消。','准备建单','本页仅一个待处理动作');
      draftReport.value=example?{title:'VPN 连接异常',description:'连接后立即断开，重新登录仍未恢复。',contact:'demo@example.invalid'}:
        {title:'',description:q,contact:q.match(/1\d{10}|\S+@\S+/)?.[0]??''};
      return respond(q,'请核对报障信息，预览不会提交。','准备建单','本人填写');
    }
    if(kind==='urge') {
      if(scenario.value!=='itsm-follow-up') return respond(q,'当前场景不允许催办，请切换到原单催办。','urge_incident / gate','场景范围','',[],'rejected');
      if(draftReport.value||preview.value) return respond(q,'请先处理下方待确认操作，或选择取消。','催办','本页仅一个待处理动作');
      return prepare('urge',{no},q);
    }
    if(scenario.value==='itsm-follow-up'&&kind==='exact') return statusForFollowUp(q,no);
    if(scenario.value!=='itsm-ops-inquire') return respond(q,'当前场景不提供此读法，请切换到运维问询。','范围检查','场景范围','',[],'rejected');
    if(kind==='exact') return exact(q,no);
    if(kind==='list') {
      const found=readByRoute('itsm:Incident','','list');
      if(!found.ok) return respond(q,found.message,'query_incidents',`Incident / 列表 · ${found.channel}`,'列表样例',[],'rejected');
      const rows=found.rows.map(item=>`${item.id} · ${item.title} · ${item.subtitle.split(' · ').at(-1)}`);
      const asOf=found.asOf?` · 数据截至 ${found.asOf}`:'';
      return respond(q,rows.join('\n')||'暂无工单。','query_incidents',`Incident / 列表${asOf}`,'列表样例');
    }
    if(/密码|知识/.test(q)) return respond(q,'在统一服务入口选择「忘记密码」，按提示操作。','search_ops','Knowledge / KB-001','知识摘要');
    if(/VPN/i.test(q)&&records.value['GZ00000021']) return respond(q,'关闭的 GZ00000021 可供参考：重启 VPN 客户端后重连。相似不代表同一事件，未自动建单。','find_similar_resolutions','Incident / GZ00000021','关闭 · 有处理说明 · 样例回源有效');
    respond(q,'没有匹配的样例。可更换问题或选择「我要报障」。','find_similar_resolutions','无匹配证据');
  }
  function statusForFollowUp(q,no){
    const ticket=records.value[no];
    if(!ticket) return respond(q,`未找到 ${no}，未转向相似检索。`,'get_incident',no,'原单状态');
    return respond(q,`${no} · ${ticket.status}`,'get_incident',no,'仅查看原单状态');
  }
  function evaluate(kind,payload) {
    if(scenario.value!==(kind==='create'?'itsm-self-service':'itsm-follow-up')) return {ok:false,message:'场景已变化，请在允许的场景重新预览。'};
    const previous=lastUrge.value[payload.no];
    const elapsed=previous===undefined?undefined:Math.floor((Date.now()-previous)/60000);
    const decision=M.rule(kind,person.value,records.value[payload.no],elapsed);
    if(!decision.ok) return decision;
    if(kind==='create'&&['title','description','contact'].some(k=>!payload[k]?.trim())) return {ok:false,message:'缺少标题、描述或联系方式。'};
    return decision;
  }
  function prepare(kind,payload,question='预览建单') {
    const account=session.value;
    if(!account) return;
    const result=evaluate(kind,payload);
    const action=kind+'_incident';
    respond(question,result.ok?'预览已生成，等待确认。':result.message,action+' / preview',payload.no||'报障',result.message,[],result.ok?'preview':'rejected');
    if(!result.ok) return;
    preview.value=Object.freeze({kind,action,payload:Object.freeze({...payload}),code:person.value.code,account:account.username,
      set:active.value.id,epoch:epoch.value,expires:Date.now()+600000,used:false});
    draftReport.value=null;
  }
  function dismiss(){preview.value=null;draftReport.value=null;}
  function cancel(){dismiss(); respond('取消操作','已取消，没有提交。','取消','用户指令','',[],'cancelled');}
  function submit(){
    const token=preview.value;
    if(!token) return;
    dismiss();
    const {kind,action,payload}=token;
    const error=token.account!==session.value?.username?'演示登录会话已变化':M.checkToken(token,person.value,active.value.id,Date.now(),epoch.value);
    const decision=evaluate(kind,payload);
    if(error||!decision.ok) return respond('确认模拟提交',`${error||decision.message} · 已拒绝，请重新预览。`,action+' / submit',payload.no||'报障',error||decision.message,[],'rejected');
    const no=payload.no??`GZ${String(20000000+Object.keys(records.value).length).padStart(8,'0')}`;
    if(kind==='create') records.value={...records.value,[no]:{title:payload.title,description:payload.description,contact:payload.contact,status:'新建',owner:token.code}};
    else lastUrge.value={...lastUrge.value,[no]:Date.now()};
    const answer=kind==='create'?`已模拟建单 ${no}，仅在本页有效。`:`已模拟催办 ${no}，未向任何人发送通知。`;
    respond('确认模拟提交',answer,action+' / submit',no,decision.message,[],'executed');
  }
  function rePreview(){const old=preview.value; if(!old) return;dismiss();prepare(old.kind,old.payload,'重新预览');}
  function resetVerificationSession(){
    dismiss();prompt.value='';conversations.value={};records.value=M.tickets;lastUrge.value={};
    scenario.value='itsm-ops-inquire';
  }
  return {previewStale,rePreview,person,domain,scenario,scene,prompt,log,messages,draftReport,preview,sampleRecords:computed(()=>records.value),liveVerifyDomains,domainScenarios,selectVerifyDomain,ask,prepare,cancel,submit,resetVerificationSession};
}
