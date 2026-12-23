import {local,contains} from './map-math.js';

const floor=p=>['floor','platform'].includes(p.type);
const rounded=n=>Math.round(n*1e5)/1e5;
export const stairTop=p=>local(p,0,p.depth/2);
export const stairBottom=p=>local(p,0,-p.depth/2);

// Match a whole stair width to an edge, rather than snapping its centre into a slab.
export function fitStairs(stair,parts,{point=stairTop(stair),tolerance=.8,start=null,autoRun=false,target=null,ground=null}={}){
  let best=null;
  for(const landing of parts){
    if(!floor(landing)||landing.id===stair.id||(target&&landing.id!==target))continue;
    if(landing.z<=Math.min(stair.z,ground??stair.z)+.05)continue;
    const width=Math.max(1.5,stair.width);
    const angle=landing.rotation*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle);
    const dx=point[0]-landing.x,dy=point[1]-landing.y,px=dx*c+dy*s,py=-dx*s+dy*c;
    for(const edge of [0,1,2,3]){
      const horizontal=edge<2,side=edge%2===0?-1:1;
      const length=horizontal?landing.width:landing.depth;
      if(length<width-.00001)continue;
      const along=Math.max(-length/2+width/2,Math.min(length/2-width/2,horizontal?px:py));
      const top=local(landing,horizontal?along:side*landing.width/2,horizontal?side*landing.depth/2:along);
      const inward=horizontal?[side*s,-side*c]:[-side*c,-side*s];
      const distance=Math.hypot(top[0]-point[0],top[1]-point[1]);
      if(distance>tolerance||best&&distance>=best.distance)continue;
      // Keep a requested longer run. Short flights grow away from the landing.
      let base=stair.z,run=stair.depth,rise=landing.z-base;
      for(let pass=0;pass<4;pass++){
        if(start||ground!==null){
          const foot=start||[top[0]-inward[0]*(run+.25),top[1]-inward[1]*(run+.25)];
          const supports=parts.filter(p=>floor(p)&&p.id!==landing.id&&p.z<landing.z-.05&&contains(p,foot)).map(p=>p.z);
          if(ground!==null&&ground<landing.z-.05)supports.push(ground);
          if(supports.length)base=Math.max(...supports);
        }
        rise=landing.z-base;
        run=start?(top[0]-start[0])*inward[0]+(top[1]-start[1])*inward[1]:autoRun?rise*2:stair.depth;
        if(run<rise*1.5)run=rise*2;
        run=Math.max(.5,run);
      }
      if(rise<.05)continue;
      const part={...stair,x:top[0]-inward[0]*run/2,y:top[1]-inward[1]*run/2,z:base,
        width,depth:run,height:rise,rotation:(Math.atan2(-inward[0],inward[1])*180/Math.PI+360)%360};
      for(const k of ['x','y','z','width','depth','height','rotation'])part[k]=rounded(part[k]);
      best={part,landing,point:top,distance};
    }
  }
  return best;
}

// Numeric height edits keep the foot of the flight fixed and avoid steep risers.
export function setStairTop(stair,top){
  const part={...stair},bottom=stairBottom(stair);
  part.height=rounded(Math.max(.05,top-stair.z));
  if(part.depth<part.height*1.5)part.depth=rounded(part.height*2);
  const r=part.rotation*Math.PI/180;
  part.x=rounded(bottom[0]-Math.sin(r)*part.depth/2);
  part.y=rounded(bottom[1]+Math.cos(r)*part.depth/2);
  return part;
}

export function snapStairHeight(top,parts){
  const nearby=parts.filter(floor).map(p=>p.z).filter(z=>Math.abs(z-top)<=.3).sort((a,b)=>Math.abs(a-top)-Math.abs(b-top));
  return nearby[0]??top;
}
