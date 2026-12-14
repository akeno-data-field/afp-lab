"""Environment integration shared by planners, without changing radio profiles."""
import copy
import math
from contextlib import contextmanager
from .paths import ROOT
from .formats import field_document, producer
from .providers import create_dem, provider_ids

DEFAULT_STORE = ROOT / 'environment-data'
SOURCE_KINDS = ('gsi_dem', 'registered_raster', 'synthetic_test')
MAX_ENVIRONMENT_SAMPLES = 4_000_000
MAX_RADIO_EVALUATIONS = 12_000_000


def configured(config):
    return 'environment' in config or 'propagation' in config


def require_legacy_model(config):
    if not configured(config):
        return
    from .environment import normalize_environment, normalize_propagation, TERRAIN_MODEL
    env = normalize_environment(config.get('environment'))
    prop = normalize_propagation(config.get('propagation'))
    if (env['ground']['kind'] != 'gsi_dem' or prop['model_id'] != TERRAIN_MODEL
            or prop['extra_loss_policy'] or prop.get('diffraction_engine')):
        raise ValueError('This legacy experiment does not support the selected environment model. Use coverage, network planning, or the measured-point overlay.')


def plan_conditions(config, profiles):
    """Pure normalization: opening a saved plan never imports optional libraries."""
    if not configured(config):
        return {}
    from .environment import normalize_environment, normalize_propagation
    from .propagation import preflight_radio_profiles
    env = normalize_environment(config.get('environment'))
    prop = normalize_propagation(config.get('propagation'))
    preflight_radio_profiles(prop, profiles, load_native=False)
    return dict(model=prop['model_id'], environment=env, propagation=prop)


def resolve(config, dem, store=None, *, shared_raster=None):
    if not configured(config):
        return dem
    from .environment import resolve_environment, normalize_environment
    # A context is request-scoped and may be shared across its radio profiles.
    if hasattr(dem, 'ground_provider') and hasattr(dem, 'snapshot'):
        if dem.config != normalize_environment(config.get('environment')):
            raise ValueError('Environment context belongs to a different Field')
        return dem
    return resolve_environment(config.get('environment'), dem, DEFAULT_STORE if store is None else store,
                               shared_raster=shared_raster)


@contextmanager
def resolved(config, dem, store=None):
    """Close only a context created here, including on exceptions.

    A caller-owned provider/context may be shared across radio evaluations.
    The owner remains responsible for closing it after the complete request.
    """
    resource = resolve(config, dem, store)
    try:
        yield resource
    finally:
        if resource is not dem:
            close(resource)


def interactive_progress(progress):
    """Legacy callbacks and untracked API/CLI calls keep their hard limits."""
    return callable(getattr(progress, 'begin_coverage', None)) and callable(getattr(progress, 'coverage_step', None))


@contextmanager
def interactive_coverage(dem, progress, plan):
    # Scope the opt-in to this specific resolved environment and coverage run.
    # Do not relax unrelated one-link inspections, CLI or network calculations.
    if not (interactive_progress(progress) and hasattr(dem, 'interactive_budget')
            and 'propagation' in plan):
        yield
        return
    previous = dem.interactive_budget
    progress.begin_coverage(plan['profile_sample_count'] + plan['cell_count'],
                            dem.geometry_limit, dem.evaluation_limit)
    dem.interactive_budget = True
    try:
        yield
    finally:
        dem.interactive_budget = previous


def coverage_step(dem, progress, plan, receiver):
    if not (getattr(dem, 'interactive_budget', False) and interactive_progress(progress)):
        return
    a = plan['source']
    distance = math.hypot(receiver['x'] - a['x'], receiver['y'] - a['y'])
    # Same nominal work as plan(), plus a unit per cell. It is a time-estimate
    # weight, not a substitute for exact native DSM work accounting.
    units = 1 if distance < 1 else max(2, math.ceil(distance / plan['profile_step_m'])) + 2
    progress.coverage_step(geometry=dem.metrics['geometry_samples'],
                           evaluation=dem.metrics['profile_evaluations'],
                           classification=dem.classification_work, units=units)


def get_environment(config, cache, offline=False, *, dem_factory=None, store=None, shared_raster=None):
    ground = config.get('environment', {}).get('ground', {})
    dem = None
    if ground.get('kind', 'gsi_dem') == 'gsi_dem':
        dem = dem_factory() if dem_factory else create_dem(provider_ids(config)[1], cache, offline)
    return resolve(config, dem, store, shared_raster=shared_raster)


def close(dem):
    """Release request-owned raster handles; legacy providers need no cleanup."""
    if hasattr(dem, 'close'):
        dem.close()


def actual_source(dem, fallback):
    return 'registered_raster' if getattr(dem, 'raster', None) is not None else fallback


def evaluate(a, b, plan, dem, profile=None):
    from .propagation import evaluate_link
    settings = plan['settings'] if profile is None else profile['settings']
    return evaluate_link(a, b, dem, plan['origin_lat'], plan['origin_lon'],
                         plan['profile_step_m'], settings,
                         environment=dem, propagation=plan['propagation'],
                         profile_id=profile['id'] if profile else plan.get('radio_profile', {}).get('id', '__default__'))


def unknown_reason(exc):
    return getattr(exc, 'code', None) if getattr(exc, 'is_unknown', False) else None


def result_details(value):
    return {k: copy.deepcopy(value[k]) for k in (
        'model_id', 'loss_breakdown', 'physical_geometry', 'reference_geometry',
        'quality_flags', 'los_basis', 'sample_count', 'obstacle_summary') if k in value}


def validate_plan_model(plan):
    """Never reinterpret an unknown saved model as the historical terrain path."""
    from .environment import TERRAIN_MODEL, normalize_environment, normalize_propagation
    if 'propagation' not in plan:
        if plan.get('model') != TERRAIN_MODEL or 'environment' in plan:
            raise ValueError('Unsupported frozen propagation model')
        return
    prop = normalize_propagation(plan['propagation'])
    normalize_environment(plan['environment'])
    if prop['model_id'] != plan.get('model'):
        raise ValueError('Frozen propagation model and configuration differ')


def validate_report_model(report):
    validate_plan_model(report['plan'])
    modern = 'propagation' in report['plan']
    if modern != report['schema'].endswith('-v2'):
        raise ValueError('Frozen report version does not match its propagation model')
    if modern and not all(isinstance(report.get(k), dict) for k in
                          ('environment_snapshot', 'propagation_snapshot', 'request_snapshot')):
        raise ValueError('Frozen environment report requires input and model snapshots')


def decorate(report, config, request, dem, metrics=None):
    """Freeze inputs, resolved evidence and implementation separately from RF values."""
    if not configured(config):
        return report
    report['schema'] = report['schema'].rsplit('-v', 1)[0] + '-v2'
    report['created_by'] = producer()
    report['source_kind'] = actual_source(dem, report.get('source_kind', 'gsi_dem'))
    report['request_snapshot'] = dict(field_document=field_document(config), options=copy.deepcopy(request))
    report['environment_snapshot'] = copy.deepcopy(dem.snapshot())
    from .propagation import propagation_snapshot
    report['propagation_snapshot'] = propagation_snapshot(report['plan']['propagation'])
    if report['plan']['model'] == 'terrain-p2108-height-v1':
        from .clutter_p2108 import ensure_available
        report['propagation_snapshot']['clutter_implementation'] = ensure_available()
    report['execution_metrics'] = copy.deepcopy(metrics or dict(profile_evaluations=0, pairs=[]))
    if hasattr(dem, 'metrics'):
        # Includes attempted work on unknown paths. During a radio comparison,
        # this is the shared run budget, while pairs describes this result only.
        report['execution_metrics']['run_totals'] = copy.deepcopy(dem.metrics)
    if report['source_kind'] == 'registered_raster':
        report['tiles'] = {}
        report['attribution'] = 'Registered elevation data; see environment_snapshot for sources and processing.'
    elif report['source_kind'] == 'gsi_dem':
        report['attribution'] = '国土地理院 標高タイルを加工'
    else:
        report['attribution'] = 'SYNTHETIC TEST DATA / NOT GSI'
    return report


def account(metrics, value, a, b, profile_id=None, *, interactive=False):
    count = value.get('sample_count', len(value.get('profile', [])))
    metrics['profile_evaluations'] = metrics.get('profile_evaluations', 0) + count
    metrics['geometry_samples'] = metrics.get('geometry_samples', 0) + (0 if value.get('geometry_reused') else count)
    metrics.setdefault('pairs', []).append(dict(a=a, b=b, profile_id=profile_id, sample_count=count))
    if not interactive and metrics['profile_evaluations'] > MAX_RADIO_EVALUATIONS:
        raise ValueError('computation_limit: more than 12 million propagation evaluations; reduce area or profiles')
    if not interactive and metrics['geometry_samples'] > MAX_ENVIRONMENT_SAMPLES:
        raise ValueError('computation_limit: more than 4 million environment samples; reduce area or profiles')


def validate_provenance(saved, current):
    keys = ('schema', 'config', 'config_sha256')
    different = any(saved.get(k) != current.get(k) for k in keys) or saved.get('classification') != current.get('classification')
    if saved.get('config', {}).get('ground', {}).get('kind') == 'registered_dem':
        different = different or saved.get('provider') != current.get('provider')
    else:
        before, now = saved.get('provider', {}), current.get('provider', {})
        different = different or bool(before and not now) or any(before.get(k) != v for k, v in now.items())
    if different:
        raise ValueError('Environment data or model implementation differs from saved prediction; evaluate again')


def validate_implementation(saved, plan):
    from .propagation import propagation_snapshot
    actual = propagation_snapshot(plan['propagation'])
    if plan['model'] == 'terrain-p2108-height-v1':
        from .clutter_p2108 import ensure_available
        actual['clutter_implementation'] = ensure_available()
    if saved != actual:
        raise ValueError('Propagation implementation differs from saved prediction; evaluate again')


def preflight_plan(plan, *, receiver=False):
    if 'propagation' not in plan:
        return
    from .propagation import preflight_environment, preflight_radio_profiles
    endpoints = plan.get('nodes', [plan.get('source')])
    preflight_environment(plan['environment'], plan['propagation'], endpoints, receiver=receiver)
    profiles = plan.get('profiles') or [plan.get('radio_profile') or dict(id='__default__', settings=plan['settings'])]
    preflight_radio_profiles(plan['propagation'], profiles, load_native=True)
