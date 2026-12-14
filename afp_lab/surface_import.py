"""Inspect and register local, explicitly aligned GeoTIFF elevation datasets."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

from .raster_surface import (SCHEMA, RasterError, _identifier, _rasterio, file_sha256,
                             list_datasets, load_manifest, public_snapshot, revision_digest)
from .paths import ROOT

UNITS = {'m': 1.0, 'metre': 1.0, 'meter': 1.0, 'metres': 1.0, 'meters': 1.0,
         'ft': .3048, 'foot': .3048, 'feet': .3048,
         'us_survey_foot': 1200 / 3937, 'cm': .01, 'mm': .001}


def _finite(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f'{name} must be a finite number')
    return float(value)


def _unit(value):
    if not isinstance(value, str) or value.strip().lower() not in UNITS:
        raise ValueError('A known vertical unit is required: m, ft, us_survey_foot, cm or mm')
    return value.strip().lower(), UNITS[value.strip().lower()]


def _json_number(value):
    if value is None or math.isfinite(float(value)):
        return value
    return str(value)


def inspect_file(path, *, band=None, vertical_unit=None, vertical_reference=None):
    """Return a draft descriptor; unknown vertical metadata stays unknown."""
    rio = _rasterio()
    import numpy as np
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f'Not a local raster file: {path}')
    with rio.open(path) as dataset:
        if dataset.driver != 'GTiff':
            raise ValueError('Only local GeoTIFF rasters are supported')
        if band is None:
            if dataset.count != 1:
                raise ValueError('A multiband raster needs an explicit elevation band')
            band = 1
        if type(band) is not int or not 1 <= band <= dataset.count:
            raise ValueError('Elevation band is outside the raster band range')
        if np.dtype(dataset.dtypes[band - 1]).kind not in 'iuf':
            raise ValueError('Elevation must be a real numeric raster band')
        if dataset.colorinterp[band - 1].name in ('red', 'green', 'blue', 'alpha', 'palette'):
            raise ValueError('RGB, alpha and palette bands are not elevation data')
        if not dataset.crs or not (dataset.crs.is_projected or dataset.crs.is_geographic):
            raise ValueError('An explicit geographic or projected horizontal CRS is required')
        transform = dataset.transform
        if not all(math.isfinite(v) for v in transform[:6]) or transform.determinant == 0:
            raise ValueError('The GeoTIFF must have an invertible finite affine transform')
        source_unit = vertical_unit or dataset.units[band - 1]
        if source_unit:
            source_unit, unit_to_m = _unit(source_unit)
        else:
            unit_to_m = None
        scale = _finite(dataset.scales[band - 1], 'band scale')
        offset = _finite(dataset.offsets[band - 1], 'band offset')
        if scale == 0:
            raise ValueError('A zero elevation scale is not supported')
        dependencies = []
        for name in sorted(set(dataset.files)):
            dependency = Path(name).resolve()
            if not dependency.is_file():
                raise ValueError('GeoTIFF dependencies must be local files')
            dependencies.append({'name': dependency.name, 'source_path': str(dependency),
                                 'sha256': file_sha256(dependency)})
        bounds_wgs84 = list(rio.warp.transform_bounds(dataset.crs, 'EPSG:4326',
                                                     *dataset.bounds, densify_pts=21))
        if not all(math.isfinite(value) for value in bounds_wgs84):
            raise ValueError('The GeoTIFF extent cannot be transformed to WGS84')
        return {'source_path': str(path), 'source_sha256': file_sha256(path), 'band': band,
                'crs': dataset.crs.to_wkt(), 'width': dataset.width, 'height': dataset.height,
                'transform': list(transform[:6]), 'bounds': list(dataset.bounds),
                'bounds_wgs84': bounds_wgs84,
                'pixel_size': [math.hypot(transform.a, transform.d),
                               math.hypot(transform.b, transform.e)],
                'area_or_point': dataset.tags().get('AREA_OR_POINT', 'Area'),
                'dtype': dataset.dtypes[band - 1], 'nodata': _json_number(dataset.nodatavals[band - 1]),
                'scale': scale, 'offset': offset, 'source_unit': source_unit,
                'unit_to_m': unit_to_m, 'vertical_reference': vertical_reference,
                'vertical_offset_m': 0.0, 'vertical_transform_basis': None,
                'source': None, 'license': None, 'acquisition_period': None,
                'block_shape': list(dataset.block_shapes[band - 1]),
                'source_files': dependencies}


def inspect_dataset(ground_files, surface_files=(), *, dataset_id='local-environment',
                    label=None, ground_band=None, surface_band=None,
                    ground_unit=None, surface_unit=None, vertical_reference=None,
                    alignment_evidence=None, source=None, license=None):
    _identifier(dataset_id)
    if not ground_files:
        raise ValueError('At least one DEM is required')
    ground = [inspect_file(path, band=ground_band, vertical_unit=ground_unit,
                           vertical_reference=vertical_reference) for path in ground_files]
    surface = [inspect_file(path, band=surface_band, vertical_unit=surface_unit,
                            vertical_reference=vertical_reference) for path in surface_files]
    return {'schema': SCHEMA, 'dataset_id': dataset_id, 'label': label or dataset_id,
            'state': 'draft', 'ground_files': ground, 'surface_files': surface,
            'vertical_reference': vertical_reference, 'vertical_unit': 'm',
            'alignment_status': 'verified' if alignment_evidence else 'unverified',
            'alignment_evidence': alignment_evidence, 'source': source, 'license': license,
            'acquisition_period': None, 'retrieved_at': datetime.now(timezone.utc).isoformat(),
            'overlap_policy': 'first-file',
            'processing': {'algorithm': 'native-grid-metre-copy-v1',
                           'resampling': 'none', 'rasterio_version': _rasterio().__version__}}


def _validate_draft(value):
    if not isinstance(value, dict) or value.get('schema') != SCHEMA:
        raise ValueError('Unsupported dataset manifest schema')
    _identifier(value.get('dataset_id'))
    if value.get('state') != 'draft':
        raise ValueError('Register requires an inspected draft manifest')
    for key in ('vertical_reference', 'alignment_evidence', 'source', 'license'):
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise ValueError(f'{key} must be explicitly documented before registration')
    if value.get('alignment_status') not in ('verified', 'paired_relative_verified'):
        raise ValueError('Vertical alignment must be explicitly verified')
    if value.get('overlap_policy') != 'first-file':
        raise ValueError('Only explicit first-file priority is supported')
    if not isinstance(value.get('ground_files'), list) or not value['ground_files']:
        raise ValueError('At least one DEM is required')
    if not isinstance(value.get('surface_files', []), list):
        raise ValueError('surface_files must be a list')
    for entry in value['ground_files'] + value.get('surface_files', []):
        _, factor = _unit(entry.get('source_unit'))
        if not math.isclose(_finite(entry.get('unit_to_m'), 'unit_to_m'), factor, rel_tol=1e-12):
            raise ValueError('unit_to_m does not match the declared source unit')
        reference = entry.get('vertical_reference')
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError('Each input needs an explicit vertical reference')
        offset = _finite(entry.get('vertical_offset_m', 0), 'vertical_offset_m')
        if reference != value['vertical_reference'] or offset != 0:
            basis = entry.get('vertical_transform_basis')
            if not isinstance(basis, str) or not basis.strip():
                raise ValueError('A different vertical reference or applied offset needs vertical_transform_basis')
        if type(entry.get('band')) is not int or entry['band'] < 1:
            raise ValueError('A valid elevation band is required')


def _normalise_file(entry, destination, *, allow_empty=False):
    rio = _rasterio()
    import numpy as np
    # Reinspect original bytes and dependencies. A stale inspect draft is not a
    # licence to freeze changed source data under its old provenance.
    current = inspect_file(entry['source_path'], band=entry['band'],
                           vertical_unit=entry['source_unit'],
                           vertical_reference=entry['vertical_reference'])
    if (current['source_sha256'] != entry.get('source_sha256')
            or current['source_files'] != entry.get('source_files')):
        raise RasterError('dataset_hash_mismatch', 'An input changed after inspect; inspect it again')
    for key in ('crs', 'width', 'height', 'transform', 'scale', 'offset'):
        if current[key] != entry.get(key):
            raise ValueError(f'The inspected {key} must not be edited; regenerate the draft')
    valid_count, invalid_count, minimum, maximum = 0, 0, None, None
    factor = entry['unit_to_m']
    with rio.Env(GDAL_TIFF_INTERNAL_MASK=True):
        with rio.open(entry['source_path']) as source:
            profile = {'driver': 'GTiff', 'width': source.width, 'height': source.height,
                       'count': 1, 'crs': source.crs, 'transform': source.transform,
                       'dtype': 'float64', 'nodata': float('nan'), 'tiled': True,
                       'blockxsize': 256, 'blockysize': 256, 'compress': 'deflate',
                       'BIGTIFF': 'IF_SAFER'}
            with rio.open(destination, 'w', **profile) as target:
                target.set_band_unit(1, 'm')
                target.update_tags(AREA_OR_POINT=entry['area_or_point'])
                for _, window in target.block_windows(1):
                    raw = source.read(entry['band'], window=window)
                    valid = source.read_masks(entry['band'], window=window) != 0
                    valid &= np.isfinite(raw)
                    nodata = source.nodatavals[entry['band'] - 1]
                    if nodata is not None and math.isfinite(nodata):
                        valid &= raw != nodata
                    data = ((raw.astype('float64') * entry['scale'] + entry['offset']) * factor
                            + entry.get('vertical_offset_m', 0))
                    valid &= np.isfinite(data)
                    selected = data[valid]
                    valid_count += int(valid.sum())
                    invalid_count += int(data.size - valid.sum())
                    if selected.size:
                        low, high = float(selected.min()), float(selected.max())
                        minimum = low if minimum is None else min(minimum, low)
                        maximum = high if maximum is None else max(maximum, high)
                    data[~valid] = np.nan
                    target.write(data, 1, window=window)
                    target.write_mask(valid.astype('uint8') * 255, window=window)
    if valid_count == 0 and not allow_empty:
        raise ValueError('An elevation raster has no valid numeric cells')
    result = {key: current[key] for key in ('crs', 'width', 'height', 'transform', 'bounds',
                                          'bounds_wgs84', 'pixel_size', 'area_or_point')}
    result.update({'path': destination.name, 'sha256': file_sha256(destination), 'band': 1,
                   'vertical_unit': 'm', 'scale': 1.0, 'offset': 0.0,
                   'quality': {'valid_cells': valid_count, 'nodata_cells': invalid_count,
                               'min_m': minimum, 'max_m': maximum},
                   'source_data': {'sha256': entry['source_sha256'], 'band': entry['band'],
                                   'files': [{k: item[k] for k in ('name', 'sha256')}
                                             for item in entry['source_files']],
                                   'scale': entry['scale'], 'offset': entry['offset'],
                                   'unit': entry['source_unit'], 'unit_to_m': factor,
                                   'vertical_reference': entry['vertical_reference'],
                                   'source': entry.get('source'), 'license': entry.get('license'),
                                   'acquisition_period': entry.get('acquisition_period'),
                                   'vertical_offset_m': entry.get('vertical_offset_m', 0),
                                   'vertical_transform_basis': entry.get('vertical_transform_basis')}})
    return result


def register_dataset(manifest, store, *, quality_policy=None, source_assets=None,
                     _normalizer=None, _quality_reporter=None):
    """Freeze independent native grids in one documented vertical reference."""
    if isinstance(manifest, (str, Path)):
        manifest = json.loads(Path(manifest).read_text(encoding='utf-8-sig'))
    _validate_draft(manifest)
    root = Path(store).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix='.register-', dir=root))
    try:
        result = {key: manifest.get(key) for key in (
            'schema', 'dataset_id', 'label', 'vertical_reference', 'alignment_status',
            'alignment_evidence', 'source', 'license', 'acquisition_period', 'retrieved_at',
            'overlap_policy')}
        result.update({'state': 'ready', 'vertical_unit': 'm',
                       'processing': {'algorithm': 'native-grid-metre-copy-v1', 'resampling': 'none',
                                      'rasterio_version': _rasterio().__version__,
                                      'gdal_version': _rasterio().__gdal_version__}})
        normalizer = _normalizer or _normalise_file
        for kind in ('ground', 'surface'):
            result[f'{kind}_files'] = [normalizer(entry, temporary / f'{kind}-{i:04d}.tif', allow_empty=quality_policy is not None)
                                      for i, entry in enumerate(manifest.get(f'{kind}_files', []))]
        bounds = [entry['bounds_wgs84'] for entry in result['ground_files'] + result['surface_files']]
        result['bounds_wgs84'] = [min(b[0] for b in bounds), min(b[1] for b in bounds),
                                  max(b[2] for b in bounds), max(b[3] for b in bounds)]
        if quality_policy is not None:
            from .surface_quality import SCHEMA_V2, FEATURES, SAMPLING_V2, policy, report
            p = policy(quality_policy)
            quality_report, quality_assets = (_quality_reporter or report)(result['ground_files'], result['surface_files'], temporary, p)
            result.update(schema=SCHEMA_V2, required_features=list(FEATURES), sampling_requirement=SAMPLING_V2,
                          quality_policy=p, quality_report=quality_report, quality_assets=quality_assets,
                          source_assets=source_assets or [])
        revision = revision_digest(result)
        result['revision_sha256'] = revision
        (temporary / 'manifest.json').write_text(json.dumps(result, ensure_ascii=False, indent=2,
                                                           allow_nan=False) + '\n', encoding='utf-8')
        parent = root / result['dataset_id']
        parent.mkdir(exist_ok=True)
        if not parent.resolve().is_relative_to(root):
            raise ValueError('Dataset directory must stay inside its store')
        destination = parent / revision
        if destination.exists():
            existing = load_manifest(root, result['dataset_id'], revision, verify_files=True)
            return public_snapshot(existing)
        try:
            os.rename(temporary, destination)
        except FileExistsError:
            existing = load_manifest(root, result['dataset_id'], revision, verify_files=True)
            return public_snapshot(existing)
        return public_snapshot(result)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    inspect = commands.add_parser('inspect', help='Inspect local GeoTIFFs and write an editable draft')
    inspect.add_argument('--dem', type=Path, action='append', required=True)
    inspect.add_argument('--surface', type=Path, action='append', default=[])
    inspect.add_argument('--dataset-id', default='local-environment')
    inspect.add_argument('--label')
    inspect.add_argument('--dem-band', type=int)
    inspect.add_argument('--surface-band', type=int)
    inspect.add_argument('--ground-unit')
    inspect.add_argument('--surface-unit')
    inspect.add_argument('--vertical-reference')
    inspect.add_argument('--alignment-evidence')
    inspect.add_argument('--source')
    inspect.add_argument('--license')
    inspect.add_argument('--out', type=Path, required=True)
    register = commands.add_parser('register', help='Create a new immutable registered revision')
    register.add_argument('--manifest', type=Path, required=True)
    register.add_argument('--store', type=Path, default=ROOT / 'environment-data')
    listing = commands.add_parser('list', help='List registered metadata without importing Rasterio')
    listing.add_argument('--store', type=Path, default=ROOT / 'environment-data')
    args = parser.parse_args(argv)
    try:
        if args.command == 'inspect':
            result = inspect_dataset(args.dem, args.surface, dataset_id=args.dataset_id,
                                     label=args.label, ground_band=args.dem_band,
                                     surface_band=args.surface_band, ground_unit=args.ground_unit,
                                     surface_unit=args.surface_unit, vertical_reference=args.vertical_reference,
                                     alignment_evidence=args.alignment_evidence, source=args.source,
                                     license=args.license)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                                encoding='utf-8')
            print(json.dumps({'manifest': str(args.out), 'state': 'draft', 'dataset_id': result['dataset_id']}))
        elif args.command == 'register':
            print(json.dumps(register_dataset(args.manifest, args.store), ensure_ascii=False, allow_nan=False))
        else:
            print(json.dumps({'datasets': list_datasets(args.store)}, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        code = getattr(exc, 'code', 'invalid_dataset')
        parser.exit(1, f'{code}: {exc}\n')


if __name__ == '__main__':
    main()
