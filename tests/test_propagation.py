"""Deterministic geometry experiments across the three explicit model choices."""
import copy
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from afp_lab.environment import (
    EnvironmentContext, normalize_environment, normalize_propagation,
    TERRAIN_MODEL, SURFACE_MODEL, P2108_MODEL, resolve_environment,
)
from afp_lab.propagation import (
    EARTH, LIGHT_SPEED, PropagationError, effective_extra_loss, evaluate_link,
    preflight_environment, preflight_radio_profiles, propagation_snapshot,
)
from afp_lab.terrain import path_model

SETTINGS = {'frequency_mhz': 923., 'tx_dbm': 13., 'sensitivity_dbm': -120.,
            'extra_loss_db': 0., 'antenna_gain_db': 0.}
A = {'id': 1, 'x': 0., 'y': 0., 'antenna_m': 2.}
B = {'id': 2, 'x': 0., 'y': 1000., 'antenna_m': 2.}


def config(model):
    return normalize_propagation({'schema': 'afp-propagation-v1', 'model_id': model})


def with_clutter(*, receiver=False):
    e = normalize_environment()
    e['sites'] = {str(i): {'clutter': {'type': 'SUBURBAN', 'reference_height_m': 20,
                    'street_width_m': 27, 'basis': 'standard_default', 'note': ''}} for i in (1, 2)}
    if receiver:
        e['receiver_clutter'] = copy.deepcopy(e['sites']['2']['clutter'])
    return e


class Ground:
    provenance = {'fixture': 'synthetic ground'}

    def __init__(self, ridge=False):
        self.calls = 0
        self.ridge = ridge

    def sample(self, lat, lon):
        self.calls += 1
        y = EARTH * math.radians(lat)
        return 110. if self.ridge and 490 <= y <= 510 else 100.


class DirectionalSurface(Ground):
    """A narrow synthetic roof 100 m north; actual DEM stays at 100 m."""
    def snapshot(self):
        return {'dataset_id': 'synthetic-roof', 'revision_sha256': 'a' * 64}

    def link_samples(self, a, b, lat0, lon0, **kwargs):
        self.calls += 1
        distance = math.hypot(b['x'] - a['x'], b['y'] - a['y'])
        roof = b['y'] > a['y']
        points = [0., 99.8, 100., 100.2, distance]
        return {'distance_m': distance,
                'samples': [(d, 100., 115. if roof and 0 < d < distance else 100.) for d in points],
                'endpoints': {'a': {'ground_m': 100., 'surface_m': 100.},
                              'b': {'ground_m': 100., 'surface_m': 100.}},
                'quality_flags': ['synthetic_surface'], 'sample_count': len(points),
                'provenance': {'sampling': 'native-cell-entry-mid-exit-v1'}}


def surface_context(provider):
    e = normalize_environment({'schema': 'afp-environment-v1', 'ground': {
        'kind': 'registered_dem', 'dataset_id': 'synthetic-roof', 'revision_sha256': 'a' * 64},
        'surface': {'kind': 'dataset_surface'}})
    return EnvironmentContext(e, provider, provider)


class PropagationTests(unittest.TestCase):
    def evaluate(self, a=A, b=B, dem=None, **kwargs):
        return evaluate_link(a, b, dem or Ground(), 0, 0, 10, SETTINGS, **kwargs)

    def test_terrain_matches_existing_physical_model(self):
        result = self.evaluate()
        expected = path_model(A, B, [100.] * 101, **SETTINGS)
        for key in ('rssi_dbm', 'margin_db', 'los', 'fresnel60', 'distance_m',
                    'fspl_db', 'diffraction_db', 'profile', 'min_clearance_m'):
            self.assertEqual(result[key], expected[key], key)
        self.assertIsNone(result['reference_profile'])
        self.assertEqual(result['loss_breakdown']['clutter_tx_db'], 0)
        json.dumps(result, allow_nan=False)

    def test_directional_roof_is_not_a_global_clutter_penalty(self):
        ctx = surface_context(DirectionalSurface())
        north = self.evaluate(environment=ctx, propagation=config(SURFACE_MODEL))
        south = self.evaluate(b={**B, 'y': -1000.}, environment=ctx, propagation=config(SURFACE_MODEL))
        self.assertFalse(north['los'])
        self.assertTrue(south['los'])
        self.assertLess(north['rssi_dbm'], south['rssi_dbm'])
        self.assertEqual(north['physical_geometry']['tx']['absolute_m'], 102.)
        self.assertEqual(north['ground_profile'][2][1], round(100 + 100 * 900 / (2 * EARTH * (4 / 3)), 3))
        self.assertEqual(north['loss_breakdown']['clutter_tx_db'], 0.)

    def test_surface_uses_explicit_nonuniform_distance_and_one_diffraction_loss(self):
        result = self.evaluate(environment=surface_context(DirectionalSurface()), propagation=config(SURFACE_MODEL))
        self.assertEqual(result['obstacle_m'], 99.8)
        d1 = 99.8
        wavelength = LIGHT_SPEED / (SETTINGS['frequency_mhz'] * 1e6)
        bulge = d1 * (1000 - d1) / (2 * EARTH * (4 / 3))
        radius = math.sqrt(wavelength * d1 * (1000 - d1) / 1000)
        v = math.sqrt(2) * (115 + bulge - 102) / radius
        expected = 6.9 + 20 * math.log10(math.hypot(v - .1, 1) + v - .1)
        self.assertAlmostEqual(result['diffraction_db'], expected, delta=.0005)
        loss = result['loss_breakdown']
        self.assertAlmostEqual(loss['total_loss_db'], loss['fspl_db'] + expected, delta=1e-6)

    def test_raising_actual_antenna_changes_roof_clearance_without_moving_ground(self):
        ctx = surface_context(DirectionalSurface())
        low = self.evaluate(environment=ctx, propagation=config(SURFACE_MODEL))
        high = self.evaluate(a={**A, 'antenna_m': 20.}, environment=ctx, propagation=config(SURFACE_MODEL))
        self.assertFalse(low['los'])
        self.assertTrue(high['los'])
        self.assertGreater(high['rssi_dbm'], low['rssi_dbm'])
        self.assertEqual(high['physical_geometry']['tx']['ground_m'], 100.)
        self.assertEqual(high['physical_geometry']['tx']['absolute_m'], 120.)

    def test_p2108_keeps_actual_los_and_reference_ray_separate_and_corrects_both_ends(self):
        provider = Ground(ridge=True)
        ctx = EnvironmentContext(with_clutter(), provider)
        with patch('afp_lab.clutter_p2108.height_gain', side_effect=[3., 5.]) as correction, \
             patch('afp_lab.clutter_p2108.ensure_available', return_value={'fixture': True}):
            result = self.evaluate(environment=ctx, propagation=config(P2108_MODEL))
        self.assertFalse(result['los'])
        self.assertFalse(result['physical_geometry']['los'])
        self.assertTrue(result['reference_geometry']['los'])
        self.assertEqual(result['profile'][0][2], 102.)
        self.assertEqual(result['reference_profile'][0][2], 120.)
        self.assertEqual(correction.call_count, 2)
        self.assertEqual(result['loss_breakdown']['clutter_tx_db'], 3.)
        self.assertEqual(result['loss_breakdown']['clutter_rx_db'], 5.)
        self.assertEqual(result['diffraction_db'], 0.)

    def test_p2108_does_not_lower_high_antenna_or_read_inactive_surface(self):
        raster = DirectionalSurface()
        ctx = surface_context(raster)
        env = {**ctx.config, 'sites': with_clutter()['sites']}
        ctx = EnvironmentContext(env, raster, raster)
        with patch.object(raster, 'link_samples', side_effect=AssertionError('P2108 read DSM')), \
             patch('afp_lab.clutter_p2108.height_gain', return_value=0.), \
             patch('afp_lab.clutter_p2108.ensure_available', return_value={}):
            result = self.evaluate(a={**A, 'antenna_m': 30.}, environment=ctx, propagation=config(P2108_MODEL))
        self.assertEqual(result['reference_geometry']['tx']['antenna_m'], 30.)
        self.assertIsNone(result['surface_profile'])

    def test_known_missing_ground_is_unknown_and_never_unreachable(self):
        class Missing(Ground):
            def sample(self, lat, lon):
                raise ValueError('No GSI elevation data at fixture')
        with self.assertRaises(PropagationError) as caught:
            self.evaluate(dem=Missing())
        self.assertEqual(caught.exception.code, 'ground_nodata')
        self.assertTrue(caught.exception.is_unknown)

    def test_missing_surface_is_not_silently_replaced_with_ground(self):
        raster = DirectionalSurface()
        with patch.object(raster, 'link_samples', side_effect=PropagationError('surface_nodata', 'fixture hole')):
            with self.assertRaises(PropagationError) as caught:
                self.evaluate(environment=surface_context(raster), propagation=config(SURFACE_MODEL))
        self.assertEqual(caught.exception.code, 'surface_nodata')

    def test_antenna_below_roof_is_ambiguous_and_not_lifted(self):
        raster = DirectionalSurface()
        original = raster.link_samples
        def below(*args, **kwargs):
            geometry = original(*args, **kwargs)
            geometry['endpoints']['a']['surface_m'] = 115.
            return geometry
        with patch.object(raster, 'link_samples', side_effect=below):
            with self.assertRaises(PropagationError) as caught:
                self.evaluate(environment=surface_context(raster), propagation=config(SURFACE_MODEL))
        self.assertEqual(caught.exception.code, 'endpoint_surface_ambiguous')

    def test_geometry_is_reused_across_radios_but_cache_and_budget_are_bounded(self):
        provider = Ground()
        ctx = EnvironmentContext(normalize_environment(), provider)
        first = self.evaluate(environment=ctx)
        calls = provider.calls
        other_radio = {**SETTINGS, 'frequency_mhz': 2412.}
        second = evaluate_link(A, B, provider, 0, 0, 10, other_radio, environment=ctx)
        self.assertFalse(first['geometry_reused'])
        self.assertTrue(second['geometry_reused'])
        self.assertEqual(provider.calls, calls)
        self.assertNotEqual(first['rssi_dbm'], second['rssi_dbm'])
        with self.assertRaises(PropagationError) as caught:
            self.evaluate(environment=ctx, max_samples=100)
        self.assertEqual(caught.exception.code, 'computation_limit')
        self.assertFalse(caught.exception.is_unknown)
        for x in range(1, 10):
            self.evaluate(b={**B, 'x': float(x)}, environment=ctx)
        self.assertLessEqual(len(ctx._geometry_cache), 8)

    def test_context_run_budget_allows_cached_geometry_but_limits_radio_work(self):
        provider = Ground()
        ctx = EnvironmentContext(normalize_environment(), provider,
                                 geometry_limit=101, evaluation_limit=202)
        first = self.evaluate(environment=ctx)
        second = self.evaluate(environment=ctx)
        self.assertFalse(first['geometry_reused'])
        self.assertTrue(second['geometry_reused'])
        self.assertEqual(ctx.metrics['geometry_samples'], 101)
        self.assertEqual(ctx.metrics['profile_evaluations'], 202)
        self.assertEqual(ctx.metrics['evaluated_links'], 2)
        with self.assertRaises(PropagationError) as caught:
            self.evaluate(environment=ctx)
        self.assertEqual(caught.exception.code, 'computation_limit')

    def test_unknown_surface_work_is_charged_before_the_next_link(self):
        provider = DirectionalSurface()
        env = surface_context(provider).config
        ctx = EnvironmentContext(env, provider, provider, geometry_limit=100)
        budgets = []
        def missing(*args, **kwargs):
            limit = kwargs['max_samples']
            budgets.append(limit)
            if limit < 60:
                raise PropagationError('computation_limit', 'fixture budget exhausted', {'sample_count': limit})
            raise PropagationError('surface_nodata', 'fixture missing interval', {'sample_count': 60})
        with patch.object(provider, 'link_samples', side_effect=missing):
            with self.assertRaises(PropagationError) as first:
                self.evaluate(environment=ctx, propagation=config(SURFACE_MODEL))
            self.assertEqual(first.exception.code, 'surface_nodata')
            self.assertEqual(ctx.metrics['geometry_samples'], 60)
            self.assertEqual(ctx.metrics['unknown_links'], 1)
            with self.assertRaises(PropagationError) as second:
                self.evaluate(environment=ctx, propagation=config(SURFACE_MODEL))
            self.assertEqual(second.exception.code, 'computation_limit')
        self.assertEqual(budgets, [100, 40])
        self.assertEqual(ctx.metrics['profile_evaluations'], 100)

    def test_unknown_terrain_work_counts_the_attempted_samples(self):
        class MissingInterior(Ground):
            def sample(self, lat, lon):
                if abs(lat) > 1e-9 and abs(EARTH * math.radians(lat) - 1000) > 1e-3:
                    raise PropagationError('ground_nodata', 'fixture interior hole')
                return 100.
        ctx = EnvironmentContext(normalize_environment(), MissingInterior())
        with self.assertRaises(PropagationError) as caught:
            self.evaluate(environment=ctx)
        self.assertEqual(caught.exception.context['sample_count'], 3)
        self.assertEqual(ctx.metrics['geometry_samples'], 3)
        self.assertEqual(ctx.metrics['profile_evaluations'], 3)
        self.assertEqual(ctx.metrics['unknown_links'], 1)


class PreflightTests(unittest.TestCase):
    def test_all_profiles_are_checked_before_loading_the_native_library(self):
        profiles = [{'id': 'lora', 'settings': SETTINGS},
                    {'id': 'outside', 'settings': {**SETTINGS, 'frequency_mhz': 3500.}}]
        with patch('afp_lab.clutter_p2108.ensure_available', side_effect=AssertionError('loaded early')):
            with self.assertRaises(PropagationError) as caught:
                preflight_radio_profiles(config(P2108_MODEL), profiles, load_native=True)
        self.assertEqual(caught.exception.code, 'model_out_of_range')

    def test_metadata_preflight_needs_no_native_dependency(self):
        with patch('afp_lab.clutter_p2108.ensure_available', side_effect=AssertionError('metadata loaded native')):
            preflight_radio_profiles(config(P2108_MODEL), {'id': 'lora', 'settings': SETTINGS})
            snapshot = propagation_snapshot(config(P2108_MODEL))
        self.assertEqual(snapshot['clutter_requirement']['section'], '3.1')

    def test_missing_physical_site_is_not_filled_from_receiver(self):
        env = with_clutter(receiver=True)
        with self.assertRaises(PropagationError) as caught:
            preflight_environment(env, config(P2108_MODEL), [1, 3], receiver=True)
        self.assertEqual(caught.exception.context['missing_endpoints'], [3])

    def test_nonzero_extra_requires_a_settings_bound_explicit_decision(self):
        settings = {**SETTINGS, 'extra_loss_db': 7.}
        p = config(SURFACE_MODEL)
        with self.assertRaises(PropagationError) as caught:
            effective_extra_loss(p, settings, 'radio')
        self.assertEqual(caught.exception.code, 'extra_loss_unconfirmed')
        p['extra_loss_policy']['radio'] = {'settings': settings, 'action': 'omit',
                                         'basis': 'unspecified', 'note': ''}
        self.assertEqual(effective_extra_loss(p, settings, 'radio'), 0.)
        self.assertEqual(settings['extra_loss_db'], 7.)
        with self.assertRaises(PropagationError) as caught:
            effective_extra_loss(p, {**settings, 'tx_dbm': 12.}, 'radio')
        self.assertEqual(caught.exception.code, 'extra_loss_policy_stale')
        self.assertEqual(effective_extra_loss(p, SETTINGS, 'radio'), 0.)

    def test_retaining_extra_requires_nonclutter_evidence(self):
        settings = {**SETTINGS, 'extra_loss_db': 3.}
        p = config(P2108_MODEL)
        p['extra_loss_policy']['radio'] = {'settings': settings, 'action': 'retain',
                                         'basis': 'unspecified', 'note': ''}
        with self.assertRaises(PropagationError):
            effective_extra_loss(p, settings, 'radio')
        p['extra_loss_policy']['radio'].update(basis='non_clutter', note='Measured feeder loss')
        self.assertEqual(effective_extra_loss(p, settings, 'radio'), 3.)
        self.assertEqual(effective_extra_loss(config(TERRAIN_MODEL), settings), 3.)
        self.assertEqual(effective_extra_loss(config(P2108_MODEL), SETTINGS), 0.)


@unittest.skipUnless(importlib.util.find_spec('rasterio'), 'Optional Rasterio is unavailable')
class RegisteredRasterPropagationTests(unittest.TestCase):
    """Real GeoTIFF -> immutable registration -> shared evaluator integration."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = self.root / 'store'
        self.a = {'id': 1, 'x': .25, 'y': .25, 'antenna_m': 2.}
        self.b = {'id': 2, 'x': 10.25, 'y': .25, 'antenna_m': 2.}

    def tearDown(self):
        self.temporary.cleanup()

    def register(self, barrier):
        import numpy as np
        from affine import Affine
        from afp_lab.surface_import import register_dataset
        from tests.test_surface_import import draft_for, write_raster
        step = math.degrees(1 / EARTH)
        ground = np.full((10, 20), -2.)
        surface = np.zeros((10, 20))
        surface[:, 10] = barrier
        # Different valid CRSs and resolutions are intentional: both arrays
        # describe the same documented vertical reference over this local area.
        dem = write_raster(self.root / 'dem.tif', ground, crs='EPSG:3857',
                           transform=Affine(2, 0, -10, 0, -2, 10))
        dsm = write_raster(self.root / 'dsm.tif', surface,
                           transform=Affine(step, 0, -5 * step, 0, -step, 5 * step))
        manifest = register_dataset(draft_for(dem, dsm), self.store)
        env = {'schema': 'afp-environment-v1', 'ground': {'kind': 'registered_dem',
               'dataset_id': manifest['dataset_id'], 'revision_sha256': manifest['revision_sha256']},
               'surface': {'kind': 'dataset_surface'}}
        return resolve_environment(env, None, self.store)

    def test_generic_registered_pair_catches_narrow_obstruction_and_height_change(self):
        with self.register(5.) as context:
            terrain = evaluate_link(self.a, self.b, context, 0, 0, 10, SETTINGS,
                                    environment=context, propagation=config(TERRAIN_MODEL))
            surface = evaluate_link(self.a, self.b, context, 0, 0, 10, SETTINGS,
                                    environment=context, propagation=config(SURFACE_MODEL))
            raised = evaluate_link({**self.a, 'antenna_m': 30.}, self.b, context, 0, 0, 10, SETTINGS,
                                   environment=context, propagation=config(SURFACE_MODEL))
            self.assertTrue(terrain['los'])
            self.assertFalse(surface['los'])
            self.assertTrue(raised['los'])
            self.assertGreater(surface['sample_count'], terrain['sample_count'])
            self.assertEqual(surface['physical_geometry']['tx']['ground_m'], -2.)
            self.assertEqual(surface['physical_geometry']['tx']['absolute_m'], 0.)
            self.assertEqual(surface['provenance']['sampling']['algorithm'], 'native-cell-entry-mid-exit-v1')
            self.assertEqual(surface['environment_digest'], context.digest)
            json.dumps(surface, allow_nan=False)

    def test_registered_surface_hole_is_unknown_even_when_ground_is_clear(self):
        with self.register(float('nan')) as context:
            terrain = evaluate_link(self.a, self.b, context, 0, 0, 10, SETTINGS,
                                    environment=context, propagation=config(TERRAIN_MODEL))
            self.assertTrue(terrain['los'])
            with self.assertRaises(PropagationError) as caught:
                evaluate_link(self.a, self.b, context, 0, 0, 10, SETTINGS,
                              environment=context, propagation=config(SURFACE_MODEL))
            self.assertEqual(caught.exception.code, 'surface_nodata')
            self.assertTrue(caught.exception.is_unknown)
            self.assertGreater(caught.exception.context['missing_fraction'], 0.)


if __name__ == '__main__':
    unittest.main()
