import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from afp_lab.raster_surface import RasterEnvironment, RasterError, capabilities, file_sha256, list_datasets
from afp_lab.surface_import import inspect_dataset, register_dataset

HAS_RASTERIO = importlib.util.find_spec('rasterio') is not None


def write_raster(path, data, *, crs='EPSG:4326', transform=None, unit='m',
                 scale=1, offset=0, nodata=None, mask=None, point=False):
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    data = np.asarray(data)
    transform = transform or from_origin(0, .01, .001, .001)
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
        with rasterio.open(path, 'w', driver='GTiff', count=1, dtype=data.dtype,
                           width=data.shape[1], height=data.shape[0], crs=crs,
                           transform=transform, nodata=nodata) as target:
            target.write(data, 1)
            target.scales = [scale]
            target.offsets = [offset]
            if unit is not None:
                target.set_band_unit(1, unit)
            if mask is not None:
                target.write_mask(np.asarray(mask, dtype='uint8'))
            if point:
                target.update_tags(AREA_OR_POINT='Point')
    return Path(path)


def draft_for(dem, dsm=None, **options):
    return inspect_dataset([dem], [dsm] if dsm else [], dataset_id='synthetic-test',
                           vertical_reference='synthetic local zero',
                           alignment_evidence='Both synthetic arrays share the explicitly defined zero.',
                           source='Synthetic test fixture, not a measured site', license='CC0', **options)


class TestRasterCapabilities(unittest.TestCase):
    def test_native_probe_reports_broken_installation_without_breaking_metadata(self):
        with patch('afp_lab.raster_surface.importlib.util.find_spec', return_value=object()), \
             patch('afp_lab.raster_surface._rasterio', side_effect=RasterError('dependency_unavailable', 'native load failed')) as loader:
            metadata = capabilities()
            self.assertTrue(metadata['rasterio_installed'])
            self.assertFalse(metadata['rasterio_load_checked'])
            loader.assert_not_called()
            probed = capabilities(probe=True)
            self.assertFalse(probed['rasterio_available'])
            self.assertTrue(probed['rasterio_load_checked'])
            self.assertEqual(probed['rasterio_error'], 'dependency_unavailable')


@unittest.skipUnless(HAS_RASTERIO, 'Optional Rasterio is not installed')
class TestSurfaceImport(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = self.root / 'store'

    def tearDown(self):
        self.temporary.cleanup()

    def test_scale_offset_units_masks_and_negative_elevations(self):
        dem = write_raster(self.root / 'dem.tif', [[-8, -4, 0, 2, 4]],
                           unit='ft', scale=.5, offset=2, mask=[[255, 255, 0, 255, 255]])
        original_hash = file_sha256(dem)
        result = register_dataset(draft_for(dem), self.store)
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            self.assertAlmostEqual(env.sample(.0095, .0005), -.6096)
            self.assertEqual(env.sample(.0095, .0015), 0)
            self.assertAlmostEqual(env.sample(.0095, .0035), .9144)
            with self.assertRaises(RasterError) as caught:
                env.sample(.0095, .0025)
            self.assertEqual(caught.exception.code, 'ground_nodata')
            self.assertEqual(env.block_reads, 1)
        self.assertEqual(file_sha256(dem), original_hash)

    def test_unknown_unit_and_height_reference_are_not_assumed(self):
        dem = write_raster(self.root / 'dem.tif', [[1., 2.]], unit=None)
        draft = draft_for(dem)
        self.assertIsNone(draft['ground_files'][0]['source_unit'])
        with self.assertRaisesRegex(ValueError, 'vertical unit'):
            register_dataset(draft, self.store)
        draft = draft_for(dem, ground_unit='m')
        draft['vertical_reference'] = None
        with self.assertRaisesRegex(ValueError, 'vertical_reference'):
            register_dataset(draft, self.store)

    def test_explicit_vertical_offset_between_references(self):
        dem = write_raster(self.root / 'dem.tif', [[100., 100.]])
        draft = draft_for(dem)
        entry = draft['ground_files'][0]
        entry['vertical_reference'] = 'Different documented synthetic zero'
        entry['vertical_offset_m'] = -90
        with self.assertRaisesRegex(ValueError, 'vertical_transform_basis'):
            register_dataset(draft, self.store)
        entry['vertical_transform_basis'] = 'Synthetic datum difference is exactly -90 m everywhere.'
        result = register_dataset(draft, self.store)
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            self.assertEqual(env.sample(.0095, .0005), 10)

    def test_immutable_copy_idempotence_and_hash_checks(self):
        dem = write_raster(self.root / 'dem.tif', [[1., 2.]])
        draft = draft_for(dem)
        first = register_dataset(draft, self.store)
        self.assertEqual(register_dataset(draft, self.store)['revision_sha256'], first['revision_sha256'])
        write_raster(dem, [[9., 9.]])
        with RasterEnvironment(self.store, first['dataset_id'], first['revision_sha256']) as env:
            self.assertEqual(env.sample(.0095, .0005), 1)
        with self.assertRaises(RasterError) as caught:
            register_dataset(draft, self.store)
        self.assertEqual(caught.exception.code, 'dataset_hash_mismatch')
        second = register_dataset(draft_for(dem), self.store)
        self.assertNotEqual(first['revision_sha256'], second['revision_sha256'])
        path = self.store / first['dataset_id'] / first['revision_sha256'] / 'ground-0000.tif'
        with path.open('ab') as stream:
            stream.write(b'changed')
        with self.assertRaises(RasterError) as caught:
            RasterEnvironment(self.store, first['dataset_id'], first['revision_sha256'])
        self.assertEqual(caught.exception.code, 'dataset_hash_mismatch')

    def test_point_grid_preserves_gdal_transform(self):
        dem = write_raster(self.root / 'dem.tif', [[1., 2.], [3., 4.]], point=True)
        draft = draft_for(dem)
        result = register_dataset(draft, self.store)
        self.assertEqual(result['ground_files'][0]['transform'], draft['ground_files'][0]['transform'])
        self.assertEqual(result['ground_files'][0]['area_or_point'], 'Point')
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            self.assertEqual(env.sample(.0095, .0005), 1)

    def test_nan_inf_and_numeric_nodata_remain_missing(self):
        dem = write_raster(self.root / 'dem.tif', [[0., float('nan'), float('inf'), -999.]], nodata=-999)
        result = register_dataset(draft_for(dem), self.store)
        self.assertEqual(result['ground_files'][0]['quality']['nodata_cells'], 3)
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            self.assertEqual(env.sample(.0095, .0005), 0)
            for lon in (.0015, .0025, .0035):
                with self.assertRaises(RasterError):
                    env.sample(.0095, lon)

    def test_external_mask_is_frozen_into_registered_copy(self):
        import numpy as np
        import rasterio
        dem = write_raster(self.root / 'dem.tif', [[1., 2.]])
        with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=False):
            with rasterio.open(dem, 'r+') as source:
                source.write_mask(np.array([[255, 0]], dtype='uint8'))
        self.assertTrue(Path(str(dem) + '.msk').exists())
        draft = draft_for(dem)
        self.assertEqual(len(draft['ground_files'][0]['source_files']), 2)
        result = register_dataset(draft, self.store)
        directory = self.store / result['dataset_id'] / result['revision_sha256']
        self.assertFalse(list(directory.glob('*.msk')))
        Path(str(dem) + '.msk').unlink()
        with RasterEnvironment(self.store, result['dataset_id'], result['revision_sha256']) as env:
            with self.assertRaises(RasterError) as caught:
                env.sample(.0095, .0015)
            self.assertEqual(caught.exception.code, 'ground_nodata')

    def test_missing_crs_and_non_numeric_bands_are_rejected(self):
        import numpy as np
        from afp_lab.surface_import import inspect_file
        no_crs = write_raster(self.root / 'no-crs.tif', [[1., 2.]], crs=None)
        with self.assertRaisesRegex(ValueError, 'CRS'):
            inspect_file(no_crs)
        complex_dem = write_raster(self.root / 'complex.tif', np.array([[1 + 2j]], dtype='complex64'))
        with self.assertRaisesRegex(ValueError, 'real numeric'):
            inspect_file(complex_dem)

    def test_metadata_and_constructor_do_not_import_rasterio(self):
        dem = write_raster(self.root / 'dem.tif', [[1., 2.]])
        result = register_dataset(draft_for(dem), self.store)
        script = '''
import builtins, json, sys
original = builtins.__import__
def blocked(name, *args, **kwargs):
    if name == 'rasterio' or name.startswith('rasterio.'):
        raise AssertionError('Metadata operation imported rasterio')
    return original(name, *args, **kwargs)
builtins.__import__ = blocked
from afp_lab.raster_surface import list_datasets, RasterEnvironment, capabilities
assert len(list_datasets(sys.argv[1])) == 1
assert capabilities()['dataset_schema'] == 'afp-environment-dataset-v1'
env = RasterEnvironment(sys.argv[1], sys.argv[2], sys.argv[3])
assert env.snapshot()['state'] == 'ready'
'''
        subprocess.run([sys.executable, '-c', script, str(self.store), result['dataset_id'],
                        result['revision_sha256']], check=True, capture_output=True, text=True)
        snapshot = json.dumps(list_datasets(self.store))
        self.assertNotIn(str(self.root), snapshot)
        self.assertNotIn('source_path', snapshot)

    def test_cli_inspect_register_and_list(self):
        dem = write_raster(self.root / 'dem.tif', [[1., 2.]])
        draft = self.root / 'draft.json'
        base = [sys.executable, '-m', 'afp_lab.surface_import']
        subprocess.run(base + ['inspect', '--dem', str(dem), '--dataset-id', 'cli-test',
                               '--vertical-reference', 'synthetic local zero',
                               '--alignment-evidence', 'Shared synthetic zero', '--source', 'Synthetic',
                               '--license', 'CC0', '--out', str(draft)], check=True, capture_output=True)
        registered = subprocess.run(base + ['register', '--manifest', str(draft), '--store', str(self.store)],
                                    check=True, capture_output=True, text=True)
        result = json.loads(registered.stdout)
        listing = subprocess.run(base + ['list', '--store', str(self.store)],
                                 check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(listing.stdout)['datasets'][0]['revision_sha256'], result['revision_sha256'])


if __name__ == '__main__':
    unittest.main()
