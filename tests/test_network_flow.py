import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from afp_lab.network_plan import evaluate as plan
from afp_lab.network_flow import assignment, evaluate, first_candidates, main
from afp_lab.network_planner_api import handle

ROOT = Path(__file__).resolve().parents[1]


class FlatDEM:
    def sample(self, lat, lon): return 700.0


class TestNetworkFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        cls.profiles = json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))
        cls.report = plan(cls.raw, cls.profiles, FlatDEM(), 'synthetic_test')

    def choose(self, source, path, technologies):
        d = next(d for d in self.report['demands'] if d['source_id']==source)
        return next(i for i,r in enumerate(d['alternatives']) if r['nodes']==path and
                    [h['technology'] for h in r['links']]==technologies)

    def test_aggregate_and_conserve(self):
        before = copy.deepcopy(self.report)
        selected = {'1':self.choose(1,[1,3,5],['esp_now_lr','lora']),
                    '2':self.choose(2,[2,3,5],['esp_now','lora']),
                    '3':self.choose(3,[3,5],['lora']),
                    '6':self.choose(6,[6,5],['lora'])}
        flow = evaluate(self.report, assignment(self.report, selected))
        nodes = {n['id']:n for n in flow['nodes']}
        self.assertAlmostEqual(nodes[3]['incoming_bps'],256/300+512/60)
        self.assertAlmostEqual(nodes[3]['generated_bps'],256/300)
        self.assertAlmostEqual(nodes[3]['outgoing_bps'],10.24)
        link = next(l for l in flow['links'] if (l['src'],l['dst'])==(3,5))
        self.assertEqual(link['source_ids'],[1,2,3]); self.assertAlmostEqual(link['payload_bps'],10.24)
        self.assertAlmostEqual(flow['summary']['collector_ingress_bps'],10.88)
        self.assertAlmostEqual(flow['summary']['hop_payload_bps'],10.88+256/300+512/60)
        for n in nodes.values():
            self.assertAlmostEqual(n['incoming_bps']+n['generated_bps'],n['outgoing_bps']+n['collector_ingress_bps']+n['unassigned_local_bps'])
        self.assertEqual(self.report,before)
        selected['2']=self.choose(2,[2,5],['lora'])
        direct=evaluate(self.report,assignment(self.report,selected))
        self.assertAlmostEqual(direct['summary']['collector_ingress_bps'],10.88)
        self.assertAlmostEqual(flow['summary']['hop_payload_bps']-direct['summary']['hop_payload_bps'],512/60)

    def test_no_assignment_and_local_generation(self):
        selected=first_candidates(self.report)['selections'];selected['3']=None
        flow=evaluate(self.report,assignment(self.report,selected))
        n=next(n for n in flow['nodes'] if n['id']==3)
        self.assertAlmostEqual(n['unassigned_local_bps'],256/300)
        self.assertAlmostEqual(n['incoming_bps'],n['outgoing_bps'])
        empty=evaluate(self.report,assignment(self.report,{k:None for k in selected}))
        self.assertEqual(empty['links'],[]);self.assertEqual(empty['summary']['collector_ingress_bps'],0)
        self.assertAlmostEqual(empty['summary']['unassigned_payload_bps'],10.88)

    def test_missing_candidate_not_assigned(self):
        raw=copy.deepcopy(self.raw);raw['network']['margin_db']=40
        r=plan(raw,self.profiles,FlatDEM(),'synthetic_test')
        chosen=first_candidates(r); flow=evaluate(r,chosen)
        self.assertTrue(all(s['assignment_state']=='no_candidate' for s in flow['sources']))
        self.assertAlmostEqual(flow['summary']['no_candidate_payload_bps'],10.88)
        chosen['selections']['1']=0
        with self.assertRaises(ValueError):evaluate(r,chosen)

    def test_validation_and_fingerprint(self):
        a=first_candidates(self.report)
        for bad in [True,-1,999,0.0,'0']:
            b=copy.deepcopy(a);b['selections']['1']=bad
            with self.assertRaises(ValueError):evaluate(self.report,b)
        b=copy.deepcopy(a);b['selections'].pop('1')
        with self.assertRaises(ValueError):evaluate(self.report,b)
        b=copy.deepcopy(a);b['selections']['99']=0
        with self.assertRaises(ValueError):evaluate(self.report,b)
        r=copy.deepcopy(self.report);r['plan']['margin_db']+=1
        with self.assertRaisesRegex(ValueError,'SHA-256'):evaluate(r,a)

    def test_parallel_profiles_and_radio_totals(self):
        # Opposite directions on the same pair, as independent per-source paths.
        r=copy.deepcopy(self.report)
        def alternative(src,path,ids):
            edges=[]
            for a,b,p in zip(path,path[1:],ids):
                l=next(l for l in r['links'] if (l['a'],l['b'],l['profile_id'])==(min(a,b),max(a,b),p))
                self.assertEqual(l['state'],'eligible')
                edges.append(dict(src=a,dst=b,profile_id=p,technology=l['technology'],state='eligible',margin_db=l['margin_db']))
            d=next(d for d in r['demands'] if d['source_id']==src)
            d['alternatives']=[dict(nodes=path,collector_id=path[-1],links=edges,hops=len(edges),bottleneck_margin_db=min(l['margin_db'] for l in edges))]
        # N3's own data goes via N4; N2 goes via N4 then N3. Cross-direction demand is retained.
        alternative(3,[3,4,5],['esp-now-hypothesis','lora-jp-hypothesis'])
        alternative(2,[2,4,3,5],['lora-jp-hypothesis','esp-now-lr-hypothesis','lora-jp-hypothesis'])
        f=evaluate(r,first_candidates(r)); keys={(l['src'],l['dst'],l['profile_id']) for l in f['links']}
        self.assertIn((3,4,'esp-now-hypothesis'),keys);self.assertIn((4,3,'esp-now-lr-hypothesis'),keys)
        for n in f['nodes']:
            self.assertAlmostEqual(sum(x['tx_payload_bps'] for x in n['radios']),n['outgoing_bps'])
            self.assertAlmostEqual(sum(x['rx_payload_bps'] for x in n['radios']),n['incoming_bps'])

    def test_cli_replay_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);r=p/'plan.json';r.write_text(json.dumps(self.report));a=p/'a.json';b=p/'b.json'
            main(['--report',str(r),'--first','--out',str(a)])
            main(['--report',str(r),'--assignment',str(a),'--out',str(b)])
            self.assertEqual(a.read_bytes(),b.read_bytes())
            with self.assertRaises(SystemExit):main(['--report',str(r),'--first','--out',str(a)])

    def test_local_api_uses_saved_report_without_dem(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); name='20261207T050000Z-abcdef01';dest=root/'network'/name;dest.mkdir(parents=True)
            (dest/'network-plan.json').write_text(json.dumps(self.report))
            def fail(): raise AssertionError('Flow must not access DEM')
            server=SimpleNamespace(output=root,dem_factory=fail)
            a=first_candidates(self.report)
            f=handle(server,'/api/network-plan/flow',dict(run_id=name,selections=a['selections']))
            self.assertEqual(f,evaluate(self.report,a))
            with self.assertRaisesRegex(ValueError,'run ID'):
                handle(server,'/api/network-plan/flow',dict(run_id='../bad',selections=a['selections']))
            with self.assertRaises(ValueError):
                handle(server,'/api/network-plan/flow',dict(run_id=name,selections={}))


if __name__=='__main__':unittest.main()
