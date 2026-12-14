"""Three explicit propagation models with one physical-geometry contract.

The surface model uses the DSM once. The P.2108 model uses DEM diffraction at
reference terminal heights plus both terminal corrections, and never DSM loss.
These are planning approximations, not delivery-probability estimates.
"""
import copy
import math

from .environment import (
    EnvironmentContext, EnvironmentError, MODELS, TERRAIN_MODEL, SURFACE_MODEL,
    P2108_MODEL, OBSTACLE_MODEL, canonical_digest, environmental_error, normalize_environment,
    normalize_propagation, normalize_radio_settings, resolve_environment,
)

from . import obstacle_loss, diffraction_engines

PropagationError = EnvironmentError
EARTH = 6371008.8
LIGHT_SPEED = 299792458.0
MAX_SAMPLES = 4_000_000


def effective_extra_loss(propagation, settings, profile_id=None):
    """Apply an explicit, settings-bound decision without changing a radio profile."""
    p = normalize_propagation(propagation)
    settings = normalize_radio_settings(settings)
    ident = profile_id or '__default__'
    policy = p['extra_loss_policy'].get(ident)
    configured = settings['extra_loss_db']
    if configured == 0:
        return 0.0
    if policy is None:
        if configured != 0 and p['model_id'] != TERRAIN_MODEL:
            raise PropagationError('extra_loss_unconfirmed',
                                   'Choose whether nonzero extra loss is equipment loss or omitted for this comparison',
                                   {'profile_id': ident, 'configured_extra_loss_db': configured})
        return configured
    if policy['settings'] != settings:
        raise PropagationError('extra_loss_policy_stale', 'Radio settings changed; review the extra-loss decision',
                               {'profile_id': ident})
    if policy['action'] == 'omit':
        return 0.0
    if policy['basis'] != 'non_clutter' or not policy['note'].strip():
        raise PropagationError('extra_loss_unconfirmed',
                               'Retaining extra loss requires non-clutter basis and an explanation',
                               {'profile_id': ident})
    return configured


def preflight_radio_profiles(propagation, profiles, *, load_native=False):
    """Validate every requested profile before any geometry or optional loading.

    ``profiles`` contains ``{'id': ..., 'settings': ...}`` dictionaries (full
    radio profiles also work). Metadata planning uses the default pure mode;
    executions may request the native dependency gate explicitly.
    """
    p = normalize_propagation(propagation)
    if isinstance(profiles, dict):
        profiles = [profiles]
    profiles = list(profiles)
    if not profiles:
        raise PropagationError('invalid_propagation', 'At least one radio profile is required')
    for profile in profiles:
        if not isinstance(profile, dict) or 'settings' not in profile:
            raise PropagationError('invalid_propagation', 'Radio preflight requires a settings snapshot')
        settings = normalize_radio_settings(profile['settings'])
        effective_extra_loss(p, settings, profile.get('id'))
        if p['model_id'] == P2108_MODEL:
            from .clutter_p2108 import validate_frequency
            validate_frequency(settings['frequency_mhz'])
        if p['model_id'] == OBSTACLE_MODEL:
            try:
                obstacle_loss.band_for(p['obstacle_profile'], settings['frequency_mhz'])
            except ValueError as exc:
                raise PropagationError('model_out_of_range', str(exc)) from exc
    if load_native and p['model_id'] == P2108_MODEL:
        from .clutter_p2108 import ensure_available
        ensure_available()
    return p


def preflight_environment(environment, propagation, endpoints=(), *, receiver=False):
    """Pure completeness validation for known physical sites before a run."""
    e = environment.config if isinstance(environment, EnvironmentContext) else normalize_environment(environment)
    p = normalize_propagation(propagation)
    if p['model_id'] in (SURFACE_MODEL, OBSTACLE_MODEL) and e['surface'] is None:
        raise PropagationError('surface_context_missing', 'Surface calculation requires a registered surface dataset')
    if p['model_id'] == P2108_MODEL:
        missing = []
        for endpoint in endpoints:
            ident = endpoint.get('id') if isinstance(endpoint, dict) else endpoint
            if not e['sites'].get(str(ident), {}).get('clutter'):
                missing.append(ident)
        if receiver and e['receiver_clutter'] is None:
            missing.append('receiver')
        if missing:
            raise PropagationError('clutter_context_missing', 'P.2108 terminal environment is not set',
                                   {'missing_endpoints': missing})
    return e


def propagation_snapshot(propagation):
    p = normalize_propagation(propagation)
    result = {'schema': 'afp-propagation-snapshot-v1', 'config': p,
              'config_sha256': canonical_digest(p), 'earth_radius_m': EARTH,
              'effective_earth_radius_factor': 4 / 3,
              'distance_basis': 'local_tangent_plane_horizontal',
              'diffraction': 'single-dominant-knife-edge'}
    if p.get('diffraction_engine') == diffraction_engines.DELTA:
        result['diffraction'] = diffraction_engines.DELTA
        result['diffraction_implementation'] = diffraction_engines.descriptor()
    if p['model_id'] == P2108_MODEL:
        from .clutter_p2108 import requirements
        result['clutter_requirement'] = requirements()
    return result


def _finite(value, name, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or (positive and value <= 0):
        raise PropagationError('invalid_geometry', f'{name}: expected a finite {"positive " if positive else ""}number')
    return float(value)


def _latlon(x, y, lat0, lon0):
    return lat0 + math.degrees(y / EARTH), lon0 + math.degrees(x / (EARTH * math.cos(math.radians(lat0))))


def _endpoint(node, context, lat0, lon0):
    lat, lon = _latlon(node['x'], node['y'], lat0, lon0)
    return {'ground_m': context.sample(lat, lon), 'antenna_m': node['antenna_m']}


def _sample_geometry(a, b, context, lat0, lon0, step, p, max_samples):
    d = math.hypot(b['x'] - a['x'], b['y'] - a['y'])
    key = (p['model_id'] if p['model_id'] in (SURFACE_MODEL, OBSTACLE_MODEL) else TERRAIN_MODEL, lat0, lon0, step,
           a['x'], a['y'], a['antenna_m'], b['x'], b['y'], b['antenna_m'],
           canonical_digest(p['surface_sampling']))
    cached = context.cached_geometry(key)
    if cached is not None:
        remaining = max_samples if context.interactive_budget else min(max_samples, context.evaluation_remaining)
        if len(cached['samples']) > remaining:
            raise PropagationError('computation_limit', 'Cached link exceeds the remaining evaluation sample budget')
        return cached, True
    # Retain the per-link hard safety cap; a confirmed cumulative budget
    # is enforced cooperatively at completed coverage-cell boundaries.
    if not context.interactive_budget:
        max_samples = min(max_samples, context.geometry_remaining, context.evaluation_remaining)
    if max_samples < 3:
        raise PropagationError('computation_limit', 'Environment run has exhausted its sample budget', context.metrics)
    if p['model_id'] in (SURFACE_MODEL, OBSTACLE_MODEL):
        if context.config['surface'] is None or context.raster is None:
            raise PropagationError('surface_context_missing', 'Surface calculation requires a resolved registered surface')
        args = p['surface_sampling']
        try:
            geometry = context.raster.link_samples(a, b, lat0, lon0, max_samples=max_samples,
                curve_tolerance_cells=args['curve_tolerance_cells'],
                max_transform_depth=args['max_transform_depth'],
                **({'allow_below_surface': True} if p['model_id'] == OBSTACLE_MODEL else {}))
        except (ValueError, OSError, RuntimeError) as exc:
            converted = environmental_error(exc)
            if converted is not None:
                count = converted.context.get('sample_count', 2)
                context.account_work(count, geometry=True, evaluation=True)
                context.metrics['unknown_links'] += int(converted.is_unknown)
                raise converted from exc
            raise
        geometry = dict(geometry)
        if not math.isclose(geometry['distance_m'], d, rel_tol=1e-9, abs_tol=1e-6):
            raise PropagationError('geometry_resolution_failed', 'Raster path changed the horizontal link distance')
        if len(geometry['samples']) > max_samples:
            raise PropagationError('computation_limit', 'Link exceeds the geometry sample budget')
    else:
        count = max(2, math.ceil(d / step))
        if count + 1 > max_samples:
            raise PropagationError('computation_limit', 'Link exceeds the geometry sample budget')
        attempted = 0
        try:
            attempted += 1
            endpoint_a = _endpoint(a, context, lat0, lon0)
            attempted += 1
            endpoint_b = _endpoint(b, context, lat0, lon0)
            endpoints = {'a': endpoint_a, 'b': endpoint_b}
            samples = []
            for j in range(count + 1):
                t = j / count
                if j == 0:
                    ground = endpoints['a']['ground_m']
                elif j == count:
                    ground = endpoints['b']['ground_m']
                else:
                    lat, lon = _latlon(a['x'] + (b['x'] - a['x']) * t,
                                      a['y'] + (b['y'] - a['y']) * t, lat0, lon0)
                    attempted += 1
                    ground = context.sample(lat, lon)
                samples.append((d * t, ground, None))
        except EnvironmentError as exc:
            context.account_work(attempted, geometry=True, evaluation=True)
            context.metrics['unknown_links'] += int(exc.is_unknown)
            exc.context['sample_count'] = attempted
            raise
        geometry = {'distance_m': d, 'samples': samples, 'endpoints': endpoints,
                    'quality_flags': [], 'sample_count': len(samples),
                    'provenance': {'sampling': 'equidistant-terrain-v1', 'profile_step_m': step}}
    context.account_work(len(geometry['samples']), geometry=True)
    context.cache_geometry(key, geometry)
    return geometry, False


def _knife_edge(samples, d, wavelength, start_absolute, end_absolute, surface=False):
    points = []
    worst_v = -math.inf
    min_clear = math.inf
    min_ratio = math.inf
    obstacle = None
    previous = -math.inf
    for sample in samples:
        distance, ground, top = sample
        distance = _finite(distance, 'sample distance')
        z = _finite(top if surface else ground, 'surface' if surface else 'ground')
        if distance < previous or distance < 0 or distance > d:
            raise PropagationError('geometry_resolution_failed', 'Profile distances are outside or not ordered on the path')
        previous = distance
        d2 = d - distance
        bulge = distance * d2 / (2 * EARTH * (4 / 3))
        obstruction = z + bulge
        ray = start_absolute + (end_absolute - start_absolute) * (distance / d)
        radius = math.sqrt(wavelength * distance * d2 / d)
        if not all(math.isfinite(value) for value in (obstruction, ray, radius)):
            raise PropagationError('model_calculation_failed', 'Nonfinite derived profile geometry')
        points.append([round(distance, 3), round(obstruction, 3), round(ray, 3), round(radius, 3)])
        if 0 < distance < d:
            clearance = ray - obstruction
            ratio = clearance / radius
            v = -math.sqrt(2) * ratio
            if not all(math.isfinite(value) for value in (clearance, ratio, v)):
                raise PropagationError('model_calculation_failed', 'Nonfinite derived diffraction geometry')
            min_clear = min(min_clear, clearance)
            min_ratio = min(min_ratio, ratio)
            if v > worst_v:
                worst_v, obstacle = v, distance
    if obstacle is None:
        raise PropagationError('geometry_resolution_failed', 'A link profile requires at least one interior sample')
    diffraction = 0.0 if worst_v <= -.78 else 6.9 + 20 * math.log10(math.hypot(worst_v - .1, 1) + worst_v - .1)
    return {'los': min_clear >= 0, 'fresnel60': min_ratio >= .6,
            'min_clearance_m': min_clear, 'min_fresnel_ratio': min_ratio,
            'obstacle_m': obstacle, 'diffraction_db': diffraction, 'profile': points}


def _geometry_summary(value, basis, endpoints, heights):
    result = {key: value[key] for key in ('los', 'fresnel60')}
    result.update(basis=basis, min_clearance_m=round(value['min_clearance_m'], 2),
                  min_fresnel_ratio=round(value['min_fresnel_ratio'], 3))
    for key, label, h in zip(('a', 'b'), ('tx', 'rx'), heights):
        endpoint = endpoints[key]
        result[label] = {'ground_m': endpoint['ground_m'], 'antenna_m': h,
                         'absolute_m': endpoint['ground_m'] + h}
        if 'surface_m' in endpoint:
            result[label]['surface_m'] = endpoint['surface_m']
    return result


def evaluate_link(a, b, dem, lat0, lon0, step, settings, *, environment=None,
                  propagation=None, profile_id=None, max_samples=MAX_SAMPLES):
    """Predict one link with old path-model keys and explicit model evidence.

    Pass a resolved ``EnvironmentContext`` to reuse dataset validation and
    bounded geometry caching across radios. Missing geometry raises a typed
    ``PropagationError``; callers represent its ``is_unknown`` codes as unknown,
    never as unreachable. Invalid models, data revisions and budgets abort runs.
    """
    p = preflight_radio_profiles(propagation, [{'id': profile_id, 'settings': settings}])
    settings = normalize_radio_settings(settings)
    if environment is None and isinstance(dem, EnvironmentContext):
        context = dem
    else:
        context = environment if isinstance(environment, EnvironmentContext) else resolve_environment(environment, dem)
    step = _finite(step, 'profile_step_m', positive=True)
    lat0, lon0 = _finite(lat0, 'origin_lat'), _finite(lon0, 'origin_lon')
    if not -80 <= lat0 <= 80 or not -180 <= lon0 <= 180:
        raise PropagationError('invalid_geometry', 'Origin is outside the supported local geographic domain')
    if type(max_samples) is not int or not 3 <= max_samples <= MAX_SAMPLES:
        raise PropagationError('computation_limit', 'Invalid or exhausted geometry sample budget')
    a, b = dict(a), dict(b)
    for node in (a, b):
        for field in ('x', 'y'):
            node[field] = _finite(node[field], field)
        node['antenna_m'] = _finite(node['antenna_m'], 'antenna_m', positive=True)
    d = math.hypot(b['x'] - a['x'], b['y'] - a['y'])
    if not math.isfinite(d) or d < 1:
        raise PropagationError('invalid_geometry', 'Node separation must be >= 1 m')
    clutter_a = clutter_b = None
    native = None
    if p['model_id'] == P2108_MODEL:
        from .clutter_p2108 import validate_inputs, ensure_available
        clutter_a, clutter_b = context.clutter_for(a), context.clutter_for(b)
        validate_inputs(settings['frequency_mhz'], a['antenna_m'], clutter_a)
        validate_inputs(settings['frequency_mhz'], b['antenna_m'], clutter_b)
        native = ensure_available()
    geometry, reused = _sample_geometry(a, b, context, lat0, lon0, step, p, max_samples)
    context.account_work(len(geometry['samples']), evaluation=True)
    endpoints = geometry['endpoints']
    wavelength = LIGHT_SPEED / (settings['frequency_mhz'] * 1e6)
    actual_heights = (a['antenna_m'], b['antenna_m'])
    actual_absolute = (endpoints['a']['ground_m'] + actual_heights[0],
                       endpoints['b']['ground_m'] + actual_heights[1])
    engine = p.get('diffraction_engine', diffraction_engines.SINGLE)
    hard_evidence = None
    if engine == diffraction_engines.DELTA:
        def diffraction(samples, distance, wave, za, zb, surface=False):
            try:
                return diffraction_engines.evaluate(samples, distance, wave, za, zb, surface=surface,
                    endpoint_ground=(endpoints['a']['ground_m'], endpoints['b']['ground_m']), legacy=_knife_edge)
            except ValueError as exc:
                if isinstance(exc, PropagationError): raise
                raise PropagationError('model_calculation_failed', str(exc)) from exc
    else:
        diffraction = _knife_edge
    def hard_diffraction(*args, **kwargs):
        nonlocal hard_evidence
        value = diffraction(*args, **kwargs)
        hard_evidence = value.get('diffraction_evidence')
        return value
    ground = diffraction(geometry['samples'], d, wavelength, *actual_absolute)
    surface = None
    physical = ground
    if p['model_id'] == SURFACE_MODEL:
        # A second guard also protects alternate/test providers from accidentally
        # placing an antenna below the DSM surface and producing false RF loss.
        for key, height in zip(('a', 'b'), actual_heights):
            endpoint = endpoints[key]
            if endpoint['ground_m'] + height < endpoint['surface_m']:
                raise PropagationError('endpoint_surface_ambiguous',
                                       'Actual antenna is below the DSM surface', {'endpoint': key})
        surface = diffraction(geometry['samples'], d, wavelength, *actual_absolute, surface=True)
        physical = surface
    reference = None
    reference_heights = actual_heights
    correction_a = correction_b = 0.0
    base = physical
    obstacle = None
    obstacle_surface = None
    if p['model_id'] == OBSTACLE_MODEL:
        try:
            classifier = context.classifier()
            if classifier is None:
                obstacle = obstacle_loss.evaluate(geometry, p['obstacle_profile'], settings['frequency_mhz'],
                                                  actual_absolute, ground, hard_diffraction, wavelength)
            else:
                from .classified_obstacle import evaluate as evaluate_classified
                if 'classification_path' not in geometry:
                    path = classifier.path(a, b, lat0, lon0, d)
                    geometry['classification_path'] = path
                path = geometry['classification_path']
                classification_count = len(path.cuts) + len(geometry['obstacle_intervals'])
                context.classification_work += classification_count
                if (classification_count > 4_000_000 or
                        (not context.interactive_budget and context.classification_work > 4_000_000)):
                    raise PropagationError('computation_limit', 'Classification segment work limit exceeded; reduce area or profiles')
                obstacle = evaluate_classified(geometry, p['obstacle_profile'], settings['frequency_mhz'],
                                                actual_absolute, ground, hard_diffraction, wavelength, path)
        except obstacle_loss.SameAssumedTerminalObstacle as exc:
            context.metrics['unknown_links'] += 1
            raise PropagationError('same_assumed_hard_obstacle', str(exc)) from exc
        except obstacle_loss.GeometryError as exc:
            context.metrics['unknown_links'] += 1
            raise PropagationError('geometry_resolution_failed', str(exc)) from exc
        # DSM profile is for display only; its diffraction is not added to the budget.
        obstacle_surface = _knife_edge(geometry['samples'], d, wavelength, *actual_absolute, surface=True)
    if p['model_id'] == P2108_MODEL:
        from .clutter_p2108 import height_gain
        reference_heights = (max(actual_heights[0], clutter_a['reference_height_m']),
                             max(actual_heights[1], clutter_b['reference_height_m']))
        reference = diffraction(geometry['samples'], d, wavelength,
                               endpoints['a']['ground_m'] + reference_heights[0],
                               endpoints['b']['ground_m'] + reference_heights[1])
        base = reference
        correction_a = height_gain(settings['frequency_mhz'], actual_heights[0], clutter_a)
        correction_b = height_gain(settings['frequency_mhz'], actual_heights[1], clutter_b)
    fspl = 20 * math.log10(4 * math.pi * d / wavelength)
    extra = effective_extra_loss(p, settings, profile_id)
    added = ({key: obstacle[key] for key in ('hard_increment_db', 'soft_db', 'terminal_building_db')}
             if obstacle is not None else {})
    total = fspl + base['diffraction_db'] + correction_a + correction_b + extra + sum(added.values())
    rssi = settings['tx_dbm'] + settings['antenna_gain_db'] - total
    if not all(math.isfinite(v) for v in (total, rssi)):
        raise PropagationError('model_calculation_failed', 'Propagation model returned a nonfinite result')
    basis = 'surface' if surface is not None else 'terrain'
    losses = {'fspl_db': fspl, 'base_diffraction_db': base['diffraction_db'],
              'clutter_tx_db': correction_a, 'clutter_rx_db': correction_b,
              'configured_extra_loss_db': settings['extra_loss_db'], 'extra_loss_db': extra,
              'total_loss_db': total, **added}
    quality = list(geometry.get('quality_flags', []))
    if engine == diffraction_engines.DELTA:
        quality.append('delta_bullington_uniform_land_assumption')
        if p['model_id'] in (SURFACE_MODEL, OBSTACLE_MODEL):
            quality.append('native_profile_maximum_at_duplicate_distances')
    else:
        quality.append('single_dominant_knife_edge_approximation')
    if surface is not None:
        quality.append('surface_2_5d_no_material_or_lateral_paths')
    if reference is not None:
        quality.append('p2108_terminal_context_assumption')
    if obstacle is not None:
        quality.extend(obstacle['quality_flags'])
    provenance = {'environment': context.snapshot(), 'propagation': propagation_snapshot(p),
                  'sampling': copy.deepcopy(geometry.get('sampling', geometry.get('provenance', {}))),
                  'profile_id': profile_id or '__default__', 'radio_settings_sha256': canonical_digest(settings)}
    if native is not None:
        provenance['clutter_model'] = native
        provenance['terminal_contexts'] = {'tx': clutter_a, 'rx': clutter_b}
    result = {'schema': 'afp-link-prediction-v3' if obstacle is not None else 'afp-link-prediction-v2', 'status': 'ok', 'reason': None,
              'model_id': p['model_id'], 'environment_digest': context.digest,
              'a': a['id'], 'b': b['id'], 'distance_m': round(d, 2),
              'los': physical['los'], 'fresnel60': physical['fresnel60'], 'los_basis': basis,
              'min_clearance_m': round(physical['min_clearance_m'], 2),
              'min_fresnel_ratio': round(physical['min_fresnel_ratio'], 3),
              'obstacle_m': round(base['obstacle_m'], 2),
              'fspl_db': round(fspl, 3), 'diffraction_db': round(base['diffraction_db'] + added.get('hard_increment_db', 0.), 3),
              'rssi_dbm': round(rssi, 3), 'margin_db': round(rssi - settings['sensitivity_dbm'], 3),
              'reachable': rssi >= settings['sensitivity_dbm'], 'profile': physical['profile'],
              'ground_profile': ground['profile'], 'surface_profile': (surface or obstacle_surface)['profile'] if (surface or obstacle_surface) else None,
              'reference_profile': reference['profile'] if reference else None,
              'loss_breakdown': {key: round(value, 6) for key, value in losses.items()},
              'physical_geometry': _geometry_summary(physical, basis, endpoints, actual_heights),
              'reference_geometry': _geometry_summary(reference, 'terrain-reference', endpoints, reference_heights) if reference else None,
              'sample_count': len(geometry['samples']), 'geometry_reused': reused,
              'quality_flags': quality, 'provenance': provenance}
    if obstacle is not None:
        result['obstacle_summary'] = {key: value for key, value in obstacle.items() if key != 'segments'}
        result['obstacle_segments'] = obstacle['segments']
    if engine == diffraction_engines.DELTA:
        result['diffraction_evidence'] = {'engine': engine, 'ground': ground['diffraction_evidence'],
            'base': base['diffraction_evidence'], 'hard': hard_evidence,
            'hard_increment_db': added.get('hard_increment_db', 0.)}
    context.metrics['evaluated_links'] += 1
    return result
