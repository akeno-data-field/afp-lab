import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from afp_lab.network_plan import evaluate as plan
from afp_lab.network_flow import assignment, first_candidates
from afp_lab.network_capacity import default_model
from afp_lab.network_temporal import default_settings, evaluate, main
from afp_lab.network_planner_api import handle

ROOT=Path(__file__).resolve().parents[1]
LORA='lora-jp-hypothesis'


class FlatDEM:
    def sample(self, lat, lon): return 700.0


class TestNetworkTemporal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        cls.profiles=json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))
        cls.report=plan(cls.raw,cls.profiles,FlatDEM(),'synthetic_test')

    def relay(self):
        choices=first_candidates(self.report)
        d=next(d for d in self.report['demands'] if d['source_id']==2)
        choices['selections']['2']=next(i for i,r in enumerate(d['alternatives']) if r['nodes']==[2,3,5] and r['links'][0]['technology']=='esp_now')
        return choices

    def simulate(self, **settings):
        s=default_settings();s.update(settings)
        return evaluate(self.report,self.relay(),settings=s)

    def test_conservation_deterministic_and_stagger(self):
        a=self.relay();m=default_model(self.report);s=default_settings()
        before=copy.deepcopy((self.report,a,m,s));v=evaluate(self.report,a,m,s)
        self.assertEqual(before,(self.report,a,m,s))
        self.assertEqual(v,evaluate(self.report,a,m,s))
        self.assertEqual(v['summary']['generated_samples'],16)
        self.assertEqual(v['summary']['generated_bytes'],816)
        self.assertEqual(v['summary']['delivered_bytes'],816)
        for r in v['sources']:
            self.assertEqual(r['generated_bytes'],r['delivered_bytes']+r['pending_bytes']+r['unassigned_bytes'])
        self.assertEqual(sum(n['collected_bytes'] for n in v['nodes']),816)
        self.assertEqual(sum(n['backlog_bytes'] for n in v['nodes']),0)
        self.assertEqual(len(v['samples']),16)
        self.assertTrue(all(x['state']=='delivered' and x['delivered_s']>=x['generated_s'] for x in v['samples']))
        w=self.simulate(phase_policy='staggered')
        self.assertEqual(v['summary']['generated_bytes'],w['summary']['generated_bytes'])
        self.assertLess(w['summary']['delay']['max_s'],v['summary']['delay']['max_s'])
        self.assertLess(w['summary']['max_node_backlog_bytes'],v['summary']['max_node_backlog_bytes'])

    def test_observation_and_send_offsets_separate(self):
        v=self.simulate(phase_policy='staggered_send',send_spread_s=20)
        self.assertEqual(set(v['resolved_phase_offsets_s'].values()),{0})
        self.assertEqual(v['resolved_send_offsets_s'],{'1':0,'2':5,'3':10,'6':15})
        self.assertEqual(v['summary']['generated_samples'],16)
        first=next(f for f in v['frames'] if any(c['source_id']==2 for c in f['chunks']))
        self.assertGreaterEqual(first['data_start_s'],5)
        a=self.simulate(phase_policy='explicit',phase_offsets_s={'1':1,'2':2,'3':3,'6':4})
        self.assertEqual(a['resolved_phase_offsets_s']['3'],3)
        self.assertTrue(all(p==0 for p in a['resolved_send_offsets_s'].values()))

    def test_aggregation_reduces_frames_and_preserves_payload(self):
        a=self.simulate(); b=self.simulate(aggregation_window_s=10)
        self.assertEqual(a['summary']['delivered_bytes'],b['summary']['delivered_bytes'])
        self.assertLess(b['summary']['data_frames_started'],a['summary']['data_frames_started'])
        self.assertTrue(any(f['src']==3 and len({c['source_id'] for c in f['chunks']})>1 for f in b['frames']))
        for f in b['frames']:
            self.assertEqual(sum(c['bytes'] for c in f['chunks']),f['payload_bytes'])
        m=default_model(self.report);m['packing']='ideal_full_payload'
        c=evaluate(self.report,self.relay(),m,default_settings())
        self.assertEqual(c['frames'],a['frames'])  # mean packing is not a schedule

    def test_resource_non_overlap_and_pacing(self):
        v=self.simulate(aggregation_window_s=10)
        resource={}; tx={}
        for f in v['frames']:
            for k in [(f['src'],f['radio_group']),(f['dst'],f['radio_group']),('channel',f['channel_group'])]:
                self.assertGreaterEqual(f['data_start_s']+1e-9,resource.get(k,0))
                resource[k]=f['exchange_end_s']
            spacing=v['capacity_model']['profiles'][f['profile_id']]['tx_start_interval_ms']/1000
            for n,t in [(f['src'],f['data_start_s']),(f['dst'],f['ack_start_s'])]:
                if t is not None:
                    k=(n,f['radio_group']);self.assertGreaterEqual(t+1e-9,tx.get(k,0));tx[k]=t+spacing
        for r in v['radios']:
            self.assertLessEqual(r['occupancy_pct'],r['reserved_pct']+1e-9)
            self.assertLessEqual(r['reserved_pct'],100+1e-9)
        self.assertAlmostEqual(sum(r['tx_seconds'] for r in v['radios']),sum(c['airtime_seconds'] for c in v['channels']))

    def test_fragmentation_and_store_forward(self):
        m=default_model(self.report)
        for r in m['profiles'].values(): r['payload_limit_bytes']=16
        v=evaluate(self.report,self.relay(),m,default_settings())
        frames=[f for f in v['frames'] if any(c['sample_id']==1 for c in f['chunks'])]
        inbound=[f for f in frames if f['src']==1];outbound=[f for f in frames if f['src']==3]
        self.assertEqual(len(inbound),2);self.assertGreaterEqual(len(outbound),1)
        self.assertGreaterEqual(outbound[0]['data_start_s'],inbound[-1]['exchange_end_s'])
        self.assertTrue(all(f['payload_bytes']<=16 for f in v['frames']))

    def test_pending_and_unassigned_no_false_failure(self):
        a=self.relay();a['selections']['6']=None
        m=default_model(self.report);m['profiles'][LORA]['tx_start_interval_ms']=600000
        s=default_settings();s['duration_s']=5
        v=evaluate(self.report,a,m,s);q=v['summary']
        self.assertEqual(q['generated_samples'],4);self.assertEqual(q['unassigned_samples'],1)
        self.assertGreater(q['pending_samples'],0)
        self.assertEqual(q['generated_bytes'],q['delivered_bytes']+q['pending_bytes']+q['unassigned_bytes'])
        self.assertEqual(sum(r['backlog_bytes'] for r in v['nodes']),q['pending_bytes'])
        self.assertEqual(sum(x['payload_bytes'] for x in v['samples'] if x['state']=='pending'),q['pending_bytes'])
        for r in v['nodes']:self.assertEqual(r['backlog'][-1],[5,r['backlog_bytes']])
        # A local send hold extending past the horizon is pending, not absent.
        w=self.simulate(duration_s=1,phase_policy='staggered_send',send_spread_s=20)
        self.assertEqual(w['summary']['generated_samples'],4)
        self.assertGreaterEqual(w['summary']['pending_samples'],3)

    def test_validation_limits_and_missing_models(self):
        a=self.relay();m=default_model(self.report);del m['profiles'][LORA]
        with self.assertRaisesRegex(ValueError,'every assigned link'):evaluate(self.report,a,m)
        for settings in (dict(duration_s=float('nan')),dict(aggregation_window_s=-1),dict(phase_policy='explicit'),dict(send_spread_s=4000)):
            with self.assertRaises(ValueError):self.simulate(**settings)
        r=copy.deepcopy(self.raw);r['network']['nodes'][0]['demand']['interval_s']=.1
        report=plan(r,self.profiles,FlatDEM(),'synthetic_test');s=default_settings();s['duration_s']=86400
        with self.assertRaisesRegex(ValueError,'budget exceeded'):evaluate(report,first_candidates(report),settings=s)
        a=assignment(self.report,{str(d['source_id']):None for d in self.report['demands']})
        v=evaluate(self.report,a);self.assertEqual(v['summary']['unassigned_samples'],16);self.assertEqual(v['frames'],[])

    def test_api_replay_cli_no_dem(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);name='20261207T050000Z-abcdef01';dest=root/'network'/name;dest.mkdir(parents=True)
            report=dest/'network-plan.json';report.write_text(json.dumps(self.report),encoding='utf-8')
            def fail():raise AssertionError('Temporal must not access DEM')
            server=SimpleNamespace(output=root,dem_factory=fail);a=self.relay();s=default_settings();s['aggregation_window_s']=10
            v=handle(server,'/api/network-plan/temporal',dict(run_id=name,selections=a['selections'],settings=s))
            self.assertEqual(v,evaluate(self.report,a,settings=s))
            with self.assertRaisesRegex(ValueError,'run ID'):handle(server,'/api/network-plan/temporal',dict(run_id='../x',selections=a['selections']))
            p=root/'saved.json';p.write_text(json.dumps(v),encoding='utf-8');out=root/'replay.json'
            main(['--report',str(report),'--assignment',str(p),'--out',str(out)])
            self.assertEqual(json.loads(out.read_text(encoding='utf-8')),v)
            with self.assertRaises(SystemExit):main(['--report',str(report),'--first','--out',str(out)])


if __name__=='__main__':unittest.main()
