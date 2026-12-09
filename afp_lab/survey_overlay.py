"""A single station's measured points, independent of network roles or DEM.

Original ZIPs and every evaluation are immutable local snapshots. The v3 CSV
validator is shared with the SD-card CLI; legacy LoRa validation is unchanged.
"""
import copy
import csv
import hashlib
import json
import math
import re
import secrets
from datetime import datetime, timezone
from pathlib import PurePosixPath

from . import multi_radio_survey as multi
from . import observations as legacy
from .field_config import check_field
from .providers import create_dem, provider_ids
from .radio_profiles import validate_profile
from .terrain import xy

SCHEMA = 'afp-observation-overlay-v1'
OVERLAY_ROUTES = tuple('/api/observation/overlay-' + name for name in
                       ('preview', 'import', 'open', 'list', 'evaluate', 'bind'))
UPLOAD_ROUTES = OVERLAY_ROUTES[:2]
MAX_EVENTS = 40000
MAX_SAMPLES = 400000
RUN_ID = re.compile(r'[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}')
OPERATING_STATES = ('unknown', 'confirmed_on', 'possibly_off')


def fingerprint(report):
    value = json.dumps(report, sort_keys=True, separators=(',', ':'),
                       ensure_ascii=False, allow_nan=False).encode('utf-8')
    return hashlib.sha256(value).hexdigest()


def json_record(data, name, optional=False):
    if data is None:
        if optional:
            return None
        raise ValueError('Missing ' + name)
    try:
        value = json.loads(data.decode('utf-8-sig'))
        json.dumps(value, allow_nan=False)
    except (UnicodeError, ValueError) as exc:
        raise ValueError('Invalid ' + name) from exc
    if not isinstance(value, dict):
        raise ValueError(name + ' must be an object')
    return value


def source_snapshot(value):
    if value is None:
        return None
    if not isinstance(value, dict) or type(value.get('id')) is not int:
        raise ValueError('Invalid source location')
    ident = legacy.integer(value['id'], 1, 65534, 'source.id')
    label = value.get('label', '')
    if not isinstance(label, str) or len(label) > 200:
        raise ValueError('Invalid source label')
    return dict(id=ident, label=label,
                lat=legacy.number(value.get('lat'), -80, 80, 'source.lat'),
                lon=legacy.number(value.get('lon'), -179, 179, 'source.lon'),
                antenna_m=legacy.number(value.get('antenna_m', 2), .1, 100, 'source.antenna_m'))


def normalize_v3(rows):
    """Keep validated radio evidence and normalize optional display fields."""
    bounds = {'alt_m': (-1000, 10000), 'speed_kmh': (0, 1000),
              'satellites': (0, 255), 'fix_age_ms': (0, 2**63-1),
              'fixed_uptime_s': (0, 2**32-1), 'fixed_boot_id': (0, 2**32-1),
              'mobile_battery_mv_at_completion': (0, 10000),
              'mobile_battery_pct_at_completion': (0, 100), 'fixed_battery_mv': (0, 10000),
              'utc_sync_age_ms': (0, 2**63-1)}
    for row in rows:
        for key, (low, high) in bounds.items():
            row[key] = legacy.opt(row.get(key), low, high, key)
        for key in ('node_id', 'peer_id'):
            row[key] = legacy.integer(row[key], 1, 65534, key)
        for key in ('utc_valid', 'alt_valid', 'speed_valid', 'ping_acked', 'fixed_keepalive'):
            row[key] = None if row.get(key) in ('', None) else legacy.integer(row[key], 0, 1, key)
        row['utc'] = row.get('utc') or None
        if row['utc_valid'] == 0:
            row['utc'] = None
        if not row['gnss_valid'] or row['alt_valid'] != 1:
            row['alt_m'] = None
        if not row['gnss_valid'] or row['speed_valid'] != 1:
            row['speed_kmh'] = None
        row['row_id'] = f"{row['radio_mode']}:{row['seq']}"
    return rows


def track_and_events(members, root):
    track, segments, current, events = [], [], [], []
    data = members.get(str(root / 'track.csv'))
    last = -1
    if data is not None:
        for row in legacy.csv_rows(data, legacy.MAX_TRACK):
            elapsed = legacy.integer(row['elapsed_ms'], 0, 2**63-1, 'track.elapsed_ms')
            if elapsed < last:
                raise ValueError('Reordered track')
            if last >= 0 and elapsed - last > 10000 and current:
                segments.append(current)
                current = []
            last = elapsed
            if row.get('gnss_valid') != '1':
                if current:
                    segments.append(current)
                    current = []
                continue
            lat = legacy.opt(row.get('lat'), -80, 80, 'track.latitude')
            lon = legacy.opt(row.get('lon'), -179, 179, 'track.longitude')
            if lat is None or lon is None:
                raise ValueError('Valid track fix without coordinates')
            point = [lat, lon, elapsed]
            track.append(point)
            current.append(point)
    if current:
        segments.append(current)
    data = members.get(str(root / 'events.csv'))
    if data is not None:
        for row in legacy.csv_rows(data, MAX_EVENTS):
            valid = row.get('gnss_valid') == '1'
            event = row.get('event', '')
            detail = row.get('detail', '')
            if len(event) > 200 or len(detail) > 4000:
                raise ValueError('Event text limit')
            events.append(dict(event=event, detail=detail, utc=row.get('utc') or None,
                               elapsed_ms=legacy.integer(row['elapsed_ms'], 0, 2**63-1, 'event.elapsed_ms'),
                               lat=legacy.opt(row.get('lat'), -80, 80, 'event.latitude') if valid else None,
                               lon=legacy.opt(row.get('lon'), -179, 179, 'event.longitude') if valid else None))
    return track, segments, events


def read_archive(raw):
    members = legacy.files(raw)
    sessions = []
    for path in sorted(members):
        if PurePosixPath(path).name != 'session.json':
            continue
        root = PurePosixPath(path).parent
        meta = json_record(members[path], str(path))
        schema = meta.get('schema')
        name = lambda n: str(root / n)
        try:
            completion_warnings = []
            try:
                completion = json_record(members.get(name('completion.json')), 'completion.json', optional=True)
            except ValueError:
                completion = None
                completion_warnings.append('Invalid completion.json; normal termination is unconfirmed. Original bytes are preserved.')
            if schema in ('afp-field-survey-1', 'afp-field-survey-2'):
                subset = {name(n): members[name(n)] for n in
                          ('session.json', 'survey.csv', 'track.csv', 'events.csv', 'completion.json', 'fixed_radio.json')
                          if name(n) in members}
                if completion_warnings:
                    subset.pop(name('completion.json'), None)
                session = legacy.sessions_from_files(subset)[0]
                for row in session['rows']:
                    row.update(radio_mode='lora', row_id=f"lora:{row['seq']}",
                               frequency_mhz=legacy.radio(meta.get('radio')).get('frequency_mhz'))
                    if row['result'] != 'SUCCESS':
                        row['rtt_ms'] = None
                completion = session['completion']
                complete = bool(completion and completion.get('status') == 'complete' and
                                completion.get('samples') == len(session['rows']))
            elif schema == 'afp-field-survey-3':
                if 'esp_now' in meta and not isinstance(meta['esp_now'], dict):
                    raise ValueError('esp_now metadata must be an object')
                data = members.get(name('survey.csv'))
                if data is None:
                    raise ValueError('Missing survey.csv')
                _, rows, complete = multi.read_session_data(meta, data.decode('utf-8-sig'), completion,
                                                            max_rows=legacy.MAX_ROWS)
                if not rows:
                    raise ValueError('Empty survey')
                session = dict(key=str(root), meta=meta, rows=normalize_v3(rows), completion=completion,
                               fixed_radio=json_record(members.get(name('fixed_radio.json')), 'fixed_radio.json', optional=True))
            else:
                raise ValueError('Unsupported survey schema: ' + str(schema))
            session['normal_completion_confirmed'] = bool(complete and type(completion.get('samples')) is int)
            session['warnings'] = completion_warnings
            session['track'], session['track_segments'], session['events'] = track_and_events(members, root)
            sessions.append(session)
        except (ValueError, TypeError, KeyError, UnicodeError, csv.Error) as exc:
            raise ValueError(f'{root}: {exc}') from exc
    if not sessions:
        raise ValueError('No Field Survey session.json found')
    if (len(sessions) > 32 or sum(len(s['rows']) for s in sessions) > legacy.MAX_ROWS or
            sum(len(s['track']) for s in sessions) > legacy.MAX_TRACK or
            sum(len(s['events']) for s in sessions) > MAX_EVENTS):
        raise ValueError('Archive session/row limit')
    return sessions


def mode_counts(rows):
    return {mode: legacy.counts([r for r in rows if r['radio_mode'] == mode])
            for mode in multi.MODES if any(r['radio_mode'] == mode for r in rows)}


def recorded_profiles(session):
    result = {}
    for mode in mode_counts(session['rows']):
        rows = [r for r in session['rows'] if r['radio_mode'] == mode]
        def single(key):
            values = {r.get(key) for r in rows}
            return next(iter(values)) if len(values) == 1 else None
        item = {key: single(key) for key in
                ('frequency_mhz', 'channel', 'tx_setting_dbm', 'tx_setting_source', 'requested_phy_rate')}
        item['frequencies_mhz'] = sorted({r['frequency_mhz'] for r in rows if r.get('frequency_mhz') is not None})
        if mode == 'lora':
            snapshot = legacy.radio(session['meta'].get('radio'))
            item.update({key: value for key, value in snapshot.items() if key not in ('frequency_mhz', 'channel')})
            item['register_frequency_mhz'] = snapshot.get('frequency_mhz')
            if item['channel'] is None and session['meta']['schema'] != 'afp-field-survey-3':
                item['channel'] = snapshot.get('channel')
            item['e220_version_register'] = session['meta'].get('e220_version_register')
        else:
            item['tx_cap_qdbm'] = session['meta'].get('esp_now', {}).get('tx_cap_qdbm')
            item['phy_verified'] = session['meta'].get('esp_now', {}).get('phy_verified', False)
        item['power_interpretation'] = 'Recorded mobile setting/driver cap, not measured RF output or fixed-station TX.'
        result[mode] = item
    return result


def preview(raw):
    result = []
    for session in read_archive(raw):
        rows = session['rows']
        dates = [r['utc'] for r in rows if r.get('utc')]
        modes = mode_counts(rows)
        result.append(dict(key=session['key'], session_id=session['meta']['session_id'],
                           peer_id=session['meta']['peer_id'], node_id=session['meta']['node_id'],
                           first_utc=dates[0] if dates else None, last_utc=dates[-1] if dates else None,
                           duration_ms=rows[-1].get('completed_elapsed_ms') or rows[-1]['elapsed_ms'],
                           firmware_revision=session['meta'].get('firmware_revision'),
                           schema=session['meta']['schema'], modes=list(modes), mode_counts=modes,
                           counts=legacy.counts(rows), complete=session['normal_completion_confirmed'],
                           recorded_profiles=recorded_profiles(session), warnings=session['warnings']))
    return result


def import_report(raw, session_key, source=None, source_operating_state='unknown'):
    if source_operating_state not in OPERATING_STATES:
        raise ValueError('Invalid fixed-station operating state')
    session = next((s for s in read_archive(raw) if s['key'] == session_key), None)
    if session is None:
        raise ValueError('Session not found in ZIP')
    source = source_snapshot(source)
    return dict(schema=SCHEMA, archive_sha256=hashlib.sha256(raw).hexdigest(),
                session_key=session_key, session=session['meta'], source=source,
                source_association='operator_selected_map_location' if source else 'unbound',
                source_operating_state=source_operating_state,
                rows=session['rows'], track=session['track'], track_segments=session['track_segments'],
                events=session['events'], completion=session['completion'],
                normal_completion_confirmed=session['normal_completion_confirmed'],
                fixed_radio=session['fixed_radio'], recorded_profiles=recorded_profiles(session),
                modes=mode_counts(session['rows']), summary=legacy.counts(session['rows']),
                warnings=['TIMEOUT means no matching round-trip response; it does not establish RF unreachability.',
                          'A successful response proves reception at that attempt, not continuous station operation.',
                          'Modes are sequential observations, possibly at different positions.'] + session['warnings'],
                interpretation={'source': 'Operator association; never inferred from the first GPS fix.',
                                'power': 'Settings and driver caps are not measured RF output.',
                                'altitude': 'GNSS altitude is not ground-relative antenna height.'})


def evaluate_report(report, config, source_id, antenna_m, profiles, dem=None, source_kind='gsi_dem', *, dem_factory=None):
    """Evaluate the requested subset at actual sample coordinates, preserving input."""
    from .planning_environment import require_legacy_model
    config = check_field(config)
    require_legacy_model(config)
    antenna_m = legacy.number(antenna_m, .1, 100, 'mobile antenna height')
    if type(source_id) is not int:
        raise ValueError('Invalid source ID')
    station = next((n for n in config['nodes'] if n['id'] == source_id), None)
    if station is None:
        raise ValueError('Fixed source ID not found')
    source = source_snapshot(station)
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 3:
        raise ValueError('Select one to three radio profiles')
    profiles = [validate_profile(p) for p in profiles]
    by_mode = {p['technology']: p for p in profiles}
    if len(by_mode) != len(profiles):
        raise ValueError('Exactly one profile per selected technology required')
    if not set(by_mode).intersection(report['modes']):
        raise ValueError('Selected profiles have no matching observations')
    geo = config['geography']
    lat0, lon0 = geo['origin_lat'], geo['origin_lon']
    step = legacy.number(geo.get('profile_step_m', 10), 5, 100, 'profile_step_m')
    ax, ay = xy(station['lat'], station['lon'], lat0, lon0)
    if max(abs(ax), abs(ay)) > 15000:
        raise ValueError('Source outside field extent')
    result = copy.deepcopy(report)
    prepared, budget = [], 0
    for row in result['rows']:
        row.pop('prediction', None)
        mode = row['radio_mode']
        if mode not in by_mode:
            row['prediction'] = {'unknown': 'mode_not_evaluated'}
            continue
        if row['lat'] is None:
            row['prediction'] = {'unknown': 'missing_coordinates'}
            continue
        if row.get('frequency_mhz') is None:
            row['prediction'] = {'unknown': 'recorded_frequency_unknown'}
            continue
        x, y = xy(row['lat'], row['lon'], lat0, lon0)
        if max(abs(x), abs(y)) > 15000:
            row['prediction'] = {'unknown': 'outside_field_extent'}
            continue
        if abs(row['frequency_mhz'] - by_mode[mode]['settings']['frequency_mhz']) <= .01:
            budget += max(2, math.ceil(math.hypot(x-ax, y-ay) / step) + 1)
        prepared.append(row)
    if budget > MAX_SAMPLES:
        raise ValueError('Observation profile-sample limit exceeded; choose fewer modes or a larger profile step')
    if dem is None and budget and dem_factory is not None:
        dem = dem_factory()
    calculation = {'rows': prepared}
    multi.predictions(calculation, config, source_id, profiles, dem, antenna_m)
    recorded = report['source']
    matches = None if recorded is None else (source['id'] == recorded['id'] and
                 all(abs(source[k] - recorded[k]) <= 1e-8 for k in ('lat', 'lon', 'antenna_m')))
    for row in result['rows']:
        prediction = row['prediction']
        prediction['source_matches_measurement'] = matches
        if matches is not True:
            prediction.pop('observed_minus_hypothesis_db', None)
        if 'rssi_dbm' in prediction:
            profile = by_mode[row['radio_mode']]
            prediction['margin_db'] = round(prediction['rssi_dbm'] - profile['settings']['sensitivity_dbm'], 3)
    context = calculation['prediction_context']
    context.update(source=source, source_matches_measurement=matches, source_kind=source_kind,
                   config=copy.deepcopy(config), profile_sample_budget=budget,
                   comparison='same_source_hypothesis' if matches is True else 'different_or_unbound_source',
                   power_interpretation='Symmetric profile TX assumption; recorded mobile TX is not fixed-station TX.')
    result['prediction_context'] = context
    return result


def save_report(dest, raw, report):
    dest.mkdir(parents=True, exist_ok=False)
    (dest / 'original.zip').write_bytes(raw)
    legacy.dump(dest / 'observation.json', report)


def handle(server, route, req):
    out = server.output / 'observation-overlays'
    def load(run, expected=None):
        if not isinstance(run, str) or not RUN_ID.fullmatch(run):
            raise ValueError('Invalid observation run ID')
        report = json_record((out / run / 'observation.json').read_bytes(), 'saved observation')
        if report.get('schema') != SCHEMA:
            raise ValueError('Unsupported saved observation schema')
        if expected is not None and expected != fingerprint(report):
            raise ValueError('Saved observation fingerprint differs from workspace reference')
        return report
    def response(run, report):
        return dict(run_id=run, directory=str((out / run).resolve()), report=report,
                    report_sha256=fingerprint(report))
    if route == OVERLAY_ROUTES[0]:
        return {'sessions': preview(legacy.archive(req['zip']))}
    if route == '/api/observation/overlay-list':
        items = []
        for path in sorted(out.glob('*/observation.json'), reverse=True)[:200]:
            if RUN_ID.fullmatch(path.parent.name):
                report = load(path.parent.name)
                dates = [row['utc'] for row in report['rows'] if row.get('utc')]
                items.append(dict(run_id=path.parent.name, report_sha256=fingerprint(report),
                                  session_id=report['session']['session_id'], session_key=report['session_key'],
                                  first_utc=dates[0] if dates else None, last_utc=dates[-1] if dates else None,
                                  firmware_revision=report['session'].get('firmware_revision'),
                                  source=report['source'], modes=report['modes'], summary=report['summary'],
                                  evaluated='prediction_context' in report))
        return {'reports': items}
    if route == '/api/observation/overlay-open':
        return response(req['run_id'], load(req['run_id'], req.get('report_sha256')))
    ident = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + secrets.token_hex(4)
    if route == '/api/observation/overlay-import':
        raw = legacy.archive(req['zip'])
        report = import_report(raw, req['session_key'], req.get('source'),
                               req.get('source_operating_state', 'unknown'))
    elif route in ('/api/observation/overlay-evaluate', '/api/observation/overlay-bind'):
        original = load(req['run_id'], req.get('report_sha256'))
        raw = (out / req['run_id'] / 'original.zip').read_bytes()
        if hashlib.sha256(raw).hexdigest() != original['archive_sha256']:
            raise ValueError('Original ZIP fingerprint differs from saved observation')
        if route == '/api/observation/overlay-bind':
            source = source_snapshot(req['source'])
            if source is None:
                raise ValueError('Select the measured fixed station')
            state = req.get('source_operating_state', original['source_operating_state'])
            if state not in OPERATING_STATES:
                raise ValueError('Invalid fixed-station operating state')
            report = copy.deepcopy(original)
            report.update(source=source, source_association='operator_selected_map_location', source_operating_state=state)
            report.pop('prediction_context', None)
            for row in report['rows']:
                row.pop('prediction', None)
        else:
            config = check_field(req['config'])
            factory = server.dem_factory or (lambda: create_dem(provider_ids(config)[1], server.cache, server.offline))
            report = evaluate_report(original, config, req['source_id'], req['antenna_m'], req['profiles'],
                                     source_kind=server.source_kind, dem_factory=factory)
        report['parent_run_id'] = req['run_id']
    else:
        raise ValueError('Unknown observation overlay route')
    save_report(out / ident, raw, report)
    return response(ident, report)
