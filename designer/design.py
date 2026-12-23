"""Authored 2D plans, wall joints, and physical-volume checks. No Unreal dependency."""
import copy
import hashlib
import json
import math
import re
import sys
from collections import defaultdict,deque
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from arenagen.user_edits import clean_walls

VERSION=1
KINDS={'wall','building','stairs','platform','floor','cover','door','spawn','exit'}
SAFE=re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,47}$')
DEFAULTS={'wall':[4,.3,4],'building':[8,8,12],'stairs':[3,6,3],'platform':[8,6,.25],
          'floor':[8,8,.25],'cover':[2,1,1.2],'door':[2.4,.3,3],'spawn':[1,1,0],'exit':[1,1,0]}


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def example():
    def item(name,kind,x,y,w=None,d=None,h=None,z=0,rot=0):
        size=DEFAULTS[kind]
        return dict(id=name,type=kind,x=x,y=y,z=z,width=w or size[0],depth=d or size[1],height=size[2] if h is None else h,rotation=rot)
    return {'version':VERSION,'name':'Courtyard','width':32,'depth':32,'auto_floor':True,'items':[
        item('start','spawn',5,5),item('finish','exit',28,28),
        item('service_building','building',24,7,8,6,12),item('cover_1','cover',10,10),
        item('wall_1','wall',8,18,8),item('wall_2','wall',12,22,8,rot=90),
        item('balcony','platform',22,23,8,6,z=3),item('stairs_1','stairs',22,17)]}


def normalize(raw):
    if not isinstance(raw,dict):raise ValueError('A design must be a JSON object')
    name=raw.get('name','Untitled')
    if not isinstance(name,str) or not SAFE.fullmatch(name):raise ValueError('Name: start with a letter; use up to 48 letters, numbers, _ or -')
    def number(value,label,lo,hi):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo<=value<=hi:
            raise ValueError(f'{label} must be a finite number from {lo} to {hi}')
        return round(float(value),5)
    p={'version':VERSION,'name':name,'width':number(raw.get('width',32),'Map width',8,128),
       'depth':number(raw.get('depth',32),'Map depth',8,128),'auto_floor':raw.get('auto_floor',True),'items':[]}
    if type(p['auto_floor']) is not bool:raise ValueError('auto_floor must be true or false')
    items=raw.get('items',[])
    if not isinstance(items,list) or len(items)>400:raise ValueError('Use at most 400 parts')
    ids=set()
    for n,item in enumerate(items):
        if not isinstance(item,dict) or item.get('type') not in KINDS:raise ValueError(f'Part {n+1}: unknown part type')
        key=item.get('id',f'part_{n+1}')
        if not isinstance(key,str) or not SAFE.fullmatch(key) or key in ids:raise ValueError('Every part needs a unique simple ID')
        ids.add(key);kind=item['type'];defaults=DEFAULTS[kind]
        out={'id':key,'type':kind}
        for field,default,lo,hi in [('x',0,-128,256),('y',0,-128,256),('z',0,-8,48),
                ('width',defaults[0],.1,128),('depth',defaults[1],.1,128),
                ('height',defaults[2],0 if kind in ('spawn','exit') else .05,48),('rotation',0,-3600,3600)]:
            out[field]=number(item.get(field,default),f'{key} {field}',lo,hi)
        out['rotation']%=360
        p['items'].append(out)
    # Use the same proven corner/collinear cleanup as the existing ArenaGen editor.
    walls=[{'module':'wall','pos':[i['x'],i['y'],i['z']],'size':[i['width'],i['depth'],i['height']],
            'rot':i['rotation'],'design_id':i['id']} for i in p['items'] if i['type']=='wall']
    cleaned,report=clean_walls(walls,[])
    p['items']=[i for i in p['items'] if i['type']!='wall']
    for n,w in enumerate(cleaned):
        key=w.get('design_id',f'wall_join_{n}')
        p['items'].append(dict(id=key,type='wall',x=w['pos'][0],y=w['pos'][1],z=w['pos'][2],
            width=w['size'][0],depth=w['size'][1],height=w['size'][2],rotation=w['rot']))
    return p,report


def rect(item):
    a=math.radians(item['rotation']);c,s=math.cos(a),math.sin(a)
    return [(item['x']+x*c-y*s,item['y']+x*s+y*c) for x,y in
            ((-item['width']/2,-item['depth']/2),(item['width']/2,-item['depth']/2),
             (item['width']/2,item['depth']/2),(-item['width']/2,item['depth']/2))]


def inside(point,item,padding=0):
    a=math.radians(item['rotation']);dx,dy=point[0]-item['x'],point[1]-item['y']
    return abs(dx*math.cos(a)+dy*math.sin(a))<item['width']/2+padding-1e-5 and abs(-dx*math.sin(a)+dy*math.cos(a))<item['depth']/2+padding-1e-5


def overlap(a,b,tolerance=.025):
    if min(a['top'],b['top'])-max(a['bottom'],b['bottom'])<=tolerance:return False
    aa,bb=rect(a),rect(b)
    for poly in (aa,bb):
        for i in (0,1):
            p,q=poly[i],poly[i+1];axis=(-(q[1]-p[1]),q[0]-p[0]);length=math.hypot(*axis)
            axis=(axis[0]/length,axis[1]/length)
            pa=[x*axis[0]+y*axis[1] for x,y in aa];pb=[x*axis[0]+y*axis[1] for x,y in bb]
            if min(max(pa),max(pb))-max(min(pa),min(pb))<=tolerance:return False
    return True


def volumes(item):
    kind=item['type'];base=dict(item,bottom=item['z'],top=item['z']+item['height'])
    if kind in ('spawn','exit'):return []
    if kind in ('floor','platform'):
        return [dict(base,bottom=item['z']-item['height'],top=item['z'])]
    if kind=='stairs':
        count=max(1,math.ceil(item['height']/.2));result=[];r=math.radians(item['rotation'])
        for n in range(count):
            along=-item['depth']/2+item['depth']*(n+.5)/count
            result.append(dict(base,x=item['x']-math.sin(r)*along,y=item['y']+math.cos(r)*along,
                depth=item['depth']/count,top=item['z']+item['height']*(n+1)/count))
        return result
    if kind=='door':
        jamb=.18;r=math.radians(item['rotation']);result=[]
        for side in (-1,1):
            x=side*(item['width']/2-jamb/2)
            result.append(dict(base,x=item['x']+math.cos(r)*x,y=item['y']+math.sin(r)*x,width=jamb))
        result.append(dict(base,bottom=item['z']+item['height']-.25))
        return result
    return [base]


def _wall_joint(a,b):
    if a['type']!='wall' or b['type']!='wall' or abs(a['z']-b['z'])>.025:return False
    # Cleaned perpendicular/angled centre-line crossings are intentional joints.
    ar,br=math.radians(a['rotation']),math.radians(b['rotation'])
    u=(math.cos(ar),math.sin(ar));v=(math.cos(br),math.sin(br));cross=u[0]*v[1]-u[1]*v[0]
    if abs(cross)<.02:return False
    dx,dy=b['x']-a['x'],b['y']-a['y']
    t=(dx*v[1]-dy*v[0])/cross;s=(dx*u[1]-dy*u[0])/cross
    return abs(t)<=a['width']/2+.04 and abs(s)<=b['width']/2+.04


def navigation(plan,solids):
    """Layered walking graph; quarter-metre samples retain short stair treads."""
    cell=.25;radius=.5;nx=math.ceil(plan['width']/cell);ny=math.ceil(plan['depth']/cell)
    bins=defaultdict(list);surfaces=defaultdict(list)
    def keys(item,pad=0):
        corners=rect(item);xs=[p[0] for p in corners];ys=[p[1] for p in corners]
        for x in range(max(0,int((min(xs)-pad)/cell)),min(nx,math.ceil((max(xs)+pad)/cell))):
            for y in range(max(0,int((min(ys)-pad)/cell)),min(ny,math.ceil((max(ys)+pad)/cell))):yield x,y
    for item in solids:
        for key in keys(item,radius):bins[key].append(item)
        if item['type'] in ('stairs','floor','platform'):
            for key in keys(item):surfaces[key].append(item)
    nodes={}
    for x in range(nx):
        for y in range(ny):
            point=((x+.5)*cell,(y+.5)*cell);heights={0.} if plan['auto_floor'] else set()
            for s in surfaces[(x,y)]:
                # Adjacent tread/slab boundaries still support feet; strict OBB interiors leave holes.
                if inside(point,s,.00002):heights.add(round(s['top'],4))
            allowed=[]
            for z in sorted(heights):
                if point[0]<radius or point[1]<radius or point[0]>plan['width']-radius or point[1]>plan['depth']-radius:continue
                blocked=False
                for s in bins[(x,y)]:
                    if s['top']<=z+.025 or s['bottom']>=z+2.1:continue
                    if s['type'] in ('stairs','floor','platform') and s['top']<=z+.45:continue
                    if inside(point,s,radius):blocked=True;break
                if not blocked:allowed.append(z)
            if allowed:nodes[(x,y)]=allowed
    def nearest(item):
        candidates=[]
        for x in range(max(0,int(item['x']/cell)-2),min(nx,int(item['x']/cell)+3)):
            for y in range(max(0,int(item['y']/cell)-2),min(ny,int(item['y']/cell)+3)):
                for z in nodes.get((x,y),[]):
                    if abs(z-item['z'])<.45:
                        d=math.hypot((x+.5)*cell-item['x'],(y+.5)*cell-item['y'])
                        if d<.9:candidates.append((d,(x,y,z)))
        return min(candidates)[1] if candidates else None
    starts=[i for i in plan['items'] if i['type']=='spawn'];ends=[i for i in plan['items'] if i['type']=='exit']
    visited=set();queue=deque()
    if starts:
        start=nearest(starts[0])
        if start:visited.add(start);queue.append(start)
    while queue:
        x,y,z=queue.popleft()
        for xx,yy in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            for zz in nodes.get((xx,yy),[]):
                key=(xx,yy,zz)
                if abs(zz-z)<=.45 and key not in visited:visited.add(key);queue.append(key)
    unreachable=[i['id'] for i in ends if nearest(i) not in visited]
    platforms=[i for i in plan['items'] if i['type']=='platform'];platform_targets={}
    # A platform is an area, not a marker. Its centre may legitimately hold cover/buildings.
    for i in platforms:
        candidates=[]
        for x,y in keys(i):
            point=((x+.5)*cell,(y+.5)*cell)
            if not inside(point,i):continue
            for z in nodes.get((x,y),[]):
                if abs(z-i['z'])<.025 and (x,y,z) in visited:
                    candidates.append((math.hypot(point[0]-i['x'],point[1]-i['y']),[point[0],point[1],z]))
        if candidates:platform_targets[i['id']]=min(candidates)[1]
    return {'walkable_nodes':sum(len(v) for v in nodes.values()),'reachable_nodes':len(visited),'start_found':bool(visited),
            'unreachable_exits':unreachable,'unreachable_platforms':[i['id'] for i in platforms if i['id'] not in platform_targets],
            'platform_targets':platform_targets,
            'point_support':{i['id']:nearest(i) is not None for i in starts+ends}}


def validate(raw):
    plan,cleanup=normalize(raw);errors=[];warnings=[];all_volumes=[]
    def issue(text,ids=(),pos=None):errors.append({'text':text,'ids':list(ids),'pos':list(pos) if pos else None})
    for i in plan['items']:
        if i['type']=='floor' and plan['auto_floor'] and abs(i['z'])<.025:
            issue(f"{i['id']} duplicates the ground floor; remove it or turn off the automatic ground",[i['id']])
        if any(x<-.025 or y<-.025 or x>plan['width']+.025 or y>plan['depth']+.025 for x,y in rect(i)):
            issue(f"{i['id']} extends beyond the map",[i['id']],[i['x'],i['y']])
        if i['type']=='stairs' and (i['width']<1.5 or i['depth']<i['height']*1.5):
            issue(f"{i['id']}: stairs need at least 1.5m width and a run at least 1.5 times the rise",[i['id']])
        if i['type']=='door' and (i['width']<1.5 or i['height']<2.4):
            issue(f"{i['id']}: a door needs at least 1.5m width and2.4m height",[i['id']])
        all_volumes.extend(volumes(i))
    items=[i for i in plan['items'] if i['type'] not in ('spawn','exit')]
    by_id={i['id']:volumes(i) for i in items}
    for n,a in enumerate(items):
        for b in items[n+1:]:
            if _wall_joint(a,b):continue
            if any(overlap(aa,bb) for aa in by_id[a['id']] for bb in by_id[b['id']]):
                issue(f"{a['id']} overlaps {b['id']} in 3D",[a['id'],b['id']],[(a['x']+b['x'])/2,(a['y']+b['y'])/2])
    for kind in ('spawn','exit'):
        number=sum(i['type']==kind for i in plan['items'])
        if number!=1:issue(f'Place exactly one {kind} marker')
    nav=navigation(plan,all_volumes)
    for key,good in nav['point_support'].items():
        if not good:issue(f'{key} needs clear standing space and a floor at its elevation',[key])
    # Route checks start at the player start; without one, every connected platform would look unreachable.
    if nav['start_found']:
        if nav['unreachable_exits']:issue('The exit is unreachable from the player start',nav['unreachable_exits'])
        for key in nav['unreachable_platforms']:issue(f'{key} is unreachable from the player start; connect stairs at its elevation',[key])
    for warning in cleanup['warnings']:warnings.append(warning['text'])
    for i in plan['items']:
        if i['type']=='stairs':
            r=math.radians(i['rotation']);end=(i['x']-math.sin(r)*i['depth']/2,i['y']+math.cos(r)*i['depth']/2)
            foot=(i['x']+math.sin(r)*(i['depth']/2+.25),i['y']-math.cos(r)*(i['depth']/2+.25))
            first=i['z']+i['height']/max(1,math.ceil(i['height']/.2))
            supports=([0.] if plan['auto_floor'] else [])+[s['top'] for s in all_volumes
                if s['id']!=i['id'] and s['type'] in ('stairs','floor','platform') and s['top']<=first+.025 and inside(foot,s)]
            if not supports or first-max(supports)>.45+.025:
                detail=f"its first step is {first-max(supports):.2f}m above the approach floor" if supports else 'there is no floor at its lower end'
                issue(f"{i['id']}: {detail}. Use Fit to nearest landing to match its bottom and top",[i['id']],foot)
            if not any(p['type'] in ('floor','platform') and abs(p['z']-i['z']-i['height'])<.1 and inside(end,p,.3) for p in plan['items']):
                issue(f"{i['id']} needs a floor/platform at its upper landing elevation",[i['id']],end)
    return {'valid':not errors,'plan':plan,'hash':digest(plan),'errors':errors,'warnings':warnings,
            'wall_fixes':{k:v for k,v in cleanup.items() if k not in ('warnings','notes')},'navigation':nav,
            'parts':len(plan['items']),'solid_volumes':len(all_volumes)}
