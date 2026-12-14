"""Local multi-radio planning endpoints; no AFP traffic or observation mutation."""
import json
import secrets
from datetime import datetime, timezone

from .coverage import plan, endpoint, link, cell_values, compare_diffraction_engines
from .paths import CONFIG_ROOT
from .providers import create_dem, provider_ids
from .radio_coverage import compare, requests
from .radio_profiles import validate_profile
from .field_config import check_field, decode_field_document
from . import planning_environment as environment

RADIO_ROUTES = ('/api/radio-comparison', '/api/radio-comparison/profile')
MAX_COMPARISON_SAMPLES = 12_000_000


def default_profiles():
    path = CONFIG_ROOT / 'radio_profiles' / 'initial-comparison.json'
    # GUI defaults: keep the historical explicit CLI/example profile file intact.
    profiles = json.loads(path.read_text(encoding='utf-8'))
    for p in profiles:
        p['settings']['extra_loss_db'] = 0
        p['source'] += ' GUI standard assumes zero additional loss; not a calibration.'
    return [validate_profile(p) for p in profiles]


def frozen_config(req):
    saved = req['plan']
    environment.validate_plan_model(saved)
    if 'propagation' in saved:
        raw = decode_field_document(req['field_document'])
        if (raw.get('environment') != saved['environment']
                or raw.get('propagation') != saved['propagation']):
            from .environment import normalize_environment, normalize_propagation
            if (normalize_environment(raw.get('environment')) != saved['environment']
                    or normalize_propagation(raw.get('propagation')) != saved['propagation']):
                raise ValueError('Frozen Field environment differs from coverage plan')
        return raw
    a = saved['source']
    return dict(geography=dict(origin_lat=saved['origin_lat'], origin_lon=saved['origin_lon'],
                              profile_step_m=saved['profile_step_m']),
                nodes=[{k: a[k] for k in ('id', 'label', 'lat', 'lon', 'antenna_m')}], messages=[])


def restore_point(req, dem, source_kind):
    """Verify one frozen point from either a GUI or CLI report against cached DEM.

    Only bounded, validated geometry is used. Never accept a path or arbitrary
    file name from the client. A report is not a measurement or authenticated data.
    """
    raw = frozen_config(req)
    with environment.resolved(raw, dem) as context:
        return _restore_point_resolved(req, raw, context, source_kind)


def _restore_point_resolved(req, raw, dem, source_kind):
    saved = req['plan']
    source_kind = environment.actual_source(dem, source_kind)
    if req['source_kind'] != source_kind:
        raise ValueError('Terrain source differs from current server')
    a = saved['source']
    options = {k: saved[k] for k in ('radius_m', 'spacing_m', 'receiver_antenna_m',
                                     'stable_margin_db', 'radio_profile')}
    # Inspecting one frozen point is bounded by the per-link limit, not the
    # cumulative size of the saved map. Keep all other plan validation.
    p = plan(raw, dict(options, source_id=a['id']), allow_large='propagation' in saved)
    for k in p:
        if k == 'source':
            if any(a.get(key) != value for key, value in p[k].items()):
                raise ValueError('Frozen source geometry mismatch')
        elif saved.get(k) != p[k]:
            raise ValueError('Frozen coverage plan mismatch: ' + k)
    b = endpoint(p, req['row'], req['col'])
    if b is None or (b['x'], b['y']) == (a['x'], a['y']):
        raise ValueError('No predicted link at this point')
    expected = req['cell']
    if not isinstance(expected, dict) or expected.get('unknown'):
        raise ValueError('No predicted link at this point')
    v = link(p, b, dem)
    if cell_values(p, v) != expected:
        raise ValueError('Point differs from frozen prediction; recalculate')
    if 'propagation' in p:
        environment.validate_provenance(req['environment_snapshot'], dem.snapshot())
        environment.validate_implementation(req['propagation_snapshot'], p)
    if source_kind == 'gsi_dem':
        actual = getattr(dem, 'provenance', {})
        tiles = req['tiles']
        if not isinstance(tiles, dict) or not actual or any(tiles.get(k) != x for k, x in actual.items()):
            raise ValueError('DEM cache differs from saved coverage; recalculate')
    if req.get('compare_engines') is True and 'propagation' in p:
        v['diffraction_comparison'] = compare_diffraction_engines(p,b,dem,v)
    return dict(link=v, source_kind=source_kind, radio_profile=p['radio_profile'])


def handle(server, route, req, *, progress=None):
    if route == '/api/radio-comparison/profile':
        raw = frozen_config(req)
        dem = environment.get_environment(raw, getattr(server, 'cache', None), True,
            dem_factory=server.dem_factory, store=getattr(server, 'environment_store', environment.DEFAULT_STORE))
        try:
            return restore_point(req, dem, server.source_kind)
        finally:
            environment.close(dem)
    if route != '/api/radio-comparison':
        raise ValueError('Unknown radio comparison route')
    raw, options, profiles = check_field(req['config']), req['coverage'], req['profiles']
    allow_large = environment.configured(raw) and environment.interactive_progress(progress)
    validated = requests(raw, options, profiles, allow_large=allow_large)
    samples = sum(plan(raw, p, allow_large=allow_large)['profile_sample_count'] for p in validated)
    if samples > MAX_COMPARISON_SAMPLES and not allow_large:
        raise ValueError('Comparison exceeds 12 million profile samples; reduce radius, increase spacing or select fewer profiles')
    for request in validated:
        environment.preflight_plan(plan(raw, request, allow_large=allow_large), receiver=True)
    dem = environment.get_environment(raw, getattr(server, 'cache', None), getattr(server, 'offline', False),
        dem_factory=server.dem_factory, store=getattr(server, 'environment_store', environment.DEFAULT_STORE))
    try:
        if progress:progress.phase('coverage')
        report = compare(raw, options, profiles, dem, server.source_kind,
                         progress or (lambda done, total: print(f'Radio coverage: {done}/{total} cells', flush=True)))
        if progress:progress.finish()
    finally:
        environment.close(dem)
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + secrets.token_hex(4)
    dest = server.output / 'radio-comparison' / name
    dest.mkdir(parents=True, exist_ok=False)
    (dest / 'comparison.json').write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)+'\n', encoding='utf-8')
    return dict(report=report, directory=str(dest.resolve()))
