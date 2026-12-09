"""Analyze Field Survey v0.4 sessions; optionally compare with explicit terrain profiles.

The input is a single original SD session directory. No coordinates or RF settings
are inferred from missing data. The report is separate from the old E220 importer.
"""
import argparse
import csv
import io
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

MODES = ('lora', 'esp_now', 'esp_now_lr')
RESULTS = ('SUCCESS', 'TIMEOUT', 'TX_REJECTED', 'TX_ERROR')
NEW_FIELDS = ('radio_mode', 'comparison_cycle_id', 'frequency_mhz', 'channel',
              'requested_phy_rate', 'tx_setting_dbm', 'tx_setting_source',
              'mac_status', 'callback_fault')
BASE_FIELDS = ('utc','elapsed_ms','node_id','peer_id','seq','lat','lon','alt_m',
               'speed_kmh','satellites','gnss_valid','fix_age_ms','uplink_rssi_dbm',
               'downlink_rssi_dbm','rtt_ms','result','session_id','completed_elapsed_ms',
               'tx_submitted','ping_acked','utc_valid','alt_valid','speed_valid',
               'utc_source','utc_sync_age_ms','mobile_battery_mv_at_completion',
               'mobile_battery_pct_at_completion','fixed_boot_id','fixed_uptime_s',
               'fixed_keepalive','fixed_battery_mv')


def integer(value, low, high, field):
    try:
        n = int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f'Invalid {field}: {value!r}') from exc
    if not low <= n <= high:
        raise ValueError(f'{field} outside {low}..{high}')
    return n


def number(value, low, high, field, optional=False):
    if optional and value == '':
        return None
    try:
        n = float(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f'Invalid {field}: {value!r}') from exc
    if not math.isfinite(n) or not low <= n <= high:
        raise ValueError(f'{field} outside {low}..{high}')
    return n


def read_session_data(meta, survey, completion=None, *, max_rows=200000):
    """Validate one v3 session from memory; shared by the SD CLI and ZIP overlay.

    ``survey`` is CSV text. A missing/malformed completion record is unconfirmed,
    never proof of successful termination. The caller owns archive byte limits.
    """
    if not isinstance(meta, dict):
        raise ValueError('Session metadata must be an object')
    if meta.get('schema') != 'afp-field-survey-3':
        raise ValueError('Expected afp-field-survey-3; use old importer for older sessions')
    selection = meta['radio_selection']
    if selection not in (*MODES,'compare_all','compare_espnow','dynamic'):
        raise ValueError('Invalid radio selection')
    selected = MODES if selection in ('compare_all','dynamic') else MODES[1:] if selection == 'compare_espnow' else (selection,)
    sid = integer(meta['session_id'],1,2**32-1,'session_id')
    rows, seen = [], set()
    with io.StringIO(survey, newline='') as f:
        reader = csv.DictReader(f,strict=True)
        if tuple(reader.fieldnames or ()) != BASE_FIELDS+NEW_FIELDS:
            raise ValueError('Unexpected v0.4 survey header')
        previous = None
        for raw in reader:
            if len(rows) >= max_rows or None in raw or any(v is None for v in raw.values()):
                raise ValueError('CSV limit, incomplete row or extra fields')
            mode, result = raw['radio_mode'],raw['result']
            if mode not in selected or result not in RESULTS:
                raise ValueError('Unknown radio mode/result')
            if integer(raw['session_id'],1,2**32-1,'session_id') != sid:
                raise ValueError('Mixed session IDs')
            for field in ('node_id','peer_id'):
                if integer(raw[field],1,65534,field) != int(meta[field]):
                    raise ValueError('Node ID mismatch')
            seq = integer(raw['seq'],0,2**32-1,'seq')
            cycle = integer(raw['comparison_cycle_id'],1,2**32-1,'cycle')
            key = mode,seq
            if key in seen:
                raise ValueError('Duplicate radio/sequence')
            seen.add(key)
            expected = (1,selected[0]) if previous is None else (
                (previous[0],selected[selected.index(previous[1])+1])
                if selected.index(previous[1])+1<len(selected) else (previous[0]+1,selected[0]))
            if selection == 'dynamic':
                # A user switch can end a partial cycle or select a subset.
                # Never merge modes across a switch or accept duplicate modes.
                if (previous is None and cycle != 1) or (previous is not None and not (
                    (cycle == previous[0] and MODES.index(mode)>MODES.index(previous[1])) or
                    cycle == previous[0]+1)):
                    raise ValueError('Unexpected dynamic cycle/mode order')
            elif (cycle,mode) != expected:
                raise ValueError('Unexpected cycle/mode order (missing or reordered rows)')
            previous = cycle,mode
            at = integer(raw['elapsed_ms'],0,2**63-1,'elapsed_ms')
            end = integer(raw['completed_elapsed_ms'],at,2**63-1,'completed_elapsed_ms')
            if rows and at < rows[-1]['completed_elapsed_ms']:
                raise ValueError('Overlapping or reordered attempts')
            lat = number(raw['lat'],-90,90,'latitude',True)
            lon = number(raw['lon'],-180,180,'longitude',True)
            valid = integer(raw['gnss_valid'],0,1,'gnss_valid')
            if (lat is None)!=(lon is None) or valid != int(lat is not None):
                raise ValueError('Inconsistent GNSS coordinates/validity')
            up = number(raw['uplink_rssi_dbm'],-256,0,'uplink RSSI',True)
            down = number(raw['downlink_rssi_dbm'],-256,0,'downlink RSSI',True)
            rtt = number(raw['rtt_ms'],0,15000,'RTT',True)
            fault = integer(raw['callback_fault'],0,1,'callback_fault')
            submitted = integer(raw['tx_submitted'],0,1,'tx_submitted')
            mac = None if raw['mac_status']=='' else integer(raw['mac_status'],0,1,'MAC status')
            if (result=='SUCCESS' and (rtt is None or not submitted)) or (result!='SUCCESS' and any(x is not None for x in (up,down,rtt))):
                raise ValueError('Inconsistent response evidence')
            if result=='TIMEOUT' and (not submitted or fault):
                raise ValueError('Timeout with unknown local submission/callback')
            if mode=='lora' and (mac is not None or fault):
                raise ValueError('MAC callback fields not applicable to LoRa')
            freq = number(raw['frequency_mhz'],800,2600,'frequency')
            channel = integer(raw['channel'],0,255,'channel')
            if mode!='lora' and (channel!=1 or abs(freq-2412)>.01):
                raise ValueError('Unexpected ESP-NOW channel')
            setting = number(raw['tx_setting_dbm'],-100,100,'TX setting',True)
            rows.append(dict(raw,session_id=sid,seq=seq,radio_mode=mode,comparison_cycle_id=cycle,
                elapsed_ms=at,completed_elapsed_ms=end,lat=lat,lon=lon,gnss_valid=valid,
                uplink_rssi_dbm=up,downlink_rssi_dbm=down,rtt_ms=rtt,tx_submitted=submitted,
                callback_fault=fault,mac_status=mac,frequency_mhz=freq,channel=channel,tx_setting_dbm=setting))
    complete = bool(isinstance(completion,dict) and completion.get('status')=='complete' and
                    type(completion.get('samples')) is int and completion['samples']==len(rows))
    return meta,rows,complete


def read_session(directory):
    directory = Path(directory)
    meta = json.loads((directory/'session.json').read_text(encoding='utf-8-sig'))
    completion = None
    try:
        completion = json.loads((directory/'completion.json').read_text(encoding='utf-8-sig'))
    except (FileNotFoundError,json.JSONDecodeError):
        pass
    return read_session_data(meta, (directory/'survey.csv').read_text(encoding='utf-8-sig'), completion)


def med(values):
    v=[x for x in values if x is not None]
    return median(v) if v else None


def summarize(meta,rows,complete):
    groups = defaultdict(list)
    for row in rows:
        groups[row['radio_mode']].append(row)
    modes = {}
    for mode in MODES:
        data=groups[mode]
        counts=Counter(r['result'] for r in data)
        denominator=counts['SUCCESS']+counts['TIMEOUT']
        successful=[r for r in data if r['result']=='SUCCESS']
        modes[mode]=dict(recorded=len(data),counts={r:counts[r] for r in RESULTS},known_outcomes=denominator,
            round_trip_success_fraction=counts['SUCCESS']/denominator if denominator else None,
            uplink_rssi_median_dbm=med(r['uplink_rssi_dbm'] for r in successful),
            downlink_rssi_median_dbm=med(r['downlink_rssi_dbm'] for r in successful),
            rtt_median_ms=med(r['rtt_ms'] for r in successful),
            callback_faults=sum(r['callback_fault'] for r in data),
            mac_ack=sum(r['mac_status']==1 for r in data),mac_fail=sum(r['mac_status']==0 for r in data),
            mac_unknown=sum(r['mac_status'] is None for r in data) if mode!='lora' else None)
    cycles=defaultdict(dict)
    for r in rows:cycles[r['comparison_cycle_id']][r['radio_mode']]=r['result']
    return dict(schema='afp-multi-radio-report-v1',session=meta,normal_completion_confirmed=complete,
        interpretation={'success':'Matching AFP application response; excludes local errors; not one-way PDR.',
                        'rssi':'Conditional on successful reply; no zero fill.',
                        'rates':'Requested rates only; TX setting is not measured RF power.',
                        'cycles':'Sequential observations at possibly different positions, not simultaneous trials. Dynamic selection may end partial cycles; inspect radio_switch events.'},
        modes=modes,cycles=[dict(id=i,results=v) for i,v in sorted(cycles.items())],rows=rows)


def predictions(report, config, source_id, profiles, dem, antenna_m):
    from .terrain import xy,link_profile,path_model,number as terrain_number
    from .radio_profiles import validate_profile
    from .coverage import missing_data
    from .field_config import check_field
    from .planning_environment import require_legacy_model
    config = check_field(config)
    require_legacy_model(config)
    by_mode={}
    for value in profiles:
        p=validate_profile(value)
        if p['technology'] in MODES:
            if p['technology'] in by_mode:raise ValueError('Exactly one profile per technology required')
            by_mode[p['technology']]=p
    if not set(r['radio_mode'] for r in report['rows'])<=set(by_mode):raise ValueError('Missing profile for recorded mode')
    station=next((n for n in config['nodes'] if n['id']==source_id),None)
    if station is None:raise ValueError('Fixed source ID not found')
    geo=config['geography'];lat0,lon0=geo['origin_lat'],geo['origin_lon']
    step=terrain_number(geo.get('profile_step_m',10),'profile_step_m',5,100)
    def endpoint(lat,lon,height,ident):
        x,y=xy(lat,lon,lat0,lon0)
        if max(abs(x),abs(y))>15000:raise ValueError('Point outside field extent')
        return dict(id=ident,x=round(x,3),y=round(y,3),lat=lat,lon=lon,antenna_m=height,ground_m=dem.sample(lat,lon))
    a=None
    for row in report['rows']:
        profile=by_mode[row['radio_mode']]
        if row['lat'] is None:row['prediction']={'unknown':'missing_coordinates'};continue
        if abs(row['frequency_mhz']-profile['settings']['frequency_mhz'])>.01:
            row['prediction']={'unknown':'profile_frequency_mismatch','profile_id':profile['id']};continue
        try:
            if a is None:a=endpoint(station['lat'],station['lon'],station.get('antenna_m',2),source_id)
            b=endpoint(row['lat'],row['lon'],antenna_m,0)
            if math.hypot(a['x']-b['x'],a['y']-b['y'])<1:
                row['prediction']={'unknown':'separation_under_1m'};continue
            t=link_profile(a,b,dem,lat0,lon0,step)
            v=path_model(a,b,t,**profile['settings'])
        except ValueError as exc:
            if not missing_data(exc):raise
            row['prediction']={'unknown':'dem_unavailable'};continue
        row['prediction']=dict(profile_id=profile['id'],rssi_dbm=v['rssi_dbm'],distance_m=v['distance_m'],los=v['los'],
            observed_minus_hypothesis_db={d:None if row[k] is None else round(row[k]-v['rssi_dbm'],3)
                for d,k in [('up','uplink_rssi_dbm'),('down','downlink_rssi_dbm')]})
    report['prediction_context']=dict(source_id=source_id,source=a,mobile_antenna_m=antenna_m,profiles=by_mode,tiles=dict(getattr(dem,'provenance',{})),
        warning='Uncalibrated symmetric hypothesis; no delivery probability or measured path loss inferred.')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('session',type=Path);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--config',type=Path);p.add_argument('--source-id',type=int);p.add_argument('--profiles',type=Path)
    p.add_argument('--antenna-m',type=float);p.add_argument('--cache',type=Path,default=Path('dem-cache'));p.add_argument('--offline',action='store_true')
    a=p.parse_args(argv)
    try:
        report=summarize(*read_session(a.session))
        args=(a.config,a.source_id,a.profiles,a.antenna_m)
        if any(v is not None for v in args):
            if any(v is None for v in args):raise ValueError('Terrain comparison requires --config --source-id --profiles --antenna-m')
            h=number(a.antenna_m,.1,100,'antenna height')
            from .field_config import load_field
            from .providers import create_dem,provider_ids
            config=load_field(a.config);profiles=json.loads(a.profiles.read_text(encoding='utf-8-sig'))
            predictions(report,config,a.source_id,profiles,create_dem(provider_ids(config)[1],a.cache,a.offline),h)
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n')
        for mode,v in report['modes'].items():print(f"{mode}: {v['counts']['SUCCESS']}/{v['known_outcomes']} known; {v['recorded']} records")
        print('Normal completion confirmed:',report['normal_completion_confirmed'])
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,csv.Error) as exc:p.exit(1,f'Error: {exc}\n')

if __name__=='__main__':main()
