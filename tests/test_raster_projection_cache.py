"""Exact projection/grid cache regression with many independent tiles."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from afp_lab.raster_surface import RasterEnvironment, RasterError
from afp_lab.surface_import import inspect_dataset, register_dataset
from tests.test_surface_import import write_raster

HAS_RASTERIO = importlib.util.find_spec('rasterio') is not None


class UncachedRasterEnvironment(RasterEnvironment):
    """Pre-consolidation projection path, retained solely as a test oracle."""

    def _candidate_pixels(self, kind, index, positions, batch):
        # Keep the historical per-file projection oracle independent of the
        # subsequent candidate-pruning optimization.
        return self._pixels(kind, index, positions)

    def _pixels(self, kind, index, positions):
        reader = self._reader(kind, index)
        xs, ys = self._rio.warp.transform('EPSG:4326', reader.crs,
                                        [lon for lat, lon in positions],
                                        [lat for lat, lon in positions])
        self.coordinate_transforms += 1
        inverse = ~reader.transform
        return [(inverse.a*x+inverse.b*y+inverse.c,
                 inverse.d*x+inverse.e*y+inverse.f) for x, y in zip(xs, ys)]


@unittest.skipUnless(HAS_RASTERIO, 'Optional Rasterio is not installed')
class ProjectionCacheTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from affine import Affine
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = self.root / 'store'
        ground, surface = [], []
        # Exceed the reader LRU. Only the last tile contains the test area.
        # A common projected CRS represents the real multi-tile import case.
        for i in range(35):
            x = 1000 + i*100 if i < 34 else -20
            affine = Affine(1, 0, x, 0, -1, 20)
            values = np.full((40, 40), float(i))
            upper = values.copy()
            upper[:, 20] += 2
            ground.append(write_raster(self.root / f'g{i}.tif', values,
                                       crs='EPSG:3857', transform=affine))
            surface.append(write_raster(self.root / f's{i}.tif', upper,
                                        crs='EPSG:3857', transform=affine))
        draft = inspect_dataset(ground, surface, dataset_id='tile-cache',
                                vertical_reference='fixture', alignment_evidence='synthetic paired grids',
                                source='synthetic', license='CC0')
        self.registered = register_dataset(draft, self.store)

    def env(self, cls=RasterEnvironment):
        return cls(self.store, self.registered['dataset_id'], self.registered['revision_sha256'])

    def test_many_tiles_exact_and_no_repeated_projection(self):
        points = [(0.00001, 0.00001*i) for i in range(5)]
        with self.env() as new, self.env(UncachedRasterEnvironment) as old:
            self.assertEqual([new.sample(*p) for p in points], [old.sample(*p) for p in points])
            self.assertEqual(new.coordinate_transforms, len(points))
            self.assertEqual(new.reader_opens, 35)
            self.assertGreater(old.reader_opens, new.reader_opens)
            a = dict(id=1, x=-10.25, y=.25, antenna_m=5)
            b = dict(id=2, x=10.25, y=.25, antenna_m=5)
            self.assertEqual(new.link_samples(a,b,0,0), old.link_samples(a,b,0,0))
            self.assertEqual(new.link_samples(a,b,0,0,allow_below_surface=True),
                             old.link_samples(a,b,0,0,allow_below_surface=True))
            with self.assertRaises(RasterError) as exc:
                new.sample(1, 1)
            self.assertEqual(exc.exception.code, 'ground_nodata')

    def test_projection_cache_has_bounded_lifetime(self):
        with self.env() as env, patch('afp_lab.raster_surface.PROJECTION_CACHE_POINTS', 3), \
                patch('afp_lab.raster_surface.PROJECTION_CACHE_ENTRIES', 2):
            for i in range(6):
                self.assertEqual(env.sample(0.00001, i*0.00001), 34.)
                self.assertLessEqual(len(env._projections), 2)
                self.assertLessEqual(env._projection_points, 3)
            env.close()
            self.assertFalse(env._projections)
            self.assertFalse(env._grids)
            self.assertEqual(env._projection_points, 0)


if __name__ == '__main__':
    unittest.main()
