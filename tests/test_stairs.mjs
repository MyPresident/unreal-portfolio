import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
// Ask the Python checker directly.
const python=(call,input='null')=>JSON.parse(execFileSync(process.env.PYTHON||'python3',['-B','-c',`import json,sys;sys.path.insert(0,'designer');import design;a=json.load(sys.stdin);print(json.dumps(${call}))`],{input,cwd:fileURLToPath(new URL('..',import.meta.url)),encoding:'utf8'}));
const validate=plan=>python('design.validate(a)',JSON.stringify(plan));
import {local} from '../docs/js/map-math.js';
import {fitStairs,stairTop,stairBottom,setStairTop,snapStairHeight} from '../docs/js/map-stairs.js';

const part=(id,type,x,y,z=0,width=8,depth=6,height=.25,rotation=0)=>({id,type,x,y,z,width,depth,height,rotation});
const landing=part('deck','platform',16,20,4);
const stair=part('flight','stairs',16,14,0,3,6,3);
const near=(a,b)=>assert.ok(Math.abs(a-b)<.0001,`${a} != ${b}`);
let checks=0;
function check(name,run){run();checks++;console.log('STAIR_PASS '+name);}
check('top height, full-width edge and safe run snap together',()=>{
  const fit=fitStairs(stair,[landing],{point:[16,16.8]});
  near(fit.part.height,4);near(stairTop(fit.part)[1],17);assert.ok(fit.part.depth>=6);near(fit.part.rotation,0);
});
check('tall landing grows the run away from its edge',()=>{
  const fit=fitStairs(stair,[{...landing,z:7}],{point:[16,17]});
  near(fit.part.depth,14);near(stairTop(fit.part)[1],17);near(fit.part.height,7);
});
check('all four sides of rotated platforms point uphill into the landing',()=>{
  for(const rotation of [0,30,90,217])for(const [x,y] of [[0,-3],[0,3],[-4,0],[4,0]]){
    const deck={...landing,rotation},point=local(deck,x,y),fit=fitStairs(stair,[deck],{point});
    assert.ok(fit);const top=stairTop(fit.part);near(top[0],point[0]);near(top[1],point[1]);
    const bottom=stairBottom(fit.part);
    assert.ok((deck.x-top[0])*(top[0]-bottom[0])+(deck.y-top[1])*(top[1]-bottom[1])>0);
  }
});
check('too narrow, lower and solid building targets are ignored',()=>{
  assert.equal(fitStairs(stair,[{...landing,width:1,depth:1}],{point:[16,17],tolerance:10}),null);
  assert.equal(fitStairs(stair,[{...landing,z:0}],{point:[16,17]}),null);
  assert.equal(fitStairs(stair,[{...landing,type:'building'}],{point:[16,17]}),null);
});
check('drawing from a lower raised floor adopts its surface height',()=>{
  const lower=part('lower','floor',16,9,2,8,6),fit=fitStairs(stair,[landing,lower],{point:[16,17],start:[16,11]});
  near(fit.part.z,2);near(fit.part.height,2);near(fit.part.depth,6);
});
check('snap range and landing choice are deterministic',()=>{
  assert.equal(fitStairs(stair,[landing],{point:[16,15]}),null);
  const other={...landing,id:'higher',z:6};
  near(fitStairs(stair,[landing,other],{target:'higher'}).part.height,6);
});
check('height edits preserve the foot and snap to floor elevations',()=>{
  const before=stairBottom(stair),p=setStairTop(stair,7);
  near(stairBottom(p)[0],before[0]);near(stairBottom(p)[1],before[1]);near(p.depth,14);
  near(snapStairHeight(3.8,[landing]),4);near(snapStairHeight(3.4,[landing]),3.4);
});
check('existing floating flight fits the ground and retains its upper edge',()=>{
  const deck={...landing,z:1},floating={...stair,z:.5,height:.5,depth:1,y:16.5};
  const fit=fitStairs(floating,[deck],{ground:0});
  near(fit.part.z,0);near(fit.part.height,1);near(fit.part.depth,2);near(stairTop(fit.part)[1],17);
});
check('ground snapping preserves a lower raised landing as the stair base',()=>{
  const upper={...landing,z:2},lower=part('lower','platform',16,11,1,8,6);
  const flight={...stair,z:1,height:1,y:15.5,depth:3};
  const fit=fitStairs(flight,[upper,lower],{ground:0});
  near(fit.part.z,1);near(fit.part.height,1);near(stairTop(fit.part)[1],17);
});

// Verify generated geometry against the independent Python overlap/navigation checker.
for(const [label,deck,start] of [
  ['ground to 4m landing',landing,[16,7]],
  ['sideways landing',{...landing,rotation:90},[4,20]],
]){
  const point=local(deck,0,-deck.depth/2),fit=fitStairs(stair,[deck],{point,start});
  const plan={version:1,name:'StairSnapCheck',width:40,depth:40,auto_floor:true,items:[deck,fit.part,part('start','spawn',3,3,0,1,1,0),part('exit','exit',35,35,0,1,1,0)]};
  const report=validate(plan);assert.equal(report.valid,true,JSON.stringify(report.errors));checks++;console.log('STAIR_PASS live 3D checker: '+label);
}
const blocked=python('design.example()');
const blockedDeck=blocked.items.find(p=>p.type==='platform');blockedDeck.z=5;
const blockedFlight=blocked.items.find(p=>p.type==='stairs');Object.assign(blockedFlight,fitStairs(blockedFlight,[blockedDeck]).part);
const blockedReport=validate(blocked);
assert.equal(blockedReport.valid,false);assert.ok(blockedReport.navigation.unreachable_platforms.includes(blockedDeck.id));
checks++;console.log('STAIR_PASS extended flight with blocked building approach remains invalid');
console.log(`${checks} stair geometry and live validation checks passed.`);
