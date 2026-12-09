"""Private, reproducible Field Survey observation import and link-loss evaluation.
No automatic calibration; TIMEOUT is not a numerical RSSI observation.
"""
import base64, binascii, csv, hashlib, io, json, math, statistics, zipfile
from pathlib import PurePosixPath, Path

MAX_ZIP=8_000_000
MAX_UNPACKED=32_000_000
MAX_ROWS=4000
MAX_TRACK=40000
MAX_PROFILE=400000
SCHEMA='afp-observation-v1'
RESULTS={'SUCCESS','TIMEOUT','TX_REJECTED','TX_ERROR'}
C=299792458.0
EARTH=6371008.8


def number(v,lo,hi,name):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:
        raise ValueError(f'{name}: expected {lo}..{hi}')
    return float(v)


def opt(v,lo,hi,name):
    return None if v is None or v=='' else number(float(v),lo,hi,name)


def integer(v,lo,hi,name):
    n=number(float(v),lo,hi,name)
    if int(n)!=n: raise ValueError(f'{name}: expected integer')
    return int(n)


def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def archive(value):
    if not isinstance(value,str) or len(value)>11_000_000: raise ValueError('ZIP too large')
    try: raw=base64.b64decode(value,validate=True)
    except binascii.Error as e: raise ValueError('Invalid base64 ZIP') from e
    if not 0<len(raw)<=MAX_ZIP: raise ValueError('ZIP must be 1..8 MB')
    return raw


def files(raw):
    if not 0<len(raw)<=MAX_ZIP: raise ValueError('ZIP too large')
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            entries=z.infolist()
            if len(entries)>256 or sum(i.file_size for i in entries)>MAX_UNPACKED: raise ValueError('ZIP expansion limit')
            out={}
            for i in entries:
                p=PurePosixPath(i.filename)
                if p.is_absolute() or '..' in p.parts or '\\' in i.filename or ':' in i.filename: raise ValueError('Unsafe ZIP path')
                if i.is_dir(): continue
                if str(p) in out: raise ValueError('Duplicate ZIP member')
                if i.flag_bits&1: raise ValueError('Encrypted ZIP unsupported')
                # Never extract to the filesystem. Read only expected UTF-8 records.
                out[str(p)]=z.read(i) if p.name in ('session.json','survey.csv','track.csv','events.csv','completion.json','fixed_radio.json') else None
            return out
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError) as e: raise ValueError('Invalid/unsupported ZIP') from e


def radio(raw):
    """Decode the JP profile as in AFPRadioE220, but NEVER infer power from an unknown revision."""
    if not isinstance(raw,dict): return {}
    h=raw.get('registers_00_to_05_hex')
    if not isinstance(h,str) or len(h)!=12: return {}
    try: r=bytes.fromhex(h)
    except ValueError: return {}
    if len(r)!=6: return {}
    code=r[2]&31; bw=code&3; sf=5+(code>>2); ch=r[4]
    if bw>2 or sf>(9,10,11)[bw] or ch>(37,36,30)[bw]: return {}
    return dict(registers=h.upper(),reg03=f'0x{r[3]:02X}',frequency_mhz=(920600+100*bw+200*ch)/1000,sf=sf,bw_khz=(125,250,500)[bw],channel=ch,profile_source=raw.get('profile_source','unknown'),live_verified=raw.get('live_radio_configuration_verified',False))


def csv_rows(data,limit):
    if data is None: raise ValueError('Missing CSV')
    rd=csv.DictReader(io.StringIO(data.decode('utf-8-sig'),newline=''))
    if not rd.fieldnames or len(set(rd.fieldnames))!=len(rd.fieldnames): raise ValueError('Invalid CSV header')
    rows=[]
    for r in rd:
        if None in r or any(v is None for v in r.values()): raise ValueError('Truncated CSV record')
        rows.append(r)
        if len(rows)>limit: raise ValueError('CSV row limit exceeded')
    return rows


def sessions(raw):
    return sessions_from_files(files(raw))


def sessions_from_files(f):
    """Validate legacy sessions from an already checked in-memory ZIP member map."""
    result=[]
    for key in sorted(f):
        if PurePosixPath(key).name!='session.json': continue
        root=PurePosixPath(key).parent
        name=lambda n:str(root/n)
        meta=json.loads(f[key].decode('utf-8-sig'))
        if meta.get('schema') not in ('afp-field-survey-1','afp-field-survey-2'): raise ValueError('Unsupported survey schema')
        sid=integer(meta['session_id'],0,2**32-1,'session ID')
        rows=csv_rows(f.get(name('survey.csv')),MAX_ROWS)
        if not rows: raise ValueError('Empty survey')
        out=[]; seen=set(); last=-1
        for r in rows:
            t=integer(r['elapsed_ms'],0,10**10,'elapsed_ms'); seq=integer(r['seq'],0,2**32-1,'seq')
            if seq in seen or t<last or integer(r['session_id'],0,2**32-1,'session_id')!=sid: raise ValueError('Inconsistent session/sequence')
            seen.add(seq);last=t
            if integer(r['node_id'],1,65534,'node_id')!=meta['node_id'] or integer(r['peer_id'],1,65534,'peer_id')!=meta['peer_id']: raise ValueError('Node ID mismatch')
            if r['result'] not in RESULTS: raise ValueError('Unknown result '+r['result'])
            valid=r.get('gnss_valid')=='1'
            lat=opt(r.get('lat'),-80,80,'latitude') if valid else None;lon=opt(r.get('lon'),-179,179,'longitude') if valid else None
            if lat is None or lon is None: lat=lon=None
            up=opt(r.get('uplink_rssi_dbm'),-256,0,'uplink RSSI');down=opt(r.get('downlink_rssi_dbm'),-256,0,'downlink RSSI')
            if r['result']!='SUCCESS': up=down=None
            out.append(dict(seq=seq,elapsed_ms=t,utc=r.get('utc') or None,lat=lat,lon=lon,alt_m=opt(r.get('alt_m'),-1000,10000,'altitude') if valid and r.get('alt_valid','1')=='1' else None,result=r['result'],uplink_rssi_dbm=up,downlink_rssi_dbm=down,rtt_ms=opt(r.get('rtt_ms'),0,10**8,'RTT'),fixed_boot_id=integer(r['fixed_boot_id'],0,2**32-1,'boot ID') if r.get('fixed_boot_id') else None))
        for r,original in zip(out,rows):
            for k,lo,hi in [('completed_elapsed_ms',0,10**10),('fix_age_ms',0,10**10),('satellites',0,255),('utc_sync_age_ms',0,10**10),('mobile_battery_mv_at_completion',0,10000),('mobile_battery_pct_at_completion',0,100),('fixed_uptime_s',0,2**32-1),('fixed_battery_mv',0,10000),('fixed_keepalive',0,1),('tx_submitted',0,1),('ping_acked',0,1),('utc_valid',0,1),('gnss_valid',0,1)]:
                r[k]=opt(original.get(k),lo,hi,k)
            r['utc_source']=original.get('utc_source') or None
        track=[]
        if f.get(name('track.csv')) is not None:
            for r in csv_rows(f[name('track.csv')],MAX_TRACK):
                if r.get('gnss_valid')!='1': continue
                lat=opt(r.get('lat'),-80,80,'latitude');lon=opt(r.get('lon'),-179,179,'longitude')
                if lat is not None and lon is not None: track.append([lat,lon,integer(r['elapsed_ms'],0,10**10,'elapsed_ms')])
        complete=json.loads(f[name('completion.json')]) if f.get(name('completion.json')) is not None else None
        if complete and complete.get('status')=='complete' and complete.get('samples')!=len(out):raise ValueError('Completion count differs from survey rows')
        fixed=json.loads(f[name('fixed_radio.json')]) if f.get(name('fixed_radio.json')) is not None else None
        result.append(dict(key=str(root),meta=meta,rows=out,track=track,completion=complete,fixed_radio=fixed))
    if not result: raise ValueError('No Field Survey session.json found')
    if len(result)>32 or sum(len(s['rows']) for s in result)>MAX_ROWS or sum(len(s['track']) for s in result)>MAX_TRACK: raise ValueError('Archive session/row limit')
    return result


def counts(rows):
    n={k:sum(r['result']==k for r in rows) for k in sorted(RESULTS)}
    den=n['SUCCESS']+n['TIMEOUT']; n['total']=len(rows);n['success_pct']=round(100*n['SUCCESS']/den,3) if den else None
    n['positioned']=sum(r['lat'] is not None for r in rows)
    vals=[r['rtt_ms'] for r in rows if r['result']=='SUCCESS' and r['rtt_ms'] is not None];n['median_rtt_ms']=statistics.median(vals) if vals else None
    return n


def recorded_power(raw):
    if not isinstance(raw,dict) or raw.get('tx_dbm') is None: return None
    return power(raw['tx_dbm'],raw.get('tx_power_source'))


def fixed_metadata(s,external=None):
    candidate=s['fixed_radio'] if external is None else external
    if candidate is None: return None
    if s['fixed_radio'] is not None and external is not None and s['fixed_radio']!=external: raise ValueError('Conflicting fixed radio metadata')
    if not isinstance(candidate,dict) or candidate.get('schema')!='afp-fixed-radio-v1': raise ValueError('Invalid fixed_radio schema')
    boot_ids={r['fixed_boot_id'] for r in s['rows'] if r['fixed_boot_id'] is not None}
    if candidate.get('node_id')!=s['meta']['peer_id'] or boot_ids!={candidate.get('boot_id')}: raise ValueError('Fixed radio metadata does not match recorded node/boot ID')
    if not radio(candidate.get('radio')): raise ValueError('Invalid fixed radio register snapshot')
    return candidate


def preview(raw):
    result=[]
    for s in sessions(raw):
        m=s['meta'];f=fixed_metadata(s)
        result.append(dict(key=s['key'],session_id=m['session_id'],peer_id=m['peer_id'],radio=radio(m.get('radio')),up_power=recorded_power(m.get('radio')),down_power=recorded_power(f.get('radio')) if f else None,counts=counts(s['rows']),first_utc=next((r['utc'] for r in s['rows'] if r['utc']),None),fixed_boot_ids=sorted({r['fixed_boot_id'] for r in s['rows'] if r['fixed_boot_id'] is not None}),has_fixed_radio=bool(f),complete=bool(s['completion'] and s['completion'].get('status')=='complete')))
    return result


def power(v,source):
    if v is None or v=='': return dict(dbm=None,source='unknown')
    if source not in ('operator_confirmed_setting','recorded_nominal_setting','measured_rf_power'): raise ValueError('Power provenance required')
    return dict(dbm=opt(v,-20,13,'TX dBm'),source=source)


def fspl(distance_m,frequency_mhz):
    return 20*math.log10(4*math.pi*distance_m*frequency_mhz*1e6/C)


def xy(lat,lon,lat0,lon0):
    return EARTH*math.radians(lon-lon0)*math.cos(math.radians(lat0)), EARTH*math.radians(lat-lat0)


def radial_candidates(rows, angle_deg=3, min_gap=50, max_gap=300, limit=15):
    # A/B in a shared bearing sector, not the same multipath ray. Power cancels if constant.
    rr=sorted((r for r in rows if r.get('distance_m',0)>=1 and r.get('fspl_db') is not None and r['result']=='SUCCESS'),key=lambda r:r['distance_m'])
    result={}
    for direction,field in [('up','uplink_rssi_dbm'),('down','downlink_rssi_dbm')]:
        candidates=[];count=0
        for i,a in enumerate(rr):
            if a.get(field) is None:continue
            for b in rr[i+1:]:
                gap=b['distance_m']-a['distance_m']
                if gap>max_gap:break
                if gap<min_gap or b.get(field) is None:continue
                delta_bearing=abs((b['bearing_deg']-a['bearing_deg']+180)%360-180)
                if delta_bearing>angle_deg:continue
                if direction=='down' and a.get('fixed_boot_id')!=b.get('fixed_boot_id'):continue
                count+=1
                delta_fs=b['fspl_db']-a['fspl_db'];delta_rssi=a[field]-b[field]
                candidates.append(dict(near_seq=a['seq'],far_seq=b['seq'],near_m=a['distance_m'],far_m=b['distance_m'],bearing_difference_deg=round(delta_bearing,3),extra_delta_db=round(delta_rssi-delta_fs,3),rssi_loss_delta_db=round(delta_rssi,3),fspl_delta_db=round(delta_fs,3)))
        candidates.sort(key=lambda p:(-abs(p['extra_delta_db']),p['near_seq'],p['far_seq']))
        result[direction]={'eligible_pairs':count,'largest_absolute_deltas':candidates[:limit]}
    return dict(angle_deg=angle_deg,min_gap_m=min_gap,max_gap_m=max_gap,selection='largest absolute difference; exploratory; not an obstacle loss estimate',directions=result)


def evaluate(raw, key, config, options, dem, *, model=None, source_kind='gsi_dem'):

    """Use exactly the existing terrain model, at real coordinates, not grid centres."""
    from .formats import field_payload
    from .planning_environment import require_legacy_model
    config = field_payload(config)
    require_legacy_model(config)
    if model is None:
        from . import terrain as model
    s=next((s for s in sessions(raw) if s['key']==key),None)
    if s is None: raise ValueError('Unknown session key')
    g=config['geography']; fixed=next((n for n in config['nodes'] if n['id']==options['source_id']),None)
    if fixed is None or fixed['id']!=s['meta']['peer_id']: raise ValueError('Select the recorded peer node ID')
    lat0=number(g['origin_lat'],-80,80,'origin latitude');lon0=number(g['origin_lon'],-179,179,'origin longitude')
    settings=model.propagation_settings(g);step=number(g.get('profile_step_m',10),5,100,'profile step')
    mob=radio(s['meta'].get('radio'));freq=mob.get('frequency_mhz')
    warnings=[]
    if freq is None: freq=settings['frequency_mhz'];warnings.append('Frequency not decoded; using explicit Planner model setting, not measured configuration.')
    elif freq!=settings['frequency_mhz']: warnings.append('Planner frequency differs; using mobile readback frequency.')
    settings['frequency_mhz']=freq
    # Historical logs lack fixed radio readback. Do not assume mobile register mapping or copy global power.
    fixed_meta=fixed_metadata(s,options.get('fixed_radio'))
    recorded={'up':recorded_power(s['meta'].get('radio')), 'down':recorded_power(fixed_meta.get('radio')) if fixed_meta else None}
    tx={}
    for d in ('up','down'):
        supplied=options.get(d+'_tx_dbm')
        if recorded[d] is not None:
            if supplied not in (None,'') and float(supplied)!=recorded[d]['dbm']: raise ValueError('Manual TX conflicts with recorded TX; preserve original metadata')
            tx[d]=recorded[d]
        else: tx[d]=power(supplied,'operator_confirmed_setting')
    fixed_profile=radio(fixed_meta.get('radio')) if fixed_meta else {}
    if fixed_profile and mob and any(fixed_profile.get(k)!=mob.get(k) for k in ('frequency_mhz','sf','bw_khz')): raise ValueError('Fixed/mobile radio profile mismatch')
    if not fixed_profile: warnings.append('Fixed radio readback absent; downlink power is operator-confirmed or unknown.')
    if not mob.get('live_verified'): warnings.append('Mobile profile is a saved readback, not a live RF measurement.')
    if any(v['dbm'] is None for v in tx.values()): warnings.append('Unknown TX: corresponding loss and residual remain null.')
    a=dict(id=fixed['id'],lat=number(fixed['lat'],-80,80,'fixed latitude'),lon=number(fixed['lon'],-179,179,'fixed longitude'),antenna_m=number(fixed.get('antenna_m'),.1,100,'fixed antenna height'))
    a['x'],a['y']=model.xy(a['lat'],a['lon'],lat0,lon0);height=number(options['receiver_antenna_m'],.1,100,'mobile antenna height')
    if max(abs(a['x']),abs(a['y']))>15000: raise ValueError('Fixed node outside field extent')
    rows=s['rows']; work=[]; budget=0
    for r in rows:
        if r['lat'] is None: continue
        x,y=model.xy(r['lat'],r['lon'],lat0,lon0);d=math.hypot(x-a['x'],y-a['y'])
        r['distance_m']=round(d,2);r['bearing_deg']=round(math.degrees(math.atan2(x-a['x'],y-a['y']))%360,2)
        if d<1 or max(abs(x),abs(y))>15000: r['prediction_status']='outside_model_bounds';continue
        budget+=max(2,math.ceil(d/step))+1
        work.append((r,x,y))
    if budget>MAX_PROFILE: raise ValueError('Observation profile sample limit exceeded')
    if work: a['ground_m']=dem.sample(a['lat'],a['lon'])
    profiles={}
    for r,x,y in work:
        b=dict(id=s['meta']['node_id'],x=x,y=y,lat=r['lat'],lon=r['lon'],antenna_m=height)
        try:
            b['ground_m']=dem.sample(b['lat'],b['lon']);prof=model.link_profile(a,b,dem,lat0,lon0,step)
            v=model.path_model(a,b,prof,**dict(settings,tx_dbm=0))
        except ValueError as e:
            if not str(e).startswith(('No GSI elevation data at ','Offline cache missing ')): raise
            r['prediction_status']='dem_unavailable';continue
        r.update(prediction_status='ok',fspl_db=v['fspl_db'],diffraction_db=v['diffraction_db'],predicted_link_loss_db=-v['rssi_dbm'],los=v['los'],fresnel60=v['fresnel60'])
        profiles[str(r['seq'])]={k:v[k] for k in ('profile','distance_m','los','diffraction_db','min_fresnel_ratio')}
    for r in rows:
        for d,field in [('up','uplink_rssi_dbm'),('down','downlink_rssi_dbm')]:
            p=tx[d]['dbm'];rx=r[field];loss=None if p is None or rx is None else round(p-rx,3)
            r[d+'_link_loss_db']=loss
            # Free-space loss can be calculated without DEM. No substitution for missing RSSI.
            f=fspl(r['distance_m'],freq) if r.get('distance_m',0)>=1 else None
            if f is not None and 'fspl_db' not in r: r['fspl_db']=round(f,3)
            r[d+'_excess_loss_db']=round(loss-r['fspl_db'],3) if loss is not None and 'fspl_db' in r else None
            pred=r.get('predicted_link_loss_db');r[d+'_predicted_rssi_dbm']=round(p-pred,3) if p is not None and pred is not None else None
            r[d+'_residual_loss_db']=round(loss-pred,3) if loss is not None and pred is not None else None
    stats=counts(rows)
    for d in ('up','down'):
        vals=[r[d+'_residual_loss_db'] for r in rows if r[d+'_residual_loss_db'] is not None]
        stats[d+'_residual_n']=len(vals);stats[d+'_residual_median_db']=statistics.median(vals) if vals else None
        stats[d+'_residual_mae_db']=statistics.mean(abs(v) for v in vals) if vals else None
        col=d+'_predicted_rssi_dbm';eligible=[r for r in rows if r.get(col) is not None and r['result'] in ('SUCCESS','TIMEOUT')]
        stats[d+'_timeouts_above_model_threshold']=sum(r['result']=='TIMEOUT' and r[col]>=settings['sensitivity_dbm'] for r in eligible)
    return dict(schema=SCHEMA,session=s['meta'],session_key=key,archive_sha256=hashlib.sha256(raw).hexdigest(),fixed=a,mobile_antenna_m=height,mobile_radio=mob,fixed_radio=fixed_profile,fixed_metadata=fixed_meta,tx=tx,settings=settings,profile_step_m=step,source_kind=source_kind,model='fspl-dominant-knife-edge-v1',tiles=dict(getattr(dem,'provenance',{})),warnings=warnings,summary=stats,radial_candidates=radial_candidates(rows),rows=rows,track=s['track'],profiles=profiles,completion=s['completion'],observation=str(options.get('observation',''))[:4000],hypothesis=str(options.get('hypothesis',''))[:4000])


def compare(a,b,radius=20):
    """Deterministic greedy nearest pairs; no point reused; not causal estimation."""
    radius=number(radius,1,100,'matching radius')
    if a['fixed']['id']!=b['fixed']['id'] or math.hypot(*xy(a['fixed']['lat'],a['fixed']['lon'],b['fixed']['lat'],b['fixed']['lon']))>5: raise ValueError('Different fixed sites; compare only within 5 m')
    aa=[r for r in a['rows'] if r['lat'] is not None and r['result'] in ('SUCCESS','TIMEOUT')];bb=[r for r in b['rows'] if r['lat'] is not None and r['result'] in ('SUCCESS','TIMEOUT')]
    if len(aa)*len(bb)>2_000_000: raise ValueError('Comparison size limit')
    candidates=[]
    for i,x in enumerate(aa):
        for j,y in enumerate(bb):
            d=math.hypot(*xy(x['lat'],x['lon'],y['lat'],y['lon']))
            if d<=radius:candidates.append((d,i,j))
    seen_a=set();seen_b=set();pairs=[]
    for dist,i,j in sorted(candidates):
        if i in seen_a or j in seen_b:continue
        seen_a.add(i);seen_b.add(j);x,y=aa[i],bb[j]
        p=dict(a_seq=x['seq'],b_seq=y['seq'],distance_m=round(dist,2),a_result=x['result'],b_result=y['result'])
        for name in ('uplink_rssi_dbm','downlink_rssi_dbm','up_link_loss_db','down_link_loss_db','up_residual_loss_db','down_residual_loss_db'):
            p[name+'_delta']=round(y[name]-x[name],3) if x.get(name) is not None and y.get(name) is not None else None
        pairs.append(p)
    summary={'pairs':len(pairs),'matching_radius_m':radius,'median_distance_m':statistics.median(p['distance_m'] for p in pairs) if pairs else None}
    for x in ('SUCCESS','TIMEOUT'):
        for y in ('SUCCESS','TIMEOUT'): summary[x+'_'+y]=sum(p['a_result']==x and p['b_result']==y for p in pairs)
    for k in ('uplink_rssi_dbm','downlink_rssi_dbm','up_link_loss_db','down_link_loss_db'):
        vals=[p[k+'_delta'] for p in pairs if p[k+'_delta'] is not None];summary[k+'_median_delta']=statistics.median(vals) if vals else None
    return dict(schema='afp-observation-comparison-v1',a=a['archive_sha256'],b=b['archive_sha256'],summary=summary,pairs=pairs)


def save_report(dest, raw, r):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=False)
    (dest/'original.zip').write_bytes(raw);dump(dest/'observation.json',r)
    fields=list(dict.fromkeys(k for row in r['rows'] for k in row))
    # Rows have only validated numeric fields, enumerated statuses and UTC from GNSS.
    with (dest/'measurements.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for row in r['rows']:
            w.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v) for k,v in row.items()})
    meta=r['session'];stats=r['summary']
    lines=['# AFP Field Experiment Report','',f"Session: {meta['session_id']}",f"Source SHA256: `{r['archive_sha256']}`",f"Model: {r['model']} / {r['source_kind']}",'', '## Recorded / configured conditions',f"- Mobile profile: {json.dumps(r['mobile_radio'],ensure_ascii=False)}",f"- TX settings and provenance: {json.dumps(r['tx'],ensure_ascii=False)}",f"- Fixed antenna height: {r['fixed']['antenna_m']} m; mobile antenna height: {r['mobile_antenna_m']} m (operator configuration)",f"- Model parameters: {json.dumps(r['settings'],ensure_ascii=False)}",'','## Observed facts',*[f'- {k}: {v}' for k,v in stats.items()],'','## Same-bearing comparison (exploratory)',f"- {json.dumps(r['radial_candidates'],ensure_ascii=False)}",'- Distance-corrected RSSI difference assumes constant TX; cannot identify one obstacle.','', '## Field observation (operator)',r['observation'] or '(none)','', '## Hypothesis (not established fact)',r['hypothesis'] or '(none)','', '## Limitations',*[f'- {v}' for v in r['warnings']],'- Timeout is not an RSSI measurement; residual statistics include received signals only.','- Do not infer an individual building loss from residuals alone.','- No model coefficients were changed.','- PRIVATE: original ZIP, exact positions and observations stay local; review before sharing.','']
    (dest/'report.md').write_text('\n'.join(lines),encoding='utf-8')
