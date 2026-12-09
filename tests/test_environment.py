"""Configuration stays portable even where optional propagation data is absent."""
import copy
import json
import unittest
from unittest.mock import patch

from afp_lab.environment import (
    EnvironmentContext, EnvironmentError, canonical_digest, normalize_environment,
    normalize_propagation, resolve_environment,
)


class FlatGround:
    provenance = {'fixture': 'synthetic flat ground'}

    def sample(self, lat, lon):
        return 100.0


class EnvironmentTests(unittest.TestCase):
    def test_default_is_ground_only_without_classifying_sites(self):
        env = normalize_environment()
        self.assertEqual(env['ground'], {'kind': 'gsi_dem'})
        self.assertIsNone(env['surface'])
        self.assertEqual(env['sites'], {})
        self.assertIsNone(env['receiver_clutter'])

    def test_metadata_validation_does_not_resolve_a_missing_dataset(self):
        raw = {'schema': 'afp-environment-v1', 'ground': {
            'kind': 'registered_dem', 'dataset_id': 'unavailable-fixture', 'revision_sha256': 'a' * 64},
            'surface': {'kind': 'dataset_surface'}, 'sites': {'1': {'clutter': {'type': 'URBAN'}}}}
        before = copy.deepcopy(raw)
        with patch('builtins.open', side_effect=AssertionError('metadata must not open files')):
            env = normalize_environment(raw)
            json.dumps(env, allow_nan=False)
        self.assertEqual(raw, before)
        self.assertEqual(env['sites']['1']['clutter']['reference_height_m'], 15)
        self.assertEqual(env['sites']['1']['clutter']['street_width_m'], 27)
        with self.assertRaises(EnvironmentError) as caught:
            resolve_environment(env, FlatGround())
        self.assertEqual(caught.exception.code, 'dataset_unavailable')

    def test_surface_cannot_be_used_as_unaligned_gsi_ground(self):
        with self.assertRaises(EnvironmentError):
            normalize_environment({'schema': 'afp-environment-v1', 'ground': {'kind': 'gsi_dem'},
                                   'surface': {'kind': 'dataset_surface'}})

    def test_context_does_not_inherit_receiver_clutter_for_unknown_physical_site(self):
        env = normalize_environment()
        env['receiver_clutter'] = {'type': 'OPEN_RURAL'}
        ctx = resolve_environment(env, FlatGround())
        self.assertEqual(ctx.clutter_for({'id': 0})['type'], 'OPEN_RURAL')
        self.assertIsNone(ctx.clutter_for({'id': 2}))

    def test_every_numeric_clutter_parameter_is_finite_and_positive(self):
        for key in ('reference_height_m', 'street_width_m'):
            for value in (0, -1, float('nan'), float('inf'), True):
                with self.subTest(key=key, value=value), self.assertRaises(EnvironmentError):
                    env = normalize_environment()
                    env['sites'] = {'1': {'clutter': {'type': 'SUBURBAN', key: value}}}
                    normalize_environment(env)

    def test_portable_snapshot_is_deterministic_and_returns_copies(self):
        ctx = resolve_environment(None, FlatGround())
        first = ctx.snapshot()
        self.assertEqual(first, ctx.snapshot())
        self.assertEqual(first['config_sha256'], canonical_digest(first['config']))
        first['config']['ground']['kind'] = 'mutated'
        self.assertEqual(ctx.config['ground']['kind'], 'gsi_dem')

    def test_unknown_providers_schemas_and_site_ids_are_rejected(self):
        for change in ({'schema': 'future'}, {'ground': {'kind': 'unknown'}},
                       {'sites': {'0': {}}}, {'sites': {'1': {'unrecognized': 1}}}):
            env = normalize_environment()
            env.update(change)
            with self.subTest(change=change), self.assertRaises(EnvironmentError):
                normalize_environment(env)

    def test_invalid_surface_sampling_cannot_weaken_resolution_silently(self):
        for sampling in ({'algorithm': 'sparse'}, {'curve_tolerance_cells': 1},
                         {'max_transform_depth': 25}, {'max_transform_depth': True}):
            with self.subTest(sampling=sampling), self.assertRaises(EnvironmentError):
                normalize_propagation({'schema': 'afp-propagation-v1',
                    'model_id': 'surface-dominant-knife-edge-v1', 'surface_sampling': sampling})

    def test_nonfinite_ground_is_unknown_but_arbitrary_provider_bugs_are_not(self):
        class BadGround:
            def sample(self, lat, lon):
                return float('nan')
        with self.assertRaises(EnvironmentError) as caught:
            EnvironmentContext(normalize_environment(), BadGround()).sample(0, 0)
        self.assertEqual(caught.exception.code, 'ground_nodata')
        self.assertTrue(caught.exception.is_unknown)
        class BuggyGround:
            def sample(self, lat, lon):
                raise ValueError('corrupt decoder')
        with self.assertRaisesRegex(ValueError, 'corrupt decoder') as caught:
            EnvironmentContext(normalize_environment(), BuggyGround()).sample(0, 0)
        self.assertNotIsInstance(caught.exception, EnvironmentError)


if __name__ == '__main__':
    unittest.main()
