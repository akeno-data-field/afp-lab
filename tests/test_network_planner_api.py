import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from afp_lab.network_plan import evaluate, main
from afp_lab.network_planner_api import handle, restore_link
from tests.test_network_plan import FlatDEM, ROOT
from afp_lab.field_config import decode_field_document


class TestNetworkPlannerAPI(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        self.profiles = json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))

    def server(self, tmp, factory=FlatDEM):
        return SimpleNamespace(output=Path(tmp), cache=Path(tmp)/'cache', offline=True,
                               dem_factory=factory, source_kind='synthetic_test')

    def test_saved_plan_same_as_cli_and_field_snapshot(self):
        before = copy.deepcopy(self.raw)
        with tempfile.TemporaryDirectory() as tmp:
            s = self.server(tmp)
            response = handle(s, '/api/network-plan', {'config': self.raw, 'profiles': self.profiles})
            report = response['report']; dest = Path(response['directory'])
            self.assertEqual(report, evaluate(self.raw, self.profiles, FlatDEM(), 'synthetic_test'))
            self.assertEqual(json.loads((dest/'network-plan.json').read_text(encoding='utf-8')), report)
            document = json.loads((dest/'field.json').read_text(encoding='utf-8'))
            self.assertEqual(document['schema_version'], 2)
            frozen = decode_field_document(document)
            self.assertEqual(frozen['network_profiles'], report['plan']['profiles'])
            self.assertEqual(self.raw, before)
            self.assertEqual(frozen['network'], self.raw['network'])
            out = Path(tmp)/'cli.json'
            with patch('afp_lab.network_plan.create_dem', return_value=FlatDEM()):
                main(['--config',str(dest/'field.json'),'--out',str(out)])
            cli = json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual(cli['demands'], report['demands'])
            self.assertEqual(cli['links'], report['links'])
            h = report['demands'][0]['alternatives'][0]['links'][0]
            v = handle(s, '/api/network-plan/profile', dict(run_id=response['run_id'],
                       src=h['src'],dst=h['dst'],profile_id=h['profile_id']))
            self.assertEqual(v['link']['margin_db'], h['margin_db'])

    def test_preflight_and_path_traversal(self):
        def fail(): raise AssertionError('DEM must not be constructed')
        with tempfile.TemporaryDirectory() as tmp:
            s = self.server(tmp, fail)
            raw = copy.deepcopy(self.raw); raw['network']['nodes'][0]['profiles'] = []
            with self.assertRaises(ValueError):
                handle(s, '/api/network-plan', {'config': raw, 'profiles': self.profiles})
            with self.assertRaisesRegex(ValueError,'run ID'):
                handle(s, '/api/network-plan/profile', {'run_id':'../escape'})
            self.assertFalse((Path(tmp)/'network').exists())

    def test_restore_direction_and_mismatch(self):
        report = evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test')
        link = next(l for l in report['links'] if l['state']!='unknown')
        a,b,p = link['a'],link['b'],link['profile_id']
        direct = restore_link(report,a,b,p,FlatDEM(),'synthetic_test')['link']
        reverse = restore_link(report,b,a,p,FlatDEM(),'synthetic_test')['link']
        self.assertEqual((reverse['a'],reverse['b']),(b,a))
        self.assertEqual(reverse['profile'][0][0],0)
        self.assertEqual(reverse['profile'][0][1:],direct['profile'][-1][1:])
        self.assertEqual(reverse['margin_db'],direct['margin_db'])
        bad = copy.deepcopy(report); bad['links'][0]['margin_db'] += 1
        with self.assertRaisesRegex(ValueError,'differs'):
            restore_link(bad,a,b,p,FlatDEM(),'synthetic_test')
        with self.assertRaises(ValueError): restore_link(report,a,a,p,FlatDEM(),'synthetic_test')

    def test_restore_checks_gsi_tiles(self):
        class DEM(FlatDEM):
            def __init__(self, sha): self.provenance={'tile':{'sha256':sha}}
        r = evaluate(self.raw,self.profiles,DEM('a'))
        l = r['links'][0]; a,b,p=l['a'],l['b'],l['profile_id']
        restore_link(r,a,b,p,DEM('a'),'gsi_dem')
        with self.assertRaisesRegex(ValueError,'DEM cache differs'):
            restore_link(r,a,b,p,DEM('b'),'gsi_dem')

    def test_http_integration(self):
        # Run against the real local PlannerServer in the repository regression suite.
        import threading
        import urllib.request
        import urllib.error
        from afp_lab.planner import PlannerServer
        with tempfile.TemporaryDirectory() as tmp, PlannerServer(('127.0.0.1',0),tmp,Path(tmp)/'out',dem_factory=FlatDEM,source_kind='synthetic_test') as server:
            t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            try:
                with urllib.request.urlopen(server.origin+'/network_planner.js') as response:
                    self.assertIn(b'npRun',response.read())
                with urllib.request.urlopen(server.origin+'/') as response:
                    self.assertIn(b'/network_planner.js',response.read())
                def post(path,data,token=server.token):
                    q=urllib.request.Request(server.origin+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json','Origin':server.origin,'X-AFP-Token':token})
                    with urllib.request.urlopen(q) as response: return json.load(response)
                payload={'config':self.raw,'profiles':self.profiles}
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan',payload,'bad')
                self.assertEqual(caught.exception.code,403); caught.exception.close()
                result=post('/api/network-plan',payload)
                h=result['report']['demands'][0]['alternatives'][0]['links'][0]
                section=post('/api/network-plan/profile',dict(run_id=result['run_id'],src=h['src'],dst=h['dst'],profile_id=h['profile_id']))
                self.assertEqual(section['link']['margin_db'],h['margin_db'])
                choices = {str(d['source_id']): 0 if d['alternatives'] else None
                           for d in result['report']['demands']}
                payload = dict(run_id=result['run_id'], selections=choices)
                flow = post('/api/network-plan/flow', payload)
                self.assertEqual(flow['schema'], 'afp-network-flow-v1')
                self.assertAlmostEqual(flow['summary']['collector_ingress_bps'], 10.88)
                cap = post('/api/network-plan/capacity', payload)
                self.assertEqual(cap['schema'], 'afp-network-capacity-v1')
                self.assertEqual(cap['assignment'], flow['assignment'])
                self.assertTrue(cap['summary']['complete_for_assigned_links'])
                temporal = post('/api/network-plan/temporal', payload)
                self.assertEqual(temporal['schema'], 'afp-network-temporal-v1')
                self.assertEqual(temporal['assignment'], flow['assignment'])
                self.assertEqual(temporal['summary']['generated_samples'], 16)
                from afp_lab.network_optimize import default_settings
                opt_payload=dict(run_id=result['run_id'],settings=dict(default_settings(),max_evaluations=12))
                opt=post('/api/network-plan/optimize',opt_payload)
                self.assertEqual(opt['schema'],'afp-network-optimization-v1')
                self.assertEqual(opt['search']['evaluated_candidates'],12)
                self.assertEqual(opt['plan_sha256'],flow['assignment']['plan_sha256'])
                self.assertTrue(opt['representatives'])
                design_payload=dict(run_id=result['run_id'],action='connectivity',optional=[4],max_sites=1)
                dc=post('/api/network-plan/design',design_payload)
                self.assertEqual(dc['artifact']['summary']['connected'],2)
                dp=post('/api/network-plan/design',dict(run_id=result['run_id'],action='capacity',parent=dc['stage_id'],selected=['I000'],route_budget=1))
                dt=post('/api/network-plan/design',dict(run_id=result['run_id'],action='temporal',parent=dp['stage_id'],selected=[dp['artifact']['rows'][0]['id']]))
                self.assertEqual(dt['artifact']['summary']['evaluated'],6)
                recovered=post('/api/network-plan/design',dict(run_id=result['run_id'],action='resume',stage_id=dt['stage_id']))
                self.assertEqual(recovered['stages'],[dc,dp,dt])
                adopted=post('/api/network-plan/design',dict(run_id=result['run_id'],action='adopt',stage_id=dt['stage_id'],candidate_id=dt['artifact']['representatives'][0]['id']))
                self.assertNotIn(4,[n['id'] for n in adopted['report']['plan']['nodes']])
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/design',design_payload,'bad')
                self.assertEqual(caught.exception.code,403); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/design',dict(design_payload,optional=[3]))
                self.assertEqual(caught.exception.code,400); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/optimize',opt_payload,'bad')
                self.assertEqual(caught.exception.code,403); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/optimize',dict(opt_payload,settings={'schema':'bad'}))
                self.assertEqual(caught.exception.code,400); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/temporal', payload, 'bad')
                self.assertEqual(caught.exception.code,403); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/temporal', dict(payload, settings={'schema':'bad'}))
                self.assertEqual(caught.exception.code,400); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/capacity', payload, 'bad')
                self.assertEqual(caught.exception.code,403); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/capacity', dict(payload, model={'schema':'bad'}))
                self.assertEqual(caught.exception.code,400); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/flow', payload, 'bad')
                self.assertEqual(caught.exception.code,403); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/flow', dict(run_id=result['run_id'], selections={}))
                self.assertEqual(caught.exception.code,400); caught.exception.close()
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/profile',{'run_id':'../escape'})
                self.assertEqual(caught.exception.code,400); caught.exception.close()
            finally: server.shutdown();t.join()


if __name__=='__main__': unittest.main()
