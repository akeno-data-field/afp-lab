"""Immutable predictions at recorded positions, separate from measured evidence.

An overlay (including any historical embedded prediction) is verified as a
whole and is never rewritten. New predictions refer to its fingerprint and
row IDs; opening a saved prediction requires no elevation or native library.
"""
from collections import Counter
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import re
import secrets

from . import planning_environment as planning
from . import survey_overlay as overlay
from .environment import canonical_digest, normalize_environment, normalize_propagation, P2108_MODEL
from .field_config import check_field
from .formats import field_document, producer
from .observations import MAX_ROWS, number
from .propagation import preflight_environment, propagation_snapshot
from .radio_profiles import validate_profile
from .terrain import xy

SCHEMA = 'afp-observation-predictions-v2'
PREDICTION_ROUTES = ('/api/observation-overlay/predict', '/api/observation-overlay/prediction-open')
SHA256 = re.compile(r'[a-f0-9]{64}')
ROW_ID = re.compile(r'(?:lora|esp_now|esp_now_lr):[0-9]+')
POWER_ASSUMPTION = 'symmetric_profile_tx'


def _reference(run_id, report_sha256):
    if not isinstance(run_id, str) or not overlay.RUN_ID.fullmatch(run_id):
        raise ValueError('Invalid observation prediction run ID')
    if not isinstance(report_sha256, str) or not SHA256.fullmatch(report_sha256):
        raise ValueError('A complete report fingerprint is required')
    return {'run_id': run_id, 'report_sha256': report_sha256}


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _row_identity(row):
    if not isinstance(row, dict):
        raise ValueError('Observation rows must be objects')
    ident = row.get('row_id', f"{row.get('radio_mode')}:{row.get('seq')}")
    if not isinstance(ident, str) or not ROW_ID.fullmatch(ident):
        raise ValueError('Invalid observation row ID')
    if ident != f"{row.get('radio_mode')}:{row.get('seq')}":
        raise ValueError('Observation row ID differs from radio mode and sequence')
    return ident


def _validate_overlay(report):
    if not isinstance(report, dict) or report.get('schema') != overlay.SCHEMA:
        raise ValueError('Unsupported saved observation schema')
    rows = report.get('rows')
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError('Observation row limit exceeded or no observations available')
    ids = [_row_identity(row) for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate observation row ID')
    json.dumps(report, allow_nan=False)
    return ids


def _source_matches(source, measured):
    if measured is None:
        return None
    recorded = overlay.source_snapshot(measured)
    return source['id'] == recorded['id'] and all(
        abs(source[key] - recorded[key]) <= 1e-8 for key in ('lat', 'lon', 'antenna_m'))


def _unknown(reason, matches, model_id, profile=None, context=None):
    value = {'unknown': reason, 'source_matches_measurement': matches, 'model_id': model_id}
    if profile is not None:
        value['profile_id'] = profile['id']
    if context:
        value['unknown_context'] = copy.deepcopy(context)
    return value


def predict_report(report, config, source_id, antenna_m, profiles, *, source_ref,
                   dem=None, dem_factory=None, cache=None, offline=False,
                   source_kind='gsi_dem', dataset_store=None):
    """Produce a v2 prediction snapshot without altering the source report.

    Radio settings describe a symmetric transmit-power hypothesis. Residuals
    compare only successful, finite RSSI observations at the associated station;
    TIMEOUT and local transmission errors never receive invented RSSI values.
    """
    row_ids = _validate_overlay(report)
    if not isinstance(source_ref, dict):
        raise ValueError('A source observation reference is required')
    ref = _reference(source_ref.get('run_id'), source_ref.get('report_sha256'))
    if overlay.fingerprint(report) != ref['report_sha256']:
        raise ValueError('Saved observation fingerprint differs from prediction source reference')
    raw = check_field(config)
    if type(source_id) is not int or not 1 <= source_id <= 65534:
        raise ValueError('Invalid source ID')
    station = next((node for node in raw['nodes'] if node['id'] == source_id), None)
    if station is None:
        raise ValueError('Fixed source ID not found')
    source = overlay.source_snapshot(station)
    mobile_height = number(antenna_m, .1, 100, 'mobile antenna height')
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 3:
        raise ValueError('Select one to three radio profiles')
    profiles = [validate_profile(profile) for profile in profiles]
    by_mode = {profile['technology']: profile for profile in profiles}
    if len(by_mode) != len(profiles) or len({p['id'] for p in profiles}) != len(profiles):
        raise ValueError('Exactly one distinct profile per selected technology is required')
    if not set(by_mode).intersection(row['radio_mode'] for row in report['rows']):
        raise ValueError('Selected profiles have no matching observations')
    if source_kind not in planning.SOURCE_KINDS:
        raise ValueError('Invalid prediction elevation source kind')
    effective_config = copy.deepcopy(raw)
    effective_config['environment'] = normalize_environment(raw.get('environment'))
    effective_config['propagation'] = normalize_propagation(raw.get('propagation'))
    conditions = planning.plan_conditions(effective_config, profiles)
    preflight_environment(conditions['environment'], conditions['propagation'], [station], receiver=True)
    geo = raw['geography']
    lat0, lon0 = geo['origin_lat'], geo['origin_lon']
    step = number(geo.get('profile_step_m', 10), 5, 100, 'profile_step_m')
    ax, ay = xy(source['lat'], source['lon'], lat0, lon0)
    if max(abs(ax), abs(ay)) > 15000:
        raise ValueError('Source outside field extent')
    a = {**source, 'x': round(ax, 3), 'y': round(ay, 3)}
    plan = {**conditions, 'origin_lat': lat0, 'origin_lon': lon0, 'profile_step_m': step,
            'source': a, 'profiles': profiles, 'receiver_antenna_m': mobile_height}
    matches = _source_matches(source, report.get('source'))
    rows, candidates = [], []
    for row_id, recorded in zip(row_ids, report['rows']):
        result_row = {'row_id': row_id}
        rows.append(result_row)
        profile = by_mode.get(recorded['radio_mode'])
        reason = None
        if profile is None:
            reason = 'mode_not_evaluated'
        elif (recorded.get('gnss_valid') == 0 or not _finite(recorded.get('lat'))
                or not _finite(recorded.get('lon'))):
            reason = 'missing_coordinates'
        elif not -80 <= recorded['lat'] <= 80 or not -179 <= recorded['lon'] <= 179:
            reason = 'invalid_coordinates'
        elif not _finite(recorded.get('frequency_mhz')):
            reason = 'recorded_frequency_unknown'
        elif abs(recorded['frequency_mhz'] - profile['settings']['frequency_mhz']) > .01:
            reason = 'profile_frequency_mismatch'
        if reason is not None:
            result_row['prediction'] = _unknown(reason, matches, plan['model'], profile)
            continue
        x, y = xy(recorded['lat'], recorded['lon'], lat0, lon0)
        if max(abs(x), abs(y)) > 15000:
            result_row['prediction'] = _unknown('outside_field_extent', matches, plan['model'], profile)
            continue
        b = {'id': 0, 'x': round(x, 3), 'y': round(y, 3), 'lat': recorded['lat'],
             'lon': recorded['lon'], 'antenna_m': mobile_height}
        if math.hypot(b['x'] - a['x'], b['y'] - a['y']) < 1:
            result_row['prediction'] = _unknown('separation_under_1m', matches, plan['model'], profile)
            continue
        candidates.append((recorded, result_row, b, profile))
    context = None
    environment_snapshot = {'schema': 'afp-environment-snapshot-v1',
                            'config': conditions['environment'],
                            'config_sha256': canonical_digest(conditions['environment']),
                            'provider': None, 'resolved': False}
    implementation = propagation_snapshot(conditions['propagation'])
    metrics = {'geometry_samples': 0, 'profile_evaluations': 0, 'evaluated_links': 0, 'unknown_links': 0}
    if candidates:
        # Complete the all-profile/native gate before opening any terrain data.
        planning.preflight_plan(plan, receiver=True)
        factory = (lambda: dem) if dem is not None else dem_factory
        cache = cache if cache is not None else planning.DEFAULT_STORE.parent / 'dem-cache'
        context = planning.get_environment(effective_config, cache, offline,
                                          dem_factory=factory, store=dataset_store)
        try:
            for recorded, result_row, b, profile in candidates:
                try:
                    value = planning.evaluate(a, b, plan, context, profile)
                except ValueError as exc:
                    reason = planning.unknown_reason(exc)
                    if reason is None:
                        raise
                    result_row['prediction'] = _unknown(reason, matches, plan['model'], profile,
                                                        getattr(exc, 'context', None))
                    continue
                prediction = {key: value[key] for key in (
                    'rssi_dbm', 'margin_db', 'los', 'fresnel60', 'distance_m',
                    'fspl_db', 'diffraction_db', 'reachable')}
                prediction.update(planning.result_details(value))
                prediction.update(profile_id=profile['id'], source_matches_measurement=matches,
                                  power_assumption=POWER_ASSUMPTION)
                if matches is True:
                    residuals = {}
                    for direction, key in (('up', 'uplink_rssi_dbm'), ('down', 'downlink_rssi_dbm')):
                        measured = recorded.get(key)
                        valid = recorded.get('result') == 'SUCCESS' and _finite(measured) and -256 <= measured <= 0
                        residuals[direction] = round(measured - value['rssi_dbm'], 3) if valid else None
                    prediction['observed_minus_hypothesis_db'] = residuals
                result_row['prediction'] = prediction
            environment_snapshot = context.snapshot()
            metrics = copy.deepcopy(context.metrics)
            source_kind = planning.actual_source(context, source_kind)
            if plan['model'] == P2108_MODEL:
                from .clutter_p2108 import ensure_available
                implementation['clutter_implementation'] = ensure_available()
        finally:
            if context is not dem:
                context.close()
    unknowns = Counter(row['prediction']['unknown'] for row in rows if 'unknown' in row['prediction'])
    return {
        'schema': SCHEMA, 'created_by': producer(), 'source_ref': ref,
        'source_archive_sha256': report.get('archive_sha256'),
        'rows': rows, 'source_kind': source_kind,
        'prediction_context': {
            'source_id': source_id, 'source': source, 'source_matches_measurement': matches,
            'mobile_antenna_m': mobile_height, 'profiles': by_mode, 'model_id': plan['model'],
            'environment_digest': canonical_digest(conditions['environment']),
            'comparison': 'same_source_hypothesis' if matches is True else 'different_or_unbound_source',
            'power_assumption': POWER_ASSUMPTION,
            'power_interpretation': 'Symmetric profile TX assumption; recorded mobile TX is not fixed-station TX.',
            'warning': 'Uncalibrated propagation hypothesis; no delivery probability or measured path loss inferred.',
        },
        'request_snapshot': {'field_document': field_document(raw), 'options': {
            'source_id': source_id, 'antenna_m': mobile_height, 'profiles': profiles}},
        'environment_snapshot': environment_snapshot, 'propagation_snapshot': implementation,
        'execution_metrics': metrics,
        'summary': {'total': len(rows), 'predicted': len(rows) - sum(unknowns.values()),
                    'unknown': sum(unknowns.values()), 'unknown_reasons': dict(unknowns)},
    }


def _saved_path(root, run, filename):
    if not isinstance(run, str) or not overlay.RUN_ID.fullmatch(run):
        raise ValueError('Invalid observation prediction run ID')
    path = root / run / filename
    if path.resolve().parent.parent != root.resolve():
        raise ValueError('Saved observation path escapes its output directory')
    return path


def _load_source(server, run, expected):
    ref = _reference(run, expected)
    root = server.output / 'observation-overlays'
    path = _saved_path(root, run, 'observation.json')
    report = overlay.json_record(path.read_bytes(), 'saved observation')
    _validate_overlay(report)
    if overlay.fingerprint(report) != ref['report_sha256']:
        raise ValueError('Saved observation fingerprint differs from workspace reference')
    archive_path = _saved_path(root, run, 'original.zip')
    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    if digest != report.get('archive_sha256'):
        raise ValueError('Original ZIP fingerprint differs from saved observation')
    return report, ref


def _load_prediction(root, run, expected):
    _reference(run, expected)
    report = overlay.json_record(_saved_path(root, run, 'predictions.json').read_bytes(), 'saved predictions')
    if report.get('schema') != SCHEMA:
        raise ValueError('Unsupported saved prediction schema')
    if overlay.fingerprint(report) != expected:
        raise ValueError('Saved prediction fingerprint differs from workspace reference')
    ref = report.get('source_ref')
    if not isinstance(ref, dict):
        raise ValueError('Saved prediction is missing its source reference')
    _reference(ref.get('run_id'), ref.get('report_sha256'))
    rows = report.get('rows')
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError('Invalid saved prediction rows')
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'row_id', 'prediction'}:
            raise ValueError('Invalid saved prediction row')
        ident, prediction = row['row_id'], row['prediction']
        if not isinstance(ident, str) or not ROW_ID.fullmatch(ident) or ident in seen or not isinstance(prediction, dict):
            raise ValueError('Invalid or duplicate saved prediction row ID')
        seen.add(ident)
        if 'unknown' in prediction:
            if not isinstance(prediction['unknown'], str) or not prediction['unknown']:
                raise ValueError('Invalid saved unknown reason')
        elif not all(_finite(prediction.get(key)) for key in ('rssi_dbm', 'margin_db', 'distance_m')):
            raise ValueError('Invalid saved prediction values')
    return report


def handle(server, route, req):
    """Called under the Planner run lock, with a decoded or versioned Field."""
    out = server.output / 'observation-predictions'
    if route == '/api/observation-overlay/prediction-open':
        run = req['run_id']
        report = _load_prediction(out, run, req.get('report_sha256'))
    elif route == '/api/observation-overlay/predict':
        original, ref = _load_source(server, req['run_id'], req.get('report_sha256'))
        report = predict_report(original, req['config'], req['source_id'], req['antenna_m'], req['profiles'],
                                source_ref=ref, dem_factory=getattr(server, 'dem_factory', None),
                                cache=getattr(server, 'cache', server.output / 'dem-cache'),
                                offline=getattr(server, 'offline', False),
                                source_kind=getattr(server, 'source_kind', 'gsi_dem'),
                                dataset_store=getattr(server, 'environment_store', planning.DEFAULT_STORE))
        payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        run = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + secrets.token_hex(4)
        destination = out / run
        destination.mkdir(parents=True, exist_ok=False)
        temporary = destination / 'predictions.json.tmp'
        with temporary.open('x', encoding='utf-8') as stream:
            stream.write(payload)
        temporary.replace(destination / 'predictions.json')
    else:
        raise ValueError('Unknown observation prediction route')
    return {'run_id': run, 'report_sha256': overlay.fingerprint(report), 'report': report,
            'directory': str((out / run).resolve())}
