"""Registered synthetic GeoTIFFs through public planning and saved-report APIs."""
import copy
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from afp_lab.coverage import compute, inspect_cell
from afp_lab.environment import SURFACE_MODEL, TERRAIN_MODEL, P2108_MODEL, resolve_environment
from afp_lab.field_config import decode_field_document, encode_field_document
from afp_lab.formats import field_document
from afp_lab.network_design import subset_report
from afp_lab.network_flow import evaluate as evaluate_flow, fingerprint, first_candidates
from afp_lab.network_plan import evaluate as evaluate_network
from afp_lab.network_planner_api import handle as network_handle, restore_link
from afp_lab.radio_coverage import compare
from afp_lab.radio_planner_api import default_profiles, handle as radio_handle
from afp_lab.surface_import import register_dataset
from afp_lab.terrain import EARTH, latlon
from tests.test_surface_import import draft_for, write_raster

HAS_RASTERIO = importlib.util.find_spec('rasterio') is not None


@unittest.skipUnless(HAS_RASTERIO, 'Optional Rasterio is not installed')
class TestEnvironmentPlanning(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from affine import Affine
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)
        self.store = self.root / 'datasets'
        self.lat0, self.lon0 = 35., 138.
        lat_step = math.degrees(5 / EARTH)
        lon_step = lat_step / math.cos(math.radians(self.lat0))
        self.transform = Affine(lon_step, 0, self.lon0 - 100 * lon_step,
                                0, -lat_step, self.lat0 + 100 * lat_step)
        self.values = np.full((200, 200), 100.)
        self.ground = write_raster(self.root / 'ground.tif', self.values, transform=self.transform)
        self.surface = write_raster(self.root / 'surface.tif', self.values, transform=self.transform)
        self.registered = register_dataset(draft_for(self.ground, self.surface), self.store)
        self.profiles = copy.deepcopy(default_profiles()[1:])
        for profile in self.profiles:
            profile['settings']['extra_loss_db'] = 0
        identifiers = [profile['id'] for profile in self.profiles]
        positions = [(1, -75, 0, 'sensor'), (2, 0, 0, 'relay'),
                     (3, 75, 0, 'collector'), (4, 0, 75, 'sensor')]
        nodes, roles = [], []
        for ident, x, y, role in positions:
            lat, lon = latlon(x, y, self.lat0, self.lon0)
            nodes.append(dict(id=ident, lat=lat, lon=lon, antenna_m=5, label=f'Synthetic {ident}'))
            setting = dict(id=ident, role=role, profiles=list(identifiers))
            if role == 'sensor':
                setting['demand'] = dict(bytes_per_sample=32, interval_s=60)
            roles.append(setting)
        self.config = dict(
            geography=dict(origin_lat=self.lat0, origin_lon=self.lon0, profile_step_m=10),
            nodes=nodes, messages=[], network=dict(margin_db=0, nodes=roles),
            environment=dict(schema='afp-environment-v1',
                             ground=dict(kind='registered_dem', dataset_id=self.registered['dataset_id'],
                                         revision_sha256=self.registered['revision_sha256']),
                             surface=dict(kind='dataset_surface'), sites={}, receiver_clutter=None),
            propagation=dict(schema='afp-propagation-v1', model_id=SURFACE_MODEL))
        self.options = dict(source_id=2, radius_m=100, spacing_m=50,
                            receiver_antenna_m=5, stable_margin_db=10)

    def context(self, config=None):
        context = resolve_environment((config or self.config)['environment'], None, self.store)
        self.addCleanup(context.close)
        return context

    def network(self, config=None):
        return evaluate_network(config or self.config, self.profiles, None,
                                dataset_store=self.store)

    def server(self):
        def forbidden():
            raise AssertionError('A registered dataset must not construct the GSI provider')
        return SimpleNamespace(output=self.root / 'out', cache=self.root / 'cache', offline=True,
                               dem_factory=forbidden, source_kind='gsi_dem', environment_store=self.store)

    def change_surface(self, values):
        write_raster(self.surface, values, transform=self.transform)
        result = register_dataset(draft_for(self.ground, self.surface), self.store)
        config = copy.deepcopy(self.config)
        config['environment']['ground']['revision_sha256'] = result['revision_sha256']
        return config

    def test_field_envelope_roundtrip_and_unknown_versions(self):
        before = copy.deepcopy(self.config)
        document = encode_field_document(self.config)
        self.assertEqual(document['format'], 'afp-field')
        self.assertEqual(document['schema_version'], 2)
        self.assertEqual(decode_field_document(json.loads(json.dumps(document))), before)
        self.assertEqual(self.config, before)
        for bad in (dict(document, schema_version=999), dict(document, format='unknown-format'),
                    dict(document, schema_version=True), self.config):
            with self.assertRaises(ValueError):
                decode_field_document(bad)

    def test_coverage_comparison_and_profile_restore_preserve_native_predictions(self):
        report = compute(field_document(self.config), self.options, None, dataset_store=self.store)
        self.assertEqual(report['schema'], 'afp-coverage-v2')
        self.assertEqual(report['source_kind'], 'registered_raster')
        self.assertEqual(report['summary']['known'], 12)
        self.assertEqual(report['cells'][2][2]['unknown'], 'source_location')
        restored = inspect_cell(report, 2, 4, self.context())
        self.assertEqual(restored['link']['rssi_dbm'], report['cells'][2][4]['rssi_dbm'])
        self.assertEqual(restored['link']['model_id'], SURFACE_MODEL)
        comparison = compare(self.config, self.options, self.profiles, None, dataset_store=self.store)
        self.assertEqual(comparison['schema'], 'afp-radio-comparison-v2')
        ordinary, long_range = comparison['results']
        for row_a, row_b in zip(ordinary['cells'], long_range['cells']):
            for a, b in zip(row_a, row_b):
                if a is not None and 'unknown' not in a:
                    self.assertEqual(a['rssi_dbm'], b['rssi_dbm'])
                    self.assertAlmostEqual(b['margin_db'] - a['margin_db'], 4)
        self.assertNotIn(str(self.root), json.dumps(comparison))

    def test_unknown_paths_keep_null_values_and_reasons(self):
        values = self.values.copy()
        values[:, 110:112] = float('nan')
        config = self.change_surface(values)
        report = compute(config, self.options, None, dataset_store=self.store)
        self.assertEqual(report['cells'][2][4]['unknown'], 'surface_nodata')
        self.assertIsNone(report['cells'][2][4].get('rssi_dbm'))
        self.assertGreater(report['summary']['known'], 0)
        network = self.network(config)
        links = [link for link in network['links'] if link['state'] == 'unknown']
        self.assertTrue(links)
        self.assertTrue(all(link['reason'] == 'surface_nodata' for link in links))
        self.assertTrue(all(link['rssi_dbm'] is None and link['margin_db'] is None for link in links))
        self.assertGreater(network['summary']['unknown'], 0)
        self.assertTrue(all(demand['state'] != 'below_margin' for demand in network['demands']))
        self.assertGreater(network['execution_metrics']['run_totals']['unknown_links'], 0)

    def test_owned_raster_readers_close_on_return_and_exception(self):
        # Hold explicit reader references so Linux also detects a missing close;
        # Windows cannot delete the registered files while a reader is open.
        from afp_lab.raster_surface import RasterEnvironment
        values = self.values.copy()
        values[:, 110:112] = float('nan')
        config = self.change_surface(values)
        original = RasterEnvironment._reader
        calls = {
            'coverage': lambda: compute(config, self.options, None, dataset_store=self.store),
            'network': lambda: self.network(config),
            'comparison': lambda: compare(config, self.options, self.profiles, None,
                                          dataset_store=self.store),
        }
        for name, run in calls.items():
            for fail in (False, True):
                with self.subTest(operation=name, exception=fail):
                    readers = {}
                    def record_reader(raster, kind, index):
                        reader = original(raster, kind, index)
                        readers[id(reader)] = reader
                        return reader
                    try:
                        with patch.object(RasterEnvironment, '_reader', record_reader):
                            if fail:
                                with patch('afp_lab.planning_environment.decorate',
                                           side_effect=RuntimeError('test report failure')):
                                    with self.assertRaisesRegex(RuntimeError, 'test report failure'):
                                        run()
                            else:
                                run()
                        self.assertTrue(readers, 'The operation must open real GeoTIFF readers')
                        self.assertTrue(all(reader.closed for reader in readers.values()),
                                        'Owned GeoTIFF readers must close before returning or raising')
                    finally:
                        for reader in readers.values():
                            reader.close()

    def test_borrowed_raster_context_stays_open_until_owner_closes_it(self):
        context = self.context()
        compute(self.config, self.options, context)
        readers = list(context.raster._readers.values())
        self.assertTrue(readers)
        self.assertTrue(all(not reader.closed for reader in readers))
        compare(self.config, self.options, self.profiles, context)
        evaluate_network(self.config, self.profiles, context)
        self.assertTrue(all(not reader.closed for reader in readers))
        context.close()
        self.assertTrue(all(reader.closed for reader in readers))

    def test_corrupt_revision_is_execution_error_not_unknown_map(self):
        path = self.store / self.registered['dataset_id'] / self.registered['revision_sha256'] / 'surface-0000.tif'
        with path.open('ab') as stream:
            stream.write(b'changed after registration')
        with self.assertRaises(ValueError) as caught:
            compute(self.config, self.options, None, dataset_store=self.store)
        self.assertEqual(getattr(caught.exception, 'code', None), 'dataset_hash_mismatch')

    def test_unknown_paths_still_spend_the_shared_run_budget(self):
        values = self.values.copy()
        values[:] = float('nan')
        values[0, 0] = 100  # Valid source data, but no evaluated path crosses this cell.
        config = self.change_surface(values)
        context = self.context(config)
        context.geometry_limit = 200
        with self.assertRaises(ValueError) as caught:
            evaluate_network(config, self.profiles, context)
        self.assertEqual(getattr(caught.exception, 'code', None), 'computation_limit')
        self.assertGreater(context.metrics['unknown_links'], 0)
        self.assertGreater(context.metrics['geometry_samples'], 0)

    def test_network_restore_flow_subset_and_saved_view_need_no_new_raster_read(self):
        response = network_handle(self.server(), '/api/network-plan',
                                  dict(config=field_document(self.config), profiles=self.profiles))
        report = response['report']
        self.assertEqual(report['schema'], 'afp-network-plan-v2')
        self.assertEqual(report['summary']['predicted_feasible'], 2)
        saved_document = json.loads((Path(response['directory']) / 'field.json').read_text())
        self.assertEqual(saved_document['schema_version'], 2)
        self.assertEqual(decode_field_document(saved_document)['environment'], self.config['environment'])
        known = next(link for link in report['links'] if link['state'] == 'eligible')
        direct = restore_link(report, known['a'], known['b'], known['profile_id'],
                              self.context(), 'registered_raster')['link']
        self.assertEqual(direct['rssi_dbm'], known['rssi_dbm'])
        with patch('afp_lab.raster_surface._rasterio', side_effect=AssertionError('Saved view must not load Rasterio')), \
             patch('afp_lab.network_planner_api.get_dem', side_effect=AssertionError('Saved graph needs no elevation provider')):
            restored = network_handle(self.server(), '/api/network-plan/restore',
                                      dict(run_id=response['run_id'], plan_sha256=response['plan_sha256']))
            self.assertEqual(restored['report'], report)
            flow = evaluate_flow(report, first_candidates(report))
            self.assertAlmostEqual(flow['summary']['offered_payload_bps'],
                                   flow['summary']['collector_ingress_bps'])
            subset = subset_report(report, [1, 3, 4])
            self.assertEqual({node['id'] for node in subset['plan']['nodes']}, {1, 3, 4})
            self.assertTrue(all(2 not in (link['a'], link['b']) for link in subset['links']))
            self.assertNotEqual(fingerprint(subset), fingerprint(report))
            self.assertEqual(subset['execution_metrics']['profile_evaluations'],
                             sum(item['sample_count'] for item in subset['execution_metrics']['pairs']))
            subset_field = decode_field_document(subset['request_snapshot']['field_document'])
            # Non-adopted sites remain map markers and possible message endpoints.
            self.assertEqual({node['id'] for node in subset_field['nodes']}, {1, 2, 3, 4})
            self.assertEqual(subset_field['environment'], self.config['environment'])
            self.assertEqual({node['id'] for node in subset_field['network']['nodes']}, {1, 3, 4})
        changed = copy.deepcopy(report)
        changed['schema'] = 'afp-network-plan-v999'
        with self.assertRaises(ValueError):
            fingerprint(changed)

    def test_environment_reference_cannot_supply_user_paths(self):
        for malicious in ({'path': str(self.ground)}, {'url': 'https://invalid.example/dem.tif'},
                          {'dataset_id': '../escape'}, {'revision_sha256': '../escape'}):
            config = copy.deepcopy(self.config)
            config['environment']['ground'].update(malicious)
            with patch('afp_lab.raster_surface.RasterEnvironment', side_effect=AssertionError('Reject before filesystem resolution')):
                with self.assertRaises(ValueError):
                    decode_field_document(field_document(config))

    def test_radio_api_restores_v2_using_the_frozen_field_and_provenance(self):
        result = radio_handle(self.server(), '/api/radio-comparison',
                              dict(config=field_document(self.config), coverage=self.options, profiles=self.profiles))
        report = result['report']['results'][0]
        request = dict(plan=report['plan'], row=2, col=4, cell=report['cells'][2][4],
                       source_kind=report['source_kind'], tiles=report['tiles'],
                       field_document=report['request_snapshot']['field_document'],
                       environment_snapshot=report['environment_snapshot'],
                       propagation_snapshot=report['propagation_snapshot'])
        restored = radio_handle(self.server(), '/api/radio-comparison/profile', request)
        self.assertEqual(restored['link']['rssi_dbm'], request['cell']['rssi_dbm'])
        altered = copy.deepcopy(request)
        altered['cell']['rssi_dbm'] += 1
        with self.assertRaisesRegex(ValueError, 'frozen prediction'):
            radio_handle(self.server(), '/api/radio-comparison/profile', altered)
        altered = copy.deepcopy(request)
        altered['field_document']['data']['environment']['ground']['revision_sha256'] = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'Frozen Field environment'):
            radio_handle(self.server(), '/api/radio-comparison/profile', altered)

    def test_model_comparison_shares_only_raw_raster_work(self):
        from afp_lab import environment_api, planning_environment, raster_surface
        from afp_lab.environment import OBSTACLE_MODEL
        # Some strict DSM links are ambiguous; obstacle-aware links must retain
        # their own semantics, sample budgets and report provenance.
        values = self.values.copy()
        values[100:120, 100:120] += 10
        config = self.change_surface(values)
        models = [TERRAIN_MODEL, SURFACE_MODEL, P2108_MODEL, OBSTACLE_MODEL]
        req = dict(config=field_document(config), target='coverage', coverage=self.options,
                   profiles=self.profiles, models=models)
        route = '/api/environment/compare'
        expected = {m: environment_api.handle(self.server(), route, dict(req, models=[m]))
                    ['report']['results'][0] for m in models}
        for order in (models, list(reversed(models))):
            contexts = []
            original = planning_environment.get_environment
            def capture(*args, **kwargs):
                context = original(*args, **kwargs)
                contexts.append(context)
                return context
            with patch.object(planning_environment, 'get_environment', side_effect=capture), \
                 patch.object(raster_surface, 'load_manifest', wraps=raster_surface.load_manifest) as load:
                actual = environment_api.handle(self.server(), route, dict(req, models=order))
            self.assertEqual(load.call_count, 1)
            self.assertEqual(len(contexts), 3)  # Missing P.2108 clutter fails preflight.
            self.assertEqual(len({id(c) for c in contexts}), 3)
            self.assertTrue(all(c.raster is contexts[0].raster for c in contexts))
            self.assertGreater(contexts[0].raster.comparison_sample_hits, 0)
            self.assertFalse(contexts[0].raster._readers)
            self.assertIsNone(contexts[0].raster._comparison_samples)
            self.assertEqual({e['model_id']: e for e in actual['report']['results']}, expected)

    def test_comparison_sample_cache_keys_and_bounds(self):
        from afp_lab import raster_surface
        raster = self.context().raster
        raster.enable_comparison_cache()
        points = [(self.lat0, self.lon0), (self.lat0 + .00001, self.lon0)]
        other = [(self.lat0 + .00002, self.lon0), points[1]]
        with patch.object(raster_surface, 'COMPARISON_SAMPLE_POINTS', 6), \
             patch.object(raster_surface, 'COMPARISON_SAMPLE_ENTRIES', 2), \
             patch.object(raster, '_sample_uncached', wraps=raster._sample_uncached) as sample:
            first = raster._sample_many('ground', points)
            first[0] = -999.  # Result mutation must not change the cache.
            self.assertEqual(raster._sample_many('ground', points), [100.,100.])
            raster._sample_many('ground', points, touches=True)
            raster._sample_many('ground', other)
            raster._sample_many('ground', other)
            raster._sample_many('ground', points, towards=other)
            self.assertEqual(sample.call_count, 5)
            self.assertEqual(raster.comparison_sample_hits, 1)
            self.assertEqual(len(raster._comparison_samples), 2)
            self.assertEqual(raster._comparison_sample_points, 4)
        raster.close()
        self.assertIsNone(raster._comparison_samples)

    def test_comparison_raster_released_on_unexpected_interrupt(self):
        from afp_lab import environment_api, planning_environment, radio_coverage
        req = dict(config=field_document(self.config), target='coverage', coverage=self.options,
                   profiles=self.profiles, models=[TERRAIN_MODEL,SURFACE_MODEL])
        contexts = []
        original = planning_environment.get_environment
        def capture(*args, **kwargs):
            context = original(*args, **kwargs)
            contexts.append(context)
            return context
        with patch.object(planning_environment, 'get_environment', side_effect=capture), \
             patch.object(radio_coverage, 'compare', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                environment_api.handle(self.server(), '/api/environment/compare', req)
        self.assertEqual(len(contexts), 1)
        self.assertIsNone(contexts[0].raster._comparison_samples)
        self.assertFalse(contexts[0].raster._readers)

    def test_http_registry_capabilities_and_model_comparison(self):
        from afp_lab.planner import PlannerServer
        with PlannerServer(('127.0.0.1', 0), self.root / 'cache', self.root / 'http-out',
                           offline=True, dem_factory=self.server().dem_factory,
                           config=self.config, environment_store=self.store) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def get(path):
                    with urllib.request.urlopen(server.origin + path) as response:
                        return json.load(response)

                def post(path, payload):
                    request = urllib.request.Request(server.origin + path, data=json.dumps(payload).encode(),
                        headers={'Content-Type': 'application/json', 'Origin': server.origin,
                                 'X-AFP-Token': server.token})
                    with urllib.request.urlopen(request) as response:
                        return json.load(response)

                with patch('afp_lab.raster_surface._rasterio', side_effect=AssertionError('Listing metadata must not import Rasterio')):
                    listing = get('/api/environment/datasets')
                self.assertEqual(listing['datasets'][0]['revision_sha256'], self.registered['revision_sha256'])
                self.assertNotIn(str(self.root), json.dumps(listing))
                capabilities = get('/api/environment/capabilities')
                self.assertTrue(capabilities['raster']['rasterio_available'])
                self.assertTrue(capabilities['raster']['rasterio_load_checked'])
                payload = dict(config=field_document(self.config), target='coverage', coverage=self.options,
                               profiles=self.profiles, models=[TERRAIN_MODEL, SURFACE_MODEL, P2108_MODEL])
                compared = post('/api/environment/compare', payload)['report']
                self.assertEqual(compared['schema'], 'afp-model-comparison-v1')
                by_model = {entry['model_id']: entry for entry in compared['results']}
                self.assertEqual(by_model[TERRAIN_MODEL]['state'], 'complete')
                self.assertEqual(by_model[SURFACE_MODEL]['state'], 'complete')
                self.assertEqual(by_model[P2108_MODEL]['state'], 'unavailable')
                self.assertEqual(by_model[P2108_MODEL]['reason'], 'clutter_context_missing')
                malformed = copy.deepcopy(payload)
                malformed['config']['schema_version'] = 999
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/environment/compare', malformed)
                self.assertEqual(caught.exception.code, 400)
                caught.exception.close()
                malicious = copy.deepcopy(payload)
                malicious['config']['data']['environment']['ground']['path'] = str(self.ground)
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/environment/compare', malicious)
                self.assertEqual(caught.exception.code, 400)
                caught.exception.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    unittest.main()
