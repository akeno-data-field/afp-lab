"""Link Design API. Persist frozen reports; detail requests use run ID + index."""
from datetime import datetime, timezone
import json
import re
import secrets

from . import planning_environment as environment
from .field_config import decode_field_document, encode_field_document
from .link_design import (SCHEMA, prepare_request, evaluate_at, evaluate_candidates,
                          verify_frozen)

LINK_DESIGN_ROUTES = ('/api/link-design', '/api/link-design/profile')


def _context(server, raw, offline):
    return environment.get_environment(raw, getattr(server, 'cache', None), offline,
        dem_factory=server.dem_factory, store=getattr(server, 'environment_store', environment.DEFAULT_STORE))


def _implementation(p):
    if 'propagation' not in p:
        return None
    from .propagation import propagation_snapshot
    snapshot = propagation_snapshot(p['propagation'])
    if p['model'] == 'terrain-p2108-height-v1':
        from .clutter_p2108 import ensure_available
        snapshot['clutter_implementation'] = ensure_available()
    return snapshot


def _evidence(p, dem, actual_source):
    result = {'source_kind': actual_source}
    if 'propagation' in p:
        result.update(environment_snapshot=dem.snapshot(), propagation_snapshot=_implementation(p))
    if actual_source == 'gsi_dem':
        result['tiles'] = getattr(dem, 'provenance', {})
    return result


def _check_evidence(report, dem, actual_source):
    if report['source_kind'] != actual_source:
        raise ValueError('Terrain source differs from Link Design result')
    p = report['plan']
    if 'propagation' in p:
        environment.validate_provenance(report['environment_snapshot'], dem.snapshot())
        environment.validate_implementation(report['propagation_snapshot'], p)
    if actual_source == 'gsi_dem':
        tiles = getattr(dem, 'provenance', {})
        if not tiles or any(report['tiles'].get(k) != v for k, v in tiles.items()):
            raise ValueError('DEM cache differs from Link Design result; evaluate again')


def _restore(server, req):
    ident = req.get('run_id')
    if not isinstance(ident, str) or not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}', ident):
        raise ValueError('Invalid Link Design run ID')
    report = json.loads((server.output / 'link-design' / ident / 'link-design.json').read_text(encoding='utf-8'))
    if report.get('schema') != SCHEMA:
        raise ValueError('Unsupported Link Design result')
    index = req.get('index')
    rows = report['candidates']
    if index == 'baseline':
        expected = report['baseline']
    elif type(index) is int and 0 <= index < len(rows):
        expected = rows[index]
    else:
        raise ValueError('Invalid candidate index')
    if expected['state'] != 'ok':
        raise ValueError('No predicted profile for this condition')
    raw = decode_field_document(report['field_document'])
    p, b = report['plan'], report['target']
    environment.validate_plan_model(p)
    environment.preflight_plan(p, receiver=True)
    dem = _context(server, raw, True)
    try:
        row, value = evaluate_at(p, b, dem, expected['height_m'], detail=True)
        if dict(row, height_m=expected['height_m']) != expected:
            raise ValueError('Link differs from saved design; evaluate again')
        _check_evidence(report, dem, environment.actual_source(dem, server.source_kind))
        return {'link': value, 'height_m': expected['height_m'], 'index': index}
    finally:
        environment.close(dem)


def handle(server, route, req, *, progress=None):
    if route == LINK_DESIGN_ROUTES[1]:
        return _restore(server, req)
    if route != LINK_DESIGN_ROUTES[0]:
        raise ValueError('Unknown Link Design route')
    raw, p, b, spec, original = prepare_request(req)
    frozen = req.get('frozen')
    dem = _context(server, raw, True if frozen is not None else getattr(server, 'offline', False))
    try:
        actual = environment.actual_source(dem, server.source_kind)
        if frozen is not None:
            verify_frozen(frozen, original, b, dem, actual)
        if progress:
            progress.phase('links')
        result = evaluate_candidates(spec, p['source']['antenna_m'],
            lambda height: evaluate_at(p, b, dem, height)[0], progress)
        report = dict(schema=SCHEMA, plan=p, target=b, search=spec,
                      input_basis='frozen_coverage' if frozen is not None else 'current_field',
                      field_document=encode_field_document(raw), **result, **_evidence(p, dem, actual))
        if frozen is not None:
            report['coverage_reference'] = {'row': frozen['row'], 'col': frozen['col'],
                'source_height_m': original['source']['antenna_m'],
                'receiver_height_m': original['receiver_antenna_m']}
        if progress:
            progress.finish()
    finally:
        environment.close(dem)
    ident = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + secrets.token_hex(4)
    dest = server.output / 'link-design' / ident
    dest.mkdir(parents=True, exist_ok=False)
    (dest / 'link-design.json').write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)+'\n', encoding='utf-8')
    return dict(run_id=ident, report=report, directory=str(dest.resolve()))
