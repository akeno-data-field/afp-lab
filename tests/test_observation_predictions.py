"""Measured evidence stays immutable while environment hypotheses are evaluated."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from afp_lab import observation_predictions as predictions
from afp_lab import survey_overlay as overlay
from afp_lab.environment import EnvironmentContext, EnvironmentError, normalize_environment, normalize_propagation, P2108_MODEL, SURFACE_MODEL
from afp_lab.formats import field_document
from tests.test_survey_overlay import archive, CONFIG, SOURCE, FlatDEM, profiles

RUN = '20260101T000000Z-1234abcd'


def source_ref(report):
    return {'run_id': RUN, 'report_sha256': overlay.fingerprint(report)}


def omit_extra(profile_values):
    return {p['id']: {'settings': copy.deepcopy(p['settings']), 'action': 'omit',
                     'basis': 'unspecified', 'note': 'Synthetic comparison excludes configured extra loss.'}
            for p in profile_values if p['settings']['extra_loss_db'] != 0}


def p2108_config():
    value = copy.deepcopy(CONFIG)
    value['environment'] = normalize_environment()
    clutter = {'type': 'OPEN_RURAL', 'reference_height_m': 10., 'street_width_m': 27.,
               'basis': 'standard_default', 'note': 'Synthetic test assumption'}
    value['environment']['sites'] = {'1': {'clutter': copy.deepcopy(clutter)}}
    value['environment']['receiver_clutter'] = copy.deepcopy(clutter)
    value['propagation'] = normalize_propagation({'schema': 'afp-propagation-v1', 'model_id': P2108_MODEL})
    value['propagation']['extra_loss_policy'] = omit_extra(profiles())
    return value


class ObservationPredictionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.server = SimpleNamespace(output=self.root, cache=self.root / 'cache', offline=True,
                                      dem_factory=FlatDEM, source_kind='synthetic_test')
        self.raw = archive()
        self.original = overlay.import_report(self.raw, 'ride', SOURCE)

    def tearDown(self):
        self.temporary.cleanup()

    def save_original(self, report=None):
        report = self.original if report is None else report
        destination = self.root / 'observation-overlays' / RUN
        overlay.save_report(destination, self.raw, report)
        return destination

    def request(self, report=None, **overrides):
        report = self.original if report is None else report
        return {**source_ref(report), 'config': field_document(CONFIG), 'source_id': 1,
                'antenna_m': 1.5, 'profiles': profiles(), **overrides}

    def evaluate(self, report=None, config=CONFIG, **overrides):
        report = self.original if report is None else report
        arguments = {'source_id': 1, 'antenna_m': 1.5, 'profiles': profiles(),
                     'source_ref': source_ref(report), 'dem': FlatDEM(), 'source_kind': 'synthetic_test'}
        arguments.update(overrides)
        return predictions.predict_report(report, config, **arguments)

    def test_new_report_keeps_old_prediction_and_measured_archive_byte_for_byte(self):
        self.original['rows'][0]['prediction'] = {'rssi_dbm': -123.456, 'legacy_fixture': True}
        self.original['prediction_context'] = {'legacy_fixture': True}
        source = self.save_original()
        saved_bytes = (source / 'observation.json').read_bytes()
        before = copy.deepcopy(self.original)
        response = predictions.handle(self.server, predictions.PREDICTION_ROUTES[0], self.request())
        self.assertEqual(self.original, before)
        self.assertEqual((source / 'observation.json').read_bytes(), saved_bytes)
        self.assertEqual((source / 'original.zip').read_bytes(), self.raw)
        report = response['report']
        self.assertEqual(report['schema'], 'afp-observation-predictions-v2')
        self.assertEqual(report['source_ref'], source_ref(self.original))
        self.assertEqual(response['report_sha256'], overlay.fingerprint(report))
        self.assertNotEqual(response['run_id'], RUN)
        self.assertEqual(Path(response['directory']).parent.name, 'observation-predictions')
        self.assertEqual([p.name for p in Path(response['directory']).iterdir()], ['predictions.json'])
        self.assertEqual([row['row_id'] for row in report['rows']], [r['row_id'] for r in self.original['rows']])
        self.assertTrue(all(set(row) == {'row_id', 'prediction'} for row in report['rows']))
        self.assertEqual(report['summary']['predicted'], 3)
        self.assertTrue(report['prediction_context']['source_matches_measurement'])
        self.assertEqual(report['prediction_context']['power_assumption'], 'symmetric_profile_tx')
        self.assertGreater(report['execution_metrics']['geometry_samples'], 0)
        self.assertEqual(report['execution_metrics']['evaluated_links'], 3)
        self.assertEqual(report['request_snapshot']['field_document']['schema_version'], 2)
        self.assertIn('loss_breakdown', report['rows'][0]['prediction'])
        self.assertIn('physical_geometry', report['rows'][0]['prediction'])

    def test_open_is_exact_and_has_no_provider_or_native_dependency(self):
        self.save_original()
        saved = predictions.handle(self.server, predictions.PREDICTION_ROUTES[0], self.request())
        ref = {'run_id': saved['run_id'], 'report_sha256': saved['report_sha256']}
        with patch.object(predictions.planning, 'get_environment', side_effect=AssertionError('open created a provider')), \
             patch('afp_lab.clutter_p2108.ensure_available', side_effect=AssertionError('open loaded native')):
            opened = predictions.handle(self.server, predictions.PREDICTION_ROUTES[1], ref)
        self.assertEqual(saved, opened)
        with self.assertRaisesRegex(ValueError, 'fingerprint'):
            predictions.handle(self.server, predictions.PREDICTION_ROUTES[1], {**ref, 'report_sha256': '0' * 64})

    def test_source_hash_includes_old_predictions_not_only_measurement_columns(self):
        self.original['rows'][0]['prediction'] = {'legacy': 1}
        self.save_original()
        different = copy.deepcopy(self.original)
        different['rows'][0]['prediction']['legacy'] = 2
        with patch.object(predictions.planning, 'get_environment', side_effect=AssertionError('hash failure did I/O')):
            with self.assertRaisesRegex(ValueError, 'fingerprint'):
                predictions.handle(self.server, predictions.PREDICTION_ROUTES[0],
                                   self.request(report_sha256=overlay.fingerprint(different)))
        self.assertFalse((self.root / 'observation-predictions').exists())

    def test_archive_hash_is_verified_before_prediction(self):
        destination = self.save_original()
        (destination / 'original.zip').write_bytes(b'changed archive')
        with self.assertRaisesRegex(ValueError, 'ZIP fingerprint'):
            predictions.handle(self.server, predictions.PREDICTION_ROUTES[0], self.request())
        self.assertFalse((self.root / 'observation-predictions').exists())

    def test_timeout_has_no_fabricated_rssi_or_residual_even_with_stale_values(self):
        # A historical file may contain stale fields. The saved source is kept;
        # only SUCCESS can contribute finite measured-minus-hypothesis values.
        self.original['rows'][1].update(uplink_rssi_dbm=-50., downlink_rssi_dbm=-60.)
        report = self.evaluate()
        timed_out = report['rows'][1]['prediction']
        self.assertIn('rssi_dbm', timed_out)  # A model prediction is still valid.
        self.assertEqual(timed_out['observed_minus_hypothesis_db'], {'up': None, 'down': None})
        self.assertEqual(self.original['rows'][1]['uplink_rssi_dbm'], -50.)
        successful = report['rows'][0]['prediction']
        self.assertAlmostEqual(successful['observed_minus_hypothesis_db']['up'],
                               round(-80 - successful['rssi_dbm'], 3))

    def test_moved_or_unbound_source_suppresses_all_residuals(self):
        for measured, expected in ((None, None), ({**SOURCE, 'antenna_m': 2.}, False),
                                   ({**SOURCE, 'id': 99}, False), ({**SOURCE, 'lat': 35.0001}, False)):
            with self.subTest(measured=measured):
                original = copy.deepcopy(self.original)
                original['source'] = measured
                report = self.evaluate(original)
                self.assertIs(report['prediction_context']['source_matches_measurement'], expected)
                for row in report['rows']:
                    self.assertNotIn('observed_minus_hypothesis_db', row['prediction'])

    def test_missing_coordinates_frequency_and_mismatch_do_not_invent_conditions(self):
        cases = [({'lat': None, 'lon': None}, 'missing_coordinates'),
                 ({'frequency_mhz': None}, 'recorded_frequency_unknown'),
                 ({'frequency_mhz': 923.}, 'profile_frequency_mismatch'),
                 ({'lat': 36.}, 'outside_field_extent'),
                 ({'lat': 35., 'lon': 139.}, 'separation_under_1m')]
        for change, expected in cases:
            original = copy.deepcopy(self.original)
            original['rows'][0].update(change)
            with self.subTest(change=change), patch.object(predictions.planning, 'get_environment',
                        side_effect=AssertionError('No comparable rows require no provider')):
                report = self.evaluate(original, profiles=profiles()[:1])
            self.assertEqual(report['rows'][0]['prediction']['unknown'], expected)
            self.assertEqual(report['rows'][1]['prediction']['unknown'], 'mode_not_evaluated')
            self.assertEqual(report['summary']['predicted'], 0)
            self.assertFalse(report['environment_snapshot']['resolved'])
            self.assertEqual(report['execution_metrics']['geometry_samples'], 0)

    def test_ground_unknown_retains_reason_and_attempted_work_without_residuals(self):
        class MissingDEM:
            provenance = {}
            def sample(self, lat, lon):
                raise ValueError('Offline cache missing synthetic fixture')
        report = self.evaluate(dem=MissingDEM())
        for row in report['rows']:
            self.assertEqual(row['prediction']['unknown'], 'ground_nodata')
            self.assertNotIn('rssi_dbm', row['prediction'])
            self.assertNotIn('observed_minus_hypothesis_db', row['prediction'])
        self.assertEqual(report['execution_metrics']['unknown_links'], 3)
        self.assertEqual(report['execution_metrics']['geometry_samples'], 3)
        self.assertEqual(report['summary']['unknown_reasons'], {'ground_nodata': 3})

    def test_native_dependency_failure_aborts_before_data_access_and_creates_no_report(self):
        source = self.save_original()
        before = (source / 'observation.json').read_bytes()
        with patch('afp_lab.clutter_p2108.ensure_available',
                   side_effect=EnvironmentError('dependency_unavailable', 'fixture native unavailable')), \
             patch.object(predictions.planning, 'get_environment', side_effect=AssertionError('data opened first')):
            with self.assertRaises(EnvironmentError) as caught:
                predictions.handle(self.server, predictions.PREDICTION_ROUTES[0],
                                   self.request(config=field_document(p2108_config())))
        self.assertEqual(caught.exception.code, 'dependency_unavailable')
        self.assertEqual((source / 'observation.json').read_bytes(), before)
        self.assertFalse((self.root / 'observation-predictions').exists())

    def test_all_requested_profiles_are_validated_before_geometry(self):
        requested = profiles()
        requested[0]['settings']['frequency_mhz'] = 3500.
        requested[0]['settings']['extra_loss_db'] = 0.
        with patch.object(predictions.planning, 'get_environment', side_effect=AssertionError('early data access')):
            with self.assertRaises(EnvironmentError) as caught:
                self.evaluate(config=p2108_config(), profiles=requested)
        self.assertEqual(caught.exception.code, 'model_out_of_range')

    def test_run_budget_failure_does_not_persist_a_partial_prediction(self):
        self.save_original()
        context = EnvironmentContext(normalize_environment(), FlatDEM(), geometry_limit=3)
        with patch.object(predictions.planning, 'get_environment', return_value=context):
            with self.assertRaises(EnvironmentError) as caught:
                predictions.handle(self.server, predictions.PREDICTION_ROUTES[0], self.request())
        self.assertEqual(caught.exception.code, 'computation_limit')
        self.assertFalse((self.root / 'observation-predictions').exists())

    def test_parameters_and_row_identity_are_checked_before_any_prediction(self):
        for options in ({'source_id': True}, {'source_id': 99}, {'antenna_m': 0}, {'profiles': []},
                        {'profiles': [profiles()[0], profiles()[0]]}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.evaluate(**options)
        original = copy.deepcopy(self.original)
        original['rows'][1]['row_id'] = original['rows'][0]['row_id']
        with self.assertRaisesRegex(ValueError, 'row ID'):
            self.evaluate(original)

    def test_open_rejects_a_future_report_schema_without_loading_dependencies(self):
        self.save_original()
        response = predictions.handle(self.server, predictions.PREDICTION_ROUTES[0], self.request())
        report = copy.deepcopy(response['report'])
        report['schema'] = 'afp-observation-predictions-v99'
        (Path(response['directory']) / 'predictions.json').write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, 'schema'):
            predictions.handle(self.server, predictions.PREDICTION_ROUTES[1],
                {'run_id': response['run_id'], 'report_sha256': overlay.fingerprint(report)})


@unittest.skipUnless(importlib.util.find_spec('rasterio'), 'Optional Rasterio is unavailable')
class RegisteredObservationPredictionTests(unittest.TestCase):
    def test_registered_dsm_uses_the_server_store_and_never_creates_gsi(self):
        import numpy as np
        from rasterio.transform import from_origin
        from afp_lab.surface_import import register_dataset
        from tests.test_surface_import import draft_for, write_raster
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = root / 'raster-store'
            data = np.full((400, 400), 100., dtype='float64')
            surface = data.copy()
            surface[189:191, :] = 112.
            transform = from_origin(138.99, 35.01, .00005, .00005)
            ground_path = write_raster(root / 'dem.tif', data, transform=transform)
            surface_path = write_raster(root / 'dsm.tif', surface, transform=transform)
            registered = register_dataset(draft_for(ground_path, surface_path), store)
            cfg = copy.deepcopy(CONFIG)
            cfg['environment'] = {'schema': 'afp-environment-v1', 'ground': {
                'kind': 'registered_dem', 'dataset_id': registered['dataset_id'],
                'revision_sha256': registered['revision_sha256']}, 'surface': {'kind': 'dataset_surface'}}
            cfg['propagation'] = {'schema': 'afp-propagation-v1', 'model_id': SURFACE_MODEL,
                                  'extra_loss_policy': omit_extra(profiles())}
            def no_gsi():
                raise AssertionError('Registered environment must not create GSI')
            server = SimpleNamespace(output=root, environment_store=store,
                                     dem_factory=no_gsi, source_kind='gsi_dem')
            raw = archive()
            report = overlay.import_report(raw, 'ride', SOURCE)
            overlay.save_report(root / 'observation-overlays' / RUN, raw, report)
            result = predictions.handle(server, predictions.PREDICTION_ROUTES[0],
                {**source_ref(report), 'config': field_document(cfg), 'source_id': 1,
                 'antenna_m': 1.5, 'profiles': profiles()})['report']
            self.assertEqual(result['source_kind'], 'registered_raster')
            self.assertEqual(result['summary']['predicted'], 3)
            self.assertFalse(result['rows'][0]['prediction']['los'])
            self.assertEqual(result['rows'][0]['prediction']['model_id'], SURFACE_MODEL)
            self.assertEqual(result['environment_snapshot']['config']['ground']['revision_sha256'],
                             registered['revision_sha256'])
            self.assertGreater(result['execution_metrics']['geometry_samples'], 0)


class NativeObservationPredictionTests(unittest.TestCase):
    def test_p2108_native_prediction_saves_both_terminal_losses_and_implementation(self):
        from afp_lab.clutter_p2108 import ensure_available
        try:
            ensure_available()
        except EnvironmentError as exc:
            if exc.code == 'dependency_unavailable':
                self.skipTest('Optional proplib-p2108 native library is unavailable')
            raise
        original = overlay.import_report(archive(), 'ride', SOURCE)
        result = predictions.predict_report(original, field_document(p2108_config()), 1, 1.5,
            profiles()[:1], source_ref=source_ref(original), dem=FlatDEM(), source_kind='synthetic_test')
        value = result['rows'][0]['prediction']
        self.assertGreater(value['loss_breakdown']['clutter_tx_db'], 0)
        self.assertGreater(value['loss_breakdown']['clutter_rx_db'], 0)
        self.assertEqual(value['physical_geometry']['tx']['antenna_m'], 5)
        self.assertEqual(value['reference_geometry']['tx']['antenna_m'], 10)
        self.assertEqual(result['propagation_snapshot']['clutter_implementation']['package_version'], '1.1.0')
        self.assertEqual(result['execution_metrics']['evaluated_links'], 1)
        self.assertEqual(result['summary']['unknown_reasons'], {'mode_not_evaluated': 2})


if __name__ == '__main__':
    unittest.main()
