import copy
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import threading
import unittest
import urllib.request
import urllib.error

from afp_lab.radio_planner_api import default_profiles, handle, restore_point
from afp_lab.radio_coverage import compare


class FlatDEM:
    def __init__(self, tile='a'):
        self.provenance = {'fixture': {'sha256': tile}}

    def sample(self, lat, lon):
        return 700.0


class TestRadioPlannerAPI(unittest.TestCase):
    def setUp(self):
        self.raw = dict(geography=dict(origin_lat=35.785, origin_lon=138.445, profile_step_m=10),
                        nodes=[dict(id=1, lat=35.785, lon=138.445, antenna_m=10)], messages=[])
        self.options = dict(source_id=1, radius_m=100, spacing_m=50,
                            receiver_antenna_m=10, stable_margin_db=10)
        self.profiles = default_profiles()
        self.request = dict(config=self.raw, coverage=self.options, profiles=self.profiles)

    def point(self, report, profile=1):
        r = report['results'][profile]
        return dict(plan=r['plan'], row=2, col=4, cell=r['cells'][2][4],
                    source_kind=r['source_kind'], tiles=r['tiles'])

    def test_saved_report_matches_cli_and_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = SimpleNamespace(output=Path(tmp), dem_factory=FlatDEM, source_kind='synthetic_test')
            response = handle(server, '/api/radio-comparison', self.request)
            report = response['report']
            self.assertEqual(report, compare(self.raw, self.options, self.profiles, FlatDEM(), 'synthetic_test'))
            self.assertEqual(report, json.loads((Path(response['directory'])/'comparison.json').read_text(encoding='utf-8')))
            point = self.point(report)
            result = handle(server, '/api/radio-comparison/profile', point)
            self.assertEqual(result['link']['rssi_dbm'], point['cell']['rssi_dbm'])

    def test_restore_rejects_tampered_plan_cell_and_source(self):
        report = compare(self.raw, self.options, self.profiles, FlatDEM(), 'synthetic_test')
        point = self.point(report)
        for key, value in [('size', 999), ('profile_step_m', 1), ('model', 'other')]:
            bad = copy.deepcopy(point); bad['plan'][key] = value
            with self.assertRaises(ValueError): restore_point(bad, FlatDEM(), 'synthetic_test')
        bad = copy.deepcopy(point); bad['cell']['rssi_dbm'] += 1
        with self.assertRaisesRegex(ValueError, 'frozen prediction'): restore_point(bad, FlatDEM(), 'synthetic_test')
        bad = copy.deepcopy(point); bad['plan']['source']['x'] += 10
        with self.assertRaisesRegex(ValueError, 'geometry mismatch'): restore_point(bad, FlatDEM(), 'synthetic_test')
        for row, col in [(-1, 0), (2, 2), (0, 0)]:
            with self.assertRaises(ValueError): restore_point(dict(point, row=row, col=col), FlatDEM(), 'synthetic_test')
        with self.assertRaisesRegex(ValueError, 'Terrain source'): restore_point(point, FlatDEM(), 'gsi_dem')

    def test_restore_checks_tile_provenance(self):
        report = compare(self.raw, self.options, self.profiles, FlatDEM(), 'gsi_dem')
        point = self.point(report)
        self.assertEqual(restore_point(point, FlatDEM(), 'gsi_dem')['link']['rssi_dbm'], point['cell']['rssi_dbm'])
        with self.assertRaisesRegex(ValueError, 'DEM cache differs'): restore_point(point, FlatDEM('b'), 'gsi_dem')

    def test_preflight_before_dem_factory(self):
        def no_dem(): raise AssertionError('DEM must not be created')
        server = SimpleNamespace(dem_factory=no_dem)
        request = copy.deepcopy(self.request); request['profiles'][1]['settings']['frequency_mhz'] = 923
        with self.assertRaises(ValueError): handle(server, '/api/radio-comparison', request)
        request = copy.deepcopy(self.request)
        request['profiles'] = [dict(self.profiles[0], id=f'p-{i}') for i in range(8)]
        request['coverage'].update(radius_m=15000, spacing_m=500)
        with self.assertRaisesRegex(ValueError, '12 million'): handle(server, '/api/radio-comparison', request)

    def test_http_comparison_and_security(self):
        from afp_lab.planner import PlannerServer
        with tempfile.TemporaryDirectory() as tmp, PlannerServer(('127.0.0.1', 0), tmp, Path(tmp)/'out',
                dem_factory=FlatDEM, source_kind='synthetic_test', config=self.raw) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                def post(path, data, token=server.token):
                    req = urllib.request.Request(server.origin+path, data=json.dumps(data).encode(),
                        headers={'Content-Type':'application/json','Origin':server.origin,'X-AFP-Token':token})
                    with urllib.request.urlopen(req) as response: return json.load(response)
                for path in ('/api/radio-profiles','/multi_radio.js','/'):
                    with urllib.request.urlopen(server.origin+path) as response:
                        data = response.read()
                        self.assertTrue(data)
                        if path == '/': self.assertIn(b'/multi_radio.js', data)
                        if path == '/api/radio-profiles': self.assertEqual(json.loads(data), self.profiles)
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    post('/api/radio-comparison', self.request, 'invalid')
                self.assertEqual(cm.exception.code, 403); cm.exception.close()
                result = post('/api/radio-comparison', self.request)
                point = self.point(result['report'])
                self.assertEqual(post('/api/radio-comparison/profile', point)['link']['rssi_dbm'], point['cell']['rssi_dbm'])
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    post('/api/radio-comparison/profile', dict(point, row=-1))
                self.assertEqual(cm.exception.code, 400); cm.exception.close()
            finally:
                server.shutdown(); thread.join()
