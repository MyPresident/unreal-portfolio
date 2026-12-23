export const defaults={wall:[4,.3,4],building:[8,8,12],stairs:[3,6,3],platform:[8,6,.25],floor:[8,8,.25],cover:[2,1,1.2],door:[2.4,.3,3],spawn:[1,1,0],exit:[1,1,0]};
export function ends(p){const r=p.rotation*Math.PI/180,x=Math.cos(r)*p.width/2,y=Math.sin(r)*p.width/2;return [[p.x-x,p.y-y],[p.x+x,p.y+y]];}
export function local(p,x,y){const r=p.rotation*Math.PI/180;return [p.x+x*Math.cos(r)-y*Math.sin(r),p.y+x*Math.sin(r)+y*Math.cos(r)];}
export function contains(p,point,pad=0){const r=p.rotation*Math.PI/180,x=point[0]-p.x,y=point[1]-p.y;return Math.abs(x*Math.cos(r)+y*Math.sin(r))<=p.width/2+pad&&Math.abs(-x*Math.sin(r)+y*Math.cos(r))<=p.depth/2+pad;}
export function snap(point,parts,grid=.5,tolerance=.5,exclude=null,z=0){
  const candidates=[];
  for(const p of parts){if(p.id===exclude||Math.abs(p.z-z)>.1)continue;
    if(p.type==='wall')for(const e of ends(p))candidates.push({point:e,kind:'joint'});
    if(['floor','platform','building'].includes(p.type))for(const x of [-p.width/2,0,p.width/2])for(const y of [-p.depth/2,0,p.depth/2])if(x!==0||y!==0)candidates.push({point:local(p,x,y),kind:'edge'});
  }
  let best=null;
  for(const c of candidates){const distance=Math.hypot(c.point[0]-point[0],c.point[1]-point[1]);if(distance<=tolerance&&(!best||distance<best.distance))best={...c,distance};}
  if(best)return best;
  for(const p of parts){if(p.type!=='wall'||p.id===exclude||Math.abs(p.z-z)>.1)continue;const [a,b]=ends(p),dx=b[0]-a[0],dy=b[1]-a[1];
    const t=Math.max(0,Math.min(1,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/(dx*dx+dy*dy)));
    const q=[a[0]+t*dx,a[1]+t*dy],distance=Math.hypot(q[0]-point[0],q[1]-point[1]);
    if(distance<=tolerance&&(!best||distance<best.distance))best={point:q,kind:'wall',distance};
  }
  return best||{point:point.map(v=>Math.round(v/grid)*grid),kind:'grid',distance:0};
}
