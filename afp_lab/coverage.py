"""Bounded, deterministic terrain coverage. No AFP nodes, events, or radio changes.
Grid cells are point predictions at cell centres, not measured coverage.
"""
import math
import copy
from .field_config import check_field
from .terrain import number, xy, latlon, path_model, propagation_settings, link_profile
from .radio_profiles import validate_profile
from . import planning_environment as environment
from .formats import require_report
from .coverage_diagnostics import summarize

MAX_RADIUS_M=15000
MAX_SOURCE_OFFSET_M=15000
MAX_CELLS=10000
MAX_SAMPLES=4_000_000
MODEL='fspl-dominant-knife-edge-v1'


def plan(raw,request,*,allow_large=False):
    """Validate *before* accessing DEM. Accept one-node drafts, not just runnable scenarios."""
    raw = check_field(raw)
    if not isinstance(request,dict): raise ValueError('Coverage settings required')
    ident=request.get('source_id')
    if type(ident) is not int: raise ValueError('Select a source node')
    node=next((n for n in raw['nodes'] if n['id']==ident),None)
    if node is None: raise ValueError('Coverage source node not found')
    g=raw['geography']; lat0=g['origin_lat'];lon0=g['origin_lon']
    profile=validate_profile(request['radio_profile']) if 'radio_profile' in request else None
    if profile is not None and 'directional_power' in request:
        raise ValueError('Explicit radio profiles do not support legacy directional_power')
    settings=dict(profile['settings']) if profile is not None else propagation_settings(g)
    conditions = environment.plan_conditions(raw, [profile or dict(id='__default__', settings=settings)])
    step=number(g.get('profile_step_m',10),'profile_step_m',5,100)
    radius=number(request.get('radius_m',5000),'radius_m',100,MAX_RADIUS_M)
    spacing=number(request.get('spacing_m',200),'spacing_m',50,500)
    if spacing>radius: raise ValueError('Grid spacing must not exceed radius')
    height=number(request.get('receiver_antenna_m',1.5),'receiver_antenna_m',.1,100)
    stable=number(request.get('stable_margin_db',10),'stable_margin_db',1,40)
    x,y=xy(node['lat'],node['lon'],lat0,lon0);x,y=round(x,3),round(y,3)
    # Only physical source placement is limited to the field extent. Virtual
    # receivers may extend beyond it, at most 30 km per axis from the origin.
    # Keep the same field origin and link model for point-to-point comparison.
    if max(abs(x),abs(y))>MAX_SOURCE_OFFSET_M: raise ValueError('Coverage source exceeds field extent (origin +/-15 km); move origin or source')
    # Use the same rounded local coordinates as prepare(). Grid centres north to south.
    n=math.floor(radius/spacing); size=2*n+1
    # Reject oversized requests before allocating grids or issuing network requests.
    if math.pi*(radius/spacing)**2>MAX_CELLS*1.02: raise ValueError(f'Grid too large; use coarser spacing (max {MAX_CELLS} cells)')
    count=samples=0
    for row in range(size):
        for col in range(size):
            d=math.hypot((col-n)*spacing,(n-row)*spacing)
            if d<=radius:
                count+=1
                if d>=1:samples+=max(2,math.ceil(d/step))+1
    if count>MAX_CELLS or (samples>MAX_SAMPLES and not allow_large):
        raise ValueError(f'Computation limit: {count} cells, {samples} profile samples; max {MAX_CELLS} cells / {MAX_SAMPLES} samples. Reduce radius or increase spacing/profile step.')
    # ensure the whole region is within geographic input bounds (including cell centres)
    for dx,dy in [(-radius,-radius),(radius,radius)]:
        lat,lon=latlon(x+dx,y+dy,lat0,lon0)
        number(lat,'coverage latitude',-80,80);number(lon,'coverage longitude',-179,179)
    p=dict(model=MODEL,origin_lat=lat0,origin_lon=lon0,settings=settings,profile_step_m=step,
                source=dict(id=ident,label=str(node.get('label',f'N{ident}')),lat=node['lat'],lon=node['lon'],x=x,y=y,antenna_m=number(node.get('antenna_m',2),'antenna_m',.1,100)),
                radius_m=radius,spacing_m=spacing,receiver_antenna_m=height,stable_margin_db=stable,
                size=size,center_index=n,cell_count=count,profile_sample_count=samples)
    if profile is not None:
        p['radio_profile']=profile
    if 'directional_power' in request:
        tx=request['directional_power']
        if not isinstance(tx,dict) or set(tx)!={'up','down'}:raise ValueError('Invalid directional TX settings')
        p['directional_power']={d:None if tx[d] is None else number(tx[d],d+' TX dBm',-20,13) for d in ('up','down')}
        if p['directional_power']['down']!=node.get('tx_dbm'):raise ValueError('Downlink TX differs from source node setting')
    p.update(conditions)
    return p


def endpoint(p,row,col):
    if type(row) is not int or type(col) is not int or not 0<=row<p['size'] or not 0<=col<p['size']:
        raise ValueError('Invalid grid cell')
    n=p['center_index'];s=p['spacing_m'];a=p['source']; dx=(col-n)*s;dy=(n-row)*s
    if math.hypot(dx,dy)>p['radius_m']:return None
    x,y=round(a['x']+dx,3),round(a['y']+dy,3);lat,lon=latlon(x,y,p['origin_lat'],p['origin_lon'])
    return dict(id=0,x=x,y=y,lat=lat,lon=lon,antenna_m=p['receiver_antenna_m'])


def link(p,b,dem):
    if 'propagation' in p:
        return environment.evaluate(dict(p['source']), dict(b), p, dem)
    a=dict(p['source']);a['ground_m']=dem.sample(a['lat'],a['lon']);b=dict(b);b['ground_m']=dem.sample(b['lat'],b['lon'])
    profile=link_profile(a,b,dem,p['origin_lat'],p['origin_lon'],p['profile_step_m'])
    return path_model(a,b,profile,**p['settings'])


def missing_data(exc):
    # GSI's explicit unavailable-data cases only. Corrupt tiles / network errors fail the run.
    return bool(environment.unknown_reason(exc)) or str(exc).startswith(('No GSI elevation data at ','Offline cache missing '))


def cell_values(p,v):
    cell={k:v[k] for k in ('rssi_dbm','margin_db','los','fresnel60','reachable','diffraction_db','distance_m')}
    if 'propagation' in p:
        cell.update(environment.result_details(v))
    if 'directional_power' in p:
        loss=round(p['settings']['tx_dbm']-v['rssi_dbm'],3)
        cell.update(predicted_link_loss_db=loss,fspl_db=v['fspl_db'],predicted_excess_loss_db=round(loss-v['fspl_db'],3))
        for d,tx in p['directional_power'].items():
            rx=round(tx-loss,3) if tx is not None else None
            cell[d+'_rssi_dbm']=rx
            cell[d+'_margin_db']=round(rx-p['settings']['sensitivity_dbm'],3) if rx is not None else None
    return cell


def compute(raw,request,dem,source_kind='gsi_dem',progress=None, *, dataset_store=None):
    raw = check_field(raw)
    p=plan(raw,request,allow_large=environment.configured(raw) and environment.interactive_progress(progress))
    environment.preflight_plan(p, receiver=True)
    if source_kind not in environment.SOURCE_KINDS:raise ValueError('Invalid terrain source')
    with environment.resolved(raw, dem, dataset_store) as context:
        with environment.interactive_coverage(context, progress, p):
            return _compute_resolved(raw, request, p, context, source_kind, progress)


def _compute_resolved(raw, request, p, dem, source_kind, progress):
    source_kind = environment.actual_source(dem, source_kind)
    a=p['source']
    if 'propagation' not in p:
        a['ground_m']=dem.sample(a['lat'],a['lon'])  # preserve legacy validation
    metrics = dict(profile_evaluations=0, pairs=[])
    rows=[];known=unknown=reachable=stable=0;done=0
    for r in range(p['size']):
        cells=[]
        for c in range(p['size']):
            b=endpoint(p,r,c)
            if b is None:cells.append(None);continue
            if r==p['center_index'] and c==p['center_index']:
                cells.append({'unknown':'source_location'});unknown+=1
            else:
                try:
                    v=link(p,b,dem)
                except ValueError as e:
                    if not missing_data(e):raise
                    cells.append({'unknown':environment.unknown_reason(e) or 'dem_unavailable'});unknown+=1
                else:
                    cells.append(cell_values(p,v));known+=1
                    if 'propagation' in p:
                        environment.account(metrics, v, a['id'], b['id'], p.get('radio_profile', {}).get('id'),
                                            interactive=getattr(dem, 'interactive_budget', False))
                    reachable+=v['reachable'];stable+=v['margin_db']>=p['stable_margin_db']
            done+=1
            if progress and (hasattr(progress,'phase') or done%250==0 or done==p['cell_count']):progress(done,p['cell_count'])
            environment.coverage_step(dem, progress, p, b)
        rows.append(cells)
    result=dict(schema='afp-coverage-v1',source_kind=source_kind,plan=p,cells=rows,
                summary=dict(known=known,unknown=unknown,reachable=reachable,stable=stable),
                tiles=dict(getattr(dem,'provenance',{})),attribution='国土地理院 標高タイルを加工' if source_kind=='gsi_dem' else 'SYNTHETIC TEST DATA / NOT GSI')
    if 'directional_power' in p:
        result['directional_summary']={}
        for d in ('up','down'):
            m=[c[d+'_margin_db'] for row in rows for c in row if c and not c.get('unknown') and c.get(d+'_margin_db') is not None]
            result['directional_summary'][d]={'known':len(m),'reachable':sum(v>=0 for v in m),'stable':sum(v>=p['stable_margin_db'] for v in m)}
    result['diagnostics'] = summarize(rows)
    return environment.decorate(result, raw, request, dem, metrics)


def compare_diffraction_engines(p, b, dem, selected):
    """Compare the exact frozen link, not the current draft or nearby grid cell.

    Run only when explicitly requested for an inspected point. The second result
    is not inserted into the frozen map, and failures are shown as unavailable.
    """
    if 'propagation' not in p:
        return []
    from .diffraction_engines import SINGLE, DELTA, ENGINES
    active = p['propagation'].get('diffraction_engine', SINGLE)
    output = []
    for engine in ENGINES:
        try:
            if engine == active:
                v = selected
            else:
                candidate = copy.deepcopy(p)
                if engine == SINGLE:
                    candidate['propagation'].pop('diffraction_engine', None)
                else:
                    candidate['propagation']['diffraction_engine'] = DELTA
                v = link(candidate, b, dem)
            loss = v['loss_breakdown']
            output.append(dict(engine=engine, selected=engine==active, state='ok',
                base_diffraction_db=loss['base_diffraction_db'],
                hard_increment_db=loss.get('hard_increment_db',0.),
                total_loss_db=loss['total_loss_db'], rssi_dbm=v['rssi_dbm'], margin_db=v['margin_db'],
                evidence=v.get('diffraction_evidence')))
        except (ValueError, OSError, RuntimeError) as exc:
            if engine == active: raise
            output.append(dict(engine=engine, selected=False, state='unavailable', reason=str(exc)))
    return output


def inspect_cell(result,row,col,dem,*,compare_engines=False):
    require_report(result, 'afp-coverage')
    environment.validate_report_model(result)
    p=result['plan'];b=endpoint(p,row,col)
    if b is None:raise ValueError('Outside coverage radius')
    cell=result['cells'][row][col]
    if 'unknown' in cell:raise ValueError('No predicted link for this cell: '+cell['unknown'])
    v=link(p,b,dem)
    # Do not present a new profile as belonging to a frozen coverage map if inputs changed.
    if cell_values(p,v)!=cell:raise ValueError('Link differs from saved coverage; recalculate map')
    if 'environment_snapshot' in result:
        environment.validate_provenance(result['environment_snapshot'], dem.snapshot())
        environment.validate_implementation(result['propagation_snapshot'], p)
    if result['source_kind']=='gsi_dem':
        tiles=getattr(dem,'provenance',{})
        if not tiles or any(result['tiles'].get(k)!=value for k,value in tiles.items()):
            raise ValueError('DEM cache differs from saved coverage; recalculate map')
    if compare_engines and 'propagation' in p:
        v['diffraction_comparison'] = compare_diffraction_engines(p,b,dem,v)
    return dict(link=v,receiver=b,source=p['source'],source_kind=result['source_kind'])
