"""Compose the existing paired elevation cache with native classification caches.

Profile identity is derived from the declarative elevation source and supported
classification adapters. RF settings and acquisition AOIs are not profile IDs.
"""
from . import environment_cache as elevation
from . import managed_classification as classification
from .ede_job_io import atom
from .surface_quality import digest

SCHEMA='afp-regional-environment-v1'


def sources(explorer):
    out=[]
    for source in elevation.sources(explorer):
        profile=dict(schema=SCHEMA,elevation_source_id=source['source_id'],
                     elevation_profile_sha256=source['profile_sha256'],
                     roles={'ground':source['source_id'],'surface':source['source_id'],
                            **{r:p['id'] for r,p in classification.PROVIDERS.items()}},
                     classification_providers=classification.PROVIDERS)
        out.append({**source,'regional_profile':profile,'regional_profile_sha256':digest(profile)})
    return out


def status(explorer,args,check,progress):
    source=next((s for s in sources(explorer) if s['source_id']==args['source_id']),None)
    if source is None:
        raise ValueError('Regional profile not found')
    chosen=classification.selection(args.get('classification_sources'))
    e=elevation.status(explorer,args,check,progress)
    frozen=explorer.get('plans',e['plan_id'])
    if digest(frozen)!=e['plan_sha256'] or digest(frozen['profile'])!=source['profile_sha256']:
        raise ValueError('Elevation profile changed during planning; check again')
    c=classification.status(explorer,chosen,e['bounds'],check,progress)
    plan=dict(format='afp-regional-plan-v1',profile=source['regional_profile'],
              profile_sha256=source['regional_profile_sha256'],classification_sources=chosen,
              bounds=e['bounds'],elevation_plan_id=e['plan_id'],elevation_plan_sha256=e['plan_sha256'])
    key=explorer.new('regional-plans',plan)
    return {**e,'plan_id':key,'plan_sha256':digest(plan),'classification':c,
            'classification_sources':chosen,'regional_profile_sha256':plan['profile_sha256']}


def prepare(explorer,args,check,progress):
    plan=explorer.get('regional-plans',args['plan_id'])
    if plan.get('format')!='afp-regional-plan-v1' or digest(plan)!=args.get('plan_sha256'):
        raise ValueError('Regional acquisition plan changed')
    if digest(plan['profile'])!=plan['profile_sha256'] or plan['profile']['classification_providers']!=classification.PROVIDERS:
        raise ValueError('Regional provider definitions changed; check acquisition status again')
    mode=args.get('mode')
    if mode not in ('download','cached') or args.get('accept_policy') is not True:
        raise ValueError('Choose acquisition mode and confirm quality policy')
    if mode=='download' and (args.get('accept_terms') is not True or explorer.offline):
        raise ValueError('Explicitly accept provider terms; downloads require online mode')
    chosen=classification.selection(plan['classification_sources'])
    # Required DEM/DSM failures remain errors; classification is optional, and
    # incomplete results require a separate explicit decision in the Planner UI.
    e=elevation.prepare(explorer,{**args,'plan_id':plan['elevation_plan_id'],
                                  'plan_sha256':plan['elevation_plan_sha256']},check,progress)
    check();c=classification.prepare(explorer,chosen,plan['bounds'],mode,check,progress)
    refs=c['references'];d=e['dataset']
    snapshot=dict(schema=SCHEMA,regional_profile=plan['profile'],regional_profile_sha256=plan['profile_sha256'],
                  bounds=plan['bounds'],classification_sources=chosen,
                  elevation={'dataset_id':d['dataset_id'],'revision_sha256':d['revision_sha256']},
                  classification_layers=refs,classification_coverage={role:{k:v for k,v in row.items() if k in ('enabled','required','used','known_absent','missing','issue')} for role,row in c['roles'].items()},
                  classification_warnings=c['warnings'],quality_policy=d.get('quality_policy'))
    key=digest(snapshot);check();progress('regional-publish',None,'Freeze regional environment references')
    atom(explorer.root/'managed-regional-snapshots'/(key+'.json'),snapshot)
    return {**e,'classification':c,'regional_snapshot':{**snapshot,'snapshot_sha256':key}}
