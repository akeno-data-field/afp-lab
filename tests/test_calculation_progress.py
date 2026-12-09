"""Progress is observable while the work lock is held; cancellation is cooperative."""
import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from afp_lab import planner
from afp_lab.calculation_progress import Calculation, Cancelled
from afp_lab.environment import TERRAIN_MODEL
from afp_lab.field_config import encode_field_document
from afp_lab.radio_planner_api import default_profiles
from afp_lab.terrain import latlon


class Flat:
    def sample(self, lat, lon):
        return 700.0


class ProgressTests(unittest.TestCase):
    def test_finalization_is_cancellation_boundary(self):
        p = Calculation('a'*32, '/api/coverage')
        p.phase('coverage'); p(3, 10); p.finish()
        self.assertEqual(p.control('cancel')['state'], 'saving')
        self.assertFalse(p.control('status')['cancellable'])
        q = Calculation('b'*32, '/api/coverage')
        q.control('cancel')
        with self.assertRaises(Cancelled):q.finish()

    def test_http_progress_cancel_and_restart_for_supported_routes(self):
        lat,lon=35.785,138.445
        raw=dict(geography=dict(origin_lat=lat,origin_lon=lon,frequency_mhz=923,tx_dbm=13,sensitivity_dbm=-120,extra_loss_db=0,antenna_gain_db=0,profile_step_m=10),nodes=[dict(id=1,lat=lat,lon=lon,antenna_m=10),dict(id=2,lat=latlon(100,0,lat,lon)[0],lon=latlon(100,0,lat,lon)[1],antenna_m=10)],messages=[])
        profile=copy.deepcopy(default_profiles()[0]);profile['settings']['extra_loss_db']=0
        raw['network']={'margin_db':10,'nodes':[{'id':1,'role':'sensor','profiles':[profile['id']],'demand':{'bytes_per_sample':32,'interval_s':60}},{'id':2,'role':'collector','profiles':[profile['id']]}]}
        coverage=dict(source_id=1,radius_m=100,spacing_m=50,receiver_antenna_m=1,stable_margin_db=10)
        field=encode_field_document(raw)
        for route,payload in [('/api/coverage',dict(config=field,coverage=coverage)),('/api/radio-comparison',dict(config=field,coverage=coverage,profiles=[profile])),('/api/network-plan',dict(config=field,profiles=[profile])),('/api/environment/compare',dict(config=field,target='coverage',coverage=coverage,profiles=[profile],models=[TERRAIN_MODEL])),('/api/environment/compare',dict(config=field,target='network',profiles=[profile],models=[TERRAIN_MODEL]))]:
            with self.subTest(route=route,target=payload.get('target')), tempfile.TemporaryDirectory() as tmp, planner.PlannerServer(('127.0.0.1',0),Path(tmp)/'cache',Path(tmp)/'out',config=raw,dem_factory=Flat,source_kind='synthetic_test') as server:
                t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
                def post(path,body,token=None):
                    req=urllib.request.Request(server.origin+path,data=json.dumps(body).encode(),headers={'Content-Type':'application/json','Origin':server.origin,'X-AFP-Token':server.token if token is None else token})
                    try:
                        with urllib.request.urlopen(req,timeout=10) as r:return r.status,json.load(r)
                    except urllib.error.HTTPError as r:
                        with r:return r.code,json.load(r)
                paused,resume=threading.Event(),threading.Event();result=[];ident='a'*32
                original=Calculation.__call__
                def pause(job,done,total):
                    original(job,done,total)
                    if not paused.is_set():
                        paused.set()
                        if not resume.wait(8):raise RuntimeError('test timeout')
                        original(job,done,total)
                worker=threading.Thread(target=lambda:result.append(post(route,dict(payload,calculation_id=ident))),daemon=True)
                try:
                    with patch.object(Calculation,'__call__',pause):
                        worker.start();self.assertTrue(paused.wait(6))
                        control='/api/calculation/control';req=dict(calculation_id=ident,action='status')
                        status,data=post(control,req);self.assertEqual(status,200);self.assertGreater(data['done'],0);self.assertTrue(data['cancellable']);self.assertTrue(server.run_lock.locked())
                        self.assertEqual(post(control,dict(req,action='cancel'),token='bad')[0],403)
                        self.assertEqual(post(control,dict(req,calculation_id='b'*32,action='cancel')),(200,{'state':'not_active'}))
                        self.assertEqual(post(route,payload)[0],409)
                        self.assertEqual(post(control,dict(req,action='cancel'))[1]['state'],'cancelling')
                        resume.set();worker.join(10);self.assertFalse(worker.is_alive());self.assertEqual(result[0][0],409);self.assertEqual(result[0][1]['reason'],'calculation_cancelled')
                    self.assertFalse(server.run_lock.locked());self.assertFalse(list(server.output.rglob('*.json')))
                    self.assertEqual(post(control,req),(200,{'state':'not_active'}))
                    self.assertEqual(post(route,dict(payload,calculation_id='c'*32))[0],200)
                finally:
                    resume.set();worker.join(10);server.shutdown();t.join()
