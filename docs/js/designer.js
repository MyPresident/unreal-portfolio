// The map designer: draw a floor plan, and the project's Python checks that it can be built and walked.
import {defaults,ends,local,contains,snap} from './map-math.js';
import {fitStairs,stairTop,stairBottom,setStairTop,snapStairHeight} from './map-stairs.js';
import {run,onState} from './engine.js';
const $=id=>document.getElementById('map-'+id),canvas=$('canvas'),ctx=canvas.getContext('2d');
const labels={select:'Select / move',wall:'Wall',building:'Building',stairs:'Stairs',platform:'Raised floor',floor:'Floor',cover:'Cover',door:'Door frame',spawn:'Player start',exit:'Exit'};
const colors={wall:'#b6c8d4',building:'#586e87',stairs:'#ca9a55',platform:'#438995',floor:'#354d60',cover:'#bb825c',door:'#a77bce',spawn:'#7be1ab',exit:'#ed9ea9'};
let plan,tool='select',selected=null,selection=new Set(),history=[],future=[],report=null,drag=null,pan=null,hint=null,revision=0,timer=null,active=false,pinch=null;
const view={w:300,h:300},fingers=new Map();
let camera={x:16,y:16,scale:18};
const clone=x=>JSON.parse(JSON.stringify(x));
const point=e=>[(e.offsetX-view.w/2)/camera.scale+camera.x,camera.y-(e.offsetY-view.h/2)/camera.scale];
const screen=p=>[(p[0]-camera.x)*camera.scale+view.w/2,view.h/2-(p[1]-camera.y)*camera.scale];
const current=()=>plan?.items.find(p=>p.id===selected);
const picked=()=>plan?.items.filter(p=>selection.has(p.id))??[];
// selected is the primary part shown in the panel; selection holds every Shift+clicked part.
function choose(id,add=false){if(!add)selection=new Set(id?[id]:[]);else if(selection.has(id))selection.delete(id);else if(id)selection.add(id);selected=id&&selection.has(id)?id:[...selection].at(-1)??null;}
function snapshot(){history.push(clone(plan));if(history.length>100)history.shift();future=[];}
function changed(){revision++;report=null;$('badge').textContent='Checking…';$('badge').className='';clearTimeout(timer);timer=setTimeout(()=>validate(false),350);draw();}
function setTool(value){tool=value;drag=null;hint=null;for(const b of document.querySelectorAll('[data-tool]'))b.classList.toggle('active',b.dataset.tool===value);$('toolName').textContent=labels[value];draw();}
for(const [value,label] of Object.entries(labels)){const b=document.createElement('button');b.textContent=label;b.dataset.tool=value;b.onclick=()=>setTool(value);$('tools').append(b);}
function newId(kind){let n=1;while(plan.items.some(p=>p.id===`${kind}_${n}`))n++;return `${kind}_${n}`;}
function snapping(p,e,skip=null){if(e.altKey)return p;const found=snap(p,$('joints').checked?plan.items.filter(i=>!skip?.has(i.id)):[],+$('grid').value,Math.max(.35,12/camera.scale),null,+$('level').value);hint=found.kind==='grid'?null:found.point;return found.point;}
function stairInfo(p){return `${p.z.toFixed(2)} m bottom → ${(p.z+p.height).toFixed(2)} m top · ${p.depth.toFixed(2)} m run · ${Math.ceil(p.height/.2)} steps`;}
function properties(){const p=selection.size>1?null:current();$('partActions').hidden=!selection.size;$('empty').textContent=selection.size>1?`${selection.size} parts selected. Drag any of them to move together · R rotates the group · Delete/Backspace erases · Shift+click adds or removes parts.`:'Select a part to move, resize or rotate it. Shift+click or drag a box to select several.';$('empty').hidden=!!p;$('properties').hidden=!p;$('stairProperties').hidden=p?.type!=='stairs';$('elevationLabel').textContent=p?.type==='stairs'?'Bottom elevation m':'Elevation m';if(!p)return;for(const k of ['id','x','y','z','rotation','width','depth','height'])$(k).value=p[k];
  if(p.type==='stairs'){
    $('stairTop').value=+(p.z+p.height).toFixed(5);$('stairInfo').textContent=stairInfo(p);
    $('stairLanding').replaceChildren(new Option('Choose upper landing…',''));
    for(const q of plan.items.filter(q=>['floor','platform'].includes(q.type)&&q.z>p.z+.05))$('stairLanding').append(new Option(`${q.id} · ${q.z} m`,q.id));
    const match=fitStairs(p,plan.items,{tolerance:.06});$('stairLanding').value=match&&Math.abs(match.part.height-p.height)<.01?match.landing.id:'';
  }
}
const raised=p=>['floor','platform'].includes(p.type);
function attachedStairs(p,skip=new Set()){return raised(p)&&$('stairSnap').checked?plan.items.filter(q=>q.type==='stairs'&&!skip.has(q.id)&&Math.abs(q.z+q.height-p.z)<.1&&fitStairs(q,[p],{tolerance:.3})):[];}
// Keep a connected flight on the same landing edge when its platform moves, turns, resizes or changes height.
function carryStairs(before,after,stairs){
  for(const q of stairs){
    const t=stairTop(q),r=before.rotation*Math.PI/180,dx=t[0]-before.x,dy=t[1]-before.y;
    let lx=dx*Math.cos(r)+dy*Math.sin(r),ly=-dx*Math.sin(r)+dy*Math.cos(r);
    if(Math.abs(Math.abs(ly)-before.depth/2)<=Math.abs(Math.abs(lx)-before.width/2))ly=Math.sign(ly)*after.depth/2;else lx=Math.sign(lx)*after.width/2;
    const top=local(after,lx,ly);q.rotation=((q.rotation+after.rotation-before.rotation)%360+360)%360;
    const a=q.rotation*Math.PI/180;q.x=top[0]+Math.sin(a)*q.depth/2;q.y=top[1]-Math.cos(a)*q.depth/2;
    const match=fitStairs(q,plan.items,{target:after.id,point:top,tolerance:.5,ground:plan.auto_floor?0:null});if(match)Object.assign(q,match.part);
  }
}
function followers(parts,skip){const seen=new Set(),result=[];for(const p of parts)for(const q of attachedStairs(p,skip))if(!seen.has(q.id)){seen.add(q.id);result.push({stair:clone(q),deck:clone(p)});}return result;}
function applyStairSnap(p,options={}){const match=fitStairs(p,plan.items,{ground:plan.auto_floor?0:null,...options});if(match){Object.assign(p,match.part);hint=match.point;$('stairHint').textContent=`Snapped to ${match.landing.id} · ${stairInfo(p)}`;}return match;}
function fillControls(){$('name').value=plan.name;$('mapWidth').value=plan.width;$('mapDepth').value=plan.depth;$('autoFloor').checked=plan.auto_floor;choose(null);properties();fit();changed();}
function fit(){if(!plan)return;camera.x=plan.width/2;camera.y=plan.depth/2;camera.scale=Math.min((view.w-24)/plan.width,(view.h-24)/plan.depth);draw();}
function resize(){const box=canvas.getBoundingClientRect(),dpr=Math.min(globalThis.devicePixelRatio||1,2);if(box.width===view.w&&box.height===view.h&&canvas.width)return;view.w=box.width;view.h=box.height;canvas.width=box.width*dpr;canvas.height=box.height*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);fit();}
function polygon(p,fill,stroke){const pts=[[-p.width/2,-p.depth/2],[p.width/2,-p.depth/2],[p.width/2,p.depth/2],[-p.width/2,p.depth/2]].map(q=>screen(local(p,...q)));ctx.beginPath();ctx.moveTo(...pts[0]);for(const q of pts.slice(1))ctx.lineTo(...q);ctx.closePath();ctx.fillStyle=fill;ctx.fill();ctx.strokeStyle=stroke;ctx.lineWidth=selection.has(p.id)?2.5:1;ctx.stroke();}
function paint(p,preview=false){const bad=report?.errors.some(e=>e.ids?.includes(p.id));
  if(['spawn','exit'].includes(p.type)){const [x,y]=screen([p.x,p.y]);ctx.beginPath();ctx.arc(x,y,Math.max(5,camera.scale*.45),0,Math.PI*2);ctx.fillStyle=bad?'#ff7474':colors[p.type];ctx.fill();if(selection.has(p.id)){ctx.strokeStyle='#fff';ctx.lineWidth=2;ctx.stroke();}ctx.fillStyle='#111';ctx.font='bold 11px system-ui';ctx.fillText(p.type==='spawn'?'S':'E',x-3,y+4);return;}
  const alpha=preview?'66':'bb';polygon(p,(bad?'#a43842':colors[p.type])+alpha,selection.has(p.id)?'#8eefff':bad?'#ff8585':colors[p.type]);
  if(p.type==='stairs'){const count=Math.max(2,Math.ceil(p.height/.2));ctx.strokeStyle='#f4c483';ctx.lineWidth=1;for(let i=1;i<count;i++){const y=-p.depth/2+p.depth*i/count,a=screen(local(p,-p.width/2,y)),b=screen(local(p,p.width/2,y));ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();}const a=screen(local(p,0,-p.depth*.3)),b=screen(local(p,0,p.depth*.3));ctx.strokeStyle='#fff2d4';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();const ang=Math.atan2(b[1]-a[1],b[0]-a[0]);ctx.beginPath();ctx.moveTo(b[0]-9*Math.cos(ang-.5),b[1]-9*Math.sin(ang-.5));ctx.lineTo(...b);ctx.lineTo(b[0]-9*Math.cos(ang+.5),b[1]-9*Math.sin(ang+.5));ctx.stroke();}
  if(p.type==='wall'){ctx.fillStyle='#bff5ff';for(const e of ends(p)){const q=screen(e);ctx.beginPath();ctx.arc(...q,3,0,7);ctx.fill();}}
  if(camera.scale>17||selection.has(p.id)){const [x,y]=screen([p.x,p.y]);ctx.font='13px system-ui';ctx.textAlign='center';ctx.fillStyle='#e9f4ff';ctx.fillText(p.id+(p.z?` ↑${p.z}m`:''),x,y-4);ctx.textAlign='start';}
}
function preview(){if(!drag||drag.kind!=='draw')return null;const a=drag.a,b=drag.b,size=defaults[tool],moved=Math.hypot(b[0]-a[0],b[1]-a[1])>.35;
  const p={id:'preview',type:tool,x:a[0],y:a[1],z:+$('level').value,width:size[0],depth:size[1],height:size[2],rotation:0};
  if(tool==='wall'&&moved){p.x=(a[0]+b[0])/2;p.y=(a[1]+b[1])/2;p.width=Math.hypot(b[0]-a[0],b[1]-a[1]);p.rotation=Math.atan2(b[1]-a[1],b[0]-a[0])*180/Math.PI;}
  else if(tool==='stairs'){
    if(moved){p.depth=Math.max(p.height*1.5,Math.hypot(b[0]-a[0],b[1]-a[1]));p.rotation=(Math.atan2(-(b[0]-a[0]),b[1]-a[1])*180/Math.PI+360)%360;const r=p.rotation*Math.PI/180;p.x=a[0]-Math.sin(r)*p.depth/2;p.y=a[1]+Math.cos(r)*p.depth/2;}
    $('stairHint').textContent=stairInfo(p);hint=null;
    if($('stairSnap').checked&&!drag.free)applyStairSnap(p,{point:drag.raw||b,tolerance:Math.max(.8,18/camera.scale),start:moved?a:null,autoRun:!moved});
  }
  else if(!['spawn','exit','wall'].includes(tool)&&moved){p.x=(a[0]+b[0])/2;p.y=(a[1]+b[1])/2;p.width=Math.max(.5,Math.abs(b[0]-a[0]));p.depth=Math.max(.5,Math.abs(b[1]-a[1]));}
  return p;
}
function draw(){ctx.fillStyle='#141414';ctx.fillRect(0,0,view.w,view.h);if(!plan)return;
  const low=screen([0,plan.depth]),high=screen([plan.width,0]);ctx.fillStyle=plan.auto_floor?'#262626':'#1b1b1b';ctx.fillRect(low[0],low[1],high[0]-low[0],high[1]-low[1]);
  const step=camera.scale>12?1:4;ctx.lineWidth=1;ctx.strokeStyle='#3a3a3a';ctx.beginPath();for(let x=0;x<=plan.width;x+=step){ctx.moveTo(...screen([x,0]));ctx.lineTo(...screen([x,plan.depth]));}for(let y=0;y<=plan.depth;y+=step){ctx.moveTo(...screen([0,y]));ctx.lineTo(...screen([plan.width,y]));}ctx.stroke();
  ctx.strokeStyle='#8a8a8a';ctx.strokeRect(low[0],low[1],high[0]-low[0],high[1]-low[1]);
  const rank=p=>['spawn','exit'].includes(p.type)?3:['floor','platform'].includes(p.type)?0:p.type==='building'?1:2;
  for(const p of [...plan.items].sort((a,b)=>a.z-b.z||rank(a)-rank(b)))paint(p);
  const p=preview();if(p)paint(p,true);const flight=p?.type==='stairs'?p:selection.size===1&&current()?.type==='stairs'?current():null;
  $('stairHint').hidden=tool!=='stairs'&&!flight;
  if(!drag)$('stairHint').textContent=flight?stairInfo(flight):'Click a raised floor edge, or drag from the bottom toward a landing. Alt: free placement.';
  if(flight){ctx.font='bold 12px system-ui';ctx.textAlign='center';ctx.fillStyle='#bfffe0';for(const [q,z,label] of [[stairBottom(flight),flight.z,'BOTTOM'],[stairTop(flight),flight.z+flight.height,'TOP']]){const xy=screen(q);ctx.fillText(`${label} ${z.toFixed(2)} m`,xy[0],xy[1]-10);}ctx.textAlign='start';}
  if(drag?.kind==='box'){const a=screen(drag.a),b=screen(drag.b);ctx.setLineDash([5,4]);ctx.strokeStyle='#8eefff';ctx.lineWidth=1;ctx.fillStyle='#8eefff18';ctx.fillRect(a[0],a[1],b[0]-a[0],b[1]-a[1]);ctx.strokeRect(a[0],a[1],b[0]-a[0],b[1]-a[1]);ctx.setLineDash([]);}
  if(hint){const q=screen(hint);ctx.strokeStyle='#76f2bd';ctx.lineWidth=2;ctx.beginPath();ctx.arc(...q,7,0,7);ctx.stroke();}
}
const call=async(name,data)=>(await run(name,data)).value;
function showReport(value){report=value;$('badge').textContent=value.valid?'Ready':'Needs fixes';$('badge').className=value.valid?'good':'bad';$('issues').replaceChildren();
  if(value.valid){const line=document.createElement('div');line.className='ok';line.textContent=`${value.parts} parts · route connected · 3D checks clear`;$('issues').append(line);}
  for(const e of [...value.errors,...value.warnings.map(text=>({text,warning:true}))]){const el=document.createElement('button');el.type='button';el.className='issue'+(e.warning?' warning':'');el.textContent=e.text;el.onclick=()=>{choose(e.ids?.[0]||null);if(e.pos){camera.x=e.pos[0];camera.y=e.pos[1];camera.scale=Math.max(18,camera.scale);}properties();draw();};$('issues').append(el);}draw();
}
async function validate(join){if(!plan)return;const requested=revision;try{const value=await call('validate',clone(plan));if(revision!==requested||drag)return;if(JSON.stringify(plan)!==JSON.stringify(value.plan)){if(join)snapshot();plan=value.plan;revision++;selection=new Set([...selection].filter(id=>plan.items.some(p=>p.id===id)));if(!current())selected=[...selection].at(-1)??null;properties();}if(join)$('status').textContent='Nearby wall ends are joined and the design is checked.';showReport(value);}catch(e){$('badge').textContent='Invalid';$('issues').textContent=e.message;}}
// Saved designs live in this browser only.
const KEY='arena-map-designs';
function stored(){try{return JSON.parse(localStorage.getItem(KEY))||{};}catch{return {};}}
function savedList(){$('saved').replaceChildren(new Option('Saved designs',''));for(const name of Object.keys(stored()).sort())$('saved').append(new Option(name,name));}
function save(){try{localStorage.setItem(KEY,JSON.stringify({...stored(),[plan.name]:plan}));$('status').textContent=`Saved “${plan.name}” in this browser.`;savedList();}catch{$('status').textContent='This browser does not allow saving here. Copy the design as text instead.';}}
canvas.addEventListener('contextmenu',e=>e.preventDefault());
// Two fingers move and zoom the map. With one finger, Select moves the map when it starts on empty space.
function startPinch(){const [a,b]=[...fingers.values()];if(drag?.kind==='move'&&drag.moved)undo();drag=null;pan=null;pinch={d:Math.hypot(a[0]-b[0],a[1]-b[1])||1,scale:camera.scale,at:point({offsetX:(a[0]+b[0])/2,offsetY:(a[1]+b[1])/2})};}
function movePinch(){const [a,b]=[...fingers.values()];camera.scale=Math.max(3,Math.min(100,pinch.scale*Math.hypot(a[0]-b[0],a[1]-b[1])/pinch.d));const p=point({offsetX:(a[0]+b[0])/2,offsetY:(a[1]+b[1])/2});camera.x+=pinch.at[0]-p[0];camera.y+=pinch.at[1]-p[1];draw();}
canvas.addEventListener('pointerdown',e=>{if(!plan)return;if(e.pointerType==='touch'){fingers.set(e.pointerId,[e.offsetX,e.offsetY]);if(fingers.size===2){canvas.setPointerCapture(e.pointerId);startPinch();return;}if(fingers.size>2)return;}if(['INPUT','SELECT'].includes(document.activeElement?.tagName))document.activeElement.blur();canvas.setPointerCapture(e.pointerId);const p=point(e);if(e.button===1||e.button===2){pan={at:[e.offsetX,e.offsetY],camera:{...camera}};return;}
  if(tool==='select'){const found=[...plan.items].reverse().find(i=>contains(i,p,.15));
    // Empty space drags a selection box; Shift adds the boxed parts to the current selection.
    if(!found){if(!e.shiftKey)choose(null);if(e.pointerType==='touch'){pan={at:[e.offsetX,e.offsetY],camera:{...camera}};properties();draw();return;}drag={kind:'box',a:p,b:p,base:new Set(selection)};properties();draw();return;}
    const keep=!e.shiftKey&&selection.has(found.id);
    if(e.shiftKey)choose(found.id,true);else if(keep)selected=found.id;else choose(found.id);
    if(selection.has(found.id))drag={kind:'move',at:p,moved:false,collapse:keep&&selection.size>1?found.id:null,originals:new Map(picked().map(i=>[i.id,clone(i)]))};
    properties();draw();return;}
  const a=snapping(p,e);drag={kind:'draw',a,b:a,raw:p,free:e.altKey};draw();});
canvas.addEventListener('pointermove',e=>{if(fingers.has(e.pointerId))fingers.set(e.pointerId,[e.offsetX,e.offsetY]);if(pinch){if(fingers.size===2)movePinch();return;}const p=point(e);$('coordinates').textContent=`${p[0].toFixed(2)}, ${p[1].toFixed(2)} m`;
  if(pan){camera.x=pan.camera.x-(e.offsetX-pan.at[0])/camera.scale;camera.y=pan.camera.y+(e.offsetY-pan.at[1])/camera.scale;draw();return;}
  if(drag?.kind==='box'){drag.b=p;draw();return;}
  if(drag?.kind==='move'){const lead=drag.originals.get(selected)||drag.originals.values().next().value;
    if(!drag.moved){if(Math.hypot(p[0]-drag.at[0],p[1]-drag.at[1])*camera.scale<3)return;snapshot();drag.moved=true;drag.followers=followers([...drag.originals.values()],new Set(drag.originals.keys()));}
    // Snap the clicked part, then move every selected part by the same offset.
    const q=snapping([lead.x+p[0]-drag.at[0],lead.y+p[1]-drag.at[1]],e,new Set(drag.originals.keys())),dx=q[0]-lead.x,dy=q[1]-lead.y;
    for(const [id,o] of drag.originals){const item=plan.items.find(i=>i.id===id);if(item)Object.assign(item,o,{x:o.x+dx,y:o.y+dy});}
    const item=current();if(drag.originals.size===1&&item?.type==='stairs'){$('stairHint').textContent=stairInfo(item);if($('stairSnap').checked&&!e.altKey)applyStairSnap(item,{tolerance:Math.max(.8,18/camera.scale)});}
    // Stairs connected to a moved platform come along; Alt leaves them behind.
    for(const f of drag.followers){const s=plan.items.find(i=>i.id===f.stair.id),deck=plan.items.find(i=>i.id===f.deck.id);if(!s||!deck)continue;Object.assign(s,f.stair);if(!e.altKey)carryStairs(f.deck,deck,[s]);}
    properties();draw();}
  if(drag?.kind==='draw'){drag.b=snapping(p,e);drag.raw=p;drag.free=e.altKey;if(tool==='wall'&&e.shiftKey){const r=Math.round(Math.atan2(drag.b[1]-drag.a[1],drag.b[0]-drag.a[0])/(Math.PI/4))*Math.PI/4,len=Math.hypot(drag.b[0]-drag.a[0],drag.b[1]-drag.a[1]);drag.b=[drag.a[0]+Math.cos(r)*len,drag.a[1]+Math.sin(r)*len];}draw();}});
canvas.addEventListener('pointerup',(e={})=>{fingers.delete(e.pointerId);if(pinch){if(!fingers.size)pinch=null;return;}if(pan){pan=null;return;}if(!drag)return;
  if(drag.kind==='box'){const a=drag.a,b=drag.b;if(Math.hypot(b[0]-a[0],b[1]-a[1])*camera.scale>4){selection=new Set(drag.base);for(const i of plan.items)if(i.x>=Math.min(a[0],b[0])&&i.x<=Math.max(a[0],b[0])&&i.y>=Math.min(a[1],b[1])&&i.y<=Math.max(a[1],b[1]))selection.add(i.id);selected=[...selection].at(-1)??null;}drag=null;properties();draw();return;}
  // A click on one part of a group, without dragging, selects just that part.
  if(drag.kind==='move'&&!drag.moved){if(drag.collapse)choose(drag.collapse);drag=null;properties();draw();return;}
  if(drag.kind==='draw'){const item=preview();snapshot();if(['spawn','exit'].includes(item.type)){plan.items=plan.items.filter(i=>i.type!==item.type);}item.id=newId(item.type);plan.items.push(item);choose(item.id);}drag=null;hint=null;properties();changed();});
canvas.addEventListener('pointercancel',e=>{fingers.delete(e.pointerId);if(!fingers.size)pinch=null;drag=null;pan=null;draw();});
// The wheel zooms once the map has been clicked, so it never catches someone scrolling past.
canvas.addEventListener('wheel',e=>{if(!active&&!e.ctrlKey)return;e.preventDefault();const a=point(e);camera.scale=Math.max(3,Math.min(100,camera.scale*Math.exp(-e.deltaY*.001)));const b=point(e);camera.x+=a[0]-b[0];camera.y+=a[1]-b[1];draw();},{passive:false});
// Names may use letters, digits, _ and -, and start with a letter. Numbers stay inside what the checker accepts.
const cleanName=(v,old)=>{const n=v.trim().replace(/[^A-Za-z0-9_-]+/g,'_').replace(/^[^A-Za-z]+/,'').slice(0,48);return n||old;};
const LIMITS={x:[-500,500],y:[-500,500],z:[-100,100],rotation:[-360,360],width:[.1,128],depth:[.1,128],height:[0,100],mapWidth:[8,128],mapDepth:[8,128]};
const cleanNumber=(key,v,old)=>{const n=parseFloat(v);return Number.isFinite(n)?Math.min(LIMITS[key][1],Math.max(LIMITS[key][0],n)):old;};
for(const key of ['id','x','y','z','rotation','width','depth','height'])$(key).addEventListener('change',()=>{const p=current();if(!p)return;snapshot();
  const before=clone(p),attached=key==='id'?[]:attachedStairs(p);
  let value=key==='id'?cleanName($(key).value,p.id):cleanNumber(key,$(key).value,p[key]);if(key==='id'&&plan.items.some(q=>q!==p&&q.id===value))value=p.id;p[key]=value;if(key==='id')choose(value);
  if(p.type==='stairs'&&['z','height'].includes(key)&&$('stairSnap').checked)Object.assign(p,setStairTop(p,snapStairHeight(p.z+p.height,plan.items)));
  carryStairs(before,p,attached);
  properties();changed();});
$('stairTop').addEventListener('change',()=>{const p=current();if(p?.type!=='stairs')return;snapshot();const top=+$('stairTop').value;Object.assign(p,setStairTop(p,$('stairSnap').checked?snapStairHeight(top,plan.items):top));properties();changed();});
function connectStair(target=null){const p=current();if(p?.type!=='stairs')return;const match=fitStairs(p,plan.items,{target,tolerance:target?Infinity:6,ground:plan.auto_floor?0:null});if(!match){$('stairInfo').textContent='No suitable landing nearby. Choose a raised floor above the stair bottom, at least as wide as the stairs.';return;}snapshot();Object.assign(p,match.part);properties();changed();}
$('fitStair').onclick=()=>connectStair();$('stairLanding').onchange=()=>{if($('stairLanding').value)connectStair($('stairLanding').value);};
for(const [id,key] of [['name','name'],['mapWidth','width'],['mapDepth','depth'],['autoFloor','auto_floor']])$(id).onchange=()=>{snapshot();plan[key]=id==='autoFloor'?$(id).checked:id==='name'?cleanName($(id).value,plan.name):cleanNumber(id,$(id).value,plan[key]);if(id!=='autoFloor')$(id).value=plan[key];changed();};
function erase(){if(!selection.size)return;snapshot();plan.items=plan.items.filter(p=>!selection.has(p.id));choose(null);properties();changed();}
function duplicate(){const parts=picked();if(!parts.length)return;snapshot();const copies=[];for(const p of parts){const q={...p,id:newId(p.type),x:p.x+1,y:p.y+1};plan.items.push(q);copies.push(q.id);}selection=new Set(copies);selected=copies.at(-1);properties();changed();}
// R turns one part in place, or a group 90 degrees around its centre. Connected stairs turn with their platform.
function rotate(){const parts=picked();if(!parts.length)return;snapshot();const xs=parts.map(p=>p.x),ys=parts.map(p=>p.y),cx=(Math.min(...xs)+Math.max(...xs))/2,cy=(Math.min(...ys)+Math.max(...ys))/2;
  const carried=followers(parts,selection),before=new Map(parts.map(p=>[p.id,clone(p)]));
  for(const p of parts){const x=p.x-cx,y=p.y-cy;p.x=cx-y;p.y=cy+x;p.rotation=(p.rotation+90)%360;}
  for(const f of carried){const s=plan.items.find(i=>i.id===f.stair.id),deck=plan.items.find(i=>i.id===f.deck.id);if(s&&deck)carryStairs(before.get(deck.id),deck,[s]);}
  properties();changed();}
function undo(){if(!history.length)return;future.push(clone(plan));plan=history.pop();choose(null);properties();fields();changed();}
function fields(){$('name').value=plan.name;$('mapWidth').value=plan.width;$('mapDepth').value=plan.depth;$('autoFloor').checked=plan.auto_floor;}
function redo(){if(!future.length)return;history.push(clone(plan));plan=future.pop();choose(null);properties();fields();changed();}
$('undo').onclick=undo;$('redo').onclick=redo;$('delete').onclick=erase;$('duplicate').onclick=duplicate;$('fit').onclick=fit;$('validate').onclick=()=>validate(true);$('save').onclick=save;
$('new').onclick=()=>{snapshot();plan={version:1,name:'MyDesign',width:32,depth:32,auto_floor:true,items:[]};fillControls();};
$('example').onclick=async()=>{snapshot();plan=await call('example');fillControls();};
$('load').onclick=()=>{const found=stored()[$('saved').value];if(!found)return;snapshot();plan=found;fillControls();};
$('copy').onclick=async()=>{const text=JSON.stringify(plan,null,1);$('json').value=text;try{await navigator.clipboard.writeText(text);$('status').textContent='Copied.';}catch{$('json').select();$('status').textContent='Select the text and copy it.';}};
$('paste').onclick=async()=>{try{const text=$('json').value;if(text.length>524288)throw new Error('the design must be smaller than 512 KB');const r=await call('validate',JSON.parse(text));snapshot();plan=r.plan;fillControls();$('status').textContent='Design loaded.';}catch(e){$('status').textContent='Could not load that design: '+e.message;}};
document.addEventListener('focusin',e=>{active=!!$('designer').contains(e.target);});
document.addEventListener('pointerdown',e=>{active=!!$('designer').contains(e.target);});
document.addEventListener('keydown',e=>{if(!active)return;if(['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName))return;if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();erase();}if(e.key.toLowerCase()==='r'&&!e.ctrlKey&&!e.metaKey)rotate();if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='a'){e.preventDefault();selection=new Set(plan.items.map(p=>p.id));selected=plan.items.at(-1)?.id??null;properties();draw();}if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();e.shiftKey?redo():undo();}if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();save();}if(e.key.toLowerCase()==='f')fit();if(e.key==='Escape'){drag=null;choose(null);setTool('select');properties();}});
onState(s=>{if(s.text)$('issues').textContent=s.text;});
new ResizeObserver(resize).observe(canvas);
// The example ships with its check result, so Python is not downloaded until something changes.
export async function start(saved){
  const first=await(await fetch(new URL('../samples/design.json',import.meta.url))).json();
  plan=saved||first.plan;resize();$('name').value=plan.name;$('mapWidth').value=plan.width;$('mapDepth').value=plan.depth;$('autoFloor').checked=plan.auto_floor;
  setTool('select');properties();savedList();if(saved)changed();else showReport(first);fit();
}
export const state=()=>plan;
