"""Offline exported network views describe the saved model and data accurately."""
import copy
import json
import re
import unittest
from unittest.mock import patch

from afp_lab.environment import (EnvironmentContext, normalize_environment, normalize_propagation,
                                TERRAIN_MODEL, SURFACE_MODEL, P2108_MODEL)
from afp_lab.network_plan import evaluate
from afp_lab.network_report import render
from tests.test_propagation import DirectionalSurface
from tests.test_survey_overlay import CONFIG, FlatDEM, profiles


class SavedDataset(DirectionalSurface):
    def snapshot(self):
        return {'dataset_id': 'registered-fixture', 'revision_sha256': 'a' * 64,
                'label': 'Synthetic DEM/DSM <script>fixture</script>',
                'source': 'Synthetic provider & local measurements', 'license': 'CC0 fixture'}


def report_for(model=TERRAIN_MODEL, *, modern=True, source_kind='synthetic_test'):
    config = copy.deepcopy(CONFIG)
    config['nodes'].append({'id': 2, 'lat': 35.001, 'lon': 139., 'antenna_m': 2., 'label': 'Synthetic receiver'})
    selected = profiles()[:1]
    selected[0]['settings']['extra_loss_db'] = 0.
    ident = selected[0]['id']
    config['network'] = {'margin_db': 0, 'nodes': [
        {'id': 1, 'role': 'sensor', 'profiles': [ident],
         'demand': {'bytes_per_sample': 32, 'interval_s': 60}},
        {'id': 2, 'role': 'collector', 'profiles': [ident]},
    ]}
    dem = FlatDEM()
    if modern:
        config['environment'] = normalize_environment()
        config['propagation'] = normalize_propagation({'schema': 'afp-propagation-v1', 'model_id': model})
        if source_kind == 'registered_raster':
            config['environment']['ground'] = {'kind': 'registered_dem', 'dataset_id': 'registered-fixture',
                                               'revision_sha256': 'a' * 64}
            config['environment']['surface'] = {'kind': 'dataset_surface'} if model == SURFACE_MODEL else None
            provider = SavedDataset()
            dem = EnvironmentContext(config['environment'], provider, provider)
        if model == P2108_MODEL:
            config['environment']['sites'] = {'1': {'clutter': {'type': 'OPEN_RURAL'}},
                                             '2': {'clutter': {'type': 'OPEN_RURAL'}}}
    # This fixture records explicit synthetic terminal corrections; rendering
    # tests must not require the optional native backend to generate a report.
    with patch('afp_lab.clutter_p2108.ensure_available', return_value={'fixture': 'synthetic implementation'}), \
         patch('afp_lab.clutter_p2108.height_gain', return_value=2.5):
        return evaluate(config, selected, dem, source_kind)


class NetworkReportTests(unittest.TestCase):
    def test_v1_and_v2_render_without_optional_dependencies(self):
        for report in (report_for(modern=False), report_for(), report_for(P2108_MODEL),
                       report_for(SURFACE_MODEL, source_kind='registered_raster')):
            with self.subTest(schema=report['schema'], model=report['plan']['model']), \
                 patch('afp_lab.raster_surface._rasterio', side_effect=AssertionError('View loaded Rasterio')), \
                 patch('afp_lab.clutter_p2108.ensure_available', side_effect=AssertionError('View loaded native')):
                html = render(report)
            encoded = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1)
            self.assertEqual(json.loads(encoded), report)
            self.assertNotIn('<script src=', html)

    def test_registered_surface_view_has_its_actual_provider_and_model(self):
        html = render(report_for(SURFACE_MODEL, source_kind='registered_raster'))
        self.assertIn('登録標高データ', html)
        self.assertIn('地表面を使う（DEM＋DSM）', html)
        self.assertIn('DEMを地面、DSMを建物・樹木を含む上面', html)
        self.assertIn('出典: Synthetic provider &amp; local measurements', html)
        self.assertIn('利用条件: CC0 fixture', html)
        self.assertIn('登録版: ' + 'a' * 64, html)
        self.assertNotIn('GSI DEM', html)
        self.assertNotIn('地形モデルによる予測', html)
        self.assertNotIn("unknown:'地形データ不足'", html)

    def test_registered_dem_view_does_not_claim_a_surface_was_used(self):
        html = render(report_for(TERRAIN_MODEL, source_kind='registered_raster'))
        self.assertIn('地形のみ（DEM）', html)
        self.assertIn('登録標高データ', html)
        self.assertNotIn('地表面を使う（DEM＋DSM）', html)
        self.assertNotIn('GSI DEM', html)

    def test_p2108_view_distinguishes_reference_heights_from_actual_los(self):
        html = render(report_for(P2108_MODEL))
        self.assertIn('周辺環境で補正（DEM＋P.2108）', html)
        self.assertIn('ITU-R P.2108 §3.1の両端補正', html)
        self.assertIn('計算用参照高さ', html)
        self.assertIn('見通し判定は実アンテナ位置', html)

    def test_gsi_and_synthetic_sources_are_distinct(self):
        gsi = render(report_for(source_kind='gsi_dem'))
        synthetic = render(report_for(source_kind='synthetic_test'))
        self.assertIn('GSI DEM（国土地理院標高タイル）', gsi)
        self.assertIn('国土地理院 標高タイルを加工', gsi)
        self.assertIn('人工標高データ', synthetic)
        self.assertIn('SYNTHETIC TEST DATA / NOT GSI', synthetic)
        self.assertNotIn('GSI DEM', synthetic)

    def test_untrusted_dataset_and_node_labels_are_escaped(self):
        report = report_for(SURFACE_MODEL, source_kind='registered_raster')
        report['plan']['nodes'][0]['label'] = '</script><script>alert(1)</script>'
        html = render(report)
        self.assertNotIn('<script>fixture</script>', html)
        self.assertNotIn('</script><script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;fixture&lt;/script&gt;', html)
        self.assertIn('\\u003c/script\\u003e', html)

    def test_unknown_report_model_or_source_is_rejected(self):
        for field, value in (('schema', 'afp-network-plan-v99'), ('source_kind', 'unknown-provider')):
            invalid = report_for()
            invalid[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                render(invalid)
        invalid = report_for(modern=False)
        invalid['plan']['model'] = P2108_MODEL
        with self.assertRaises(ValueError):
            render(invalid)
        invalid = report_for()
        invalid.pop('environment_snapshot')
        with self.assertRaises(ValueError):
            render(invalid)


if __name__ == '__main__':
    unittest.main()
