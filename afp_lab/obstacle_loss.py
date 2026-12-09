"""DSM-only obstacle model: versioned research hypotheses, not ITU compliance.

The geometry represents vertical occupied columns, not observed materials. The
same horizontal interval is counted once, irrespective of raster subdivision.
"""
import copy
import heapq
import math

MODEL = 'obstacle-aware-hybrid-v1'
PROFILE_ID = 'dsm-only-hypothesis-v1'
ALGORITHM = 'native-interval-column-v1'
EARTH = 6371008.8
BANDS = {
    '920': {'min_mhz': 900., 'max_mhz': 930., 'generic_gamma': .30,
            'generic_amax': 30., 'vegetation_gamma': .17, 'vegetation_amax': 26.5,
            'terminal_db': 15.},
    '2400': {'min_mhz': 2400., 'max_mhz': 2500., 'generic_gamma': .50,
             'generic_amax': 40., 'vegetation_gamma': .34, 'vegetation_amax': 34.1,
             'terminal_db': 20.},
}
BASIS = ('Generic and terminal losses are uncalibrated research hypotheses. '
         'Vegetation reference: ITU-R P.833-10 Annex 1 Table 1, 949/2117.5 MHz; '
         'not validated in Akeno or a claim of P.833 compliance.')


def _number(value, name, low, high):
    if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{name}: expected finite number {low}..{high}')
    return float(value)


def normalize_profile(value=None):
    """Store every effective value, so subsequent default changes cannot silently alter a run."""
    if value is None:
        value = {}
    allowed = {'profile_id', 'unknown_policy', 'min_obstacle_height_m', 'bands', 'basis', 'geometry_algorithm'}
    if not isinstance(value, dict) or set(value) - allowed:
        raise ValueError('Invalid obstacle profile fields')
    if value.get('profile_id', PROFILE_ID) != PROFILE_ID or value.get('geometry_algorithm', ALGORITHM) != ALGORITHM:
        raise ValueError('Unsupported obstacle profile or geometry algorithm')
    if value.get('basis', BASIS) != BASIS:
        raise ValueError('Unsupported obstacle profile evidence basis')
    mode = value.get('unknown_policy', 'generic')
    if mode not in ('generic', 'unknown-as-hard'):
        raise ValueError('Unknown obstacle assumption')
    bands = value.get('bands', BANDS)
    # Version 1 has frozen frequency bands. Numerical research overrides are explicit.
    if not isinstance(bands, dict) or set(bands) != set(BANDS):
        raise ValueError('Both supported obstacle bands are required')
    normalized = copy.deepcopy(BANDS)
    for name, values in bands.items():
        if not isinstance(values, dict) or set(values) != set(BANDS[name]):
            raise ValueError('Incomplete obstacle band')
        for bound in ('min_mhz', 'max_mhz'):
            if values[bound] != BANDS[name][bound] or type(values[bound]) not in (int, float):
                raise ValueError('Frequency bounds are fixed in profile v1')
        for key in ('generic_gamma', 'vegetation_gamma'):
            normalized[name][key] = _number(values[key], key, 0., 20.)
        for key in ('generic_amax', 'vegetation_amax'):
            normalized[name][key] = _number(values[key], key, .001, 300.)
        normalized[name]['terminal_db'] = _number(values['terminal_db'], 'terminal_db', 0., 200.)
    return {'profile_id': PROFILE_ID, 'geometry_algorithm': ALGORITHM, 'basis': BASIS,
            'unknown_policy': mode, 'min_obstacle_height_m': _number(value.get('min_obstacle_height_m', .5), 'min_obstacle_height_m', .001, 100.),
            'bands': normalized}


def band_for(profile, frequency):
    for band in profile['bands'].values():
        if band['min_mhz'] <= frequency <= band['max_mhz']:
            return band
    raise ValueError('Obstacle-aware v1 supports 900–930 and 2400–2500 MHz only')


def saturated_loss(distance, gamma, amax):
    return -amax * math.expm1(-gamma * distance / amax)


class GeometryError(ValueError):
    """Invalid or incomplete native interval geometry."""


class SameAssumedTerminalObstacle(GeometryError):
    """Both endpoints occupy a single contiguous assumed hard obstacle."""


def nonoverlapping(raw, distance):
    """Sweep native cell intervals; zero-length contacts are not penetration.

    On an exactly shared grid edge use the highest valid column (conservative
    explicit approximation), never sum the two sides. O(n log n), bounded by
    the caller's native sample budget. Ties are deterministic.
    """
    events = {}
    rows = []
    for start, end, ground, surface in raw:
        if not all(math.isfinite(v) for v in (start, end, ground, surface)) or not 0 <= start <= end <= distance or surface < ground:
            raise GeometryError('Invalid native obstacle interval')
        if start == end:
            continue
        i = len(rows)
        rows.append((ground, surface))
        events.setdefault(start, [[], []])[0].append(i)
        events.setdefault(end, [[], []])[1].append(i)
    if not events or min(events) != 0 or max(events) != distance:
        raise GeometryError('Native obstacle intervals do not cover path')
    active = set()
    heap = []
    points = sorted(events)
    for s, e in zip(points, points[1:]):
        starts, ends = events[s]
        active.difference_update(ends)
        for i in starts:
            active.add(i)
            g, top = rows[i]
            heapq.heappush(heap, (-top, -g, i))
        while heap and heap[0][2] not in active:
            heapq.heappop(heap)
        if not heap:
            raise GeometryError('Native obstacle intervals contain a gap')
        g, top = rows[heap[0][2]]
        yield s, e, g, top


def _roots(a, b, c):
    disc = b*b - 4*a*c
    if disc < 0:
        return ()
    q = -.5 * (b + math.copysign(math.sqrt(disc), b))
    if q == 0:
        return (-b/(2*a),)
    return (q/a, c/q)


def occupied_length(s, e, ground, top, distance, za, zb):
    """Exact intersection of ray with a constant column and effective-Earth bulge.

    Length is horizontal, not the number of samples or a path of diffracted waves.
    """
    if e <= s or top <= ground:
        return 0.
    a = distance**2/(2*EARTH*(4/3))
    b = zb - za - a
    lo, hi = s/distance, e/distance
    cuts = sorted({lo, hi, *(x for z in (ground, top) for x in _roots(a,b,za-z) if lo < x < hi)})
    length = 0.
    for left, right in zip(cuts, cuts[1:]):
        t = (left+right)/2
        z = za + b*t + a*t*t
        if ground <= z <= top:
            length += (right-left)*distance
    return length


def evaluate(geometry, profile, frequency, actual_absolute, ground_result, knife_edge, wavelength):
    """Return incremental losses and evidence using a caller-owned terrain evaluator."""
    band = band_for(profile, frequency)
    d = geometry['distance_m']
    za, zb = actual_absolute
    threshold = profile['min_obstacle_height_m']
    intervals = list(nonoverlapping(geometry['obstacle_intervals'], d))
    occupied = [row[3]-row[2] >= threshold for row in intervals]
    endpoint_below = [z < geometry['endpoints'][key]['surface_m'] and
                      geometry['endpoints'][key]['surface_m'] - geometry['endpoints'][key]['ground_m'] >= threshold
                      for z, key in zip(actual_absolute, ('a', 'b'))]
    flags = ['dsm_vertical_column_approximation', 'classification_layer_not_used']
    if any(occupied):
        flags.append('height_only_assumed')
    if any(endpoint_below):
        flags.append('endpoint_class_assumed')
    if not ground_result['los']:
        flags.append('obstructed_ray_proxy')
    hard = profile['unknown_policy'] == 'unknown-as-hard'
    excluded = set()
    terminal_roles = {}
    terminal_count = 0
    if any(endpoint_below):
        for key, below, indexes in zip(('a','b'),endpoint_below,(range(len(intervals)), range(len(intervals)-1,-1,-1))):
            if not below:
                continue
            terminal_count += int(hard)
            for i in indexes:
                if not occupied[i]:
                    break
                terminal_roles[i] = 'both_terminals' if i in terminal_roles else 'terminal_'+key
                if hard:
                    if i in excluded and 'both_endpoints_same_assumed_run' not in flags:
                        flags.append('both_endpoints_same_assumed_run')
                    excluded.add(i)
        if terminal_count:
            flags.append('terminal_hard_loss_assumed')
    # Same contiguous run under the hard hypothesis is outside the model,
    # not a verified building or an inferred indoor radio link.
    if 'both_endpoints_same_assumed_run' in flags:
        raise SameAssumedTerminalObstacle('Both endpoints are in the same assumed hard obstacle')
    length = 0.
    hard_samples = [(s,g,g) for s,g,_ in geometry['samples']] if hard else []
    segments = []
    for i, (s,e,g,top) in enumerate(intervals):
        is_obstacle = occupied[i]
        inside = occupied_length(s,e,g,top,d,za,zb) if is_obstacle else 0.
        if is_obstacle and not hard:
            length += inside
        if is_obstacle and hard and i not in excluded:
            hard_samples.extend((x,g,top) for x in (s,(s+e)/2,e))
        segments.append({'s0_m':s,'s1_m':e,'ground_m':g,'surface_m':top,
                         'height_m':top-g,'class':'unknown_obstacle' if is_obstacle else 'open',
                         'evidence_level':'height_only_assumed' if is_obstacle else 'height_only',
                         'occupied_ray_m':inside,'role':terminal_roles.get(i,'interior')})
    hard_increment = 0.
    if hard:
        # Native corner-only contacts contribute to hard diffraction but not soft
        # length. Terminal contiguous intervals are excluded from both candidates.
        ranges = []
        first = 0
        while first in excluded: first += 1
        last = len(intervals)-1
        while last in excluded: last -= 1
        if first: ranges.append((0., intervals[first-1][1]))
        if last < len(intervals)-1: ranges.append((intervals[last+1][0], d))
        for s,g,top in geometry.get('obstacle_contacts', ()):
            if top-g >= threshold and not any(lo <= s <= hi for lo,hi in ranges):
                hard_samples.append((s,g,top))
        hard_samples.sort(key=lambda row: row[0])
        combined = knife_edge(hard_samples,d,wavelength,za,zb,surface=True)
        hard_increment = max(0.,combined['diffraction_db']-ground_result['diffraction_db'])
    soft = saturated_loss(length,band['generic_gamma'],band['generic_amax'])
    return {'hard_increment_db':hard_increment,'soft_db':soft,'terminal_building_db':terminal_count*band['terminal_db'],
            'generic_length_m':length,'quality_flags':flags,'segments':segments,
            'endpoint_below_surface':dict(zip(('a','b'),endpoint_below)),
            'unknown_policy':profile['unknown_policy'], 'evidence_level':'height_only_assumed' if any(occupied) else 'height_only'}
