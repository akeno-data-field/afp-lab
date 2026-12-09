"""Summarize paired ATOM ESP-NOW field probes. Optional exact-point terrain predictions.
No location is inferred from timestamps, point IDs, MAC addresses or missing data.
"""
import argparse
import csv
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

HEADER = ('boot_id', 'session_id', 'point_id', 'seq', 'mode', 'elapsed_ms',
          'channel', 'tx_cap_qdbm', 'result', 'mac_status', 'uplink_rssi_dbm',
          'downlink_rssi_dbm', 'rtt_ms', 'fixed_boot_id')
POINT_HEADER = ('boot_id', 'session_id', 'point_id', 'lat', 'lon', 'antenna_m')
MODES = ('esp_now', 'esp_now_lr')
RESULTS = ('SUCCESS', 'TIMEOUT', 'LOCAL_ERROR', 'CALLBACK_TIMEOUT')
MAX_BYTES = 2_000_000
ATTEMPTS = 20


def integer(value, name, low, high, optional=False):
    if value == '' and optional:
        return None
    try:
        n = int(value)
    except (ValueError, TypeError) as e:
        raise ValueError(f'Invalid {name}: {value!r}') from e
    if not low <= n <= high:
        raise ValueError(f'{name} outside {low}..{high}')
    return n


def decimal(value, name, low, high):
    try:
        n = float(value)
    except (ValueError, TypeError) as e:
        raise ValueError(f'Invalid {name}') from e
    if not math.isfinite(n) or not low <= n <= high:
        raise ValueError(f'{name} outside {low}..{high}')
    return n


def csv_rows(text, header):
    if len(text.encode('utf-8')) > MAX_BYTES:
        raise ValueError('CSV too large')
    lines = text.lstrip('\ufeff').splitlines()
    # Permit the exact dump markers and boot/status lines outside them. A
    # timestamped serial monitor is not a CSV: turn timestamps off and re-dump.
    begins = [i for i, line in enumerate(lines) if line.strip() == '=== CSV BEGIN ===']
    ends = [i for i, line in enumerate(lines) if line.strip() == '=== CSV END ===']
    if begins or ends:
        if len(begins) != 1 or len(ends) != 1 or begins[0] >= ends[0]:
            raise ValueError('Expected exactly one complete CSV dump')
        lines = lines[begins[0]+1:ends[0]]
    reader = csv.DictReader(io.StringIO('\n'.join(lines)), strict=True)
    if tuple(reader.fieldnames or ()) != header:
        raise ValueError('Unexpected CSV header; export raw CSV without serial timestamps')
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError('Incomplete or extra CSV columns')
        yield row


def point_key(row):
    return tuple(integer(row[k], k, 1, 2**32-1) for k in POINT_HEADER[:3])


def parse(text):
    rows = []
    seen = set()
    for raw in csv_rows(text, HEADER):
        key = point_key(raw)
        seq = integer(raw['seq'], 'seq', 1, ATTEMPTS)
        if (*key, seq) in seen:
            raise ValueError('Duplicate probe; do not concatenate overlapping dumps')
        seen.add((*key, seq))
        mode = raw['mode']
        if mode != MODES[(seq-1) % 2]:
            raise ValueError('Mode/sequence mismatch')
        result = raw['result']
        if result not in RESULTS:
            raise ValueError('Unknown result')
        row = dict(zip(POINT_HEADER[:3], key))
        row.update(seq=seq, mode=mode, result=result,
                   elapsed_ms=integer(raw['elapsed_ms'], 'elapsed_ms', 0, 2**32-1),
                   channel=integer(raw['channel'], 'channel', 1, 13),
                   tx_cap_qdbm=integer(raw['tx_cap_qdbm'], 'tx_cap_qdbm', -128, 127, True),
                   mac_status=integer(raw['mac_status'], 'mac_status', 0, 1, True),
                   uplink_rssi_dbm=integer(raw['uplink_rssi_dbm'], 'uplink RSSI', -128, 0, True),
                   downlink_rssi_dbm=integer(raw['downlink_rssi_dbm'], 'downlink RSSI', -128, 0, True),
                   rtt_ms=integer(raw['rtt_ms'], 'rtt_ms', 0, 1500, True),
                   fixed_boot_id=integer(raw['fixed_boot_id'], 'fixed_boot_id', 1, 2**32-1, True))
        if result == 'SUCCESS':
            if row['rtt_ms'] is None or row['fixed_boot_id'] is None:
                raise ValueError('SUCCESS without matching reply evidence')
        elif any(row[k] is not None for k in ('uplink_rssi_dbm','downlink_rssi_dbm','rtt_ms','fixed_boot_id')):
            raise ValueError('No reply measurements allowed for unsuccessful rows')
        if result == 'LOCAL_ERROR' and row['mac_status'] is not None:
            raise ValueError('LOCAL_ERROR cannot have a MAC callback')
        rows.append(row)
    if not rows:
        raise ValueError('No records')
    return rows


def read_points(text):
    points = {}
    for row in csv_rows(text, POINT_HEADER):
        key = point_key(row)
        if key in points:
            raise ValueError('Duplicate point coordinate')
        points[key] = dict(lat=decimal(row['lat'], 'lat', -80, 80),
                           lon=decimal(row['lon'], 'lon', -179, 179),
                           antenna_m=decimal(row['antenna_m'], 'antenna_m', .1, 100))
    return points


def median_or_none(values):
    v = [x for x in values if x is not None]
    return median(v) if v else None


def metrics(rows):
    counts = Counter(r['result'] for r in rows)
    completed = counts['SUCCESS'] + counts['TIMEOUT']
    observed = [r for r in rows if r['result'] == 'SUCCESS']
    return dict(recorded=len(rows), submitted=len(rows)-counts['LOCAL_ERROR'],
                success=counts['SUCCESS'], timeout=counts['TIMEOUT'],
                local_error=counts['LOCAL_ERROR'], callback_timeout=counts['CALLBACK_TIMEOUT'],
                known_exchange_outcomes=completed,
                round_trip_success_fraction=counts['SUCCESS']/completed if completed else None,
                mac_ack=sum(r['mac_status']==1 for r in rows),
                mac_fail=sum(r['mac_status']==0 for r in rows),
                mac_unknown=sum(r['mac_status'] is None for r in rows),
                uplink_rssi_count=sum(r['uplink_rssi_dbm'] is not None for r in observed),
                downlink_rssi_count=sum(r['downlink_rssi_dbm'] is not None for r in observed),
                uplink_rssi_median_dbm=median_or_none(r['uplink_rssi_dbm'] for r in observed),
                downlink_rssi_median_dbm=median_or_none(r['downlink_rssi_dbm'] for r in observed),
                rtt_median_ms=median_or_none(r['rtt_ms'] for r in observed))


def summarize(rows, points=None):
    points = points or {}
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in POINT_HEADER[:3])].append(row)
    if set(points)-set(groups):
        raise ValueError('Point coordinates reference unknown sessions')
    report = []
    for key, data in sorted(groups.items()):
        data.sort(key=lambda r:r['seq'])
        if len({r['channel'] for r in data})!=1 or len({r['tx_cap_qdbm'] for r in data})!=1:
            raise ValueError('Radio settings changed within point')
        if any(a['elapsed_ms']>b['elapsed_ms'] for a,b in zip(data,data[1:])):
            raise ValueError('Elapsed time went backwards within point')
        by_seq = {r['seq']:r for r in data}
        pairs = Counter()
        for n in range(1, ATTEMPTS+1, 2):
            a, b = by_seq.get(n), by_seq.get(n+1)
            if not a or not b or a['result'] not in ('SUCCESS','TIMEOUT') or b['result'] not in ('SUCCESS','TIMEOUT'):
                pairs['unknown'] += 1
            elif a['result']==b['result']=='SUCCESS': pairs['both']+=1
            elif a['result']==b['result']=='TIMEOUT': pairs['neither']+=1
            elif a['result']=='SUCCESS': pairs['normal_only']+=1
            else: pairs['lr_only']+=1
        fixed_boots = sorted({r['fixed_boot_id'] for r in data if r['fixed_boot_id'] is not None})
        report.append(dict(**dict(zip(POINT_HEADER[:3],key)), point=points.get(key),
                           channel=data[0]['channel'], tx_cap_qdbm=data[0]['tx_cap_qdbm'],
                           fixed_boot_ids=fixed_boots, fixed_reboot_observed=len(fixed_boots)>1,
                           complete_record_count=len(data)==ATTEMPTS,
                           modes={m:metrics([r for r in data if r['mode']==m]) for m in MODES},
                           pairs={k:pairs[k] for k in ('both','normal_only','lr_only','neither','unknown')}, rows=data))
    return dict(schema='afp-espnow-survey-v1', interpretation={
        'success':'Matching application reply, not one-way packet delivery rate; fraction excludes local errors and unknown callback outcomes.',
        'rssi':'Conditional on received replies; missing RSSI is not zero. Uplink is reported by fixed peer.',
        'tx_cap_qdbm':'Configured mobile maximum TX power in quarter dBm, not actual radiated or per-frame power.',
        'pairs':'Adjacent normal/LR attempts; unknown includes unrecorded attempts.',
        'rates':'Requested peer TX rates 1 Mbps / LR 250 kbps; actual over-the-air PHY rate is not verified.'}, points=report)


def add_predictions(report, raw, source_id, profiles, dem, source_kind='gsi_dem'):
    """Use explicit coordinates and uncalibrated profiles; never infer exact power."""
    from .terrain import xy, link_profile, path_model, number
    from .radio_profiles import validate_profile
    from .coverage import missing_data
    from .field_config import check_field
    from .planning_environment import require_legacy_model
    raw = check_field(raw)
    require_legacy_model(raw)
    node = next((n for n in raw['nodes'] if n['id']==source_id), None)
    if node is None:
        raise ValueError('Fixed station source ID not found')
    selected = [validate_profile(p) for p in profiles]
    chosen = [p for p in selected if p['technology'] in MODES]
    if len(chosen)!=2 or {p['technology'] for p in chosen}!=set(MODES):
        raise ValueError('Need exactly one explicit profile per ESP-NOW mode')
    if source_kind not in ('gsi_dem','synthetic_test'):
        raise ValueError('Invalid terrain source')
    geo=raw['geography']; lat0,lon0=geo['origin_lat'],geo['origin_lon']
    step=number(geo.get('profile_step_m',10),'profile_step_m',5,100)
    def endpoint(n, ident):
        x,y=xy(n['lat'],n['lon'],lat0,lon0)
        if max(abs(x),abs(y))>15000:
            raise ValueError('Point outside field extent')
        return dict(id=ident,x=round(x,3),y=round(y,3),lat=n['lat'],lon=n['lon'],
                    antenna_m=n.get('antenna_m',2),ground_m=dem.sample(n['lat'],n['lon']))
    a=endpoint(node,source_id)
    for row in report['points']:
        row['predictions']={}
        if row['point'] is None:
            row['prediction_unknown']='missing_coordinates'; continue
        try:
            b=endpoint(row['point'],0)
            if math.hypot(a['x']-b['x'],a['y']-b['y'])<1:
                row['prediction_unknown']='separation_under_1m';continue
            terrain=link_profile(a,b,dem,lat0,lon0,step)
        except ValueError as e:
            if not missing_data(e): raise
            row['prediction_unknown']='dem_unavailable';continue
        for p in chosen:
            m=p['technology']
            if abs(p['settings']['frequency_mhz']-(2407+5*row['channel']))>.01:
                row['predictions'][m]={'unknown':'profile_channel_mismatch','radio_profile':p};continue
            v=path_model(a,b,terrain,**p['settings'])
            measured=row['modes'][m]
            delta={}
            for direction in ('up','down'):
                key='uplink_rssi_median_dbm' if direction=='up' else 'downlink_rssi_median_dbm'
                obs=measured[key]
                delta[direction]=None if obs is None else round(obs-v['rssi_dbm'],3)
            row['predictions'][m]=dict(radio_profile=p,link={k:v[k] for k in ('distance_m','los','fresnel60','rssi_dbm','margin_db','diffraction_db')},
                observed_minus_hypothesis_db=delta)
    report['prediction_context']=dict(source_kind=source_kind, model='fspl-dominant-knife-edge-v1',
        source_id=source_id,source=a,origin_lat=lat0,origin_lon=lon0,profile_step_m=step,
        tiles=dict(getattr(dem,'provenance',{})),
        warning='RSSI differences use assumed symmetric TX/antenna/loss, not measured path loss or calibrated predictions.')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('csv',type=Path);p.add_argument('--points',type=Path)
    p.add_argument('--config',type=Path);p.add_argument('--profiles',type=Path)
    p.add_argument('--source-id',type=int);p.add_argument('--cache',type=Path,default=Path('dem-cache'))
    p.add_argument('--offline',action='store_true');p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv)
    try:
        rows=parse(a.csv.read_text(encoding='utf-8-sig'))
        points=read_points(a.points.read_text(encoding='utf-8-sig')) if a.points else None
        report=summarize(rows,points)
        if any(v is not None for v in (a.config,a.profiles,a.source_id)):
            if not all(v is not None for v in (a.config,a.profiles,a.source_id,a.points)):
                raise ValueError('Terrain comparison requires --points, --config, --profiles, --source-id')
            from .field_config import load_field
            from .providers import create_dem,provider_ids
            raw=load_field(a.config);profiles=json.loads(a.profiles.read_text(encoding='utf-8-sig'))
            add_predictions(report,raw,a.source_id,profiles,create_dem(provider_ids(raw)[1],a.cache,a.offline))
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f:
            json.dump(report,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n')
        print('point (boot/session) | ESP-NOW success/known | LR success/known | pairs both/normal/LR/neither/unknown')
        for row in report['points']:
            m=row['modes']; a1,b=m['esp_now'],m['esp_now_lr']; q=row['pairs']
            print(f"{row['point_id']} ({row['boot_id']}/{row['session_id']}) | {a1['success']}/{a1['known_exchange_outcomes']} | {b['success']}/{b['known_exchange_outcomes']} | "+'/'.join(str(q[k]) for k in ('both','normal_only','lr_only','neither','unknown')))
        print(a.out)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, csv.Error) as exc:
        p.exit(1,f'Error: {exc}\n')


if __name__=='__main__':
    main()
