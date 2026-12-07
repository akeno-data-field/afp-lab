import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from afp_lab.network_plan import evaluate as plan
from afp_lab.network_flow import assignment, first_candidates
from afp_lab.network_capacity import default_model, evaluate, main
from afp_lab.network_planner_api import handle

ROOT = Path(__file__).resolve().parents[1]
LORA = 'lora-jp-hypothesis'
NORMAL = 'esp-now-hypothesis'
LR = 'esp-now-lr-hypothesis'


class FlatDEM:
    def sample(self, lat, lon): return 700.0


class TestNetworkCapacity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        cls.profiles = json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))
        cls.report = plan(cls.raw, cls.profiles, FlatDEM(), 'synthetic_test')

    def choose(self, source, path, technologies):
        d = next(d for d in self.report['demands'] if d['source_id'] == source)
        return next(i for i, r in enumerate(d['alternatives']) if r['nodes'] == path and
                    [h['technology'] for h in r['links']] == technologies)

    def relay_assignment(self):
        selected = {'1':self.choose(1,[1,3,5],['esp_now_lr','lora']),
                    '2':self.choose(2,[2,3,5],['esp_now','lora']),
                    '3':self.choose(3,[3,5],['lora']), '6':self.choose(6,[6,5],['lora'])}
        return assignment(self.report, selected)

    def test_frame_math_fragmentation_and_ack(self):
        m = default_model(self.report); m['profiles'][LORA]['payload_limit_bytes'] = 16
        r = evaluate(self.report, self.relay_assignment(), m)
        link = next(l for l in r['links'] if (l['src'],l['dst']) == (3,5))
        # N1/N3 32 B/300 s; N2 64 B/60 s. Separate sample fragmentation.
        frames = 2*12 + 2*12 + 4*60
        self.assertEqual(link['data_frames_per_hour'], frames)
        self.assertEqual(link['ack_frames_per_hour'], frames)
        payload = 32*12 + 32*12 + 64*60
        self.assertAlmostEqual(link['data_airtime_s_per_hour'], (payload+frames*12)*8/2400 + frames*.1)
        self.assertAlmostEqual(link['ack_airtime_s_per_hour'], frames*(8*8/2400 + .1))
        m['profiles'][LORA]['ack_wire_bytes'] = m['profiles'][LORA]['ack_fixed_ms'] = 0
        r = evaluate(self.report, self.relay_assignment(), m)
        self.assertTrue(all(l['ack_frames_per_hour']==0 for l in r['links'] if l['profile_id']==LORA))

    def test_shared_wifi_half_duplex_and_channel_count_once(self):
        r = evaluate(self.report, self.relay_assignment())
        wifi = next(n for n in r['radios'] if (n['node_id'], n['radio_group']) == (3,'wifi'))
        self.assertEqual(wifi['profile_ids'], [NORMAL, LR])
        self.assertEqual(wifi['tx_frames_per_hour'], 72)
        self.assertEqual(wifi['rx_frames_per_hour'], 72)
        self.assertAlmostEqual(wifi['occupancy_pct'], (wifi['tx_seconds_per_hour']+wifi['rx_seconds_per_hour'])/36)
        self.assertAlmostEqual(sum(n['tx_seconds_per_hour'] for n in r['radios']), sum(c['airtime_seconds_per_hour'] for c in r['channels']))
        self.assertAlmostEqual(sum(n['rx_seconds_per_hour'] for n in r['radios']), sum(c['airtime_seconds_per_hour'] for c in r['channels']))
        self.assertAlmostEqual(sum(c['airtime_seconds_per_hour'] for c in r['channels']),sum(l['data_airtime_s_per_hour']+l['ack_airtime_s_per_hour'] for l in r['links']))

    def test_ideal_packing_is_lower_bound_and_route_switch(self):
        a = self.relay_assignment(); m = default_model(self.report)
        before = copy.deepcopy((self.report,a,m))
        baseline = evaluate(self.report,a,m)
        self.assertEqual((self.report,a,m),before)
        m['packing']='ideal_full_payload'; packed=evaluate(self.report,a,m)
        self.assertEqual(packed['flow_summary'],baseline['flow_summary'])
        for x,y in zip(packed['links'],baseline['links']):
            self.assertLessEqual(x['data_frames_per_hour'],y['data_frames_per_hour'])
            self.assertLessEqual(x['data_airtime_s_per_hour']+x['ack_airtime_s_per_hour'],y['data_airtime_s_per_hour']+y['ack_airtime_s_per_hour'])
        a['selections']['2']=self.choose(2,[2,5],['lora'])
        direct=evaluate(self.report,a)
        self.assertEqual(direct['flow_summary']['collector_ingress_bps'],baseline['flow_summary']['collector_ingress_bps'])
        self.assertLess(direct['flow_summary']['hop_payload_bps'],baseline['flow_summary']['hop_payload_bps'])

    def test_spacing_separate_and_overload(self):
        m=default_model(self.report); m['profiles'][LORA]['tx_start_interval_ms']=600000
        r=evaluate(self.report,first_candidates(self.report),m)
        self.assertGreater(r['summary']['max_tx_spacing_load_pct'],100)
        self.assertLess(r['summary']['max_radio_occupancy_pct'],100)
        self.assertEqual(r['summary']['state'],'over_budget')
        m['profiles'][LORA]['bit_rate_bps']=1
        r=evaluate(self.report,first_candidates(self.report),m)
        self.assertGreater(r['summary']['max_radio_occupancy_pct'],100)
        self.assertGreater(r['summary']['max_channel_airtime_load_pct'],100)
        m=default_model(self.report);m['planning_limit_pct']=1
        r=evaluate(self.report,first_candidates(self.report),m)
        self.assertEqual(r['summary']['state'],'above_planning_limit')

    def test_missing_model_and_unassigned(self):
        m=default_model(self.report);del m['profiles'][LORA]
        a=first_candidates(self.report);r=evaluate(self.report,a,m)
        self.assertEqual(r['summary']['state'],'incomplete')
        self.assertFalse(r['summary']['complete_for_assigned_links'])
        self.assertTrue(any(l['model_state']=='unknown' and 'data_frames_per_hour' not in l for l in r['links']))
        empty=evaluate(self.report,assignment(self.report,{k:None for k in a['selections']}),m)
        self.assertEqual(empty['summary']['state'],'no_assigned_links')
        self.assertEqual(empty['radios'],[])
        self.assertIsNone(empty['summary']['max_radio_occupancy_pct'])
        self.assertAlmostEqual(empty['summary']['unassigned_payload_bps'],10.88)

    def test_validate_model_and_fingerprint(self):
        a=first_candidates(self.report);m=default_model(self.report)
        for k,v in [('bit_rate_bps',0),('payload_limit_bytes',True),('ack_fixed_ms',float('nan')),('radio_group','bad group'),('source','')]:
            bad=copy.deepcopy(m);bad['profiles'][LORA][k]=v
            with self.assertRaises(ValueError):evaluate(self.report,a,bad)
        bad=copy.deepcopy(m);bad['profiles']['absent']=bad['profiles'][LORA]
        with self.assertRaises(ValueError):evaluate(self.report,a,bad)
        bad=copy.deepcopy(a);bad['plan_sha256']='changed'
        with self.assertRaises(ValueError):evaluate(self.report,bad,m)
        r=copy.deepcopy(self.report);r['demands'][0]['demand']['bytes_per_sample']+=1
        with self.assertRaisesRegex(ValueError,'differs'):evaluate(r,first_candidates(r),m)

    def test_cli_replay_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);r=p/'plan.json';r.write_text(json.dumps(self.report));a=p/'a.json';b=p/'b.json'
            main(['--report',str(r),'--first','--out',str(a)])
            main(['--report',str(r),'--assignment',str(a),'--out',str(b)])
            self.assertEqual(a.read_bytes(),b.read_bytes())
            with self.assertRaises(SystemExit):main(['--report',str(r),'--first','--out',str(a)])

    def test_local_api_no_dem_and_explicit_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);name='20261207T050000Z-abcdef01';dest=root/'network'/name;dest.mkdir(parents=True)
            (dest/'network-plan.json').write_text(json.dumps(self.report))
            def fail():raise AssertionError('Capacity must not access DEM')
            server=SimpleNamespace(output=root,dem_factory=fail)
            a=first_candidates(self.report);m=default_model(self.report);m['packing']='ideal_full_payload'
            self.assertEqual(handle(server,'/api/network-plan/capacity',dict(run_id=name,selections=a['selections'],model=m)),evaluate(self.report,a,m))
            with self.assertRaisesRegex(ValueError,'run ID'):
                handle(server,'/api/network-plan/capacity',dict(run_id='../bad',selections=a['selections']))


if __name__=='__main__':unittest.main()
