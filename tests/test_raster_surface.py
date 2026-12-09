import importlib.util
import math
from pathlib import Path
import tempfile
import unittest

from afp_lab.raster_surface import RasterEnvironment, RasterError, _segment_cells
from afp_lab.surface_import import register_dataset, inspect_file
from afp_lab.terrain import EARTH, latlon
from tests.test_surface_import import draft_for, write_raster

HAS_RASTERIO = importlib.util.find_spec('rasterio') is not None


class TestSupercover(unittest.TestCase):
    def test_diagonal_includes_corner_only_cells(self):
        intervals = _segment_cells((.5, .5), (2.5, 2.5), 4, 4, 100)
        cells = {(row, col) for _, _, row, col, _ in intervals}
        self.assertTrue({(0, 1), (1, 0), (1, 2), (2, 1)} <= cells)

    def test_boundary_line_includes_both_sides(self):
        intervals = _segment_cells((1, .5), (1, 3.5), 4, 4, 100)
        self.assertEqual({col for _, _, _, col, _ in intervals}, {0, 1})
        self.assertTrue(any(contact for *_, contact in intervals))

    def test_outside_extent_does_not_enumerate_faraway_cells(self):
        self.assertEqual(_segment_cells((-100000, -10), (100000, -10), 10, 10, 10), [])


@unittest.skipUnless(HAS_RASTERIO, 'Optional Rasterio is not installed')
class TestRasterSurface(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from affine import Affine
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = self.root / 'store'
        self.step = math.degrees(1 / EARTH)
        self.transform = Affine(self.step, 0, -5 * self.step, 0, -self.step, 5 * self.step)
        self.zero = np.zeros((10, 20), dtype='float64')
        self.a = {'id': 1, 'x': .25, 'y': .25, 'antenna_m': 2}
        self.b = {'id': 2, 'x': 10.25, 'y': .25, 'antenna_m': 2}

    def tearDown(self):
        self.temporary.cleanup()

    def environment(self, surface=None, ground=None, ground_transform=None, ground_crs='EPSG:4326', **kwargs):
        dem = write_raster(self.root / 'dem.tif', self.zero if ground is None else ground,
                           transform=ground_transform or self.transform, crs=ground_crs)
        dsm = write_raster(self.root / 'surface.tif', self.zero if surface is None else surface,
                           transform=self.transform)
        result = register_dataset(draft_for(dem, dsm), self.store)
        return RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256'], **kwargs)

    def test_native_cells_capture_thin_barrier_with_explicit_distances(self):
        surface = self.zero.copy()
        surface[:, 10] = 12
        with self.environment(surface) as env:
            result = env.link_samples(self.a, self.b, 0, 0)
            self.assertEqual(result['distance_m'], 10)
            self.assertEqual(max(z for _, _, z in result['samples']), 12)
            distances = [d for d, _, _ in result['samples']]
            self.assertEqual(distances, sorted(distances))
            self.assertAlmostEqual(min(d for d, _, z in result['samples'] if z == 12), 4.75)
            # Both boundary heights remain at the same explicit distance.
            boundary = [(g, s) for d, g, s in result['samples'] if abs(d - 4.75) < 1e-8]
            self.assertEqual({s for _, s in boundary}, {0, 12})
            self.assertEqual(result['sample_count'], len(result['samples']))

    def test_different_crs_resolution_and_source_are_supported(self):
        import numpy as np
        from affine import Affine
        ground = np.full((10, 20), -2.)
        surface = self.zero.copy()
        surface[:, 10] = 5
        with self.environment(surface, ground, Affine(2, 0, -10, 0, -2, 10), 'EPSG:3857') as env:
            result = env.link_samples(self.a, self.b, 0, 0)
            self.assertTrue(all(g == -2 for _, g, _ in result['samples']))
            self.assertEqual(max(s for _, _, s in result['samples']), 5)

    def test_sloping_identical_ground_and_surface_do_not_false_flag_cell_boundaries(self):
        ground = self.zero.copy()
        for col in range(ground.shape[1]):
            ground[:, col] = col * .1
        with self.environment(ground, ground) as env:
            geometry = env.link_samples(self.a, self.b, 0, 0)
            self.assertTrue(all(g == s for _, g, s in geometry['samples']))
            boundary = dict(self.a, y=0)
            other = dict(self.b, y=0)
            self.assertTrue(all(g == s for _, g, s in env.link_samples(boundary, other, 0, 0)['samples']))

    def test_endpoint_surface_is_not_used_as_antenna_mount_height(self):
        surface = self.zero.copy()
        surface[4, 5] = 8
        with self.environment(surface) as env:
            self.assertEqual(env.sample(*latlon(.25, .25, 0, 0)), 0)
            with self.assertRaises(RasterError) as caught:
                env.link_samples(self.a, self.b, 0, 0)
            self.assertEqual(caught.exception.code, 'endpoint_surface_ambiguous')
            self.assertEqual(caught.exception.context['endpoint'], 'a')
            raised = dict(self.a, antenna_m=10)
            self.assertGreater(env.link_samples(raised, self.b, 0, 0)['sample_count'], 0)

    def test_missing_and_surface_below_ground_are_distinct_errors(self):
        for value, code in ((float('nan'), 'surface_nodata'), (-1, 'environment_inconsistent')):
            surface = self.zero.copy()
            surface[:, 10] = value
            with self.environment(surface) as env:
                with self.assertRaises(RasterError) as caught:
                    env.link_samples(self.a, self.b, 0, 0)
                self.assertEqual(caught.exception.code, code)
                self.assertGreaterEqual(caught.exception.context['sample_count'], 3)
                if code == 'surface_nodata':
                    self.assertAlmostEqual(caught.exception.context['missing_fraction'], .1)

    def test_surface_extent_gap_is_unknown_not_clear_air(self):
        with self.environment() as env:
            other = dict(self.b, x=30.25)
            with self.assertRaises(RasterError) as caught:
                env.link_samples(self.a, other, 0, 0)
            self.assertIn(caught.exception.code, ('ground_nodata', 'surface_nodata'))

    def test_endpoint_on_boundary_checks_both_incident_cells(self):
        surface = self.zero.copy()
        surface[:, 4] = 8
        a = dict(self.a, x=0)
        with self.environment(surface) as env:
            with self.assertRaises(RasterError) as caught:
                env.link_samples(a, self.b, 0, 0)
            self.assertEqual(caught.exception.code, 'endpoint_surface_ambiguous')

    def test_mosaic_keeps_native_tiles_and_priority_without_nodata_fallback(self):
        from affine import Affine
        dem = write_raster(self.root / 'dem.tif', self.zero, transform=self.transform)
        left = write_raster(self.root / 'left.tif', self.zero[:, :10], transform=self.transform)
        right_transform = Affine(self.step, 0, 5 * self.step, 0, -self.step, 5 * self.step)
        right_values = self.zero[:, 10:].copy()
        right_values[:, 0] = 5
        right = write_raster(self.root / 'right.tif', right_values, transform=right_transform)
        draft = draft_for(dem, left)
        draft['surface_files'].append(inspect_file(right, vertical_reference=draft['vertical_reference']))
        result = register_dataset(draft, self.store)
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            samples = env.link_samples(self.a, self.b, 0, 0)['samples']
            self.assertEqual(max(z for _, _, z in samples), 5)
        # A first file covering the whole path wins over the later high tile.
        full = write_raster(self.root / 'full.tif', self.zero, transform=self.transform)
        draft['surface_files'].insert(0, inspect_file(full, vertical_reference=draft['vertical_reference']))
        result = register_dataset(draft, self.store)
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            self.assertTrue(all(z == 0 for _, _, z in env.link_samples(self.a, self.b, 0, 0)['samples']))
        masked = self.zero.copy()
        masked[:, 10] = float('nan')
        write_raster(full, masked, transform=self.transform)
        draft['surface_files'][0] = inspect_file(full, vertical_reference=draft['vertical_reference'])
        result = register_dataset(draft, self.store)
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            with self.assertRaises(RasterError) as caught:
                env.link_samples(self.a, self.b, 0, 0)
            self.assertEqual(caught.exception.code, 'surface_nodata')

    def test_bounded_sampling_and_window_cache(self):
        with self.environment(cache_bytes=4096) as env:
            with self.assertRaises(RasterError) as caught:
                env.link_samples(self.a, self.b, 0, 0, max_samples=3)
            self.assertEqual(caught.exception.code, 'computation_limit')
            result = env.link_samples(self.a, self.b, 0, 0, max_samples=1000)
            self.assertLess(env._cache_size, 4097)
            reads = env.block_reads
            self.assertEqual(result, env.link_samples(self.a, self.b, 0, 0, max_samples=1000))
            self.assertEqual(env.block_reads, reads)

    def test_rotated_affine_uses_pixel_space(self):
        import numpy as np
        from affine import Affine
        cosine, sine = math.cos(math.radians(15)), math.sin(math.radians(15))
        self.transform = Affine(self.step * cosine, -self.step * sine, -5 * self.step,
                                -self.step * sine, -self.step * cosine, 5 * self.step)
        with self.environment(np.full((10, 20), 0.)) as env:
            result = env.link_samples(self.a, dict(self.b, x=7), 0, 0)
            self.assertGreater(result['sample_count'], 3)
            self.assertTrue(all(s == 0 for _, _, s in result['samples']))


if __name__ == '__main__':
    unittest.main()
