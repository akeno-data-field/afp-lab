"""Real synthetic DEM/DSM plus Planner HTTP control; optional Rasterio."""
import copy
import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from afp_lab import coverage, environment_api, planner, planning_environment, radio_coverage, radio_planner_api
from afp_lab.calculation_progress import Calculation, Cancelled
from afp_lab.environment import SURFACE_MODEL, OBSTACLE_MODEL
from afp_lab.field_config import encode_field_document
from tests import test_environment_planning as fixtures
from tests.test_coverage_budget_control import wait_for_pause


@unittest.skipUnless(fixtures.HAS_RASTERIO, 'Optional Rasterio is not installed')
class CoverageBudgetIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.TestEnvironmentPlanning('test_field_envelope_roundtrip_and_unknown_versions')
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.f = self.fixture

    def test_native_dsm_pause_resume_matches_uninterrupted_result(self):
        for model in (SURFACE_MODEL, OBSTACLE_MODEL):
            with self.subTest(model=model):
                config = copy.deepcopy(self.f.config)
                config['propagation']['model_id'] = model
                expected = coverage.compute(config, self.f.options, None, dataset_store=self.f.store)
                context = self.f.context(config); context.geometry_limit = 20; context.evaluation_limit = 100
                job = Calculation('a'*32, '/api/coverage'); job.phase('coverage')
                results, errors = [], []
                def run():
                    try:
                        results.append(coverage.compute(config, self.f.options, context, progress=job))
                    except Exception as exc:
                        errors.append(exc)
                worker=threading.Thread(target=run, daemon=True);worker.start()
                try:
                    paused=wait_for_pause(job)
                    self.assertGreaterEqual(paused['sample_counts']['geometry'],20)
                    self.assertGreater(paused['done'],0)
                    self.assertLess(paused['done'],paused['total'])
                    self.assertEqual(results,[])
                    self.assertTrue(context.interactive_budget)
                    job.control('resume_all',paused['pause_id']);worker.join(20)
                    self.assertFalse(worker.is_alive())
                    self.assertEqual(errors,[])
                    self.assertEqual(results[0]['cells'],expected['cells'])
                    self.assertEqual(results[0]['summary'],expected['summary'])
                    self.assertEqual(results[0]['execution_metrics'],expected['execution_metrics'])
                    self.assertFalse(context.interactive_budget)
                finally:
                    job.control('cancel');worker.join(20)

    def test_100m_grid_is_subset_of_50m_grid_under_same_inputs(self):
        # Match the single-radio workflow; a change in spacing is not a
        # change in model, radio settings or source. Same grid-centre
        # predictions must be identical for a deterministic dataset.
        for model in (SURFACE_MODEL, OBSTACLE_MODEL):
            with self.subTest(model=model):
                config = copy.deepcopy(self.f.config)
                config['propagation']['model_id'] = model
                fine = radio_coverage.compare(config, dict(self.f.options, radius_m=200, spacing_m=50),
                    self.f.profiles[:1], None, dataset_store=self.f.store)['results'][0]
                coarse = radio_coverage.compare(config, dict(self.f.options, radius_m=200, spacing_m=100),
                    self.f.profiles[:1], None, dataset_store=self.f.store)['results'][0]
                self.assertEqual(fine['plan']['model'], model)
                self.assertEqual(coarse['plan']['model'], model)
                self.assertEqual(fine['plan']['cell_count'], 49)
                self.assertEqual(coarse['plan']['cell_count'], 13)
                for row, cells in enumerate(coarse['cells']):
                    for col, cell in enumerate(cells):
                        self.assertEqual(cell, fine['cells'][row*2][col*2])

    def test_selected_dsm_single_radio_route_resumes_with_100m_grid(self):
        config = copy.deepcopy(self.f.config)
        config['propagation']['model_id'] = SURFACE_MODEL
        options = dict(self.f.options, radius_m=200, spacing_m=100)
        req = dict(config=config, coverage=options, profiles=self.f.profiles[:1])
        route = '/api/radio-comparison'
        baseline = radio_planner_api.handle(self.f.server(), route, req)['report']
        job = Calculation('d'*32, route)
        original = planning_environment.get_environment
        def limited(*args, **kwargs):
            context = original(*args, **kwargs)
            context.geometry_limit = 20
            context.evaluation_limit = 100
            return context
        results, errors = [], []
        def run():
            try:
                results.append(radio_planner_api.handle(self.f.server(), route, req, progress=job))
            except Exception as exc:
                errors.append(exc)
        with patch.object(planning_environment, 'get_environment', side_effect=limited):
            worker = threading.Thread(target=run, daemon=True)
            worker.start()
            try:
                paused = wait_for_pause(job)
                self.assertEqual(paused['total'], 13)
                self.assertLess(paused['done'], 13)
                job.control('resume_all', paused['pause_id'])
                worker.join(20)
                self.assertFalse(worker.is_alive())
                self.assertEqual(errors, [])
                report = results[0]['report']
                self.assertEqual(report['results'][0]['plan']['model'], SURFACE_MODEL)
                self.assertEqual(report, baseline)
            finally:
                job.control('cancel')
                worker.join(20)

    def test_untracked_hard_limit_and_large_preflight(self):
        context=self.f.context();context.geometry_limit=20
        with self.assertRaises(ValueError) as caught:
            coverage.compute(self.f.config,self.f.options,context)
        self.assertEqual(getattr(caught.exception,'code',None),'computation_limit')
        self.assertFalse(context.interactive_budget)
        with patch.object(coverage,'MAX_SAMPLES',3):
            with self.assertRaises(ValueError):coverage.plan(self.f.config,self.f.options)
            result=coverage.plan(self.f.config,self.f.options,allow_large=True)
            self.assertGreater(result['profile_sample_count'],3)
            ready=environment_api.handle(self.f.server(),'/api/environment/compare',dict(
                config=self.f.config,target='coverage',coverage=self.f.options,
                profiles=self.f.profiles,models=[SURFACE_MODEL],preflight_only=True))
            self.assertEqual(ready['results'][0]['state'],'ready')

    def test_http_two_dsm_models_continue_all_and_cancel(self):
        f=self.f
        req=dict(config=encode_field_document(f.config),target='coverage',coverage=f.options,
                 profiles=f.profiles,models=[SURFACE_MODEL,OBSTACLE_MODEL])
        route='/api/environment/compare';control='/api/calculation/control'
        baseline=environment_api.handle(f.server(),route,dict(req,config=f.config))['report']['results']
        self.assertTrue(all(e['state']=='complete' for e in baseline))
        contexts=[];original=planning_environment.get_environment
        def limited(*args,**kwargs):
            ctx=original(*args,**kwargs);ctx.geometry_limit=20;ctx.evaluation_limit=40;contexts.append(ctx);return ctx
        with planner.PlannerServer(('127.0.0.1',0),f.root/'http-cache',f.root/'http-out',
                config=f.config,offline=True,environment_store=f.store) as server:
            listener=threading.Thread(target=server.serve_forever,daemon=True);listener.start()
            def post(path,body,token=None):
                request=urllib.request.Request(server.origin+path,data=json.dumps(body).encode(),
                    headers={'Content-Type':'application/json','Origin':server.origin,
                             'X-AFP-Token':server.token if token is None else token})
                try:
                    with urllib.request.urlopen(request,timeout=30) as response:return response.status,json.load(response)
                except urllib.error.HTTPError as response:return response.code,json.load(response)
            def wait(ident):
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    code,data=post(control,dict(calculation_id=ident,action='status'))
                    self.assertEqual(code,200)
                    if data['state']=='paused_budget':return data
                    time.sleep(.02)
                raise AssertionError('Expected HTTP budget pause')
            try:
                with patch.object(planning_environment,'get_environment',side_effect=limited):
                    for ident,action in [('b'*32,'cancel'),('c'*32,'resume_all')]:
                        response=[]
                        worker=threading.Thread(target=lambda:response.append(post(route,dict(req,calculation_id=ident))),daemon=True)
                        worker.start()
                        try:
                            paused=wait(ident)
                            self.assertEqual(paused['model'],SURFACE_MODEL)
                            self.assertTrue(server.run_lock.locked())
                            action_req=dict(calculation_id=ident,action=action)
                            if action!='cancel':action_req['pause_id']=paused['pause_id']
                            self.assertEqual(post(control,action_req,token='invalid')[0],403)
                            self.assertEqual(post(control,action_req)[0],200)
                            worker.join(25);self.assertFalse(worker.is_alive())
                            self.assertFalse(server.run_lock.locked())
                            if action=='cancel':
                                self.assertEqual(response[0][0],409)
                                self.assertEqual(response[0][1]['reason'],'calculation_cancelled')
                                self.assertFalse(list(server.output.rglob('*.json')))
                            else:
                                self.assertEqual(response[0][0],200)
                                actual=response[0][1]['report']['results']
                                self.assertEqual(actual,baseline)
                        finally:
                            post(control,dict(calculation_id=ident,action='cancel'));worker.join(25)
                self.assertTrue(all(not c.interactive_budget for c in contexts))
            finally:
                server.shutdown();listener.join(5)
