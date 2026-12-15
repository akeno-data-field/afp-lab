"""Bounded, deterministic single-link height design. Predictions, not measurements.

The only variable in V0.1 is source antenna height AGL. Every candidate uses
exactly the coverage link evaluator; no monotonicity or interpolation assumption.
"""
from copy import deepcopy
from decimal import Decimal
import math

MAX_CANDIDATES = 201
MAX_DISTANCE_M = 15_000
SCHEMA = 'afp-link-design-v1'


def _number(value, name, lo, hi):
    if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f'{name}: expected number {lo}..{hi}')
    return float(value)


def search_spec(value):
    if not isinstance(value, dict) or set(value) != {'min_m', 'max_m', 'step_m', 'target_margin_db'}:
        raise ValueError('Link Design search requires min_m, max_m, step_m and target_margin_db')
    result = dict(min_m=_number(value['min_m'], 'Minimum height AGL', .1, 100),
                  max_m=_number(value['max_m'], 'Maximum height AGL', .1, 100),
                  step_m=_number(value['step_m'], 'Height step', .1, 100),
                  target_margin_db=_number(value['target_margin_db'], 'Target margin', 0, 40))
    if result['max_m'] < result['min_m']:
        raise ValueError('Maximum height must be >= minimum height')
    candidate_heights(result)
    return result


def candidate_heights(spec):
    """Inclusive bounds, even when the final step is shorter than requested."""
    low, high, step = (Decimal(str(spec[k])) for k in ('min_m', 'max_m', 'step_m'))
    if step <= 0 or high < low:
        raise ValueError('Invalid search range')
    count = int((high - low) // step) + 1
    if count + int(low + (count - 1) * step != high) > MAX_CANDIDATES:
        raise ValueError(f'Link Design supports at most {MAX_CANDIDATES} candidate heights; increase the step')
    heights = [low + i * step for i in range(count)]
    if heights[-1] != high:
        heights.append(high)
    return [float(h) for h in heights]


def summarize(rows, target_margin_db):
    known = [row for row in rows if row['state'] == 'ok']
    unknown = [row for row in rows if row['state'] == 'unknown']
    met = [row for row in known if row['margin_db'] >= target_margin_db]
    minimum = min(met, key=lambda row: row['height_m']) if met else None
    best = min(known, key=lambda row: (-row['margin_db'], row['height_m'])) if known else None
    return dict(state='met' if minimum else 'indeterminate' if unknown else 'not_met',
                minimum_height_m=minimum['height_m'] if minimum else None,
                minimum_margin_db=minimum['margin_db'] if minimum else None,
                lower_unknown_count=sum(row['height_m'] < minimum['height_m'] for row in unknown) if minimum else None,
                best_height_m=best['height_m'] if best else None,
                best_margin_db=best['margin_db'] if best else None,
                known_count=len(known), unknown_count=len(unknown), met_count=len(met),
                basis='evaluated candidates only; no interpolation or monotonicity assumption')


def evaluate_candidates(spec, baseline_height, evaluate, progress=None):
    """Pure search; evaluate(height) returns a summary (ok or unknown)."""
    spec = search_spec(spec)
    heights = candidate_heights(spec)
    extra_baseline = baseline_height not in heights
    total = len(heights) + int(extra_baseline)
    rows = []
    if progress:
        progress(0, total)
    for index, height in enumerate(heights):
        row = {**evaluate(height), 'height_m': height}
        rows.append(row)
        if progress:
            progress(index + 1, total)
    if extra_baseline:
        baseline = {**evaluate(baseline_height), 'height_m': baseline_height}
        if progress:
            progress(total, total)
    else:
        baseline = deepcopy(rows[heights.index(baseline_height)])
    return dict(candidates=rows, baseline=baseline, summary=summarize(rows, spec['target_margin_db']))


def _target(point, p, receiver_height):
    from .terrain import xy
    if not isinstance(point, dict):
        raise ValueError('Select a target point')
    lat = _number(point.get('lat'), 'Target latitude', -80, 80)
    lon = _number(point.get('lon'), 'Target longitude', -179, 179)
    x, y = (round(v, 3) for v in xy(lat, lon, p['origin_lat'], p['origin_lon']))
    b = dict(id=0, lat=lat, lon=lon, x=x, y=y, antenna_m=receiver_height)
    _check_distance(p, b)
    return b


def _check_distance(p, b):
    a = p['source']
    distance = math.hypot(b['x'] - a['x'], b['y'] - a['y'])
    if not 1 <= distance <= MAX_DISTANCE_M + .001:
        raise ValueError('Link Design distance must be 1 m..15 km')
    return distance


def direct_plan(raw, source_id, profile, point, receiver_height):
    from .field_config import check_field
    from .radio_profiles import validate_profile
    from .terrain import xy
    from .coverage import MAX_SOURCE_OFFSET_M, MODEL
    from . import planning_environment as environment
    raw = check_field(raw)
    if type(source_id) is not int:
        raise ValueError('Select a source node')
    node = next((n for n in raw['nodes'] if n['id'] == source_id), None)
    if node is None:
        raise ValueError('Source node not found')
    profile = validate_profile(profile)
    g = raw['geography']
    lat0, lon0 = g['origin_lat'], g['origin_lon']
    x, y = (round(v, 3) for v in xy(node['lat'], node['lon'], lat0, lon0))
    if max(abs(x), abs(y)) > MAX_SOURCE_OFFSET_M:
        raise ValueError('Source exceeds Field extent; move origin or source')
    p = dict(model=MODEL, origin_lat=lat0, origin_lon=lon0,
             profile_step_m=_number(g.get('profile_step_m', 10), 'Profile step', 5, 100),
             source=dict(id=source_id, label=str(node.get('label', f'N{source_id}')),
                         lat=node['lat'], lon=node['lon'], x=x, y=y,
                         antenna_m=_number(node.get('antenna_m', 2), 'Source height AGL', .1, 100)),
             settings=deepcopy(profile['settings']), radio_profile=profile,
             receiver_antenna_m=receiver_height)
    p.update(environment.plan_conditions(raw, [profile]))
    return p, _target(point, p, receiver_height)


def prepare_request(req):
    """Current Field or exact frozen grid centre, never implicitly mix them."""
    from . import planning_environment as environment
    from .coverage import plan as coverage_plan, endpoint
    from .radio_planner_api import frozen_config
    from .field_config import check_field
    if not isinstance(req, dict):
        raise ValueError('Link Design request must be an object')
    spec = search_spec(req.get('search'))
    rx = _number(req.get('receiver_antenna_m'), 'Receiver height AGL', .1, 100)
    frozen = req.get('frozen')
    original = None
    if frozen is not None:
        if not isinstance(frozen, dict) or 'config' in req:
            raise ValueError('Choose either frozen coverage or current Field')
        raw = frozen_config(frozen)
        saved = frozen['plan']
        options = {k: saved[k] for k in ('radius_m', 'spacing_m', 'receiver_antenna_m',
                                         'stable_margin_db', 'radio_profile')}
        original = coverage_plan(raw, dict(options, source_id=saved['source']['id']),
                                 allow_large='propagation' in saved)
        if any((any(saved['source'].get(key) != value for key, value in val.items())
                if k == 'source' else saved.get(k) != val) for k, val in original.items()):
            raise ValueError('Frozen coverage plan mismatch; recalculate coverage')
        old_b = endpoint(original, frozen['row'], frozen['col'])
        if old_b is None:
            raise ValueError('Target lies outside the frozen coverage')
        _check_distance(original, old_b)
        if not isinstance(frozen.get('cell'), dict):
            raise ValueError('Frozen coverage cell is missing')
        # The search can change receiver height, but the saved map remains frozen.
        p = deepcopy(original)
        p['receiver_antenna_m'] = rx
        b = dict(old_b, antenna_m=rx)
    else:
        raw = check_field(req['config'])
        p, b = direct_plan(raw, req.get('source_id'), req['radio_profile'], req.get('target'), rx)
    environment.preflight_plan(p, receiver=True)
    return raw, p, b, spec, original


def evaluate_at(p, b, dem, height, *, detail=False):
    from .coverage import link, missing_data
    from . import planning_environment as environment
    candidate = dict(p, source=dict(p['source'], antenna_m=height))
    try:
        value = link(candidate, b, dem)
    except (ValueError, OSError, RuntimeError) as exc:
        reason = environment.unknown_reason(exc)
        if reason or missing_data(exc):
            return dict(state='unknown', reason=reason or 'dem_unavailable', detail=str(exc)), None
        raise
    row = dict(state='ok', rssi_dbm=value['rssi_dbm'], margin_db=value['margin_db'],
               los=value['los'], fresnel60=value['fresnel60'])
    for k in ('distance_m', 'obstacle_m', 'min_clearance_m', 'min_fresnel_ratio', 'fspl_db',
              'diffraction_db', 'loss_breakdown', 'physical_geometry', 'quality_flags'):
        if k in value:
            row[k] = deepcopy(value[k])
    return row, value if detail else None


def verify_frozen(frozen, original, b, dem, actual_source):
    from . import planning_environment as environment
    from .coverage import cell_values
    if frozen.get('source_kind') != actual_source:
        raise ValueError('Terrain source differs from frozen coverage')
    old_b = dict(b, antenna_m=original['receiver_antenna_m'])
    row, value = evaluate_at(original, old_b, dem, original['source']['antenna_m'], detail=True)
    expected = frozen['cell']
    if 'unknown' in expected:
        # Unknown in the map can become a valid link at other heights, but not
        # when replaying exactly the same condition on a different data revision.
        if row['state'] != 'unknown' or row['reason'] != expected['unknown']:
            raise ValueError('Unknown state differs from frozen coverage; recalculate')
    elif value is None or cell_values(original, value) != expected:
        raise ValueError('Point differs from frozen prediction; recalculate coverage')
    if 'propagation' in original:
        if frozen['environment_snapshot'].get('classification') is not None and hasattr(dem, 'classifier'):
            dem.classifier()
        environment.validate_provenance(frozen['environment_snapshot'], dem.snapshot())
        environment.validate_implementation(frozen['propagation_snapshot'], original)
    if actual_source == 'gsi_dem':
        tiles = getattr(dem, 'provenance', {})
        saved = frozen.get('tiles', {})
        if not tiles or any(saved.get(k) != v for k, v in tiles.items()):
            raise ValueError('DEM cache differs from frozen coverage; recalculate')
