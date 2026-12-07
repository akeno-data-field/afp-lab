import copy
import json
import math
import unittest
from pathlib import Path

from afp_lab.coverage import compute, inspect_cell, plan
from afp_lab.radio_coverage import compare, requests
from afp_lab.radio_profiles import validate_profile


class FlatDEM:
    def sample(self, lat, lon):
        return 700.0


class TestMultiRadioCoverage(unittest.TestCase):
    def setUp(self):
        self.raw = dict(geography=dict(origin_lat=35.785, origin_lon=138.445,
                                      frequency_mhz=923, tx_dbm=13, sensitivity_dbm=-120,
                                      extra_loss_db=15, antenna_gain_db=0, profile_step_m=10),
                        nodes=[dict(id=1, lat=35.785, lon=138.445, antenna_m=10)], messages=[])
        self.request = dict(source_id=1, radius_m=1000, spacing_m=500,
                            receiver_antenna_m=10, stable_margin_db=10)
        path = Path(__file__).resolve().parents[1] / 'configs/radio_profiles/initial-comparison.json'
        self.profiles = json.loads(path.read_text(encoding='utf-8'))

    def test_legacy_lora_unchanged(self):
        a = compute(self.raw, self.request, FlatDEM(), 'synthetic_test')
        b = compute(self.raw, dict(self.request, radio_profile=self.profiles[0]), FlatDEM(), 'synthetic_test')
        self.assertEqual(a['cells'], b['cells'])
        self.assertEqual(a['summary'], b['summary'])
        self.assertNotIn('radio_profile', a['plan'])
        self.assertEqual(b['plan']['radio_profile']['status'], 'hypothesis')

    def test_frequency_and_sensitivity_on_same_geometry(self):
        before = copy.deepcopy((self.raw, self.request, self.profiles))
        report = compare(self.raw, self.request, self.profiles, FlatDEM(), 'synthetic_test')
        self.assertEqual(report['schema'], 'afp-radio-comparison-v1')
        lora, esp, lr = report['results']
        self.assertEqual(lora['plan']['source'], esp['plan']['source'])
        self.assertEqual(esp['plan']['size'], lr['plan']['size'])
        a, b, c = [r['cells'][2][4] for r in (lora, esp, lr)]
        self.assertAlmostEqual(a['rssi_dbm'] - b['rssi_dbm'], 20*math.log10(2412/923), places=2)
        self.assertEqual(b['rssi_dbm'], c['rssi_dbm'])
        self.assertAlmostEqual(c['margin_db'] - b['margin_db'], 4, places=3)
        self.assertEqual(inspect_cell(lr, 2, 4, FlatDEM())['link']['rssi_dbm'], c['rssi_dbm'])
        self.assertEqual((self.raw, self.request, self.profiles), before)

    def test_explicit_profile_does_not_change_legacy_geography(self):
        req = dict(self.request, radio_profile=self.profiles[1])
        p = plan(self.raw, req)
        self.assertEqual(p['settings']['frequency_mhz'], 2412)
        self.assertEqual(self.raw['geography']['frequency_mhz'], 923)
        self.assertEqual(plan(self.raw, self.request)['settings']['frequency_mhz'], 923)

    def test_validation(self):
        bad = copy.deepcopy(self.profiles[1]); bad['settings']['frequency_mhz'] = 923
        with self.assertRaises(ValueError): validate_profile(bad)
        bad = copy.deepcopy(self.profiles[1]); del bad['settings']['tx_dbm']
        with self.assertRaises(ValueError): validate_profile(bad)
        bad = copy.deepcopy(self.profiles[1]); bad['settings']['tx_dbm'] = float('nan')
        with self.assertRaises(ValueError): validate_profile(bad)
        with self.assertRaises(ValueError): requests(self.raw, self.request, [self.profiles[0]]*2)
        with self.assertRaises(ValueError): plan(self.raw, dict(self.request, radio_profile=self.profiles[1], directional_power={'up':13,'down':13}))

    def test_preflight_before_dem(self):
        class NoDEM:
            def sample(self, lat, lon): raise AssertionError('DEM must not be accessed')
        bad = copy.deepcopy(self.profiles[1]); bad['technology'] = 'unknown'
        with self.assertRaises(ValueError):
            compare(self.raw, self.request, [self.profiles[0], bad], NoDEM(), 'synthetic_test')


if __name__ == '__main__':
    unittest.main()
