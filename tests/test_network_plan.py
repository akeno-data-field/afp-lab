import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afp_lab.network_plan import prepare, evaluate, evaluate_routes, main
from afp_lab.terrain import latlon

ROOT = Path(__file__).resolve().parents[1]
LORA = 'lora-jp-hypothesis'
NOW = 'esp-now-hypothesis'
LR = 'esp-now-lr-hypothesis'


class FlatDEM:
    def sample(self, lat, lon):
        return 700.0


class TestNetworkPlan(unittest.TestCase):
    def setUp(self):
        self.profiles=json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))
        self.raw=dict(geography=dict(origin_lat=35.785,origin_lon=138.445,profile_step_m=10),
                      nodes=[],messages=[],network=dict(margin_db=10,nodes=[]))
        self.add(1,0,'sensor',[NOW,LR],True)
        self.add(2,100,'observation',[NOW,LR,LORA],True)
        self.add(3,1500,'collector',[LORA])

    def add(self, ident,x,role,profiles,demand=False,y=0):
        lat,lon=latlon(x,y,35.785,138.445)
        self.raw['nodes'].append(dict(id=ident,lat=lat,lon=lon,antenna_m=10))
        n=dict(id=ident,role=role,profiles=profiles)
        if demand: n['demand']=dict(bytes_per_sample=32,interval_s=60)
        self.raw['network']['nodes'].append(n)

    def test_mixed_radio_routes(self):
        original=copy.deepcopy(self.raw)
        r=evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test')
        d=r['demands'][0]
        self.assertEqual(d['state'],'predicted_feasible')
        self.assertEqual({tuple(s['technology'] for s in p['links']) for p in d['alternatives']},
                         {('esp_now','lora'),('esp_now_lr','lora')})
        self.assertTrue(all(p['nodes']==[1,2,3] for p in d['alternatives']))
        self.assertAlmostEqual(d['demand']['offered_payload_bps'],256/60)
        self.assertEqual(r['demands'][1]['alternatives'][0]['nodes'],[2,3])
        self.assertEqual(self.raw,original)
        self.assertEqual(r,evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test'))

    def test_direct_and_relay_choices(self):
        self.raw['network']['nodes'][0]['profiles'].append(LORA)
        r=evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test')['demands'][0]
        self.assertEqual(r['alternatives'][0]['nodes'],[1,3])
        self.assertIn([1,2,3],[p['nodes'] for p in r['alternatives']])

    def test_sensor_never_forwards(self):
        self.raw['network']['nodes'][1]['role']='sensor'
        r=evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test')['demands'][0]
        self.assertEqual(r['state'],'no_compatible_route')
        self.assertEqual(r['alternatives'],[])

    def test_below_margin_not_unknown(self):
        self.raw['network']['margin_db']=40
        r=evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test')['demands'][0]
        self.assertEqual(r['state'],'below_margin')
        self.assertEqual(r['alternatives'],[])
        self.assertIn('below_margin',[l['state'] for l in r['diagnostic_path']['links']])

    def test_missing_dem_is_unknown(self):
        class Missing:
            def sample(self,lat,lon):
                if lon>138.450: raise ValueError('Offline cache missing test')
                return 700.0
        r=evaluate(self.raw,self.profiles,Missing(),'synthetic_test')['demands'][0]
        self.assertEqual(r['state'],'unknown')
        self.assertIsNone(r['diagnostic_path']['bottleneck_margin_db'])
        class Corrupt:
            def sample(self,lat,lon): raise ValueError('PNG CRC mismatch')
        with self.assertRaisesRegex(ValueError,'CRC'):
            evaluate(self.raw,self.profiles,Corrupt(),'synthetic_test')

    def test_validate_before_dem(self):
        class NoDEM:
            def sample(self,lat,lon): raise AssertionError('must validate before DEM')
        invalid=copy.deepcopy(self.raw); invalid['network']['nodes'][0]['profiles']=['bad']
        with self.assertRaises(ValueError): evaluate(invalid,self.profiles,NoDEM())
        invalid=copy.deepcopy(self.raw); invalid['network']['nodes'][0]['demand']['interval_s']=0
        with self.assertRaises(ValueError): evaluate(invalid,self.profiles,NoDEM())
        invalid=copy.deepcopy(self.raw); invalid['nodes'][1]['lon']=invalid['nodes'][0]['lon']
        with self.assertRaises(ValueError): evaluate(invalid,self.profiles,NoDEM())
        with self.assertRaises(ValueError): prepare(self.raw,self.profiles+[self.profiles[0]])

    def test_example_and_cli(self):
        raw=json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        r=evaluate(raw,self.profiles,FlatDEM(),'synthetic_test')
        self.assertEqual(r['summary']['demand_count'],4)
        self.assertEqual(r['schema'],'afp-network-plan-v1')
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'report.json'; html=Path(tmp)/'report.html'
            with patch('afp_lab.network_plan.create_dem',return_value=FlatDEM()):
                main(['--config',str(ROOT/'configs/network_planning/example-field.json'),
                      '--profiles',str(ROOT/'configs/radio_profiles/initial-comparison.json'),
                      '--out',str(out),'--html',str(html)])
            self.assertEqual(json.loads(out.read_text(encoding='utf-8'))['summary'],r['summary'])
            self.assertIn('AFP Lab',html.read_text(encoding='utf-8'))

    def test_report_escapes_untrusted_labels(self):
        from afp_lab.network_report import render
        self.raw['nodes'][0]['label']='</script><script>alert(1)</script>'
        report=evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test')
        html=render(report)
        self.assertNotIn('</script><script>alert(1)</script>',html)
        self.assertIn('\\u003c/script\\u003e',html)


if __name__=='__main__': unittest.main()
