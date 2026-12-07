"""Explore bounded route and operating-policy choices on a frozen network plan.
No DEM, new equipment, stochastic delivery, or weighted single optimum.
"""
import argparse
import json
import math
from pathlib import Path

from .network_flow import assignment, fingerprint
from .network_capacity import default_model, validate_model, evaluate as evaluate_capacity
from .network_temporal import (default_settings as temporal_defaults, evaluate as simulate,
                               micros, MAX_SAMPLES, MAX_FRAMES)
from .terrain import number

SCHEMA = 'afp-network-optimization-v1'
SETTINGS = 'afp-network-optimization-settings-v1'
MAX_EVALUATIONS = 1200
# Bound the total number of generated samples and upper-bound separate frames.
MAX_SEARCH_WORK = 300_000
OBJECTIVES = ('max_delay_s', 'airtime_s', 'peak_reserved_pct', 'negative_margin_db')


def default_settings():
    return dict(schema=SETTINGS, duration_s=600, aggregation_windows_s=[0,10,60],
                send_spreads_s=[0,10], max_delay_s=None, max_backlog_bytes=None,
                max_reserved_pct=None, max_evaluations=720)


def validate_settings(settings):
    if (not isinstance(settings,dict) or set(settings)!=set(default_settings())
            or settings['schema']!=SETTINGS):
        raise ValueError('Invalid optimization settings')
    def options(key):
        a=settings[key]
        if not isinstance(a,list) or not 1<=len(a)<=4:
            raise ValueError(f'{key}: expected 1..4 values')
        vals=[micros(number(x,key,0,3600))/1_000_000 for x in a]
        if len(set(vals))!=len(vals): raise ValueError(f'{key}: duplicate values')
        return sorted(vals)
    windows=options('aggregation_windows_s'); spreads=options('send_spreads_s')
    n=settings['max_evaluations']
    if type(n) is not int or not len(windows)*len(spreads)<=n<=MAX_EVALUATIONS:
        raise ValueError('max_evaluations must cover at least one policy grid and be <= 1200')
    def optional(k,lo,hi):
        return None if settings[k] is None else number(settings[k],k,lo,hi)
    return dict(schema=SETTINGS,duration_s=micros(number(settings['duration_s'],'duration_s',1,86400))/1_000_000,
                aggregation_windows_s=windows,send_spreads_s=spreads,
                max_delay_s=optional('max_delay_s',0,86400),
                max_backlog_bytes=optional('max_backlog_bytes',0,10_000_000_000),
                max_reserved_pct=optional('max_reserved_pct',0,100),max_evaluations=n)


def grid_indices(total, count):
    """Deterministic evenly spaced mixed-radix indices, including both ends."""
    if count==1: return [0]
    return [i*(total-1)//(count-1) for i in range(count)]


def selection_at(options, index):
    values={}
    for key, choices in reversed(options):
        index, i=divmod(index,len(choices)); values[key]=choices[i]
    return {key:values[key] for key,_ in options}


def objective_vector(row):
    m=row['metrics']
    return tuple(round(m[k],9) for k in OBJECTIVES[:-1])+(-round(m['min_margin_db'],9),)


def dominates(a,b):
    return all(x<=y for x,y in zip(a,b)) and any(x<y for x,y in zip(a,b))


def pareto_front(rows):
    """Equal metric vectors are not domination; keep all tied candidates."""
    front=[]
    for row in rows:
        v=objective_vector(row)
        if any(dominates(w,v) for _,w in front): continue
        front=[(r,w) for r,w in front if not dominates(v,w)]
        front.append((row,v))
    return [r for r,_ in front]


def representatives(front, rows):
    selected={}
    if front:
        for j,label in enumerate(('lowest_max_delay','lowest_airtime','lowest_peak_reservation','highest_min_margin')):
            r=min(front,key=lambda r:(objective_vector(r)[j],objective_vector(r),r['id']))
            selected.setdefault(r['id'],[]).append(label)
    else:
        # Diagnostic, not a feasible or recommended result. Same offered samples
        # for all candidates; do not rank censored delay ahead of delivery.
        def key(r):
            m=r['metrics']
            return (m['unassigned_samples'],m['pending_samples'],len(r['violations']),
                    m['max_delay_s'] if m['max_delay_s'] is not None else math.inf,
                    m['airtime_s'],r['id'])
        for r in sorted(rows,key=key)[:3]: selected[r['id']]=['diagnostic']
    return [dict(candidate_id=k,labels=v) for k,v in selected.items()]


def evaluate(report,model=None,settings=None,*,route_indices=None,work_limit=None):
    if work_limit is None: work_limit=MAX_SEARCH_WORK
    if type(work_limit) is not int or not 0<=work_limit<=MAX_SEARCH_WORK:
        raise ValueError('Invalid search work limit')
    digest=fingerprint(report)
    model=validate_model(report,default_model(report) if model is None else model)
    settings=validate_settings(default_settings() if settings is None else settings)
    models=model['profiles']; horizon=micros(settings['duration_s'])
    demands=sorted(report['demands'],key=lambda d:d['source_id'])
    if not demands: raise ValueError('No data demands to optimize')
    options=[]; bounds={}; count_by_source={}; unavailable=[]; excluded=0
    for d in demands:
        src=str(d['source_id']); sample=d['demand']; size=sample['bytes_per_sample']
        if type(size) is not int or not 1<=size<=1_000_000: raise ValueError('Invalid sample bytes')
        interval=micros(number(sample['interval_s'],'interval_s',.1,31_536_000))
        count=(horizon-1)//interval+1; count_by_source[src]=count
        valid=[]
        for i,r in enumerate(d['alternatives']):
            if any(h['profile_id'] not in models for h in r['links']):
                excluded+=1; continue
            valid.append(i)
            bounds[(src,i)]=count*sum((size+models[h['profile_id']]['payload_limit_bytes']-1)//models[h['profile_id']]['payload_limit_bytes'] for h in r['links'])
        if not valid:
            unavailable.append(dict(source_id=d['source_id'],reason='capacity_model_missing' if d['alternatives'] else d['state']))
        options.append((src,valid or [None]))
    offered=sum(count_by_source.values())
    if offered>MAX_SAMPLES: raise ValueError('Temporal sample budget exceeded; shorten optimization duration')
    policies=[dict(temporal_defaults(),duration_s=settings['duration_s'],phase_policy='synchronous' if spread==0 else 'staggered_send',
                   send_spread_s=spread,aggregation_window_s=window) for window in settings['aggregation_windows_s'] for spread in settings['send_spreads_s']]
    total=math.prod(len(a) for _,a in options); planned=total*len(policies)
    selected=min(total,settings['max_evaluations']//len(policies))
    if route_indices is None:
        indices=grid_indices(total,selected)
    else:
        if (not isinstance(route_indices,list) or not 1<=len(route_indices)<=selected
                or any(type(i) is not int or not 0<=i<total for i in route_indices)
                or len(set(route_indices))!=len(route_indices)):
            raise ValueError('Invalid explicit route grid selection')
        indices=route_indices;selected=len(indices)
    rows=[]; skipped_frame=skipped_work=work=0; completed_assignments=0
    for ix in indices:
        picks=selection_at(options,ix)
        frame_bound=sum(bounds.get((key,i),0) for key,i in picks.items())
        if frame_bound>MAX_FRAMES:
            skipped_frame+=1; continue
        cost=(offered+frame_bound)*len(policies)
        if work+cost>work_limit:
            skipped_work+=1; continue
        work+=cost; completed_assignments+=1
        chosen=assignment(report,picks)
        # Mean separate-frame load is diagnostic, never an exclusion of a
        # temporally feasible aggregated schedule.
        cap=evaluate_capacity(report,chosen,dict(model,packing='separate_samples'))['summary']
        peak_mean=max((cap[k] or 0 for k in ('max_radio_occupancy_pct','max_tx_spacing_load_pct','max_channel_airtime_load_pct')),default=0)
        routes=[d['alternatives'][picks[str(d['source_id'])]] for d in demands if picks[str(d['source_id'])] is not None]
        margin=min((r['bottleneck_margin_db'] for r in routes),default=None)
        for policy in policies:
            result=simulate(report,chosen,model,policy); s=result['summary']
            peak=max((r['reserved_pct'] for r in result['radios']+result['channels']),default=0)
            metrics=dict(generated_samples=s['generated_samples'],delivered_samples=s['delivered_samples'],
                pending_samples=s['pending_samples'],unassigned_samples=s['unassigned_samples'],
                generated_bytes=s['generated_bytes'],delivered_bytes=s['delivered_bytes'],
                mean_delay_s=s['delay']['mean_s'],max_delay_s=s['delay']['max_s'],
                max_backlog_bytes=s['max_node_backlog_bytes'],data_frames=s['data_frames_started'],
                ack_frames=s['ack_frames_started'],airtime_s=math.fsum(c['airtime_seconds'] for c in result['channels']),
                peak_reserved_pct=peak,min_margin_db=margin,mean_separate_peak_load_pct=peak_mean,
                active_intermediate_nodes=sorted({n for r in routes for n in r['nodes'][1:-1]}))
            violations=[]
            if s['unassigned_samples']: violations.append('unassigned')
            if s['pending_samples']: violations.append('pending_at_horizon')
            if settings['max_delay_s'] is not None and (metrics['max_delay_s'] is None or metrics['max_delay_s']>settings['max_delay_s']): violations.append('max_delay')
            if settings['max_backlog_bytes'] is not None and metrics['max_backlog_bytes']>settings['max_backlog_bytes']: violations.append('max_backlog')
            if settings['max_reserved_pct'] is not None and peak>settings['max_reserved_pct']: violations.append('max_reserved')
            rows.append(dict(id=f'C{len(rows)+1:04d}',route_grid_index=str(ix),assignment=chosen,
                             temporal_settings=result['settings'],metrics=metrics,violations=violations,
                             state='meets_model_conditions' if not violations else 'diagnostic'))
    feasible=[r for r in rows if r['state']=='meets_model_conditions'];front=pareto_front(feasible)
    return dict(schema=SCHEMA,source_kind=report['source_kind'],plan_sha256=digest,capacity_model=model,
                settings=settings,search=dict(method='deterministic_stratified_route_grid' if route_indices is None else 'explicit_route_grid_indices',route_combinations=str(total),
                    policies=len(policies),candidate_combinations=str(planned),selected_route_combinations=selected,
                    evaluated_route_combinations=completed_assignments,evaluated_candidates=len(rows),
                    skipped_frame_budget_assignments=skipped_frame,skipped_search_work_assignments=skipped_work,
                    search_work=work,search_work_limit=work_limit,complete_modeled_grid=len(rows)==planned,
                    excluded_routes_missing_capacity_model=excluded,sources_without_modeled_route=unavailable),
                summary=dict(generated_samples_per_candidate=offered,meets_model_conditions=len(feasible),
                             pareto_candidates=len(front)),objectives=['min_max_delay_s','min_total_airtime_s','min_peak_reserved_pct','max_min_margin_db'],
                representatives=representatives(front,rows),pareto_ids=[r['id'] for r in front],candidates=rows,
                interpretation='Fixed equipment and frozen representative route candidates only. All observations remain synchronous; vary local send-request offsets and relay aggregation window. Same offered samples in every candidate. Full modeled delivery by finite horizon plus optional delay, logical backlog and reservation limits. Ideal centralized scheduler, no collision/loss/retry prediction, no cost/energy/reliability inference. Mean separate-frame load is diagnostic. Pareto frontier only over evaluated candidates meeting model conditions; objective values compared at 9 decimal places, ties retained. Grid completeness excludes routes without capacity models and does not imply all physical paths or global optimum. Budget-limited searches may miss better/feasible alternatives. No automatic adoption. Save the matching frozen plan to replay.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',type=Path,required=True);p.add_argument('--model',type=Path);p.add_argument('--settings',type=Path)
    p.add_argument('--replay',type=Path,help='Saved optimization result (uses frozen model and settings)')
    p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    def load(path): return json.loads(path.read_text(encoding='utf-8-sig'))
    try:
        report=load(a.report);old=load(a.replay) if a.replay else None
        if old is not None and (old.get('schema')!=SCHEMA or old.get('plan_sha256')!=fingerprint(report)):
            raise ValueError('Replay must match the frozen network plan')
        result=evaluate(report,load(a.model) if a.model else old['capacity_model'] if old else None,
                        load(a.settings) if a.settings else old['settings'] if old else None)
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n')
        print(result['search']);print(result['summary']);print(a.out)
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,RuntimeError) as e: p.exit(1,f'Error: {e}\n')


if __name__=='__main__': main()
