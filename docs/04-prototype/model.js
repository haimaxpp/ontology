/* Offline fixtures and pure transformations. No transport, authorisation or persistence. */
const OntoModel = (() => {
  const cards = ['1:1','1:N','N:1','N:M'];
  const dataTypes = ['string','integer','decimal','boolean','date','dateTime','enum'];
  const packages = {core:'主数据',itsm:'运维域'};
  const baselinePackages = {
    core:{key:'core',label:packages.core,maintainer:'企业本体组',imports:[]},
    itsm:{key:'itsm',label:packages.itsm,maintainer:'运维建模组',imports:['core']}
  };
  const isReleaseMember = key => Object.hasOwn(baselinePackages,key);
  const namespace = key => `https://omp.local/ontology/${key}#`;
  const tickets = {
    'GZ00000086': {title:'VPN 连上后立刻断开',status:'处理中',owner:'10001',name:'李四',code:'10002',reporter:'10001',description:'VPN 已连接，数秒后断开。',priority:'P3',category:'网络',channel:'AI'},
    'GZ00000087': {title:'邮箱同步延迟',status:'搁置中',owner:'10001',name:'李四',reporter:'10001',description:'邮箱客户端长时间不同步。',priority:'P3',category:'办公',channel:'AI'},
    'GZ00000021': {title:'VPN 频繁掉线',status:'关闭',owner:'10001',name:'王五',code:'10003',reporter:'10001',description:'办公网 VPN 间歇中断。',priority:'P2',category:'网络',channel:'门户',resolution:'重启 VPN 客户端后重连。'}
  };
  const staff = [
    {code:'10001',name:'张三',dept:'ORG-01'}, {code:'10002',name:'李四',dept:'ORG-02'},
    {code:'10003',name:'王五',dept:'ORG-02'}
  ];
  const departments = {'ORG-01':'研发部','ORG-02':'信息化部'};
  const capability=(pkg,name,label,description,extra={})=>({id:`${pkg}:${name}`,packageKey:pkg,name,label,description,...extra});
  const functions = [
    capability('itsm','get_incident','按单号查询','实时读取；完整单号不能转向相似检索',{target:'itsm:Incident',params:[['ticketNo','文本','故障单号']],adapter:'itsm_user',roles:['itsm_ops']}),
    capability('itsm','query_incidents','条件查单','列出样例工单',{target:'itsm:Incident',params:[],adapter:'itsm_user',roles:['itsm_ops']}),
    capability('itsm','find_similar_resolutions','相似处理方案','只取回源有效的历史摘要',{target:'itsm:Incident',params:[['ticketNo','文本','故障单号']],adapter:'itsm_user',roles:['itsm_ops']}),
    capability('itsm','search_ops','运维问询','返回知识摘要',{target:'itsm:Incident',params:[],adapter:'itsm_user',roles:['itsm_ops']})
  ];
  const actions = [
    capability('itsm','create_incident','创建故障单','标题、描述、联系方式；须预览确认',{target:'itsm:Incident',params:[['title','文本','故障单标题'],['description','文本','详细描述'],['contact','文本','联系电话']],guard:[['报告人编码可用','通过'],['对象处于可新建状态','通过']],adapter:'itsm_user',roles:['itsm_ops'],risk:'L1'}),
    capability('itsm','urge_incident','催办故障单','可催状态 · 间隔 30 分钟',{target:'itsm:Incident',params:[['ticketNo','文本','待催故障单号'],['interval','数字','分钟']],guard:[['原单存在','通过'],['可催状态 · 距上次催办 ≥30 分钟','通过']],adapter:'itsm_user',roles:['itsm_ops'],risk:'L1'})
  ];
  const key = (name,label,required=false,dataType='string') => ({name,label,required,dataType});
  function type(localName,label,primaryKey,pkLabel,definition,synonyms=[],extra=[],pkg='core') {
    const id = `${pkg}:${localName}`;
    const properties = [key(primaryKey,pkLabel,true), ...extra];
    return {id,packageKey:pkg,localName,label,primaryKey,properties,definition,synonyms};
  }
  function link(name,label,from,to,cardinality,kind='',field='') {
    return {id:`${from.split(':')[0]}:${name}`,localName:name,label,from,to,cardinality,kind,field};
  }
  function seed() {
    const name = key('name','名称',true);
    const types = [
      type('Organization','组织','orgCode','组织编码','承担管理职责的单位或部门。',['部门','单位'],[name,key('parentOrgCode','上级组织编码')]),
      type('Employee','员工','employeeCode','人员编码','以全公司共用的人员编码唯一识别，不按姓名合并。',['人员'],[key('name','姓名',true),key('orgCode','所属组织编码'),key('status','在职状态'),key('email','邮箱')]),
      type('Incident','故障单','ticketNo','故障单号','服务中断或质量下降时发起的报障记录，对应 ITSM 故障单 GZ。',['工单','报障单','事件单'],[
        key('title','标题',true),key('status','处理状态',true),key('assigneeEmployeeCode','处理人编码'),key('reporterEmployeeCode','报告人编码'),key('resolution','关闭说明'),
        key('description','描述'),key('priority','优先级'),key('assignmentGroupId','处理组标识'),key('configurationItemId','配置项标识'),
        key('category','分类'),key('impact','影响度'),key('urgency','紧急度'),key('channel','渠道'),
        key('problemNumber','关联问题单号'),key('changeRequestNumber','关联变更单号')
      ],'itsm'),
      type('ServiceRequest','服务请求','ticketNo','服务请求单号','员工提交的标准化服务申请，对应 ITSM 请求单 FW。',['请求单'],[
        key('title','标题',true),key('status','处理状态',true)
      ],'itsm'),
      type('Problem','问题单','ticketNo','问题单号','针对重复或重大故障开展根因分析的单据，对应 ITSM 问题单 GY。',['根因单'],[
        key('title','标题',true),key('status','处理状态',true)
      ],'itsm'),
      type('ChangeRequest','变更单','ticketNo','变更单号','对生产环境实施受控变更的审批单，对应 ITSM 变更单 BG。',['变更'],[
        key('title','标题',true),key('status','处理状态',true)
      ],'itsm'),
      type('ConfigurationItem','配置项','ciId','配置项标识','支撑业务运行的配置项。工单上保存的是配置项标识，主数据不在故障扩展表。',['CI'],[
        key('name','名称')
      ],'itsm'),
      type('KnowledgeArticle','知识文章','knowledgeNo','知识编号','用于自助排障与坐席引用的知识条目。',['知识','KB'],[
        key('title','标题',true)
      ],'itsm'),
      type('SupportGroup','处理组','groupId','处理组标识','工单分派组，对应 ITSM 用户组，不是组织编码。',['分派组'],[
        key('name','名称',true)
      ],'itsm')
    ];
    const links = [
      link('worksIn','任职于','core:Employee','core:Organization','N:1','key','orgCode'),
      link('assignedTo','处理人','itsm:Incident','core:Employee','N:1','key','assigneeEmployeeCode'),
      link('reportedBy','报告人','itsm:Incident','core:Employee','N:1','key','reporterEmployeeCode'),
      link('assignedGroup','处理组','itsm:Incident','itsm:SupportGroup','N:1','key','assignmentGroupId'),
      link('affectsCi','影响配置项','itsm:Incident','itsm:ConfigurationItem','N:1','key','configurationItemId'),
      link('relatedToProblem','关联问题','itsm:Incident','itsm:Problem','N:1','key','problemNumber'),
      link('relatedToChange','关联变更','itsm:Incident','itsm:ChangeRequest','N:1','key','changeRequestNumber'),
      link('partOf','隶属于','core:Organization','core:Organization','N:1','key','parentOrgCode')
    ];
    return {packages:structuredClone(baselinePackages),types,links,functions:structuredClone(functions),actions:structuredClone(actions)};
  }
  function modelPart(m,keep){
    return {packages:Object.fromEntries(Object.entries(m.packages).filter(([key])=>keep(key))),
      types:m.types.filter(t=>keep(t.packageKey)),links:m.links.filter(l=>keep(l.from.split(':')[0])),
      functions:(m.functions??[]).filter(f=>keep(f.packageKey)),actions:(m.actions??[]).filter(a=>keep(a.packageKey))};
  }
  const releaseModel = m => modelPart(m,isReleaseMember);
  const sandboxModel = m => modelPart(m,key=>!isReleaseMember(key));
  function withRelease(m,release){
    const sandbox=sandboxModel(m);
    return {packages:{...release.packages,...sandbox.packages},types:[...release.types,...sandbox.types],links:[...release.links,...sandbox.links],
      functions:[...release.functions,...sandbox.functions],actions:[...release.actions,...sandbox.actions]};
  }
  function rebaseSandboxHistory(changes,release){
    const rebased=changes.filter(c=>c.sandbox).map(c=>({...c,release:false,before:withRelease(c.before,release)}));
    const firstInvalid=rebased.findIndex(({before})=>{
      const ids=new Set(before.types.map(t=>t.id));
      return before.links.some(l=>!ids.has(l.from)||!ids.has(l.to));
    });
    // Older states depend on undoing the intervening steps in sequence.
    return firstInvalid<0?rebased:rebased.slice(0,firstInvalid);
  }
  function addDomain(m,{key,label,maintainer,scope=''}){
    ensure(typeof key==='string'&&/^[a-z][a-z0-9_]{0,31}$/.test(key),'包键须以小写字母开头，最多 32 位，仅可用小写字母、数字、下划线');
    ensure(!Object.hasOwn(m.packages,key),'包键已存在，请选择另一个键');
    ensure(!['owl','rdfs','sh'].includes(key),'包键为标准语义前缀保留，请选择另一个键');
    ensure(typeof label==='string'&&label.trim()&&label.trim().length<=24,'请输入 24 字以内的业务域名称');
    ensure(typeof maintainer==='string'&&maintainer.trim()&&maintainer.trim().length<=32,'请输入 32 字以内的维护方');
    ensure(typeof scope==='string'&&scope.trim().length<=120,'请输入 120 字以内的业务范围');
    const summary=scope.trim();
    return {...m,packages:{...m.packages,[key]:{key,label:label.trim(),maintainer:maintainer.trim(),...(summary?{scope:summary}:{}),imports:['core']}}};
  }
  function referencesTo(m,id){
    const owner=m.types.find(t=>t.id===id)?.packageKey;
    return owner?m.links.filter(l=>l.to===id&&l.from.split(':')[0]!==owner):[];
  }
  function allowsReference(m,from,to){
    return Object.hasOwn(m.packages,from)&&Object.hasOwn(m.packages,to)&&(from===to||m.packages[from].imports.includes(to));
  }
  function resolve(model,no,records=tickets) {
    const ticket=records[no];
    const stop=(reason,message)=>({reason,message,steps:[]});
    if(!ticket) return stop('not_found',`未找到 ${no}，未转向相似检索`);
    if(!hasPath(model)) return stop('unbound','关系尚未绑定，无法继续查部门');
    return department(ticket,['故障单',no,'ticketNo'],'处理人');
  }
  function leave(model,code='10001') {
    if(!bound(model,'core:worksIn')) return {reason:'unbound',message:'任职于未绑定',steps:[]};
    return department({code},['请假单','OA-001','leaveNo'],'申请人');
  }
  function department(ticket,start,role) {
    const person=staff.find(p=>p.code===ticket.code);
    if(!person) return {reason:'missing_key',steps:[],message:`仅有${ticket.name ? '姓名「'+ticket.name+'」' : '工单信息'}，缺少可解析的${role}编码，无法确定部门。不按姓名推断。`};
    const dept=departments[person.dept];
    return {reason:'resolved',message:`${start[1]} 的${role}是${person.name}，所属部门为${dept}。`,steps:[
      start,[role,person.name,person.code],['所属组织',dept,person.dept]
    ]};
  }
  const keyLinks=seed().links.filter(l=>l.kind==='key');
  function bound(m,id) {
    const spec=keyLinks.find(l=>l.id===id);
    return !!spec && m.types.some(t=>t.id===spec.from&&t.properties.some(p=>p.name===spec.field&&p.dataType==='string')) &&
      m.types.some(t=>t.id===spec.to&&t.properties.some(p=>p.name===t.primaryKey&&p.dataType==='string')) && m.links.some(l=>['id','from','to','field','cardinality','kind'].every(k=>l[k]===spec[k]));
  }
  function hasPath(m) {
    return ['itsm:assignedTo','core:worksIn'].every(id=>bound(m,id));
  }
  function rule(action,person,ticket,elapsed=30) {
    const deny = message=>({ok:false,message});
    if(typeof person?.code!=='string'||!person.code.trim()) return deny('缺少报告人编码，不能提交。');
    if(action==='create') return {ok:true,message:'报障资料可继续核对'};
    if(action!=='urge') return deny('未登记的动作');
    if(!ticket) return deny('未找到故障单');
    if(!['处理中','新建','搁置中'].includes(ticket.status)) return deny(`${ticket.status}，不可催办`);
    if(elapsed<30) return deny(`两次催办需间隔 30 分钟，还需等待 ${30-elapsed} 分钟`);
    return {ok:true,message:'工单状态与间隔均满足'};
  }
  function checkToken(token,user,set,now,epoch) {
    if(token.used) return 'token_reused';
    if(token.code!==user.code || token.expires<=now) return 'token_invalid';
    return token.set===set && token.epoch===epoch?'':'release_changed';
  }
  function intent(raw) {
    const text=raw.trim();
    const ticket=text.match(/\b(?:GZ|FW|GY|BG)\d{8}\b/i);
    const no=ticket?.[0]?.toUpperCase();
    const command=ticket?text.slice(0,ticket.index).trimEnd():text;
    const tail=ticket?text.slice(ticket.index+no.length).trim():'';
    // Ticket questions may mention an action. The offline demo only acts on explicit commands.
    const cancel=/^(?:请\s*)?(?:先\s*)?(?:(?:不(?:用|要|再|需要)|别|无需)\s*(?:再\s*)?(?:帮我\s*)?(?:建单|催办|催一下|报障|报修|提交(?:故障)?)(?:了)?(?:\s+1\d{10})?|取消(?:操作|提交|建单|催办)?|已解决|已经好了)[。！!]*$/;
    const urge=/^(?:(?:请|帮我|我要|我想|能否|可以|继续|再)\s*)*催(?:办|一下)?(?:\s*工单)?\s*[:：]?[。！!]*$/;
    const create=/^(?:(?:请|帮我|我要|我想|继续|现在)\s*)*(?:建单|报障|报修|提交故障)\s*(?:[:：][\s\S]+|[。！!]*)$/;
    const endsCommand=/^[。！!]*$/.test(tail);
    if(endsCommand&&cancel.test(command)) return {kind:'cancel'};
    if(endsCommand&&urge.test(command)) return {kind:'urge',no};
    if(no) return {kind:'exact',no};
    if(create.test(text)) return {kind:'create'};
    if(/列出工单|工单列表|列表|我的/.test(raw)) return {kind:'list'};
    return {kind:'similar'};
  }
  function record(history,before,after,title) {
    if(JSON.stringify(before)===JSON.stringify(after)) return history;
    return [{before,title}, ...history];
  }
  function diff(before,after) {
    const entries=m=>[...Object.values(m.packages??{}).map(pkg=>({...pkg,id:'@package/'+pkg.key})),...m.types,...m.links,...(m.functions??[]),...(m.actions??[])];
    const old=new Map(entries(before).map(t=>[t.id,t])), updated=new Map(entries(after).map(t=>[t.id,t]));
    return [...new Set([...old.keys(),...updated.keys()])].flatMap(id=>{
      const a=old.get(id), b=updated.get(id);
      return JSON.stringify(a)===JSON.stringify(b)?[]:[{id,label:(b??a).label,
        operation:a?(b?'修改':'删除'):'新增',before:a??null,after:b??null}];
    });
  }
  function bundle(m) {
    return {format:'ontocore.model',schemaVersion:1,sample:true,objectTypes:m.types.map(({id,schema,queryRoute,...t})=>t),
      linkTypes:m.links.map(({localName,label,from,to,cardinality})=>({localName,label,from,to,cardinality})),
      functionTypes:(m.functions??[]).map(({id,...f})=>f),actionTypes:(m.actions??[]).map(({id,...a})=>a)};
  }
  function ensure(valid,reason) { if(!valid) throw Error(reason); }
  function text(v,max=64) {
    ensure(typeof v==='string'&&v.trim()&&v.length<=max,'文本为空或超过长度限制');
    return v.trim();
  }
  function name(v) {
    ensure(text(v)===v&&/^[A-Za-z][A-Za-z0-9_]*$/.test(text(v)),'标识请用字母开头的英文、数字或下划线');
    return v;
  }
  function property(p) {
    const dt=p.dataType??'string';
    ensure(dataTypes.includes(dt)&&[true,false,undefined].includes(p.required),'属性类型或必填标记无效');
    return key(name(p.name),text(p.label??p.name),!!p.required,dt);
  }
  function mergeType(types,t,fallback,catalog) {
    const pkg=t.packageKey??fallback;
    ensure(typeof pkg==='string'&&Object.hasOwn(catalog,pkg),'目标本体包不存在，请先创建业务域');
    const local=name(t.localName);
    ensure(pkg==='core'||!/^(employee|person|organization)$/i.test(local),'请引用核心员工或组织');
    const id=`${pkg}:${local}`;
    const old=types.find(obj=>obj.id===id);
    ensure(!old || (t.label===undefined||t.label===old.label) && (t.definition===undefined||t.definition===old.definition),'对象定义冲突：'+id);
    ensure(Array.isArray(t.properties??[])&&Array.isArray(t.synonyms??[]),'属性或同义词必须为数组');
    const props=(t.properties??[]).map(property);
    ensure(new Set(props.map(p=>p.name)).size===props.length,'重复属性');
    const primaryKey=old?.primaryKey??name(t.primaryKey);
    ensure(!t.primaryKey||t.primaryKey===primaryKey,'已定义的主键不能覆盖');
    const previous=old?.properties??[];
    for(const p of props) {
      const actual=previous.find(v=>v.name===p.name);
      ensure(!actual||JSON.stringify(p)===JSON.stringify(actual),`属性冲突：${id}.${p.name}`);
    }
    const properties=[...previous,...props.filter(p=>!previous.some(v=>v.name===p.name))];
    ensure(properties.length<=100&&properties.some(p=>p.name===primaryKey&&p.required),'需提供必填的主键属性，属性最多 100 个');
    const synonyms=[...new Set([...(old?.synonyms??[]),...(t.synonyms??[]).map(s=>text(s))])];
    ensure(synonyms.length<=32,'同义词超过 32 个');
    const next=old?{...old,properties,synonyms}:{id,packageKey:pkg,localName:local,label:text(t.label,24),primaryKey,properties,synonyms,definition:t.definition?text(t.definition,300):''};
    return old?types.map(x=>x===old?next:x):[...types,next];
  }
  function mergeLink(links,l,types,m) {
    const from=types.find(t=>t.id===l.from), to=types.find(t=>t.id===l.to);
    ensure(from&&to,'关系端点须使用存在的包限定名');
    ensure(allowsReference(m,from.packageKey,to.packageKey),'关系超出当前包的依赖范围，Core 不得反向引用域');
    ensure(cards.includes(l.cardinality),'关系基数无效');
    const item=link(name(l.localName),text(l.label,24),from.id,to.id,l.cardinality);
    const old=links.find(x=>x.id===item.id);
    ensure(!old||['from','to','cardinality','label'].every(k=>old[k]===item[k]),'关系标识冲突');
    return old?links:[...links,item];
  }
  const capabilityTypes=['文本','数字','日期','选择','布尔'];
  function capabilityParam(p){
    ensure(Array.isArray(p)&&p.length>=2&&p.length<=3,'参数须为 [名称, 类型, 显示名]，类型缺省为文本');
    const [pn,pt='文本',pl]=p;
    return [name(pn),capabilityTypes.includes(pt)?pt:'文本',text(pl??pn,24)];
  }
  function mergeCapability(all,c,pkg){
    const local=name(c.name);
    const id=`${c.packageKey??pkg}:${local}`;
    const old=all.find(x=>x.id===id);
    ensure(!old||old.label===c.label,'能力标识冲突：'+id);
    ensure(Array.isArray(c.params??[])&&Array.isArray(c.roles??[]),'参数或角色须为数组');
    ensure(!c.risk||['L1','L2'].includes(c.risk),'风险级仅 L1/L2');
    const params=(c.params??[]).map(capabilityParam);
    const guard=(c.guard??[]).map(g=>{ensure(Array.isArray(g)&&g.length>=1,'前置条件须为 [条件] 或 [条件, 结论]');return [text(g[0],64),g[1]??'通过'];});
    const roles=(c.roles??[]).map(r=>text(r,32));
    const base=old??{id,packageKey:c.packageKey??pkg,name:local,label:text(c.label,24),description:c.description?text(c.description,300):'',target:c.target?text(c.target,64):''};
    const next={...base,params,roles,adapter:(c.adapter??'').trim(),...(guard.length?{guard}:{}),...(c.risk?{risk:c.risk}:{})};
    return old?all.map(x=>x===old?next:x):[...all,next];
  }
  function merge(m,data) {
    ensure(data&&Array.isArray(data.objectTypes)&&Array.isArray(data.linkTypes??[]),'需要本体结构 JSON：objectTypes / linkTypes');
    ensure(data.objectTypes.length<=80&&(data.linkTypes??[]).length<=200,'单次导入超过样例上限');
    ensure((data.schemaVersion===undefined||data.schemaVersion===1)&&(data.format===undefined||data.format==='ontocore.model'),'文件格式或结构版本不支持');
    const typeNames=data.objectTypes.map(t=>(t.packageKey??data.packageKey)+':'+t.localName);
    const linkNames=(data.linkTypes??[]).map(l=>l.from.split(':')[0]+':'+l.localName);
    const fnNames=(data.functionTypes??[]).map(f=>(f.packageKey??data.packageKey)+':'+f.name);
    const acNames=(data.actionTypes??[]).map(a=>(a.packageKey??data.packageKey)+':'+a.name);
    ensure([typeNames,linkNames,fnNames,acNames].every(names=>new Set(names).size===names.length),'批内标识重复');
    const types=data.objectTypes.reduce((all,t)=>mergeType(all,t,data.packageKey,m.packages),m.types);
    const links=(data.linkTypes??[]).reduce((all,l)=>mergeLink(all,l,types,m),m.links);
    const functions=(data.functionTypes??[]).reduce((all,f)=>mergeCapability(all,f,data.packageKey),m.functions??[]);
    const actions=(data.actionTypes??[]).reduce((all,a)=>mergeCapability(all,a,data.packageKey),m.actions??[]);
    ensure(!links.some(l=>types.some(t=>t.id===l.id)),'对象与关系限定名冲突');
    ensure(types.length<=80&&links.length<=200,'超出原型上限：80 个类型、200 条关系');
    return {...m,types,links,functions,actions};
  }
  function gates(m) {
    const check=(key,label,pass,reason)=>({key,label,status:pass?'pass':'fail',reason:pass?'':reason});
    const has=id=>m.types.some(t=>t.id===id);
    const ready=m.types.every(t=>t.properties.some(p=>p.name===t.primaryKey&&p.required));
    const deferred=m.links.filter(l=>!l.kind).length;
    return [check('core_a','员工与组织',has('core:Employee')&&has('core:Organization'),'缺少主数据类型'),
      check('space_deps','跨包依赖与端点',m.links.every(l=>has(l.from)&&has(l.to)),'端点缺失'),
      check('meta_complete','主键与必填声明',ready,'请恢复必填主键'),
      check('relation_binding','处理人 → 组织',hasPath(m),'请恢复处理人、任职于的 N:1 绑定'),
      check('registry','故障单能力',has('itsm:Incident'),'缺少故障单'),
      {key:'deferred',label:'未承诺的关系',status:deferred?'warn':'pass',reason:deferred?`${deferred} 项仅定义，不对外提供遍历`:''},
      {key:'live',label:'真实接口联调',status:'na',reason:'仅离线演练，不代表生产门禁通过'}];
  }
  function blocked(results) {
    const required=['core_a','space_deps','meta_complete','relation_binding','registry'];
    return required.some(key=>!results.some(c=>c.key===key&&c.status==='pass')) ||
      results.some(c=>!['pass','warn'].includes(c.status)&&!(c.key==='live'&&c.status==='na'&&c.reason));
  }
  function structuredCandidates(pkg,raw){
    const qualify=id=>id.includes(':')?id:`${pkg}:${id}`;
    const fieldsByKind={对象:4,属性:4,关系:5};
    return raw.split(/\r?\n/).flatMap((line,i)=>{
      const parsed=line.trim().match(/^(对象|属性|关系)\s*[：:]\s*(.*)$/);
      if(!parsed) return [];
      const [,kind,description]=parsed, cells=description.split(/[|｜]/).map(v=>v.trim());
      ensure(cells.length===fieldsByKind[kind]&&cells.every(Boolean),`第 ${i+1} 行的${kind}格式不完整，请对照示例`);
      const [a,b,c,d,e]=cells;
      const base={packageKey:pkg,objectTypes:[],linkTypes:[]};
      if(kind==='对象') return [{label:`新对象 · ${a}`,quote:line,data:{...base,objectTypes:[{label:a,localName:b,primaryKey:c,properties:[key(c,d,true)]}]}}];
      if(kind==='属性') return [{label:`新增属性 · ${c}`,quote:line,data:{...base,objectTypes:[{localName:a,properties:[key(b,c,false,d)]}]}}];
      return [{label:`新关系 · ${c}`,quote:line,data:{...base,linkTypes:[{localName:b,label:c,from:qualify(a),to:qualify(d),cardinality:e}]}}];
    });
  }
  function suggest(pkg,raw) {
    const structured=structuredCandidates(pkg,raw);
    if(structured.length||!isReleaseMember(pkg)) return structured;
    const item=(match,label,objectTypes,linkTypes=[])=>({match,label,data:{packageKey:pkg,objectTypes,linkTypes}});
    const prop=(localName,name,label)=>item(label,'新增属性 · '+label,[{localName,properties:[key(name,label)]}]);
    const rules=pkg==='core'?[prop('Employee','office','办公地点'),prop('Organization','shortName','组织简称')]:[
      prop('Incident','location','故障地点'),prop('Incident','severity','严重程度'),
      item('事件单','同义词 · 事件单',[{localName:'Incident',synonyms:['事件单']}]),
      item('服务目录','新对象 · 服务目录',[{localName:'ServiceCatalog',label:'服务目录',primaryKey:'catalogId',properties:[key('catalogId','服务目录标识',true)]}]),
      item('服务目录由员工负责','新关系 · 负责人（复用核心员工）',[],[{localName:'managedBy',label:'负责人',from:'itsm:ServiceCatalog',to:'core:Employee',cardinality:'N:1'}])
    ];
    return rules.filter(r=>raw.includes(r.match)).map(r=>({...r,quote:raw.split(/[。！？\n]/).find(t=>t.includes(r.match))}));
  }
  function turtle(m,format) {
    const catalogKeys=new Set([...Object.keys(m.packages??baselinePackages),...m.types.map(t=>t.packageKey)]);
    const prefixes=['# OntoCore sample / read only',
      ...[...catalogKeys].map(k=>`@prefix ${k}: <${namespace(k)}> .`),
      '@prefix owl: <http://www.w3.org/2002/07/owl#> .','@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .',
      '@prefix sh: <http://www.w3.org/ns/shacl#> .'];
    const types=m.types.map(t=>format==='owl'?
      [t.id+' a owl:Class .',...t.properties.map(p=>t.id+'.'+p.name+' a owl:DatatypeProperty ; rdfs:domain '+t.id+' .')].join('\n'):
      '[] a sh:NodeShape ; sh:targetClass '+t.id+t.properties.filter(p=>p.required).map(p=>
        ' ; sh:property [ sh:path '+t.id+'.'+p.name+' ; sh:minCount 1 ]').join('')+' .');
    const edges=format==='owl'?m.links.map(l=>l.id+' a owl:ObjectProperty ; rdfs:domain '+l.from+' ; rdfs:range '+l.to+' .'):[];
    return [...prefixes,...types,...edges].join('\n');
  }
  return {diff,leave,bound,suggest,turtle,cards,dataTypes,packages,tickets,staff,departments,functions,actions,
    seed,resolve,rule,checkToken,intent,record,bundle,merge,gates,blocked,addDomain,referencesTo,allowsReference,isReleaseMember,releaseModel,sandboxModel,withRelease,rebaseSandboxHistory,namespace};
})();
if(typeof module==='object') module.exports=OntoModel;
