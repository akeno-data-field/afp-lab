"""Pure, review-only import draft conversion. No downloads, writes or consent."""
import re


def fields(obj, allowed, required=()):
    if not isinstance(obj, dict) or set(obj)-set(allowed) or set(required)-set(obj):
        raise ValueError('Unknown or missing import draft fields')
    return obj


def text(value, name, limit=2000):
    if not isinstance(value, str) or len(value)>limit:
        raise ValueError(f'Invalid {name}')
    return value


def prepare_import(value, lookup_profile, validate_policy):
    fields(value, ('format','schema_version','source_profile_id','dataset','confirmations'),
           ('format','schema_version','source_profile_id','dataset'))
    if value['format']!='afp-ede-import-draft' or type(value['schema_version']) is not int or value['schema_version']!=1:
        raise ValueError('Unsupported import draft format or version')
    ident=value['source_profile_id']
    if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',ident):
        raise ValueError('Invalid source profile ID')
    source=lookup_profile(ident)['data']
    dataset=fields(value['dataset'],('id','label','roles','height_unit','vertical_reference','quality_policy'),('id',))
    did=dataset['id']
    if not isinstance(did,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',did):
        raise ValueError('Invalid dataset ID')
    roles=dataset.get('roles',['ground','surface'])
    if not isinstance(roles,list) or sorted(roles)!=['ground','surface']:
        raise ValueError('Import draft v1 requires ground and surface')
    unit=dataset.get('height_unit','m')
    if unit not in ('','m','ft','cm','mm'):
        raise ValueError('Unsupported height unit')
    vertical=fields(dataset.get('vertical_reference',{}),('mode','absolute_reference_verified','scope','evidence','reference'))
    mode=vertical.get('mode','unverified')
    evidence=text(vertical.get('evidence',''),'vertical evidence')
    reference=text(vertical.get('reference',source['vertical_reference']),'vertical reference')
    verified=vertical.get('absolute_reference_verified',False)
    if type(verified) is not bool:
        raise ValueError('Invalid absolute verification flag')
    if mode=='relative_same_product':
        if verified or vertical.get('scope')!='this_pair_set_only' or not evidence.strip():
            raise ValueError('Relative alignment requires explicit pair-set scope and evidence; absolute datum remains unverified')
        alignment='relative'
        evidence='[This pair set only; absolute reference unverified] '+evidence
    elif mode=='documented':
        if not verified or not evidence.strip() or not vertical.get('reference'):
            raise ValueError('Documented alignment requires a reference and evidence')
        alignment='documented'
    elif mode=='unverified' and not verified:
        alignment=''
        evidence=evidence or source['alignment_evidence']
    else:
        raise ValueError('Unsupported vertical reference mode')
    quality=fields(dataset.get('quality_policy',{}),('mode','small_difference_m','max_correction_m','reason'))
    qmode=quality.get('mode','clamp')
    if qmode=='strict' and set(quality)<= {'mode'}:
        policy={'id':'strict-v1'}
    elif qmode=='clamp' and set(quality)<= {'mode'}:
        policy={'id':'clamp-v1'}
    elif qmode=='research_clamp':
        policy={'id':'research-clamp-v1','small_m':quality.get('small_difference_m',.1),
                'max_m':quality.get('max_correction_m',.5),'reason':text(quality.get('reason',''),'quality reason')}
    else:
        raise ValueError('Unsupported quality policy mode or fields')
    validate_policy(policy)
    confirmations=fields(value.get('confirmations',{}),('reviewed','license_accepted'))
    if any(type(v) is not bool for v in confirmations.values()):
        raise ValueError('Confirmation flags must be booleans')
    return {'source_profile_id':ident,'metadata':{'dataset_id':did,'label':text(dataset.get('label',source['label']),'label'),
              'unit':unit,'vertical_reference':reference,'alignment_mode':alignment,'alignment_evidence':evidence,
              'source':source['source'],'license':source['license']+' / '+source['license_url']},
            'quality_policy':policy,'confirmations':{'reviewed':False,'license_accepted':False},
            'needs_review':['dataset scope and actual files','vertical datum and evidence','quality policy','license terms']}
