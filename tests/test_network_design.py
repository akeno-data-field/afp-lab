import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from afp_lab.network_plan import evaluate
from afp_lab.network_flow import fingerprint
from afp_lab.network_capacity import default_model
from afp_lab.network_temporal import evaluate as simulate
from afp_lab.network_optimize import default_settings, evaluate as optimize
from afp_lab.network_design import (connectivity, capacity, temporal, subset_report,
    digest, main, MAX_SEARCH_WORK)
from afp_lab.network_planner_api import handle
from tests.test_network_plan import FlatDEM, ROOT, LORA, NOW


class TestNetworkDesign(unittest.TestCase):
    def setUp(self):
        self.raw=json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        self.profiles=json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))
        self.report=evaluate(self.raw,self.profiles,FlatDEM(),'synthetic_test')

    def test_layout_subsets_preserve_demand_and_frozen_links(self):
        original=copy.deepcopy(self.report)
        c=connectivity(self.report,[4],1)
        self.assertEqual(c['summary'],dict(total=2,evaluated=2,connected=2,unknown=0,disconnected=0,site_limit=0))
        for row in c['rows']:
            r=subset_report(self.report,row['installed'])
            self.assertEqual([d['demand'] for d in r['demands']],[d['demand'] for d in self.report['demands']])
            self.assertTrue(all(set(a['nodes'])<=set(row['installed']) for d in r['demands'] for a in d['alternatives']))
            raw=copy.deepcopy(self.raw);raw['network']['nodes']=[n for n in raw['network']['nodes'] if n['id'] in row['installed']]
            direct=evaluate(raw,self.profiles,FlatDEM(),'synthetic_test')
            self.assertEqual(r['links'],direct['links']);self.assertEqual(r['plan'],direct['plan']);self.assertEqual(r['demands'],direct['demands'])
        self.assertEqual(self.report,original)
        limited=connectivity(self.report,[4],0)
        self.assertEqual(limited['rows'][1]['state'],'site_limit');self.assertEqual(limited['summary']['evaluated'],1)
        self.assertEqual(limited['rows'][1]['reasons'],['max_optional_sites'])
        with self.assertRaises(ValueError):connectivity(self.report,[3],1)  # observation with demand is required
        with self.assertRaises(ValueError):connectivity(self.report,[4,4],2)
        with self.assertRaises(ValueError):subset_report(self.report,[1,2,4,5,6])

    def test_disconnected_unknown_and_site_limit_are_distinct(self):
        raw=copy.deepcopy(self.raw);raw['nodes']=[n for n in raw['nodes'] if n['id'] in (1,4,5)]
        relay=next(n for n in raw['nodes'] if n['id']==4);relay.update(lat=35.7851,lon=138.4452)
        raw['network']['nodes']=[dict(id=1,role='sensor',profiles=[NOW],demand=dict(bytes_per_sample=32,interval_s=60)),
            dict(id=4,role='relay',profiles=[NOW,LORA]),dict(id=5,role='collector',profiles=[LORA])]
        r=evaluate(raw,self.profiles,FlatDEM(),'synthetic_test');c=connectivity(r,[4],1)
        self.assertEqual(c['rows'][0]['state'],'disconnected');self.assertEqual(c['rows'][0]['reasons'][0]['state'],'no_compatible_route')
        self.assertEqual(c['rows'][1]['state'],'connected')
        bad=copy.deepcopy(r)
        for l in bad['links']:
            l.update(state='unknown',margin_db=None,rssi_dbm=None,reason='dem_unavailable')
        c=connectivity(bad,[4],1)
        self.assertEqual(c['rows'][1]['state'],'unknown')
        with self.assertRaises(ValueError):capacity(bad,c,['I001'])

    def test_connectivity_diagnosis_uses_each_installed_subset(self):
        report=copy.deepcopy(self.report)
        for link in report['links']:
            link.update(state='below_margin',margin_db=-10.0)
        result=connectivity(report,[4],1)
        self.assertEqual(result['summary']['connected'],0)
        self.assertEqual(result['summary']['disconnected'],2)
        for row in result['rows']:
            subset=subset_report(report,row['installed'])
            for stored,demand in zip(row['demands'],subset['demands']):
                self.assertEqual(stored['state'],'below_margin')
                self.assertEqual(stored['route_count'],0)
                self.assertEqual(stored['diagnostic_path'],demand['diagnostic_path'])
                self.assertEqual(stored['diagnostic_path']['bottleneck_margin_db'],-10.0)
                self.assertTrue(set(stored['diagnostic_path']['nodes'])<=set(row['installed']))
        with self.assertRaises(ValueError):capacity(report,result,['I000'])

    def test_capacity_preserves_partial_search_and_unknown_models(self):
        c=connectivity(self.report,[4],1)
        a=capacity(self.report,c,['I000','I001'],route_budget=2)
        self.assertEqual(a['summary']['modeled'],4)
        self.assertTrue(all(not r['complete'] for r in a['coverage']))
        self.assertTrue(all(r['ideal_peak_pct']<=r['separate_peak_pct']+1e-9 for r in a['rows']))
        self.assertTrue(all(len(r['routes'])==4 for r in a['rows']))
        model=default_model(self.report);model['profiles']={}
        unknown=capacity(self.report,c,['I000','I001'],model=model)
        self.assertEqual(unknown['summary']['unknown_model'],2)
        self.assertTrue(all(r['state']=='unknown_model' for r in unknown['rows']))
        with self.assertRaises(ValueError):capacity(self.report,c,['I000','I000'])
        with self.assertRaises(ValueError):capacity(self.report,c,['I000'],route_budget=13)
        with self.assertRaises(ValueError):temporal(self.report,c,unknown,[unknown['rows'][0]['id']])

    def test_time_only_selected_assignments_and_exact_replay(self):
        c=connectivity(self.report,[4],1);a=capacity(self.report,c,['I000','I001'],route_budget=3)
        ids=[a['rows'][0]['id'],a['rows'][-1]['id']]
        t=temporal(self.report,c,a,ids)
        self.assertEqual(t['summary']['planned'],12);self.assertEqual(t['summary']['evaluated'],12)
        self.assertEqual({r['capacity_id'] for r in t['rows']},set(ids))
        self.assertLessEqual(t['summary']['search_work'],MAX_SEARCH_WORK)
        for x in t['representatives']:
            row=next(r for r in t['rows'] if r['id']==x['id']);r=subset_report(self.report,row['installed'])
            replay=simulate(r,row['assignment'],a['inputs']['model'],row['temporal_settings'])
            self.assertEqual(replay['summary']['delay']['max_s'],row['metrics']['max_delay_s'])
        bad=temporal(self.report,c,a,ids,dict(default_settings(),max_delay_s=0))
        self.assertEqual(bad['summary']['meets_model_conditions'],0)
        self.assertEqual(bad['pareto_ids'],[]);self.assertEqual(bad['parent_sha256'],digest(a))
        with self.assertRaises(ValueError):temporal(self.report,connectivity(self.report,[4],0),a,ids)
        with self.assertRaises(ValueError):temporal(self.report,c,a,ids,dict(default_settings(),max_evaluations=6))

    def test_explicit_route_grid_and_shared_work_limit(self):
        model=default_model(self.report)
        t=optimize(self.report,model,route_indices=[215,0],work_limit=0)
        self.assertEqual(t['search']['evaluated_candidates'],0);self.assertEqual(t['search']['skipped_search_work_assignments'],2)
        self.assertEqual(t['search']['search_work_limit'],0)
        t=optimize(self.report,model,route_indices=[215,0])
        self.assertEqual({r['route_grid_index'] for r in t['candidates']},{'0','215'})
        self.assertEqual(t['search']['evaluated_candidates'],12)
        with self.assertRaises(ValueError):optimize(self.report,model,route_indices=[216])

    def test_local_checkpoints_resume_adopt_and_no_dem(self):
        with tempfile.TemporaryDirectory() as tmp:
            s=SimpleNamespace(output=Path(tmp),cache=Path(tmp),offline=True,dem_factory=FlatDEM,source_kind='synthetic_test')
            base=handle(s,'/api/network-plan',dict(config=self.raw,profiles=self.profiles))
            def fail():raise AssertionError('must not recreate DEM')
            s.dem_factory=fail
            def post(action,**args):return handle(s,'/api/network-plan/design',dict(run_id=base['run_id'],action=action,**args))
            c=post('connectivity',optional=[4],max_sites=1)
            self.assertEqual(c,post('connectivity',optional=[4],max_sites=1))
            a=post('capacity',parent=c['stage_id'],selected=['I000'],route_budget=1)
            ids=[a['artifact']['rows'][0]['id']]
            t=post('temporal',parent=a['stage_id'],selected=ids)
            other=post('temporal',parent=a['stage_id'],selected=ids,settings=dict(default_settings(),max_delay_s=0))
            self.assertNotEqual(t['stage_id'],other['stage_id'])
            recovered=post('resume',stage_id=t['stage_id'])
            self.assertEqual(recovered['stages'],[c,a,t]);self.assertEqual(recovered['report'],base['report'])
            chosen=t['artifact']['representatives'][0]['id'];row=next(r for r in t['artifact']['rows'] if r['id']==chosen)
            adopted=post('adopt',stage_id=t['stage_id'],candidate_id=chosen)
            self.assertNotIn(4,[n['id'] for n in adopted['field']['data']['network']['nodes']])
            self.assertEqual(adopted['assignment']['plan_sha256'],fingerprint(adopted['report']))
            replay=handle(s,'/api/network-plan/temporal',dict(run_id=adopted['run_id'],selections=adopted['assignment']['selections'],model=adopted['model'],settings=adopted['settings']))
            self.assertEqual(replay['summary']['delay']['max_s'],row['metrics']['max_delay_s'])
            with self.assertRaises(ValueError):post('resume',stage_id='../bad')
            with self.assertRaises(ValueError):post('adopt',stage_id=other['stage_id'],candidate_id=other['artifact']['representatives'][0]['id'])
            with self.assertRaises(ValueError):post('capacity',parent=a['stage_id'],selected=['I000'])
            path=Path(base['directory'])/'design'/(c['stage_id']+'.json')
            data=json.loads(path.read_text(encoding='utf-8'));data['summary']['connected']=0;path.write_text(json.dumps(data),encoding='utf-8')
            with self.assertRaises(ValueError):post('resume',stage_id=t['stage_id'])

    def test_cli_replay_and_immutable_output(self):
        c=connectivity(self.report,[4],1);a=capacity(self.report,c,['I000'],route_budget=1);t=temporal(self.report,c,a,[a['rows'][0]['id']])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);report=p/'report.json';w=p/'workflow.json';out=p/'out.json'
            report.write_text(json.dumps(self.report),encoding='utf-8')
            w.write_text(json.dumps(dict(schema='afp-network-design-workflow-v1',plan_sha256=fingerprint(self.report),connectivity=c['inputs'],capacity=a['inputs'],temporal=t['inputs'])),encoding='utf-8')
            args=['--report',str(report),'--workflow',str(w),'--out',str(out)]
            main(args);data=json.loads(out.read_text(encoding='utf-8'))
            self.assertEqual(data['connectivity'],c);self.assertEqual(data['capacity'],a);self.assertEqual(data['temporal'],t)
            with self.assertRaises(SystemExit):main(args)


if __name__=='__main__':unittest.main()
