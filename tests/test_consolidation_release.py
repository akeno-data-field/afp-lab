"""Release gates: four-model integration, public examples and optional dependencies.
Synthetic terrain and test-double native adapter are not field calibration.
"""
import copy
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from afp_lab import clutter_p2108, environment_api
from afp_lab.coverage import plan
from afp_lab.diffraction_engines import DELTA
from afp_lab.ede_catalog import validate_profile
from afp_lab.environment import MODELS, P2108_MODEL, EnvironmentError
from afp_lab.field_config import load_field, encode_field_document
from afp_lab.radio_planner_api import default_profiles
from tests import test_environment_planning as ep

ROOT = Path(__file__).resolve().parents[1]


class PublicExampleTests(unittest.TestCase):
    def test_bundled_examples_require_no_private_dataset(self):
        for name in ('akeno-coverage', 'tatsuno-coverage'):
            with self.subTest(example=name):
                field = load_field(ROOT / 'configs' / 'geography' / (name + '.json'))
                self.assertEqual(field['environment']['ground'], {'kind': 'gsi_dem'})
                self.assertEqual(field['propagation']['diffraction_engine'], DELTA)
                self.assertEqual(field['geography']['extra_loss_db'], 0)
                opts = field['planner']['coverage']
                for profile in default_profiles():
                    result = plan(field, dict(opts, radio_profile=profile))
                    self.assertEqual(result['cell_count'], 81)
                    self.assertEqual(result['settings']['extra_loss_db'], 0)

    def test_corrected_bundled_source_profiles(self):
        base = ROOT / 'afp_lab' / 'environment_sources'
        def get(name):
            return validate_profile(json.loads((base / (name + '.json')).read_text(encoding='utf8')))['data']
        y = get('yamanashi-lp-dem-dsm2')
        self.assertIn('japan-pointcloud.s3.ap-northeast-1.amazonaws.com', y['hosts'])
        h = get('gsj-hyogo-dem-dsm')
        for c in h['catalogs']:
            self.assertTrue(c['asset_template'].startswith('https://tiles.gsj.jp/tiles/elev2/'))
        for p in (y, h):
            self.assertEqual(p['review_metadata']['mode'], 'relative')


@unittest.skipUnless(importlib.util.find_spec('rasterio'), 'Optional Rasterio is not installed')
class FourModelReleaseTests(unittest.TestCase):
    def setUp(self):
        self.fixture = ep.TestEnvironmentPlanning('test_field_envelope_roundtrip_and_unknown_versions')
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        values = self.fixture.values.copy()
        values[94:107, 108:112] += 10  # A narrow, off-source synthetic obstacle.
        self.config = self.fixture.change_surface(values)
        # All sites have explicit hypotheses, not an inferred rural default.
        self.config['environment']['sites'] = {str(n['id']): {'clutter': {'type': 'SUBURBAN'}}
                                              for n in self.config['nodes']}
        self.config['environment']['receiver_clutter'] = {'type': 'SUBURBAN'}
        self.config['propagation']['diffraction_engine'] = DELTA
        self.req = dict(config=encode_field_document(self.config), target='coverage',
                        coverage=self.fixture.options, profiles=self.fixture.profiles,
                        models=list(MODELS))

    def compare(self, req):
        return environment_api.handle(self.fixture.server(), '/api/environment/compare', req)['report']

    def verify_complete(self):
        for target in ('coverage', 'network'):
            req = dict(self.req, target=target)
            expected = {m: self.compare(dict(req, models=[m]))['results'][0] for m in MODELS}
            for order in (list(MODELS), list(reversed(MODELS))):
                got = self.compare(dict(req, models=order))
                self.assertEqual([r['model_id'] for r in got['results']], order)
                for entry in got['results']:
                    model = entry['model_id']
                    self.assertEqual(entry['state'], 'complete', entry.get('message'))
                    self.assertEqual(expected[model]['state'], 'complete')
                    self.assertEqual(entry['report'], expected[model]['report'])
                    if target == 'coverage':
                        for report in entry['report']['results']:
                            self.assertGreater(report['summary']['known'], 0)
                            self.assertEqual(report['plan']['propagation']['diffraction_engine'], DELTA)
                            if model == P2108_MODEL:
                                known = [c for row in report['cells'] for c in row if c and not c.get('unknown')]
                                self.assertTrue(any(c['loss_breakdown']['clutter_tx_db'] > 0 for c in known))

    def test_four_models_with_explicit_test_double(self):
        # This checks orchestration only. The native numerical gate is separate.
        with patch.object(clutter_p2108, 'ensure_available', return_value={'fixture': 'test double'}), \
             patch.object(clutter_p2108, 'height_gain', return_value=3.0):
            self.verify_complete()

    def test_four_models_with_native_p2108(self):
        try:
            clutter_p2108.ensure_available()
        except EnvironmentError as exc:
            if exc.code == 'dependency_unavailable':
                self.skipTest('Native P.2108 unavailable; native four-model gate not passed')
            raise
        self.verify_complete()

    def test_missing_clutter_does_not_hide_other_models(self):
        req = copy.deepcopy(self.req)
        req['config']['data']['environment']['receiver_clutter'] = None
        result = self.compare(req)
        for entry in result['results']:
            if entry['model_id'] == P2108_MODEL:
                self.assertEqual((entry['state'], entry['reason']), ('unavailable', 'clutter_context_missing'))
            else:
                self.assertEqual(entry['state'], 'complete', entry.get('message'))
