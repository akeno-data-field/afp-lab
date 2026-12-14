"""Versioned, explicit research policy for local elevation inconsistencies."""
import hashlib
import json
import math

EPSILON = 1e-6
SCHEMA_V2 = 'afp-environment-dataset-v2'
FEATURES = ('surface-use-policy-v1', 'quality-evidence-v1', 'paired-native-sampling-v1')
SAMPLING_V2 = 'paired-native-cell-entry-mid-exit-v1'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def policy(value=None):
    if value is None:
        value = {'id': 'strict-v1'}
    if not isinstance(value, dict) or value.get('id') not in ('strict-v1', 'research-clamp-v1', 'clamp-v1'):
        raise ValueError('Unsupported surface quality policy')
    if value.get('roundoff_epsilon_m', EPSILON) != EPSILON:
        raise ValueError('The roundoff epsilon is fixed for this policy version')
    result = {'id': value['id'], 'roundoff_epsilon_m': EPSILON}
    if value['id'] == 'strict-v1':
        if set(value) - set(result):
            raise ValueError('Unexpected strict quality policy parameter')
        return result
    if value['id'] == 'clamp-v1':
        if set(value) - set(result) - {'small_m'}:
            raise ValueError('Unexpected clamp quality policy parameter')
        n = value.get('small_m', .1)
        if type(n) not in (int, float) or not math.isfinite(n) or not EPSILON <= n <= 100:
            raise ValueError('Clamp warning threshold must be finite and positive')
        result['small_m'] = float(n)
        return result
    if set(value) - {'id', 'roundoff_epsilon_m', 'small_m', 'max_m', 'reason'}:
        raise ValueError('Unexpected research quality policy parameter')
    for key in ('small_m', 'max_m'):
        n = value.get(key)
        if type(n) not in (int, float) or not math.isfinite(n) or not EPSILON <= n <= 100:
            raise ValueError('Research thresholds must be finite metres between epsilon and 100')
        result[key] = float(n)
    if result['small_m'] > result['max_m']:
        raise ValueError('Small threshold must not exceed maximum')
    if not isinstance(value.get('reason'), str) or not value['reason'].strip():
        raise ValueError('Document why the research thresholds are used')
    result['reason'] = value['reason'].strip()
    return result


def classify(ground, surface, p):
    """Return effective surface, classification, magnitude; None is unknown."""
    if ground is None or surface is None:
        return None, 'nodata', None
    d = ground - surface
    if d <= 0:
        return surface, 'normal', 0.
    if d <= EPSILON:
        return ground, 'roundoff', d
    if p['id'] == 'clamp-v1' or (p['id'] == 'research-clamp-v1' and d <= p['max_m']):
        return ground, 'small' if d <= p['small_m'] else 'warning', d
    return None, 'inconsistent', d


def report(ground_entries, surface_entries, directory, p, *, file_limit=100_000_000):
    """Exact, bounded native-cell review of pairs with identical grids.

    Different grids are deliberately not claimed to have been fully compared.
    Per-path quality checks use the original grids, not this report.
    """
    import numpy as np
    import rasterio
    from pathlib import Path
    from .raster_surface import file_sha256
    directory = Path(directory)
    grid = lambda e: (e['crs'], tuple(e['transform']), e['width'], e['height'])
    ground = {}
    for g in ground_entries:
        ground.setdefault(grid(g), g)
    total = dict(valid=0, nodata=0, normal=0, roundoff=0, small=0, warning=0, inconsistent=0)
    pairs, masks, compared, maximum = [], [], 0, 0.
    for i, s in enumerate(surface_entries):
        g = ground.get(grid(s))
        if g is None:
            pairs.append({'surface_sha256': s['sha256'], 'bounds_wgs84': s['bounds_wgs84'],
                          'state': 'different_grid_not_compared'})
            continue
        count = s['width'] * s['height']
        if compared + count > file_limit:
            pairs.append({'surface_sha256': s['sha256'], 'bounds_wgs84': s['bounds_wgs84'],
                          'state': 'inspection_budget_exceeded'})
            continue
        compared += count
        stats = {k: 0 for k in total}; high = 0.
        maskname = f'quality-{i:04d}.tif'
        with rasterio.open(directory / g['path']) as dem, rasterio.open(directory / s['path']) as dsm:
            opts = dsm.profile.copy(); opts.update(dtype='uint8', nodata=255, compress='deflate')
            with rasterio.open(directory / maskname, 'w', **opts) as out:
                for _, win in dsm.block_windows(1):
                    a, b = dem.read(1, window=win, masked=True), dsm.read(1, window=win, masked=True)
                    valid = ~np.ma.getmaskarray(a) & ~np.ma.getmaskarray(b) & np.isfinite(a.data) & np.isfinite(b.data)
                    d = a.data - b.data
                    codes = np.full(a.shape, 255, np.uint8)
                    codes[valid & (d <= 0)] = 0
                    codes[valid & (d > 0) & (d <= EPSILON)] = 1
                    codes[valid & (d > EPSILON)] = 4
                    if p['id'] in ('clamp-v1','research-clamp-v1'):
                        codes[valid & (d > EPSILON) & (d <= p['small_m'])] = 2
                        warning = valid & (d > p['small_m'])
                        if p['id'] == 'research-clamp-v1':warning &= d <= p['max_m']
                        codes[warning] = 3
                    stats['valid'] += int(valid.sum()); stats['nodata'] += int((~valid).sum())
                    for code, key in enumerate(('normal','roundoff','small','warning','inconsistent')):
                        stats[key] += int((codes == code).sum())
                    if valid.any(): high = max(high, float(d[valid].max()))
                    out.write(codes, 1, window=win)
        for k in total: total[k] += stats[k]
        maximum = max(maximum, high)
        pairs.append(dict(state='exact_native_grid', ground_sha256=g['sha256'], surface_sha256=s['sha256'],
                          bounds_wgs84=s['bounds_wgs84'], counts=stats, max_negative_difference_m=high))
        masks.append(dict(path=maskname, sha256=file_sha256(directory / maskname), role='quality_classification',
                          ground_sha256=g['sha256'], surface_sha256=s['sha256'],
                          bounds_wgs84=s['bounds_wgs84'], codec='uint8-quality-v1', used_for_calculation=False))
    return dict(schema='afp-quality-report-v1', method='exact-matching-native-grids-v1',
                counts=total, max_negative_difference_m=maximum, pairs=pairs, inspected_cells=compared,
                complete=all(x['state']=='exact_native_grid' for x in pairs),
                classes={'0':'normal','1':'roundoff','2':'small','3':'warning','4':'inconsistent','255':'nodata'}), masks
