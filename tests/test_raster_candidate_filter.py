"""Compare native-CRS candidate filtering against the unfiltered 02a sampler."""
import importlib.util
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from afp_lab.raster_surface import (RasterEnvironment, RasterError, PIXEL_EPS,
    _sided_cell, _touching_cells, _projected_bounds, _outside_pixel_bounds)
from afp_lab.surface_import import inspect_dataset, register_dataset
from tests.test_surface_import import write_raster

HAS_RASTERIO = importlib.util.find_spec('rasterio') is not None


class UnfilteredRasterEnvironment(RasterEnvironment):
    """The previous point sampler, with no envelope or point rejection."""

    def _sample_many(self, kind, positions, *, touches=False, towards=None):
        values = [None] * len(positions)
        pending = set(range(len(positions)))
        for index, entry in enumerate(self.manifest.get(f'{kind}_files', [])):
            indices = sorted(pending)
            if not indices:
                break
            transformed = [positions[i] for i in indices]
            if towards is not None:
                transformed += [towards[i] for i in indices]
            pixels = self._pixels(kind, index, transformed)
            for offset, (item, (x, y)) in enumerate(zip(indices, pixels)):
                if towards is not None:
                    ref_x, ref_y = pixels[len(indices) + offset]
                    columns, rows = (_sided_cell(x, ref_x),), (_sided_cell(y, ref_y),)
                else:
                    columns = _touching_cells(x) if touches else (math.floor(x),)
                    rows = _touching_cells(y) if touches else (math.floor(y),)
                cells = [(r, c) for r in rows for c in columns
                         if 0 <= r < entry['height'] and 0 <= c < entry['width']]
                if not cells:
                    continue
                pending.remove(item)
                sampled = [self._cell(kind, index, r, c) for r, c in cells]
                values[item] = max(sampled) if all(v is not None for v in sampled) else None
        return values


@unittest.skipUnless(HAS_RASTERIO, 'Optional Rasterio is not installed')
class CandidateFilterTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from affine import Affine
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.store = root / 'store'
        ground, surface = [], []

        def pair(i, transform, crs, values):
            ground.append(write_raster(root / f'g{i}.tif', values, crs=crs, transform=transform))
            surface.append(write_raster(root / f's{i}.tif', values, crs=crs, transform=transform))

        for i in range(12):
            pair(i, Affine(.001, 0, 1 + i*.1, 0, -.001, 1), 'EPSG:4326', np.full((10,10), float(i)))
        # A distinct CRS must not accidentally reuse a geographic projection.
        pair('projected', Affine(1,0,100000,0,-1,100000), 'EPSG:3857', np.zeros((10,10)))
        self.local = Affine(.001, 0, 0, 0, -.001, .003)
        data = np.arange(9, dtype='float64').reshape(3,3)
        data[0,0] = float('nan')
        pair('priority', self.local, 'EPSG:4326', data)
        pair('overlap', self.local, 'EPSG:4326', np.full((3,3), 99.))
        self.rotated = Affine(.001, -.0002, .008, .0003, -.001, .003)
        pair('rotated', self.rotated, 'EPSG:4326', np.arange(9, dtype='float64').reshape(3,3)+20)
        draft = inspect_dataset(ground, surface, dataset_id='candidate-filter',
                                vertical_reference='fixture', alignment_evidence='synthetic paired grids',
                                source='synthetic', license='CC0')
        self.registered = register_dataset(draft, self.store)

    def env(self, cls=RasterEnvironment):
        return cls(self.store, self.registered['dataset_id'], self.registered['revision_sha256'])

    @staticmethod
    def pos(transform, x, y):
        lon, lat = transform * (x, y)
        return lat, lon

    def test_batch_filter_matches_oracle_and_preserves_nodata_priority(self):
        # Test a masked first-file cell, interior points, exact outer/inner
        # edges, near-edge sided contacts, rotated/sheared cells, and gaps.
        local = [(0.5,0.5), (1.5,1.5), (0.,1.), (3.,1.5),
                 (-PIXEL_EPS/2,1.5), (-PIXEL_EPS*2,1.5),
                 (3.+PIXEL_EPS/2,1.5), (3.+PIXEL_EPS*2,1.5)]
        points = [self.pos(self.local,x,y) for x,y in local]
        points += [self.pos(self.rotated,x,y) for x,y in [(1.5,1.5),(0,1),(3,3)]]
        points.append((-.03,-.03))
        towards = [self.pos(self.local,1.5,1.5)]*len(local)
        towards += [self.pos(self.rotated,1.5,1.5)]*3 + [(-.03,-.03)]
        with self.env() as new, self.env(UnfilteredRasterEnvironment) as old:
            for kind in ('ground','surface'):
                for opts in ({}, {'touches':True}, {'towards':towards}):
                    got = new._sample_many(kind, points, **opts)
                    self.assertEqual(got, old._sample_many(kind, points, **opts))
                    self.assertIsNone(got[0])  # Mask never falls through to 99.
                    self.assertEqual(got[1], 4.)
                    self.assertIsNone(got[-1])
            self.assertGreaterEqual(new.sample_batches_rejected, 12)
            self.assertGreater(new.sample_points_rejected, 100)
            self.assertEqual(new.block_reads, old.block_reads)

    def test_disjoint_tiles_do_not_do_sided_cell_work(self):
        # Keep the full batch inside one tile, with different reference points
        # at its native boundaries. Far-away files must not inspect each cell.
        points = [self.pos(self.local,1+i/1000,1.5) for i in range(1000)]
        towards = [self.pos(self.local,1.5,1.5)]*len(points)
        with self.env() as new, self.env(UnfilteredRasterEnvironment) as old:
            with patch('afp_lab.raster_surface._sided_cell', wraps=_sided_cell) as sided:
                got = new._sample_many('ground', points, towards=towards)
                self.assertEqual(sided.call_count, 2*len(points))
            self.assertEqual(got, old._sample_many('ground', points, towards=towards))
            self.assertEqual(new.sample_batches_rejected, 13)
            self.assertEqual(new.sample_points_rejected, 13*len(points))

    def test_nonfinite_projection_is_not_pruned(self):
        with self.env() as new:
            with patch.object(new, '_project', return_value=((float('nan'), 0.),)):
                with self.assertRaises(RasterError) as caught:
                    new._sample_many('ground',[(0.,0.)])
            self.assertEqual(caught.exception.code, 'geometry_resolution_failed')
            self.assertEqual(new.sample_batches_rejected, 0)

    def test_affine_enclosure_conservative_at_tolerant_boundary(self):
        from affine import Affine
        identity = Affine.identity()
        for x, expect in [(-PIXEL_EPS/2,False),(-PIXEL_EPS*2,True),
                          (10+PIXEL_EPS/2,False),(10+PIXEL_EPS*2,True)]:
            self.assertEqual(_outside_pixel_bounds(identity,_projected_bounds([(x,5)]),10,10),expect)
        self.assertFalse(_outside_pixel_bounds(identity,None,10,10))


if __name__ == '__main__':
    unittest.main()
