import copy,json,math,unittest
from pathlib import Path
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'designer'))
import design as D


class Reachability(unittest.TestCase):
    def layout(self):
        return json.loads((Path(__file__).parent/'fixtures/reachability_test2d.json').read_text())

    def grounded(self):
        p=self.layout()
        for i in p['items']:
            if i['id'] in ('stairs_2','stairs_3','stairs_4'):
                top=i['y']+i['depth']/2
                i.update(z=0,height=1,depth=2,y=top-1)
        return p

    def test_screenshot_layout_identifies_actual_floating_stair_entries(self):
        r=D.validate(self.layout())
        ids=[e['ids'][0] for e in r['errors'] if '0.67m above the approach floor' in e['text']]
        self.assertCountEqual(ids,['stairs_2','stairs_3','stairs_4'])
        self.assertFalse(r['valid'])

    def test_all_six_platforms_and_exit_reachable_after_grounding_three_entries(self):
        p=self.grounded();before=copy.deepcopy(p);r=D.validate(p)
        self.assertEqual(p,before)
        self.assertTrue(r['valid'],r['errors'])
        self.assertEqual(len(r['navigation']['platform_targets']),6)
        self.assertEqual(r['navigation']['reachable_nodes'],r['navigation']['walkable_nodes'])

    def test_platform_reachability_and_native_targets_avoid_building_centres(self):
        r=D.validate(self.grounded());parts={p['id']:p for p in r['plan']['items']}
        for platform,building in [('platform_2','building_1'),('platform_5','building_2')]:
            target=r['navigation']['platform_targets'][platform]
            self.assertTrue(D.inside(target[:2],parts[platform]))
            self.assertFalse(D.inside(target[:2],parts[building],.5))
            self.assertEqual(target[2],parts[platform]['z'])

    def test_short_stair_landing_is_independent_of_grid_phase(self):
        for shift in (0,.075,.125,.24):
            p=D.example();deck=next(i for i in p['items'] if i['type']=='platform')
            flight=next(i for i in p['items'] if i['type']=='stairs')
            deck.update(z=1,y=23+shift)
            flight.update(z=0,height=1,depth=2,y=19+shift)
            r=D.validate(p);self.assertTrue(r['valid'],(shift,r['errors']))

    def test_rotated_short_stair_landings(self):
        for degrees in (0,30,90,135,217):
            a=math.radians(degrees);p={'name':'Rotated','width':32,'depth':32,'auto_floor':True,'items':[
                dict(id='start',type='spawn',x=3,y=3),dict(id='end',type='exit',x=28,y=28),
                dict(id='deck',type='platform',x=16,y=16,z=1,width=8,depth=6,rotation=degrees),
                dict(id='stairs',type='stairs',x=16+math.sin(a)*4,y=16-math.cos(a)*4,z=0,height=1,width=3,depth=2,rotation=degrees)]}
            r=D.validate(p);self.assertTrue(r['valid'],(degrees,r['errors']))

    def test_building_approach_block_is_still_rejected(self):
        p=D.example();deck=next(i for i in p['items'] if i['type']=='platform');deck['z']=5
        next(i for i in p['items'] if i['type']=='stairs').update(height=5,depth=10,y=15)
        r=D.validate(p);self.assertFalse(r['valid']);self.assertIn('balcony',r['navigation']['unreachable_platforms'])

    def test_missing_start_does_not_blame_connected_stairs(self):
        p={'name':'Dock','width':32,'depth':32,'auto_floor':True,'items':[
            dict(id='stairs_1',type='stairs',x=6.5,y=15.075,z=0,width=3,depth=10,height=3),
            dict(id='stairs_2',type='stairs',x=19.5,y=15,z=0,width=3,depth=10,height=3),
            dict(id='platform_1',type='platform',x=13,y=23,z=3,width=16.1,depth=5.85)]}
        texts=[e['text'] for e in D.validate(p)['errors']]
        self.assertCountEqual(texts,['Place exactly one spawn marker','Place exactly one exit marker'])
        p['items']+=[dict(id='start',type='spawn',x=16,y=5),dict(id='end',type='exit',x=13,y=24,z=3)]
        r=D.validate(p);self.assertTrue(r['valid'],r['errors'])

    def test_adjacent_half_metre_cliff_is_not_a_walking_connection(self):
        p={'name':'Cliff','width':16,'depth':16,'auto_floor':True,'items':[
            dict(id='start',type='spawn',x=2,y=2),dict(id='end',type='exit',x=14,y=14),
            dict(id='deck',type='platform',x=8,y=8,z=.5,width=4,depth=4)]}
        self.assertIn('deck',D.validate(p)['navigation']['unreachable_platforms'])


if __name__=='__main__':unittest.main(verbosity=2)
