/* Geometry is stored separately from semantic changes. Coordinates are SVG user units. */
function useGraph(model, selected, select, startLink, readOnly) {
  const {ref,computed,watch}=Vue;
  const scope=ref('itsm'), focus=ref(false), showInspector=ref(true);
  const stage=ref(null), source=ref(null), positions=ref({});
  const center=ref({x:0,y:0}), zoom=ref(1);
  const linking=computed(()=>source.value!==null);
  const nodes=computed(()=>{
    const types=model.value.types;
    if(!scope.value) return types;
    const refs=model.value.links.filter(l=>l.from.startsWith(scope.value+':')).map(l=>l.to);
    if(refs.includes('core:Employee')&&model.value.links.some(l=>l.id==='core:worksIn')) refs.push('core:Organization');
    return types.filter(t=>t.packageKey===scope.value||refs.includes(t.id));
  });
  const anchors={
    'itsm:Incident':[100,210], 'core:Employee':[375,130], 'core:Organization':[650,130],
    'itsm:ServiceRequest':[100,390], 'itsm:Problem':[375,390], 'itsm:ChangeRequest':[650,390],
    'itsm:ConfigurationItem':[100,570], 'itsm:KnowledgeArticle':[375,570], 'itsm:SupportGroup':[650,570]
  };
  function point(t,i) {
    const [x,y]=anchors[t.id]??[100+(i%4)*265,750+Math.floor(i/4)*210];
    return positions.value[t.id]??{x,y};
  }
  const dots=computed(()=>nodes.value.map((t,i)=>({...t,...point(t,i)})));
  const filterEdges=computed(()=>{
    const ids=new Set(nodes.value.map(t=>t.id));
    return model.value.links.filter(l=>ids.has(l.from)&&ids.has(l.to)&&(!scope.value||l.from.startsWith(scope.value+':')||l.id==='core:worksIn'));
  });
  const related=l=>[l.id,l.from,l.to].includes(selected.value);
  const bright=id=>id===selected.value||filterEdges.value.some(l=>related(l)&&[l.from,l.to].includes(id));
  function geometry(l) {
    const a=dots.value.find(t=>t.id===l.from), b=dots.value.find(t=>t.id===l.to);
    const peers=filterEdges.value.filter(e=>(e.from===a.id&&e.to===b.id)||(e.from===b.id&&e.to===a.id));
    const i=peers.indexOf(l), height=104+i*68;
    if(a===b) return {...l,x:a.x,y:a.y-height-4,
      d:`M${a.x-36} ${a.y-36} C${a.x-105} ${a.y-height-28} ${a.x+105} ${a.y-height-28} ${a.x+37} ${a.y-37}`};
    const dx=b.x-a.x,dy=b.y-a.y,length=Math.hypot(dx,dy)||1;
    const bend=(i-(peers.length-1)/2)*138*(a.id<b.id?1:-1);
    const cx=(a.x+b.x)/2-dy/length*bend,cy=(a.y+b.y)/2+dx/length*bend;
    const end=(p,r)=>{
      const angle=Math.atan2(cy-p.y,cx-p.x);
      return `${p.x+r*Math.cos(angle)} ${p.y+r*Math.sin(angle)}`;
    };
    return {...l,x:(a.x+b.x+2*cx)/4,y:(a.y+b.y+2*cy)/4,d:`M${end(a,51)} Q${cx} ${cy} ${end(b,56)}`};
  }
  const edges=computed(()=>filterEdges.value.filter(l=>!focus.value||related(l)).map(geometry));
  const bounds=computed(()=>{
    const xs=dots.value.map(p=>p.x),ys=dots.value.map(p=>p.y);
    if(!xs.length) return {x:0,y:0,w:600,h:480};
    const x=Math.min(...xs)-95, y=Math.min(...ys,...edges.value.filter(e=>e.from===e.to).map(e=>e.y+50))-100;
    return {x,y,w:Math.max(...xs)+95-x,h:Math.max(...ys)+105-y};
  });
  const viewBox=computed(()=>{
    const {x,y,w,h}=frame.value??bounds.value;
    return [x+w/2-w/zoom.value/2+center.value.x,y+h/2-h/zoom.value/2+center.value.y,w/zoom.value,h/zoom.value].join(' ');
  });
  const frame=ref(null);
  function fit(){frame.value=bounds.value;zoom.value=1;center.value={x:0,y:0};}
  function scale(factor){zoom.value=Math.max(.4,Math.min(5,zoom.value*factor));}
  function setScope(value) {
    scope.value=value;
    source.value=null;
    const visible=nodes.value.some(t=>t.id===selected.value)||filterEdges.value.some(l=>l.id===selected.value);
    select(visible?selected.value:(nodes.value[0]?.id??''),value);
    fit();
  }
  watch(model,()=>{
    if(scope.value&&!Object.hasOwn(model.value.packages,scope.value)) scope.value='';
    if(!drag) fit();
  });
  const isReference=id=>!!scope.value&&id.split(':')[0]!==scope.value;
  function choose(id) {
    if(readOnly.value||!linking.value) return select(id,scope.value);
    if(!source.value) {
      if(isReference(id)) return;
      source.value=id;
    } else {
      startLink(source.value,id);
      source.value=null;
    }
  }
  let drag=null;
  function down(e,id='') {
    if(e.button!==0 || !e.isPrimary) return;
    const node=dots.value.find(p=>p.id===id);
    if(!frame.value) frame.value=bounds.value;
    drag={id,node,pointer:e.pointerId,x:e.clientX,y:e.clientY,origin:center.value,unit:stage.value.getScreenCTM().a};
    stage.value.setPointerCapture(e.pointerId);
  }
  function move(e) {
    if(!drag||drag.pointer!==e.pointerId) return;
    const {id,node,origin,unit}=drag, dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if(!drag.moved&&Math.hypot(dx,dy)<4) return;
    drag={...drag,moved:true};
    if(!id) center.value={x:origin.x-dx/unit,y:origin.y-dy/unit};
    else if(!linking.value&&!readOnly.value&&!isReference(id)) positions.value={...positions.value,[id]:{x:node.x+dx/unit,y:node.y+dy/unit}};
  }
  function up(e){
    if(drag?.pointer!==e.pointerId) return;
    if(!drag.moved&&drag.id) choose(drag.id);
    drag=null;
  }
  function stop(){drag=null;}
  return {stop,scope,focus,showInspector,stage,source,linking,dots,edges,bright,related,viewBox,zoom,fit,scale,setScope,choose,down,move,up};
}
