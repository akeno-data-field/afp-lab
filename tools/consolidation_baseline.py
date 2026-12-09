"""Replay a frozen AFP coverage model-comparison and capture a performance baseline.
Run from the repository root; no Planner server is required. Does not change datasets.
"""
from __future__ import annotations
import argparse
import copy
import cProfile
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import pstats
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'afp-model-comparison-v1'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def sha(path):
    with Path(path).open('rb') as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
        return h.hexdigest()


def request_from_report(report):
    if report.get('schema') != SCHEMA or report.get('target') != 'coverage':
        raise ValueError('Expected an AFP model-comparison-v1 coverage report')
    snapshot = report['request_snapshot']
    required = ('field_document', 'profiles', 'coverage', 'models')
    if any(k not in snapshot for k in required) or not isinstance(snapshot['coverage'], dict):
        raise ValueError('Report lacks the frozen comparison inputs')
    return copy.deepcopy({'target': 'coverage', 'config': snapshot['field_document'],
                          'profiles': snapshot['profiles'], 'coverage': snapshot['coverage'],
                          'models': snapshot['models']})


def ground_from_request(req):
    config = req['config']
    if config.get('format') == 'afp-field':
        config = config['data']
    return config.get('environment', {}).get('ground', {'kind': 'gsi_dem'})


def report_ground(report):
    return ground_from_request(request_from_report(report))


def find_reports(root):
    candidates = []
    for path in Path(root).rglob('comparison.json'):
        if path.parent.parent.name != 'model-comparison':
            continue
        try:
            report = load(path)
            req = request_from_report(report)
            ground = ground_from_request(req)
            candidates.append((path.stat().st_mtime, path, ground.get('dataset_id', 'gsi_dem'),
                               ground.get('revision_sha256'), req['coverage'],
                               [r['model_id'] for r in report['results'] if r['state']=='complete']))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(candidates, key=lambda x: x[0], reverse=True)


def result_projection(report):
    """Compare only frozen inputs, model availability, and numerical cell results.
    Ignore producer/version, run IDs, timestamps, execution counters and file paths.
    Preserve all cell diagnostic flags and unknown reasons.
    """
    items = {}
    for model in report['results']:
        key = model['model_id']
        if key in items:
            raise ValueError('Duplicate model in report')
        value = {'state': model['state']}
        if model['state'] == 'complete':
            profiles = {}
            for result in model['report']['results']:
                plan = result['plan']
                pid = plan['radio_profile']['id']
                if pid in profiles:
                    raise ValueError('Duplicate radio profile in report')
                profiles[pid] = {k: result[k] for k in ('cells', 'summary', 'diagnostics') if k in result}
                profiles[pid]['plan'] = {k: plan[k] for k in (
                    'source','radius_m','spacing_m','receiver_antenna_m','stable_margin_db',
                    'profile_step_m','origin_lat','origin_lon','radio_profile','model','propagation','environment') if k in plan}
            value['profiles'] = profiles
        else:
            value['reason'] = model.get('reason')
        items[key] = value
    request = request_from_report(report)
    if request['config'].get('format') == 'afp-field':
        request['config'].pop('created_by', None)
    return {'request': request, 'models': items}


def differences(a, b, path='$', limit=20):
    out = []
    def walk(x, y, p):
        if len(out) >= limit or x == y:
            return
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x)|set(y)):
                if k not in x or k not in y:
                    out.append({'path': p+'.'+str(k), 'change': 'missing key', 'before_present': k in x, 'after_present': k in y})
                else:
                    walk(x[k], y[k], p+'.'+str(k))
                if len(out)>=limit: break
        elif isinstance(x, list) and isinstance(y, list):
            if len(x)!=len(y):
                out.append({'path': p, 'change': 'length', 'before': len(x), 'after': len(y)})
            for i,(xx,yy) in enumerate(zip(x,y)):
                walk(xx, yy, f'{p}[{i}]')
                if len(out)>=limit: break
        else:
            # A compact report must not duplicate private full inputs or rasters.
            def brief(v):
                return v if v is None or isinstance(v,(int,float,bool)) else str(v)[:240]
            out.append({'path':p,'before':brief(x),'after':brief(y)})
    walk(a,b,path)
    return out[:limit]


def git_info(root):
    def cmd(*args):
        return subprocess.run(['git','-C',str(root),*args], check=True, capture_output=True).stdout
    try:
        return {'commit': cmd('rev-parse','HEAD').decode().strip(),
                'branch': cmd('rev-parse','--abbrev-ref','HEAD').decode().strip(),
                'status': cmd('status','--porcelain','--untracked-files=normal').decode('utf-8', 'replace').splitlines(),
                'tracked_diff_sha256': hashlib.sha256(cmd('diff','--binary','HEAD')).hexdigest()}
    except (OSError, subprocess.CalledProcessError):
        return {'warning':'Git identity unavailable'}


def replay(req, output, cache, store, offline=True, profile=False):
    # Import local implementation, not a copied or stale implementation.
    sys.path.insert(0,str(ROOT))
    from afp_lab import environment_api, planning_environment, radio_coverage
    from afp_lab.field_config import check_field
    check_field(req['config'])
    ground = ground_from_request(req)
    server = SimpleNamespace(output=output, cache=cache, environment_store=store,
                             offline=offline, dem_factory=None, source_kind='gsi_dem')
    events = []
    original_get = planning_environment.get_environment
    original_compare = radio_coverage.compare
    def timed_get(config,*args,**kwargs):
        model = config['propagation']['model_id']; t=time.perf_counter()
        print(f'  [{model}] environment initialization',flush=True)
        state='complete'
        try: return original_get(config,*args,**kwargs)
        except BaseException:
            state='failed'; raise
        finally:
            events.append({'model':model,'phase':'environment_init','seconds':time.perf_counter()-t,'state':state})
    def timed_compare(config,*args,**kwargs):
        model = config['propagation']['model_id']; t=time.perf_counter()
        print(f'  [{model}] coverage evaluation',flush=True)
        state='complete'
        try: return original_compare(config,*args,**kwargs)
        except BaseException:
            state='failed'; raise
        finally:
            elapsed=time.perf_counter()-t
            events.append({'model':model,'phase':'coverage_evaluation','seconds':elapsed,'state':state})
            print(f'  [{model}] {state}: {elapsed:.3f} s',flush=True)
    profiler=cProfile.Profile() if profile else None
    t=time.perf_counter()
    with patch.object(planning_environment,'get_environment',timed_get), patch.object(radio_coverage,'compare',timed_compare):
        if profiler: profiler.enable()
        try: result=environment_api.handle(server,'/api/environment/compare',copy.deepcopy(req))
        finally:
            if profiler: profiler.disable()
    elapsed=time.perf_counter()-t
    if profiler:
        profiler.dump_stats(str(output/'profile.pstats'))
        with (output/'profile.txt').open('w',encoding='utf-8') as f:
            pstats.Stats(profiler,stream=f).strip_dirs().sort_stats('cumulative').print_stats(100)
            pstats.Stats(profiler,stream=f).strip_dirs().sort_stats('tottime').print_stats(60)
    return result['report'], elapsed, events


def all_models_completed(report, model_ids):
    """Reject subset or unavailable-model replays as a full integration pass."""
    expected = set(model_ids)
    results = report['results']
    requested = report['request_snapshot']['models']
    return (len(requested) == len(expected) and set(requested) == expected
            and len(results) == len(expected)
            and {m['model_id'] for m in results} == expected
            and all(m['state'] == 'complete' for m in results))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    choice=parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--list',action='store_true',help='List saved coverage model comparisons')
    choice.add_argument('--case',help='Dataset ID; select most recent saved coverage model comparison')
    choice.add_argument('--report',type=Path,help='Explicit frozen comparison JSON')
    parser.add_argument('--search-root',type=Path,default=ROOT/'experiments')
    parser.add_argument('--store',type=Path,default=ROOT/'environment-data')
    parser.add_argument('--cache',type=Path,default=ROOT/'dem-cache')
    parser.add_argument('--out',type=Path,default=ROOT/'experiments'/'consolidation')
    parser.add_argument('--online',action='store_true',help='Permit GSI network access (default: offline)')
    parser.add_argument('--profile',action='store_true',help='Capture cProfile; profiling overhead affects timings')
    parser.add_argument('--require-all-models',action='store_true',help='Require all four models complete in both reference and replay')
    args=parser.parse_args(argv)
    if args.list or args.case:
        reports=find_reports(args.search_root)
        if args.list:
            for _,path,dataset,revision,coverage,models in reports:
                print(f'{dataset} {str(revision or "")[:10]} | {coverage} | complete={len(models)} | {path}')
            return 0 if reports else 1
        matches=[v for v in reports if v[2]==args.case]
        if not matches: parser.error(f'No saved coverage comparison for {args.case}; use --list or --report')
        source=matches[0][1]
    else:
        source=args.report
    old=load(source); req=request_from_report(old); ground=ground_from_request(req)
    if args.require_all_models:
        sys.path.insert(0,str(ROOT))
        from afp_lab.environment import MODELS
        if not all_models_completed(old, MODELS):
            parser.error('The reference must contain all four completed models; configure P.2108 and save a new comparison first')
    print(f'Input: {source}\nDataset: {ground}\nCoverage: {req["coverage"]}\nModels: {req["models"]}',flush=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out=args.out/stamp; out.mkdir(parents=True,exist_ok=False)
    dump(out/'input-comparison.json',old)
    meta={'schema':'afp-consolidation-baseline-v1','git':git_info(ROOT),'python':sys.version,
          'platform':platform.platform(),'logical_cpus':os.cpu_count(),'input_sha256':sha(source),
          'input_name':str(source),'ground':ground,'coverage':req['coverage'],'profile_enabled':args.profile,
          'offline':not args.online,'status':'running'}
    dump(out/'baseline.json',meta)
    try:
        new,elapsed,events=replay(req,out,args.cache,args.store,offline=not args.online,profile=args.profile)
        dump(out/'comparison.json',new)
        diff=differences(result_projection(old),result_projection(new))
        meta.update(status='complete',elapsed_seconds=elapsed,phases=events,exact_projection_match=not diff,
                    first_differences=diff,models=[{'model_id':m['model_id'],'state':m['state'],
                    **({'reason':m.get('reason')} if m['state']!='complete' else {})} for m in new['results']])
    except (Exception,KeyboardInterrupt) as exc:
        meta.update(status='failed',error=f'{type(exc).__name__}: {exc}')
        dump(out/'baseline.json',meta)
        raise
    if args.require_all_models:
        meta['all_models_completed'] = all_models_completed(new, MODELS)
    dump(out/'baseline.json',meta)
    print(f'Output: {out}\nElapsed: {elapsed:.3f} s (profiling={args.profile})\nExact result projection: {not diff}',flush=True)
    if diff:
        print('Differences:',json.dumps(diff,ensure_ascii=False,indent=2),flush=True)
    if args.require_all_models and not meta['all_models_completed']:
        print('Not all four models completed; full integration gate failed.',file=sys.stderr)
        return 3
    if not any(m['state']=='complete' for m in new['results']):
        print('No model completed; not a successful baseline.',file=sys.stderr)
        return 3
    return 0 if not diff else 2


if __name__=='__main__':
    raise SystemExit(main())
