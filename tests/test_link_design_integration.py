"""Existing real link evaluator, frozen grid replay, registered DSM and HTTP."""
import copy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
import urllib.request
import urllib.error

from afp_lab import link_design_api, radio_planner_api
from afp_lab.coverage import plan, endpoint, link
from afp_lab.field_config import encode_field_document
from afp_lab.radio_coverage import compare
from afp_lab.calculation_progress import Calculation, Cancelled
from afp_lab.terrain import latlon
from tests.test_link_design import spec
from tests.test_radio_planner_api import FlatDEM
from tests import test_environment_planning as fixtures

ROUTE='/api/link-design'
PROFILE=ROUTE+'/profile'


def point(report, row=2, col=4):
    r=report['results'][0]
    p=dict(plan=r['plan'],row=row,col=col,cell=r['cells'][row][col],source_kind=r['source_kind'],tiles=r['tiles'])
    if 'request_snapshot' in r:
        p.update(field_document=r['request_snapshot']['field_document'],environment_snapshot=r['environment_snapshot'],propagation_snapshot=r['propagation_snapshot'])
    return p


class LinkDesignIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.raw=dict(geography=dict(origin_lat=35.,origin_lon=138.,profile_step_m=10),nodes=[dict(id=1,lat=35.,lon=138.,antenna_m=5.)],messages=[])
        self.profile=radio_planner_api.default_profiles()[0]
        self.options=dict(source_id=1,radius_m=100,spacing_m=50,receiver_antenna_m=1.,stable_margin_db=10)
        lat,lon=latlon(100,0,35,138)
        self.request=dict(config=self.raw,source_id=1,radio_profile=self.profile,target=dict(lat=lat,lon=lon),receiver_antenna_m=1.,search=spec(5,7,1))

    def server(self,tmp):
        return SimpleNamespace(output=Path(tmp),dem_factory=FlatDEM,source_kind='synthetic_test',offline=True)

    def test_direct_matches_coverage_and_profile_restore(self):
        before=copy.deepcopy(self.raw)
        with tempfile.TemporaryDirectory() as tmp:
            server=self.server(tmp)
            response=link_design_api.handle(server,ROUTE,self.request)
            report=response['report']
            self.assertEqual(self.raw,before)
            for i,row in enumerate(report['candidates']):
                raw=copy.deepcopy(self.raw);raw['nodes'][0]['antenna_m']=row['height_m']
                p=plan(raw,dict(self.options,radio_profile=self.profile));b=endpoint(p,2,4)
                v=link(p,b,FlatDEM())
                self.assertEqual(row['margin_db'],v['margin_db'])
                restored=link_design_api.handle(server,PROFILE,dict(run_id=response['run_id'],index=i))
                self.assertEqual(restored['link']['profile'],v['profile'])
            self.assertEqual(report,json.loads((Path(response['directory'])/'link-design.json').read_text(encoding='utf-8')))
            with self.assertRaises(ValueError):link_design_api.handle(server,PROFILE,dict(run_id='../other',index=0))

    def test_frozen_grid_replay_and_tamper_rejection(self):
        r=compare(self.raw,self.options,[self.profile],FlatDEM(),'synthetic_test')
        f=point(r);req=dict(frozen=f,receiver_antenna_m=1.,search=spec(5,7,1))
        with tempfile.TemporaryDirectory() as tmp:
            result=link_design_api.handle(self.server(tmp),ROUTE,req)['report']
            self.assertEqual(result['baseline']['margin_db'],f['cell']['margin_db'])
            self.assertEqual(result['input_basis'],'frozen_coverage')
            bad=copy.deepcopy(req);bad['frozen']['cell']['rssi_dbm']+=1
            with self.assertRaisesRegex(ValueError,'frozen prediction'):link_design_api.handle(self.server(tmp),ROUTE,bad)

    def test_cancel_before_save(self):
        job=Calculation('a'*32,ROUTE);job.control('cancel')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(Cancelled):link_design_api.handle(self.server(tmp),ROUTE,self.request,progress=job)
            self.assertEqual(list(Path(tmp).rglob('*.json')),[])

    def test_http_large_profile_and_lock(self):
        from afp_lab.planner import PlannerServer
        with tempfile.TemporaryDirectory() as tmp, PlannerServer(('127.0.0.1',0),Path(tmp)/'cache',Path(tmp)/'out',config=self.raw,dem_factory=FlatDEM,source_kind='synthetic_test') as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            def post(route,body,token=None):
                req=urllib.request.Request(server.origin+route,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Origin':server.origin,'X-AFP-Token':server.token if token is None else token})
                try:
                    with urllib.request.urlopen(req,timeout=10) as r:return r.status,json.load(r)
                except urllib.error.HTTPError as r:
                    with r:return r.code,json.load(r)
            try:
                with urllib.request.urlopen(server.origin+'/') as r: self.assertIn(b'/link_design.js',r.read())
                for asset in ('/link_design.js','/point_request_queue.js'):
                    with urllib.request.urlopen(server.origin+asset) as r:self.assertEqual(r.status,200)
                payload=dict(self.request,config=encode_field_document(self.raw))
                self.assertEqual(post(ROUTE,payload,'bad')[0],403)
                with server.run_lock:self.assertEqual(post(ROUTE,payload)[0],409)
                status,data=post(ROUTE,dict(payload,calculation_id='b'*32));self.assertEqual(status,200)
                self.assertEqual(post(PROFILE,dict(run_id=data['run_id'],index=0))[0],200)
                comparison=compare(self.raw,self.options,[self.profile],FlatDEM(),'synthetic_test')
                f=point(comparison);f['padding']='x'*812244
                # Payload exceeds previous 256 KB cap, but has valid frozen content.
                self.assertEqual(post('/api/radio-comparison/profile',f)[0],200)
                self.assertEqual(post(ROUTE,dict(frozen=f,receiver_antenna_m=1.,search=spec(5,7,1)))[0],200)
            finally:server.shutdown();thread.join()


@unittest.skipUnless(fixtures.HAS_RASTERIO,'Optional Rasterio is not installed')
class RegisteredLinkDesignTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.TestEnvironmentPlanning('test_field_envelope_roundtrip_and_unknown_versions')
        self.addCleanup(self.f.doCleanups);self.f.setUp()

    def test_dsm_matches_frozen_map_and_height_variations(self):
        f=self.f
        for model in ('surface-dominant-knife-edge-v1','obstacle-aware-hybrid-v1'):
            with self.subTest(model=model):
                raw=copy.deepcopy(f.config);raw['propagation']['model_id']=model
                r=compare(raw,f.options,f.profiles[:1],None,dataset_store=f.store)
                frozen=point(r);req=dict(frozen=frozen,receiver_antenna_m=5.,search=spec(5,7,1))
                out=link_design_api.handle(f.server(),ROUTE,req);report=out['report']
                self.assertEqual(report['baseline']['margin_db'],frozen['cell']['margin_db'])
                for i,row in enumerate(report['candidates']):
                    candidate=copy.deepcopy(raw);next(n for n in candidate['nodes'] if n['id']==2)['antenna_m']=row['height_m']
                    expected=compare(candidate,f.options,f.profiles[:1],None,dataset_store=f.store)['results'][0]['cells'][2][4]
                    self.assertEqual(row['margin_db'],expected['margin_db'])
                    self.assertEqual(link_design_api.handle(f.server(),PROFILE,dict(run_id=out['run_id'],index=i))['link']['margin_db'],row['margin_db'])

if __name__=='__main__':unittest.main()
