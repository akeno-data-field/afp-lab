"""Local network-design API; reports and their coordinates stay on this PC."""
import json
import re
import secrets
from datetime import datetime, timezone

from .network_plan import prepare, evaluate
from .network_flow import assignment, evaluate as evaluate_flow
from .network_capacity import evaluate as evaluate_capacity
from .network_temporal import evaluate as evaluate_temporal
from .network_optimize import evaluate as evaluate_optimization
from . import network_design as design
from .providers import create_dem, provider_ids
from .terrain import link_profile, path_model
from .field_config import check_field, encode_field_document
from .formats import require_report
from . import planning_environment as environment

NETWORK_ROUTES = ('/api/network-plan', '/api/network-plan/restore', '/api/network-plan/profile', '/api/network-plan/flow', '/api/network-plan/capacity', '/api/network-plan/temporal', '/api/network-plan/optimize', '/api/network-plan/design')


def get_dem(server, config, offline):
    config = check_field(config)
    return environment.get_environment(config, server.cache, offline,
        dem_factory=server.dem_factory, store=getattr(server, 'environment_store', environment.DEFAULT_STORE))


def restore_link(report, src, dst, profile_id, dem, source_kind):
    """Recreate one saved link using its original ordering and terrain provenance."""
    require_report(report, 'afp-network-plan')
    environment.validate_report_model(report)
    if report['source_kind'] != environment.actual_source(dem, source_kind):
        raise ValueError('Terrain source differs from saved network plan')
    if type(src) is not int or type(dst) is not int or src == dst or not isinstance(profile_id, str):
        raise ValueError('Invalid link identity')
    plan = report['plan']
    a_id, b_id = sorted((src, dst))
    saved = next((l for l in report['links'] if (l['a'], l['b'], l['profile_id']) ==
                  (a_id, b_id, profile_id)), None)
    if not saved or saved['state'] == 'unknown':
        raise ValueError('No known saved link for these endpoints and profile')
    nodes = {n['id']: n for n in plan['nodes']}
    a, b = dict(nodes[a_id]), dict(nodes[b_id])
    profile = next(p for p in plan['profiles'] if p['id'] == profile_id)
    if 'propagation' in plan:
        result = environment.evaluate(a, b, plan, dem, profile)
        environment.validate_provenance(report['environment_snapshot'], dem.snapshot())
        environment.validate_implementation(report['propagation_snapshot'], plan)
    else:
        for n in (a, b):
            n['ground_m'] = dem.sample(n['lat'], n['lon'])
        section = link_profile(a, b, dem, plan['origin_lat'], plan['origin_lon'], plan['profile_step_m'])
        result = path_model(a, b, section, **profile['settings'])
    for key in ('distance_m', 'rssi_dbm', 'margin_db', 'los', 'fresnel60', 'diffraction_db'):
        if result[key] != saved[key]:
            raise ValueError('Link differs from frozen prediction; recalculate')
    if report['source_kind'] == 'gsi_dem':
        actual = getattr(dem, 'provenance', {})
        if not actual or any(report['tiles'].get(k) != v for k, v in actual.items()):
            raise ValueError('DEM cache differs from saved network plan; recalculate')
    # Path model uses sorted endpoints for reproducibility. For display, orient the
    # section in the selected data-flow direction, including the obstacle position.
    if src != a_id:
        d = result['distance_m']
        total = result['profile'][-1][0]
        result['profile'] = [[round(total-p[0], 3), *p[1:]] for p in reversed(result['profile'])]
        for key in ('ground_profile', 'surface_profile', 'reference_profile'):
            if result.get(key) is not None:
                result[key] = [[round(total-p[0], 3), *p[1:]] for p in reversed(result[key])]
        for key in ('physical_geometry', 'reference_geometry'):
            if result.get(key):
                result[key]['tx'], result[key]['rx'] = result[key]['rx'], result[key]['tx']
        if result.get('loss_breakdown'):
            loss = result['loss_breakdown']
            loss['clutter_tx_db'], loss['clutter_rx_db'] = loss['clutter_rx_db'], loss['clutter_tx_db']
        contexts = result.get('provenance', {}).get('terminal_contexts')
        if contexts and 'tx' in contexts and 'rx' in contexts:
            contexts['tx'], contexts['rx'] = contexts['rx'], contexts['tx']
        if result.get('diffraction_evidence'):
            from .diffraction_engines import reverse_evidence
            result['diffraction_evidence'] = reverse_evidence(result['diffraction_evidence'], total)
        if result.get('obstacle_segments'):
            roles = {'terminal_a':'terminal_b','terminal_b':'terminal_a'}
            for seg in result['obstacle_segments']:
                seg['s0_m'],seg['s1_m'] = max(0.,total-seg['s1_m']), max(0.,total-seg['s0_m'])
                seg['role'] = roles.get(seg['role'],seg['role'])
            result['obstacle_segments'].reverse()
            for key in ('endpoint_below_surface','endpoint_states'):
                v = result.get('obstacle_summary',{}).get(key)
                if v is not None:v['a'],v['b']=v['b'],v['a']
        result['obstacle_m'] = round(d-result['obstacle_m'], 2)
        result['a'], result['b'] = src, dst
    return dict(link=result, radio_profile=profile, source_kind=report['source_kind'])


def saved_field(dest, report):
    """Return the saved inputs only when they still describe the frozen plan."""
    environment.validate_report_model(report)
    field = check_field(json.loads((dest/'field.json').read_text(encoding='utf-8')))
    if prepare(field, report['plan']['profiles']) != report['plan']:
        raise ValueError('Saved Field differs from frozen network plan')
    if field.get('network_profiles') != report['plan']['profiles']:
        raise ValueError('Saved Field radio profiles differ from frozen network plan')
    return field


def handle(server, route, req, *, progress=None):
    if route in ('/api/network-plan/restore', '/api/network-plan/profile', '/api/network-plan/flow', '/api/network-plan/capacity', '/api/network-plan/temporal', '/api/network-plan/optimize', '/api/network-plan/design'):
        name = req['run_id']
        if not isinstance(name, str) or not re.fullmatch(r'[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}', name):
            raise ValueError('Invalid network run ID')
        dest = server.output/'network'/name
        report = json.loads((dest/'network-plan.json').read_text(encoding='utf-8'))
        if route == '/api/network-plan/restore':
            expected = req['plan_sha256']
            if not isinstance(expected, str) or not re.fullmatch(r'[a-f0-9]{64}', expected):
                raise ValueError('Invalid network plan SHA-256')
            actual = design.fingerprint(report)
            if actual != expected:
                raise ValueError('Saved network plan differs from requested SHA-256')
            return dict(run_id=name, plan_sha256=actual, report=report,
                        field=encode_field_document(saved_field(dest, report)), directory=str(dest.resolve()))
        if route == '/api/network-plan/design':
            return handle_design(server, dest, report, req)
        if route == '/api/network-plan/flow':
            return evaluate_flow(report, assignment(report, req['selections']))
        if route == '/api/network-plan/capacity':
            return evaluate_capacity(report, assignment(report, req['selections']), req.get('model'))
        if route == '/api/network-plan/temporal':
            return evaluate_temporal(report, assignment(report, req['selections']), req.get('model'), req.get('settings'))
        if route == '/api/network-plan/optimize':
            return evaluate_optimization(report, req.get('model'), req.get('settings'))
        config = json.loads((dest/'field.json').read_text(encoding='utf-8'))
        dem = get_dem(server, config, True)
        try:
            return restore_link(report, req['src'], req['dst'], req['profile_id'], dem, server.source_kind)
        finally:
            environment.close(dem)
    if route != '/api/network-plan':
        raise ValueError('Unknown network planning route')
    config, profiles = check_field(req['config']), req['profiles']
    environment.preflight_plan(prepare(config, profiles))
    dem = get_dem(server, config, server.offline)
    try:
        if progress:progress.phase('links')
        report = evaluate(config, profiles, dem, server.source_kind, **({"progress":progress} if progress else {}))
        if progress:progress.finish()
    finally:
        environment.close(dem)
    return save_plan(server, config, report)


def save_plan(server, config, report):
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + secrets.token_hex(4)
    dest = server.output/'network'/name
    dest.mkdir(parents=True, exist_ok=False)
    frozen_config = dict(config, network_profiles=report['plan']['profiles'])
    for filename, data in [('field.json', encode_field_document(frozen_config)), ('network-plan.json', report)]:
        (dest/filename).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)+'\n', encoding='utf-8')
    return dict(run_id=name, plan_sha256=design.fingerprint(report), report=report, directory=str(dest.resolve()))


def handle_design(server, dest, report, req):
    """Only server-owned frozen stages can be parents. Content-addressed, immutable files."""
    action=req['action']; folder=dest/'design'
    def read(ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{64}',ident):
            raise ValueError('Invalid design stage ID')
        a=json.loads((folder/(ident+'.json')).read_text(encoding='utf-8'))
        if design.digest(a)!=ident or a.get('plan_sha256')!=design.fingerprint(report):
            raise ValueError('Saved design stage differs from its identity or plan')
        return a
    def chain(ident):
        a=read(ident); name=a['stage']
        if name=='connectivity':
            design.check_stage(report,a,name); return [a]
        if name=='capacity':
            c=read(a['parent_sha256']);design.check_stage(report,c,'connectivity');design.check_stage(report,a,name,c);return [c,a]
        if name=='temporal':
            b=read(a['parent_sha256']);c=read(b['parent_sha256']);design.check_stage(report,c,'connectivity');design.check_stage(report,b,'capacity',c);design.check_stage(report,a,name,b);return [c,b,a]
        raise ValueError('Unknown design stage')
    if action=='connectivity':
        result=design.connectivity(report,req['optional'],req['max_sites'])
    elif action=='capacity':
        c=read(req['parent']);result=design.capacity(report,c,req['selected'],req.get('route_budget',design.MAX_ROUTE_GRID),req.get('model'))
    elif action=='temporal':
        c,b=chain(req['parent']);result=design.temporal(report,c,b,req['selected'],req.get('settings'))
    elif action=='resume':
        artifacts=chain(req['stage_id']);field=saved_field(dest,report)
        return dict(run_id=req['run_id'],plan_sha256=design.fingerprint(report),field=encode_field_document(field),report=report,
                    directory=str(dest.resolve()),stages=[dict(stage_id=design.digest(a),artifact=a) for a in artifacts])
    elif action in ('preview','adopt'):
        artifacts=chain(req['stage_id'])
        if len(artifacts)!=3 or artifacts[-1]['stage']!='temporal':
            raise ValueError('A temporal design stage is required for preview or adoption')
        c,b,t=artifacts
        allowed={'meets_model_conditions'} if action=='adopt' else {r['state'] for r in t['rows']}
        row=design.choose(t['rows'],[req['candidate_id']],1,allowed)[0]
        subset=design.subset_report(report,row['installed'])
        field=saved_field(dest,report)
        # Retain all map markers and other Field information; inactive sites are
        # no longer network nodes. This also preserves legacy message endpoints.
        field['network']['nodes']=[n for n in field['network']['nodes'] if n['id'] in row['installed']]
        route=design.choose(b['rows'],[row['capacity_id']],1,{'modeled'})[0]
        if row['assignment']!=route['assignment'] or row['assignment']['plan_sha256']!=design.fingerprint(subset):
            raise ValueError('Saved candidate assignment differs from frozen subset')
        # Preview uses saved predictions and metrics. It does not save a new run,
        # fetch terrain, rerun capacity/time, or imply that a diagnostic is usable.
        response=(dict(run_id=req['run_id'],plan_sha256=design.fingerprint(subset),report=subset,
                       directory=str(dest.resolve()),preview=True)
                  if action=='preview' else save_plan(server,field,subset))
        return dict(response,source_run_id=req['run_id'],source_plan_sha256=design.fingerprint(report),
                    stage_id=req['stage_id'],candidate_id=row['id'],adoptable=row['state']=='meets_model_conditions',
                    field=encode_field_document(field),candidate=row,routes=route['routes'],assignment=row['assignment'],
                    settings=row['temporal_settings'],model=b['inputs']['model'])
    else:raise ValueError('Unknown design action')
    ident=design.digest(result);folder.mkdir(parents=True,exist_ok=True);path=folder/(ident+'.json')
    if path.exists():
        if read(ident)!=result:raise ValueError('Saved design stage differs from result')
    else:
        with path.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n')
    return dict(stage_id=ident,artifact=result)
