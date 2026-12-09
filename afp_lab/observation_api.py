"""Same-origin observation endpoints; called under Planner's existing run lock."""
import json, re, secrets
from datetime import datetime, timezone
from .observations import archive, preview, evaluate, compare, save_report, dump
from .field_config import check_field
from .providers import provider_ids, create_dem
from .planning_environment import require_legacy_model


def handle(server,route,req):
    out=server.output/'observations'
    if route=='/api/observation/preview': return {'sessions':preview(archive(req['zip']))}
    ident=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+secrets.token_hex(4)
    if route=='/api/observation/import':
        raw=archive(req['zip']); config=check_field(req['config']); options=req['options']
        require_legacy_model(config)
        dem=server.dem_factory() if server.dem_factory else create_dem(provider_ids(config)[1],server.cache,server.offline)
        report=evaluate(raw,req['session_key'],config,options,dem,source_kind=server.source_kind)
        dest=out/ident;save_report(dest,raw,report)
        return {'run_id':ident,'directory':str(dest.resolve()),'report':{k:v for k,v in report.items() if k!='profiles'}}
    def load(run):
        if not isinstance(run,str) or not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}',run):raise ValueError('Invalid observation run ID')
        return json.loads((out/run/'observation.json').read_text(encoding='utf-8'))
    if route=='/api/observation/list':
        items=[]
        for p in sorted(out.glob('*/observation.json'),reverse=True)[:200]:
            if not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}',p.parent.name):continue
            r=load(p.parent.name);items.append({'run_id':p.parent.name,'session_id':r['session']['session_id'],'summary':r['summary']})
        return {'reports':items}
    if route=='/api/observation/open':
        r=load(req['run_id']);return {'run_id':req['run_id'],'directory':str((out/req['run_id']).resolve()),'report':{k:v for k,v in r.items() if k!='profiles'}}
    if route=='/api/observation/profile':
        r=load(req['run_id']);p=r['profiles'].get(str(req['seq']))
        if not p:raise ValueError('No terrain profile for this observation')
        return p
    if route=='/api/observation/compare':
        result=compare(load(req['a']),load(req['b']),req.get('radius_m',20))
        dest=out/'comparisons'/ident;dest.mkdir(parents=True,exist_ok=False);dump(dest/'comparison.json',result)
        return {'directory':str(dest.resolve()),'result':result}
    raise ValueError('Unknown observation route')
