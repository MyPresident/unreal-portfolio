import copy,json,math,unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'designer'))
import design as D


class Geometry(unittest.TestCase):
    def base(self):return {'name':'Test','width':16,'depth':16,'auto_floor':True,'items':[
        dict(id='start',type='spawn',x=2,y=2),dict(id='finish',type='exit',x=14,y=14)]}
    def test_demo_has_reachable_raised_platform(self):
        r=D.validate(D.example());self.assertTrue(r['valid'],r['errors'])
        self.assertFalse(r['navigation']['unreachable_platforms'])
        self.assertEqual(r['navigation']['walkable_nodes'],r['navigation']['reachable_nodes'])
    def test_determinism_and_no_input_mutation(self):
        p=D.example();before=copy.deepcopy(p);a=D.validate(p);b=D.validate(p)
        self.assertEqual(p,before);self.assertEqual(a,b)
    def test_wall_cleanup_is_idempotent(self):
        a=D.validate(D.example());b=D.validate(a['plan'])
        self.assertEqual(a['plan'],b['plan'])
    def test_rotated_building_overlap_rejected(self):
        p=self.base();p['items'] += [dict(id='one',type='building',x=8,y=8,width=5,depth=1,rotation=45),
                                   dict(id='two',type='building',x=8,y=8,width=5,depth=1,rotation=135)]
        r=D.validate(p);self.assertFalse(r['valid']);self.assertTrue(any('overlaps' in e['text'] for e in r['errors']))
    def test_aabb_overlap_without_actual_obb_overlap_is_valid(self):
        a=dict(id='a',type='building',x=7,y=7,z=0,width=6,depth=.3,height=3,rotation=45)
        b=dict(a,id='b',x=6,y=8)
        self.assertFalse(D.overlap(D.volumes(a)[0],D.volumes(b)[0]))
    def test_different_heights_do_not_collide(self):
        a=dict(id='a',type='cover',x=8,y=8,z=0,width=3,depth=3,height=1,rotation=0)
        b=dict(a,id='b',z=2)
        self.assertFalse(D.overlap(D.volumes(a)[0],D.volumes(b)[0]))
    def test_collinear_duplicate_walls_merge(self):
        p=self.base();p['items'] += [dict(id='one',type='wall',x=6,y=8,width=6),dict(id='two',type='wall',x=8,y=8,width=6)]
        r=D.validate(p);self.assertTrue(r['valid'],r['errors'])
        self.assertEqual(sum(i['type']=='wall' for i in r['plan']['items']),1)
    def test_closed_room_blocks_exit(self):
        p=self.base();p['items'] += [dict(id='barrier',type='wall',x=8,y=8,width=16,rotation=90)]
        self.assertIn('finish',D.validate(p)['navigation']['unreachable_exits'])
    def test_spawn_inside_building_rejected(self):
        p=self.base();p['items'].append(dict(id='block',type='building',x=2,y=2,width=3,depth=3))
        self.assertFalse(D.validate(p)['navigation']['point_support']['start'])
    def test_stairs_cannot_end_in_midair(self):
        p=self.base();p['items'].append(dict(id='stairs',type='stairs',x=8,y=8))
        self.assertTrue(any('upper landing' in e['text'] for e in D.validate(p)['errors']))
    def test_platform_requires_stairs(self):
        p=self.base();p['items'].append(dict(id='balcony',type='platform',x=8,y=8,z=3,width=4,depth=4))
        self.assertIn('balcony',D.validate(p)['navigation']['unreachable_platforms'])
    def test_low_ceiling_blocks_spawn(self):
        p=self.base();p['items'].append(dict(id='ceiling',type='floor',x=2,y=2,z=1.8,width=4,depth=4))
        self.assertFalse(D.validate(p)['navigation']['point_support']['start'])
    def test_three_metre_bridge_keeps_ground_route(self):
        p=D.example();p['items'][0].update(x=22,y=23)
        r=D.validate(p);self.assertTrue(r['valid'],r['errors'])
    def test_invalid_numbers_and_paths(self):
        for value in (float('nan'),float('inf'),True,'12'):
            p=self.base();p['width']=value
            with self.assertRaises(ValueError):D.validate(p)
        for name in ('../escape','/Game/Maps/empty','bad name',''):
            p=self.base();p['name']=name
            with self.assertRaises(ValueError):D.validate(p)
    def test_duplicate_ids_and_part_limit(self):
        p=self.base();p['items'].append(dict(p['items'][0]))
        with self.assertRaises(ValueError):D.validate(p)
        p=self.base();p['items']*=201
        with self.assertRaises(ValueError):D.validate(p)
    def test_out_of_bounds_and_steep_stairs(self):
        p=self.base();p['items'].append(dict(id='bad',type='stairs',x=0,y=0,width=1,depth=1,height=4))
        r=D.validate(p);self.assertGreaterEqual(len(r['errors']),2)


if __name__=='__main__':unittest.main(verbosity=2)
