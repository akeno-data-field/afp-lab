"""Stepwise infrastructure design on a frozen superset of candidate sites.
Pure stages, with explicit human selections and no implicit deployment.
"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path

from .network_plan import evaluate_routes, FORWARD
from .network_flow import fingerprint, assignment
from .network_capacity import default_model, validate_model, evaluate as capacity_eval
from .network_optimize import (grid_indices, selection_at, validate_settings,
    default_settings, evaluate as optimize, dominates, MAX_SEARCH_WORK)

SCHEMA = 'afp-network-design-stage-v1'
MAX_OPTIONAL = 8
MAX_LAYOUTS = 16
MAX_ROUTE_GRID = 12
MAX_TIME_ASSIGNMENTS = 24
LOAD_KEYS = ('max_radio_occupancy_pct','max_tx_spacing_load_pct','max_channel_airtime_load_pct')


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=True,allow_nan=False,
                                    separators=(',',':')).encode()).hexdigest()


def optional_sites(report):
    return [n['id'] for n in report['plan']['nodes'] if n['role'] in FORWARD and n['demand'] is None]


def stage(report, name, inputs, rows, summary, parent=None, **extra):
    return dict(schema=SCHEMA,stage=name,plan_sha256=fingerprint(report),
                parent_sha256=digest(parent) if parent is not None else None,
                inputs=copy.deepcopy(inputs),rows=rows,summary=summary,**extra)


def check_stage(report, artifact, name, parent=None):
    if (not isinstance(artifact,dict) or artifact.get('schema')!=SCHEMA or artifact.get('stage')!=name
            or artifact.get('plan_sha256')!=fingerprint(report)
            or artifact.get('parent_sha256')!=(digest(parent) if parent is not None else None)):
        raise ValueError('Stage does not match frozen plan or parent; return to previous step')


def choose(rows, ids, limit, allowed):
    if not isinstance(ids,list) or not 1<=len(ids)<=limit or any(type(x) is not str for x in ids) or len(set(ids))!=len(ids):
        raise ValueError(f'Select 1..{limit} distinct candidates')
    index={r['id']:r for r in rows}
    if any(i not in index or index[i]['state'] not in allowed for i in ids):
        raise ValueError('Selection contains unknown or ineligible candidate')
    return [index[i] for i in ids]


def subset_report(report, installed):
    """Rebuild routes on a subset of the frozen link graph, never fetch DEM.
    Keep superset DEM provenance for section restoration; no new prediction.
    """
    nodes=report['plan']['nodes']; all_ids={n['id'] for n in nodes}
    active=set(installed)
    if not active<=all_ids or not all_ids-set(optional_sites(report))<=active:
        raise ValueError('Cannot remove a required demand, collector, or non-candidate node')
    plan=copy.deepcopy(report['plan']); plan['nodes']=[n for n in plan['nodes'] if n['id'] in active]
    plan['pairs']=[p for p in plan['pairs'] if {p['a'],p['b']}<=active]
    by={n['id']:n for n in plan['nodes']}; step=plan['profile_step_m']
    plan['profile_sample_count']=sum((max(2,math.ceil(math.hypot(by[p['a']]['x']-by[p['b']]['x'],by[p['a']]['y']-by[p['b']]['y'])/step))+1)*len(p['profiles']) for p in plan['pairs'])
    links=[copy.deepcopy(l) for l in report['links'] if {l['a'],l['b']}<=active]
    demands=evaluate_routes(plan,links)
    states=('predicted_feasible','unknown','below_margin','no_compatible_route')
    result = dict(report,plan=plan,links=links,demands=demands,
                summary=dict(demand_count=len(demands),link_count=len(links),
                             **{s:sum(d['state']==s for d in demands) for s in states}),
                interpretation=dict(report['interpretation'],subset='Reused frozen superset links and DEM provenance; routes recomputed on installed nodes.'))
    if 'execution_metrics' in report:
        metrics = copy.deepcopy(report['execution_metrics'])
        metrics['pairs'] = [p for p in metrics.get('pairs', []) if {p['a'],p['b']} <= active]
        metrics['profile_evaluations'] = sum(p['sample_count'] for p in metrics['pairs'])
        unique = {}
        for pair in metrics['pairs']:
            unique.setdefault((pair['a'], pair['b']), pair['sample_count'])
        metrics['geometry_samples'] = sum(unique.values())
        result['execution_metrics'] = metrics
        snapshot = copy.deepcopy(report['request_snapshot'])
        field = snapshot['field_document']['data']
        field['network']['nodes'] = [n for n in field['network']['nodes'] if n['id'] in active]
        result['request_snapshot'] = snapshot
    return result


def connectivity(report, optional, max_sites):
    permitted=set(optional_sites(report))
    if (not isinstance(optional,list) or len(optional)>MAX_OPTIONAL or any(type(x) is not int for x in optional)
            or len(set(optional))!=len(optional) or not set(optional)<=permitted):
        raise ValueError('Select up to 8 distinct non-demand observation/relay nodes as optional sites')
    if type(max_sites) is not int or not 0<=max_sites<=len(optional):
        raise ValueError('Maximum optional sites must be between zero and candidate count')
    optional=sorted(optional); required=sorted({n['id'] for n in report['plan']['nodes']}-set(optional))
    rows=[]; rejected=0
    for mask in range(1<<len(optional)):
        chosen=[n for i,n in enumerate(optional) if mask & (1<<i)]
        row=dict(id=f'I{mask:03d}',optional_installed=chosen,installed=sorted(required+chosen),site_count=len(chosen))
        if len(chosen)>max_sites:
            row.update(state='site_limit',reasons=['max_optional_sites'],demands=[]);rejected+=1
        else:
            r=subset_report(report,row['installed'])
            reasons=[dict(source_id=d['source_id'],state=d['state']) for d in r['demands'] if not d['alternatives']]
            row.update(state=('connected' if not reasons else 'unknown' if any(x['state']=='unknown' for x in reasons) else 'disconnected'),
                       reasons=reasons,demands=[dict(source_id=d['source_id'],state=d['state'],route_count=len(d['alternatives']),
                                                     **({'diagnostic_path':d['diagnostic_path']} if d['diagnostic_path'] is not None else {}))
                                                for d in r['demands']],
                       route_combinations=str(math.prod(len(d['alternatives']) for d in r['demands'])))
        rows.append(row)
    counts={s:sum(r['state']==s for r in rows) for s in ('connected','unknown','disconnected','site_limit')}
    return stage(report,'connectivity',dict(optional=optional,max_sites=max_sites),rows,
                 dict(total=len(rows),evaluated=len(rows)-rejected,**counts),required_sites=required,
                 interpretation='All subsets of explicitly optional sites; fixed profile bundles and demands. Connectivity is a prediction; unknown is not failure. No DEM access here.')


def route_options(report,model):
    return [(str(d['source_id']),[i for i,r in enumerate(d['alternatives'])
                if all(h['profile_id'] in model['profiles'] for h in r['links'])])
            for d in sorted(report['demands'],key=lambda d:d['source_id'])]


def peak(summary):
    return max((summary[k] for k in LOAD_KEYS if summary[k] is not None),default=0.)


def capacity(report,conn,selected,route_budget=MAX_ROUTE_GRID,model=None):
    check_stage(report,conn,'connectivity')
    layouts=choose(conn['rows'],selected,MAX_LAYOUTS,{'connected'})
    if type(route_budget) is not int or not 1<=route_budget<=MAX_ROUTE_GRID:
        raise ValueError('Route evaluation budget must be 1..12 per layout')
    model=validate_model(report,default_model(report) if model is None else model)
    rows=[]; coverage=[]
    for layout in layouts:
        r=subset_report(report,layout['installed']); opts=route_options(r,model)
        missing=[int(k) for k,a in opts if not a]; total=math.prod(len(a) for _,a in opts)
        record=dict(layout_id=layout['id'],modeled_route_combinations=str(total),
                    excluded_routes=sum(len(d['alternatives'])-len(a) for d,(_,a) in zip(sorted(r['demands'],key=lambda d:d['source_id']),opts)),
                    sources_without_modeled_route=missing,evaluated=0,complete=False)
        if missing:
            rows.append(dict(id=layout['id']+'-unknown',layout_id=layout['id'],state='unknown_model',reasons=missing));coverage.append(record);continue
        for ix in grid_indices(total,min(total,route_budget)):
            selections=selection_at(opts,ix); chosen=assignment(r,selections)
            separate=capacity_eval(r,chosen,dict(model,packing='separate_samples'))['summary']
            ideal=capacity_eval(r,chosen,dict(model,packing='ideal_full_payload'))['summary']
            a,b=peak(separate),peak(ideal)
            routes=[dict(source_id=d['source_id'],route=d['alternatives'][selections[str(d['source_id'])]]) for d in r['demands']]
            margin=min(x['route']['bottleneck_margin_db'] for x in routes)
            rows.append(dict(id=f"{layout['id']}-R{ix}",layout_id=layout['id'],route_index=str(ix),
                state='modeled',assignment=chosen,routes=routes,site_count=layout['site_count'],separate_peak_pct=a,ideal_peak_pct=b,
                min_margin_db=margin,planning_state=('ideal_above_limit' if b>model['planning_limit_pct'] else 'separate_above_limit' if a>model['planning_limit_pct'] else 'within_planning_limit')))
            record['evaluated']+=1
        record['complete']=record['evaluated']==total; coverage.append(record)
    return stage(report,'capacity',dict(selected=selected,route_budget=route_budget,model=model),rows,
                 dict(selected_layouts=len(layouts),modeled=sum(r['state']=='modeled' for r in rows),unknown_model=sum(r['state']=='unknown_model' for r in rows)),
                 conn,coverage=coverage,interpretation='Mean shared resource demand, separate and optimistic ideal packing. No automatic rejection by load; human selects route assignments for time evaluation. Unevaluated routes are not rejected.')


def vector(row):
    m=row['metrics']
    return (row['site_count'],round(m['max_delay_s'],9),round(m['airtime_s'],9),round(m['peak_reserved_pct'],9),-round(m['min_margin_db'],9))


def temporal(report,conn,cap,selected,settings=None):
    check_stage(report,conn,'connectivity');check_stage(report,cap,'capacity',conn)
    picks=choose(cap['rows'],selected,MAX_TIME_ASSIGNMENTS,{'modeled'})
    settings=validate_settings(default_settings() if settings is None else settings)
    policies=len(settings['aggregation_windows_s'])*len(settings['send_spreads_s'])
    if len(picks)*policies>settings['max_evaluations']:
        raise ValueError('Temporal evaluation budget must cover selected route/policy combinations; select fewer or increase budget')
    layouts={r['id']:r for r in conn['rows']}; groups={}
    for p in picks: groups.setdefault(p['layout_id'],[]).append(p)
    rows=[]; coverage=[]; remaining=MAX_SEARCH_WORK
    for ident,choices in groups.items():
        r=subset_report(report,layouts[ident]['installed'])
        indices=[int(x['route_index']) for x in choices]
        opt=optimize(r,cap['inputs']['model'],settings,route_indices=indices,work_limit=remaining)
        remaining-=opt['search']['search_work']
        coverage.append(dict(layout_id=ident,selected_route_assignments=len(indices),**opt['search']))
        lookup={x['route_index']:x for x in choices}
        for c in opt['candidates']:
            p=lookup[c['route_grid_index']]
            if c['assignment']!=p['assignment']: raise ValueError('Temporal assignment differs from capacity stage')
            rows.append(dict(c,id=f"{ident}-{c['id']}",layout_id=ident,capacity_id=p['id'],site_count=p['site_count'],installed=layouts[ident]['installed']))
    feasible=[r for r in rows if r['state']=='meets_model_conditions']; front=[]
    for r in feasible:
        v=vector(r)
        if any(dominates(w,v) for _,w in front): continue
        front=[(x,w) for x,w in front if not dominates(v,w)];front.append((r,v))
    labels={}
    for j,label in enumerate(('fewest_optional_sites','lowest_max_delay','lowest_airtime','lowest_peak_reservation','highest_min_margin')):
        if front:
            r,_=min(front,key=lambda rv:(rv[1][j],rv[1],rv[0]['id'])); labels.setdefault(r['id'],[]).append(label)
    if not front:
        for r in sorted(rows,key=lambda r:(r['metrics']['unassigned_samples'],r['metrics']['pending_samples'],len(r['violations']),r['id']))[:3]: labels[r['id']]=['diagnostic']
    return stage(report,'temporal',dict(selected=selected,settings=settings),rows,
                 dict(planned=len(picks)*policies,evaluated=len(rows),unevaluated=len(picks)*policies-len(rows),
                      meets_model_conditions=len(feasible),pareto_candidates=len(front),search_work=MAX_SEARCH_WORK-remaining),cap,
                 coverage=coverage,pareto_ids=[r['id'] for r,_ in front],representatives=[dict(id=k,labels=v) for k,v in labels.items()],
                 interpretation='Five objectives include optional site count (not monetary cost). Pareto only over evaluated feasible candidates. Ideal scheduler and hypotheses; no measured delivery or cost claim.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path,required=True);p.add_argument('--workflow',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
    try:
        def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
        report=load(a.report); w=load(a.workflow)
        if w.get('schema')!='afp-network-design-workflow-v1' or w.get('plan_sha256')!=fingerprint(report):raise ValueError('Workflow must match frozen plan')
        c=connectivity(report,**w['connectivity']);result=dict(schema=w['schema'],plan_sha256=fingerprint(report),connectivity=c)
        if w.get('capacity') is not None:
            b=capacity(report,c,**w['capacity']);result['capacity']=b
            if w.get('temporal') is not None:result['temporal']=temporal(report,c,b,**w['temporal'])
        elif w.get('temporal') is not None:raise ValueError('Capacity stage required')
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n')
        print({k:v['summary'] for k,v in result.items() if isinstance(v,dict)})
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,RuntimeError) as e:p.exit(1,f'Error: {e}\n')


if __name__=='__main__':main()
