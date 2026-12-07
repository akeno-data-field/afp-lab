import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from afp_lab.network_plan import evaluate as plan
from afp_lab.network_capacity import default_model
from afp_lab.network_temporal import evaluate as temporal
from afp_lab.network_optimize import (default_settings, evaluate, main, objective_vector, dominates,
                                     pareto_front, grid_indices, selection_at)
from afp_lab.network_planner_api import handle
from tests.test_network_plan import FlatDEM, ROOT


class TestNetworkOptimize(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        cls.profiles=json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))
        cls.report=plan(cls.raw,cls.profiles,FlatDEM(),'synthetic_test')

    def settings(self, **overrides):
        s=default_settings();s.update(max_evaluations=36);s.update(overrides);return s

    def test_bounded_deterministic_search_and_same_generation(self):
        s=self.settings();model=default_model(self.report);before=copy.deepcopy((self.report,model,s))
        r=evaluate(self.report,model,s)
        self.assertEqual(r,evaluate(self.report,model,s));self.assertEqual(before,(self.report,model,s))
        self.assertEqual(r['search']['candidate_combinations'],'1296')
        self.assertEqual(r['search']['evaluated_candidates'],36)
        self.assertFalse(r['search']['complete_modeled_grid'])
        self.assertEqual({c['metrics']['generated_samples'] for c in r['candidates']},{16})
        self.assertEqual({c['metrics']['generated_bytes'] for c in r['candidates']},{816})
        self.assertEqual(len({(c['route_grid_index'],c['temporal_settings']['aggregation_window_s'],c['temporal_settings']['send_spread_s']) for c in r['candidates']}),36)
        self.assertTrue(all(c['temporal_settings']['phase_policy'] in ('synchronous','staggered_send') for c in r['candidates']))

    def test_pareto_keeps_ties_and_tradeoffs(self):
        def row(id,delay,air,peak,margin):return dict(id=id,metrics=dict(max_delay_s=delay,airtime_s=air,peak_reserved_pct=peak,min_margin_db=margin))
        rows=[row('a',1,4,5,10),row('b',2,3,5,10),row('c',2,4,6,9),row('d',1,4,5,10),row('e',2,4,5,12)]
        self.assertEqual({r['id'] for r in pareto_front(rows)},{'a','b','d','e'})
        result=evaluate(self.report,settings=self.settings())
        feasible=[r for r in result['candidates'] if not r['violations']];ids=set(result['pareto_ids'])
        self.assertTrue(ids)
        for r in feasible:
            dominated=any(dominates(objective_vector(q),objective_vector(r)) for q in feasible)
            self.assertEqual(r['id'] not in ids,dominated)
        self.assertTrue(all(x['candidate_id'] in ids for x in result['representatives']))

    def test_full_grid_and_large_integer_indices(self):
        r=evaluate(self.report,settings=self.settings(aggregation_windows_s=[0],send_spreads_s=[0],max_evaluations=216))
        self.assertTrue(r['search']['complete_modeled_grid']);self.assertEqual(len(r['candidates']),216)
        self.assertEqual(len({tuple(x['assignment']['selections'].values()) for x in r['candidates']}),216)
        total=100**15;indices=grid_indices(total,5)
        self.assertEqual(indices[0],0);self.assertEqual(indices[-1],total-1)
        self.assertEqual(selection_at([(str(i),list(range(100))) for i in range(15)],indices[-1]),{str(i):99 for i in range(15)})

    def test_representative_replays_exact_temporal_metrics(self):
        r=evaluate(self.report,settings=self.settings())
        by_id={c['id']:c for c in r['candidates']}
        for rep in r['representatives']:
            c=by_id[rep['candidate_id']];t=temporal(self.report,c['assignment'],r['capacity_model'],c['temporal_settings']);m=c['metrics'];s=t['summary']
            self.assertEqual(m['delivered_samples'],s['delivered_samples']);self.assertEqual(m['max_delay_s'],s['delay']['max_s'])
            self.assertEqual(m['data_frames'],s['data_frames_started']);self.assertEqual(m['max_backlog_bytes'],s['max_node_backlog_bytes'])
            self.assertAlmostEqual(m['airtime_s'],sum(x['airtime_seconds'] for x in t['channels']))
            self.assertEqual(m['peak_reserved_pct'],max(x['reserved_pct'] for x in t['radios']+t['channels']))

    def test_deadline_and_pending_not_feasible(self):
        r=evaluate(self.report,settings=self.settings(max_delay_s=0))
        self.assertEqual(r['summary']['meets_model_conditions'],0);self.assertEqual(r['pareto_ids'],[])
        self.assertTrue(all('max_delay' in c['violations'] for c in r['candidates']))
        self.assertTrue(all(rep['labels']==['diagnostic'] for rep in r['representatives']))
        t=evaluate(self.report,settings=self.settings(duration_s=1,max_reserved_pct=0,max_backlog_bytes=0))
        self.assertTrue(any('pending_at_horizon' in c['violations'] for c in t['candidates']))
        self.assertTrue(any('max_reserved' in c['violations'] for c in t['candidates']))
        self.assertEqual(t['summary']['meets_model_conditions'],0)

    def test_missing_models_and_no_routes(self):
        m=default_model(self.report);del m['profiles']['lora-jp-hypothesis']
        r=evaluate(self.report,m,self.settings())
        self.assertGreater(r['search']['excluded_routes_missing_capacity_model'],0)
        self.assertTrue(r['search']['sources_without_modeled_route'])
        self.assertEqual(r['summary']['meets_model_conditions'],0)
        self.assertTrue(all('unassigned' in c['violations'] for c in r['candidates']))
        bad=copy.deepcopy(self.report);bad['demands'][0]['alternatives']=[];bad['demands'][0]['state']='unknown'
        r=evaluate(bad,settings=self.settings());self.assertEqual(r['search']['sources_without_modeled_route'][0]['reason'],'unknown')
        self.assertTrue(all(c['assignment']['selections']['1'] is None for c in r['candidates']))

    def test_budget_and_validation(self):
        for bad in [dict(max_evaluations=1),dict(aggregation_windows_s=[0,0]),dict(send_spreads_s=[-1]),dict(max_delay_s=float('nan')),dict(max_reserved_pct=101)]:
            with self.assertRaises(ValueError): evaluate(self.report,settings=self.settings(**bad))
        with patch('afp_lab.network_optimize.MAX_SEARCH_WORK',1):
            r=evaluate(self.report,settings=self.settings());self.assertEqual(r['search']['evaluated_candidates'],0);self.assertGreater(r['search']['skipped_search_work_assignments'],0);self.assertFalse(r['search']['complete_modeled_grid'])
        with patch('afp_lab.network_optimize.MAX_FRAMES',1):
            r=evaluate(self.report,settings=self.settings());self.assertGreater(r['search']['skipped_frame_budget_assignments'],0)
        with patch('afp_lab.network_optimize.MAX_SAMPLES',1):
            with self.assertRaisesRegex(ValueError,'sample budget'):evaluate(self.report,settings=self.settings())

    def test_local_api_and_cli_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);name='20261207T050000Z-abcdef01';dest=root/'network'/name;dest.mkdir(parents=True)
            p=dest/'network-plan.json';p.write_text(json.dumps(self.report),encoding='utf-8')
            def fail():raise AssertionError('Optimization must not access DEM')
            server=SimpleNamespace(output=root,dem_factory=fail)
            s=self.settings();v=handle(server,'/api/network-plan/optimize',dict(run_id=name,settings=s))
            self.assertEqual(v,evaluate(self.report,settings=s))
            with self.assertRaisesRegex(ValueError,'run ID'):handle(server,'/api/network-plan/optimize',dict(run_id='../x'))
            old=root/'saved.json';old.write_text(json.dumps(v),encoding='utf-8');out=root/'replay.json'
            main(['--report',str(p),'--replay',str(old),'--out',str(out)])
            self.assertEqual(json.loads(out.read_text(encoding='utf-8')),v)
            with self.assertRaises(SystemExit):main(['--report',str(p),'--replay',str(old),'--out',str(out)])


if __name__=='__main__':unittest.main()
