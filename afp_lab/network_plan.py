"""Evaluate candidate networks from demand, sites and explicit radio profiles.
Terrain link budgets only: no packet delivery, airtime or automatic deployment.
"""
import argparse
import heapq
import json
import math
from collections import defaultdict
from pathlib import Path

from .coverage import missing_data
from .field_config import check_field, load_field
from .providers import create_dem, provider_ids
from .radio_profiles import validate_profile
from .terrain import link_profile, number, path_model, xy
from . import planning_environment as environment

SCHEMA = 'afp-network-plan-v1'
MODEL = 'fspl-dominant-knife-edge-v1'
ROLES = ('sensor', 'observation', 'relay', 'collector', 'mobile')
FORWARD = ('observation', 'relay')
MAX_PROFILES = 8
MAX_PROFILE_SAMPLES = 4_000_000


def prepare(raw, profiles):
    """Validate the whole scenario and bound work before accessing DEM."""
    raw = check_field(raw)
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= MAX_PROFILES:
        raise ValueError('Expected 1..8 radio profiles')
    normalized = [validate_profile(p) for p in profiles]
    conditions = environment.plan_conditions(raw, normalized)
    by_profile = {p['id']: p for p in normalized}
    if len(by_profile) != len(normalized):
        raise ValueError('Duplicate radio profile ID')
    net = raw.get('network')
    if not isinstance(net, dict) or set(net) != {'margin_db', 'nodes'}:
        raise ValueError('network requires margin_db and nodes')
    margin = number(net['margin_db'], 'margin_db', 0, 40)
    rows = net['nodes']
    if not isinstance(rows, list) or not 2 <= len(rows) <= 20:
        raise ValueError('Expected 2..20 network nodes')
    geo = raw['geography']
    lat0, lon0 = geo['origin_lat'], geo['origin_lon']
    step = number(geo.get('profile_step_m', 10), 'profile_step_m', 5, 100)
    field = {n['id']: n for n in raw['nodes']}
    nodes = {}
    for n in rows:
        if (not isinstance(n, dict) or not {'id','role','profiles'} <= n.keys()
                or n.keys() - {'id','role','profiles','demand'}):
            raise ValueError('Network node requires id, role, profiles; demand is optional')
        ident = n['id']
        if type(ident) is not int or ident not in field or ident in nodes:
            raise ValueError('Unknown or duplicate network node ID')
        role = n['role']
        if role not in ROLES:
            raise ValueError('Unknown network role')
        ids = n['profiles']
        if (not isinstance(ids, list) or not 1 <= len(ids) <= MAX_PROFILES
                or any(not isinstance(i, str) or i not in by_profile for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('Node profiles must be distinct known profile IDs')
        demand = None
        if 'demand' in n:
            d = n['demand']
            if (role == 'collector' or not isinstance(d, dict)
                    or set(d) != {'bytes_per_sample','interval_s'}
                    or type(d['bytes_per_sample']) is not int):
                raise ValueError('Demand requires integer bytes_per_sample and interval_s on non-collector')
            size = int(number(d['bytes_per_sample'], 'bytes_per_sample', 1, 1_000_000))
            interval = number(d['interval_s'], 'interval_s', .1, 31_536_000)
            demand = dict(bytes_per_sample=size, interval_s=interval,
                          offered_payload_bps=8*size/interval)
        elif role in ('sensor','mobile'):
            raise ValueError('Sensor/mobile requires explicit demand')
        f = field[ident]
        x,y = xy(f['lat'],f['lon'],lat0,lon0)
        x,y = round(x,3),round(y,3)
        if max(abs(x),abs(y)) > 15000:
            raise ValueError('Network node exceeds origin +/-15 km extent')
        nodes[ident] = dict(id=ident, label=str(f.get('label',f'N{ident}')), role=role,
                            profiles=sorted(ids), demand=demand, lat=f['lat'],lon=f['lon'],
                            x=x,y=y,antenna_m=number(f.get('antenna_m',2),'antenna_m',.1,100))
    if not any(n['role']=='collector' for n in nodes.values()):
        raise ValueError('At least one collector is required')
    if not any(n['demand'] is not None for n in nodes.values()):
        raise ValueError('At least one demand is required')
    pairs=[]; work=0
    ordered=sorted(nodes.values(),key=lambda n:n['id'])
    for i,a in enumerate(ordered):
        for b in ordered[i+1:]:
            d=math.hypot(a['x']-b['x'],a['y']-b['y'])
            if d<1:
                raise ValueError('Network node separation must be >= 1 m')
            common=sorted(set(a['profiles']) & set(b['profiles']))
            if common:
                work += (max(2,math.ceil(d/step))+1)*len(common)
                pairs.append(dict(a=a['id'],b=b['id'],profiles=common,distance_m=round(d,2)))
    if work>MAX_PROFILE_SAMPLES:
        raise ValueError('Network computation limit exceeded; use fewer sites/profiles or a coarser profile step')
    result = dict(model=MODEL,origin_lat=lat0,origin_lon=lon0,profile_step_m=step,
                  margin_db=margin,nodes=ordered,profiles=normalized,pairs=pairs,profile_sample_count=work)
    result.update(conditions)
    return result


def evaluate_links(plan, dem, metrics=None, progress=None):
    """Reuse each terrain section across profiles; retain missing evidence."""
    nodes={n['id']:dict(n) for n in plan['nodes']}
    profiles={p['id']:p for p in plan['profiles']}
    extended = 'propagation' in plan
    metrics = metrics if metrics is not None else dict(profile_evaluations=0, pairs=[])
    for n in nodes.values():
        if extended:
            continue
        try:
            n['ground_m']=dem.sample(n['lat'],n['lon'])
        except ValueError as exc:
            if not missing_data(exc): raise
            n['ground_m']=None
    links=[]
    for index,pair in enumerate(plan['pairs']):
        a,b=nodes[pair['a']],nodes[pair['b']]
        section=None
        if not extended and a['ground_m'] is not None and b['ground_m'] is not None:
            try:
                section=link_profile(a,b,dem,plan['origin_lat'],plan['origin_lon'],plan['profile_step_m'])
            except ValueError as exc:
                if not missing_data(exc): raise
        for ident in pair['profiles']:
            p=profiles[ident]
            link=dict(a=a['id'],b=b['id'],profile_id=ident,technology=p['technology'],
                      distance_m=pair['distance_m'])
            if extended:
                try:
                    v = environment.evaluate(a, b, plan, dem, p)
                except ValueError as exc:
                    reason = environment.unknown_reason(exc)
                    if not reason:
                        raise
                    link.update(state='unknown', reason=reason, margin_db=None, rssi_dbm=None)
                else:
                    link.update({k:v[k] for k in ('rssi_dbm','margin_db','los','fresnel60','diffraction_db')})
                    link.update(environment.result_details(v))
                    link['state']='eligible' if v['margin_db']>=plan['margin_db'] else 'below_margin'
                    environment.account(metrics, v, a['id'], b['id'], ident)
            elif section is None:
                link.update(state='unknown',reason='dem_unavailable',margin_db=None,rssi_dbm=None)
            else:
                v=path_model(a,b,section,**p['settings'])
                link.update({k:v[k] for k in ('rssi_dbm','margin_db','los','fresnel60','diffraction_db')})
                link['state']='eligible' if v['margin_db']>=plan['margin_db'] else 'below_margin'
            links.append(link)
        if progress:progress(index+1,len(plan['pairs']))
    return links


def evaluate_routes(plan, links):
    """One representative eligible route per first-hop/profile; not a global optimum."""
    nodes={n['id']:n for n in plan['nodes']}
    adjacency=defaultdict(list)
    index={}
    for link in links:
        a,b,p=link['a'],link['b'],link['profile_id']
        adjacency[a].append((b,p,link)); adjacency[b].append((a,p,link))
        index[a,b,p]=index[b,a,p]=link
    def expandable(ident):
        return nodes[ident]['role'] in FORWARD
    def collector(ident):
        return nodes[ident]['role']=='collector'
    def valid_target(ident):
        return expandable(ident) or collector(ident)
    def quality(link):
        return link['margin_db'] if link['margin_db'] is not None else -1e9
    def path_record(path, radio):
        segments=[]
        for a,b,p in zip(path,path[1:],radio):
            e=index[a,b,p]
            segments.append(dict(src=a,dst=b,profile_id=p,technology=e['technology'],
                                 state=e['state'],margin_db=e['margin_db']))
        margins=[s['margin_db'] for s in segments]
        return dict(nodes=list(path),collector_id=path[-1],hops=len(radio),links=segments,
                    bottleneck_margin_db=min(margins) if all(m is not None for m in margins) else None)
    def continuation(path, radio, q, allowed):
        # Lexicographic: fewest hops, then largest bottleneck; ties by node/profile IDs.
        heap=[(len(radio),-q,path,radio)]
        settled=set()
        while heap:
            hops,negq,pth,rad=heapq.heappop(heap)
            at=pth[-1]
            if at in settled: continue
            settled.add(at)
            if collector(at): return path_record(pth,rad)
            if not expandable(at): continue
            for other,p,e in adjacency[at]:
                if other in pth or not valid_target(other) or e['state'] not in allowed:
                    continue
                heapq.heappush(heap,(hops+1,-min(-negq,quality(e)),pth+(other,),rad+(p,)))
        return None
    def options(src, allowed):
        alternatives=[]
        for other,p,e in adjacency[src]:
            if not valid_target(other) or e['state'] not in allowed: continue
            route=continuation((src,other),(p,),quality(e),allowed)
            if route is not None: alternatives.append(route)
        return sorted(alternatives,key=lambda r:(r['hops'],
             -(r['bottleneck_margin_db'] if r['bottleneck_margin_db'] is not None else -1e9),
             r['nodes'],[s['profile_id'] for s in r['links']]))
    result=[]
    for src,n in sorted(nodes.items()):
        if n['demand'] is None: continue
        routes=options(src,{'eligible'})
        diagnosis=None
        if routes:
            state='predicted_feasible'
        else:
            possible=options(src,{'eligible','unknown'})
            if possible:
                state='unknown'; diagnosis=possible[0]
            else:
                compatible=options(src,{'eligible','unknown','below_margin'})
                if compatible:
                    state='below_margin'; diagnosis=compatible[0]
                else:
                    state='no_compatible_route'
        result.append(dict(source_id=src,demand=n['demand'],state=state,
                           alternatives=routes,diagnostic_path=diagnosis))
    return result


def evaluate(raw, profiles, dem, source_kind='gsi_dem', *, dataset_store=None, progress=None):
    raw = check_field(raw)
    if source_kind not in environment.SOURCE_KINDS:
        raise ValueError('Invalid terrain source')
    plan=prepare(raw,profiles)
    environment.preflight_plan(plan)
    with environment.resolved(raw, dem, dataset_store) as context:
        return _evaluate_resolved(raw, profiles, plan, context, source_kind, progress)


def _evaluate_resolved(raw, profiles, plan, dem, source_kind, progress=None):
    source_kind = environment.actual_source(dem, source_kind)
    metrics = dict(profile_evaluations=0, pairs=[])
    links=evaluate_links(plan,dem,metrics,progress)
    if progress:progress.phase('routes')
    demands=evaluate_routes(plan,links)
    states=('predicted_feasible','unknown','below_margin','no_compatible_route')
    result = dict(schema=SCHEMA,source_kind=source_kind,plan=plan,links=links,demands=demands,
                tiles=dict(getattr(dem,'provenance',{})),
                summary=dict(demand_count=len(demands),link_count=len(links),
                             **{s:sum(d['state']==s for d in demands) for s in states}),
                interpretation={
                    'link':'Symmetric hypothetical link budget; shared profile ID is a compatibility assumption, not proven interoperability.',
                    'route':'One representative route per eligible first-hop/profile, sorted by hops then bottleneck margin. No global optimum or route assignment.',
                    'demand':'Nominal application payload bits per second only; no overhead, aggregation, airtime, concurrency, capacity, or energy evaluation.',
                    'unknown':'Missing or ambiguous environment data is unknown, not a failed link. Eligible does not imply a measured delivery probability.',
                    'roles':'Observation and relay may forward between their declared profiles; bridging firmware and hardware availability are assumed, not verified. Mobile is a fixed-position snapshot.'})
    return environment.decorate(result, raw, dict(profiles=profiles), dem, metrics)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--profiles',type=Path,help='Profile array; defaults to network_profiles in Field JSON')
    parser.add_argument('--cache',type=Path,default=Path('dem-cache'))
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--environment-store',type=Path,default=environment.DEFAULT_STORE)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--html',type=Path,help='Optional self-contained local visual report')
    args=parser.parse_args(argv)
    try:
        raw=load_field(args.config)
        profiles=(json.loads(args.profiles.read_text(encoding='utf-8-sig'))
                  if args.profiles else raw.get('network_profiles'))
        prepare(raw,profiles)
        if args.out.exists() or (args.html and (args.html.exists() or args.html.resolve()==args.out.resolve())):
            raise ValueError('Output already exists or output paths coincide; choose new files')
        dem = (environment.get_environment(raw,args.cache,args.offline,store=args.environment_store)
               if environment.configured(raw) else create_dem(provider_ids(raw)[1],args.cache,args.offline))
        try:
            report=evaluate(raw,profiles,dem,dataset_store=args.environment_store)
        finally:
            environment.close(dem)
        args.out.parent.mkdir(parents=True,exist_ok=True)
        with args.out.open('x',encoding='utf-8') as f:
            json.dump(report,f,ensure_ascii=False,allow_nan=False,indent=2); f.write('\n')
        print('Demand | payload bps | status | route candidates')
        for d in report['demands']:
            print(f"N{d['source_id']} | {d['demand']['offered_payload_bps']:.3f} | {d['state']} | {len(d['alternatives'])}")
            for route in d['alternatives']:
                path=''.join(f"N{s['src']} --{s['technology']}--> " for s in route['links'])+f"N{route['collector_id']}"
                print(f"  {path} (min margin {route['bottleneck_margin_db']:.1f} dB)")
        print(args.out)
        if args.html:
            from .network_report import render
            args.html.parent.mkdir(parents=True,exist_ok=True)
            with args.html.open('x',encoding='utf-8') as f: f.write(render(report))
            print(args.html)
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
        parser.exit(1,f'Error: {exc}\n')


if __name__=='__main__':
    main()
