"""Saved model contracts must not silently fall back to terrain-only execution."""
import copy
import unittest
from unittest.mock import patch

from afp_lab.coverage import compute, inspect_cell
from afp_lab.environment import normalize_environment, normalize_propagation, SURFACE_MODEL
from afp_lab.field_config import check_field
from afp_lab.network_plan import evaluate as evaluate_network
from afp_lab.network_planner_api import restore_link
from afp_lab.radio_coverage import compare
from tests.test_survey_overlay import CONFIG, FlatDEM, profiles


OPTIONS = {'source_id': 1, 'radius_m': 100, 'spacing_m': 100,
           'receiver_antenna_m': 1.5, 'stable_margin_db': 10}


def configured():
    config = copy.deepcopy(CONFIG)
    config['environment'] = normalize_environment()
    config['propagation'] = normalize_propagation()
    return config


class EnvironmentContractTests(unittest.TestCase):
    def test_v1_coverage_unknown_or_surface_model_is_rejected_before_resampling(self):
        saved = compute(CONFIG, OPTIONS, FlatDEM(), 'synthetic_test')
        for model in ('unrecognized-model-v99', SURFACE_MODEL):
            invalid = copy.deepcopy(saved)
            invalid['plan']['model'] = model
            with self.subTest(model=model), \
                 patch('afp_lab.coverage.link', side_effect=AssertionError('Unsupported saved model was executed')):
                with self.assertRaises(ValueError):
                    inspect_cell(invalid, 0, 1, FlatDEM())

    def test_v2_coverage_requires_model_settings_and_both_snapshots(self):
        saved = compute(configured(), OPTIONS, FlatDEM(), 'synthetic_test')
        mutations = []
        for field in ('environment_snapshot', 'propagation_snapshot'):
            missing = copy.deepcopy(saved)
            missing.pop(field)
            mutations.append((f'missing {field}', missing))
        missing = copy.deepcopy(saved)
        missing['plan'].pop('propagation')
        mutations.append(('missing propagation', missing))
        mismatch = copy.deepcopy(saved)
        mismatch['plan']['model'] = SURFACE_MODEL
        mutations.append(('model differs from propagation', mismatch))
        for name, invalid in mutations:
            with self.subTest(name=name), \
                 patch('afp_lab.coverage.link', side_effect=AssertionError('Invalid saved model was executed')):
                with self.assertRaises(ValueError):
                    inspect_cell(invalid, 0, 1, FlatDEM())

    def test_v1_network_unknown_model_is_rejected_before_resampling(self):
        config = copy.deepcopy(CONFIG)
        config['nodes'].append({'id': 2, 'lat': 35.001, 'lon': 139., 'antenna_m': 5.})
        selected = profiles()[:1]
        ident = selected[0]['id']
        config['network'] = {'margin_db': 0, 'nodes': [
            {'id': 1, 'role': 'sensor', 'profiles': [ident],
             'demand': {'bytes_per_sample': 32, 'interval_s': 60}},
            {'id': 2, 'role': 'collector', 'profiles': [ident]},
        ]}
        report = evaluate_network(config, selected, FlatDEM(), 'synthetic_test')
        report['plan']['model'] = 'unrecognized-model-v99'
        with patch('afp_lab.network_planner_api.path_model',
                   side_effect=AssertionError('Unsupported saved network model was executed')):
            with self.assertRaises(ValueError):
                restore_link(report, 1, 2, ident, FlatDEM(), 'synthetic_test')

    def test_environment_comparison_rejects_unknown_source_kind_before_data_access(self):
        class NoDEM:
            def sample(self, lat, lon):
                raise AssertionError('Invalid source kind reached a provider')
        with self.assertRaises(ValueError):
            compare(configured(), OPTIONS, profiles()[:1], NoDEM(), 'unsupported-source')

    def test_gsi_attribution_is_present_in_the_new_radio_comparison(self):
        result = compare(configured(), OPTIONS, profiles()[:1], FlatDEM(), 'gsi_dem')
        self.assertEqual(result['results'][0]['source_kind'], 'gsi_dem')
        self.assertIn('国土地理院', result['results'][0]['attribution'])

    def test_explicit_null_environment_or_propagation_is_a_validation_error(self):
        for key in ('environment', 'propagation'):
            invalid = copy.deepcopy(CONFIG)
            invalid[key] = None
            with self.subTest(field=key), self.assertRaises(ValueError):
                check_field(invalid)


if __name__ == '__main__':
    unittest.main()
