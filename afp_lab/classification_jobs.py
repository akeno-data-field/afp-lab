"""Adapter for existing EDE asynchronous job lifecycle."""
from .classification_layers import register, WORLD_COVER
from .classification_sources import fetch_gsi, fetch_worldcover


def acquire(explorer,args,check,progress):
    if args.get('accept_terms') is not True:raise ValueError('Confirm source terms before acquisition/registration')
    source=args['source'];check()
    if source in ('gsi','worldcover'):
        if explorer.offline:raise ValueError('Planner offline: classification network acquisition is disabled')
        fn=fetch_gsi if source=='gsi' else fetch_worldcover
        return {'layers':fn(explorer.store,args['bounds'],args['layer_id'],check,progress)}
    if source!='local':raise ValueError('Unknown classification source')
    entry=explorer.get('inputs',args['input_id']);path=explorer.blob_path(entry)
    meta=args['metadata'];check();progress('classification',.1,'Inspect and register classification file')
    cmap=WORLD_COVER if meta.get('mapping_profile')=='worldcover-2021' else meta.get('code_map',{})
    doc=register(explorer.store,path,layer_id=args['layer_id'],role=meta['role'],label=meta['label'],source=meta['source'],license=meta['license'],acquisition_period=meta['acquisition_period'],code_map=cmap,source_details={'input_sha256':entry['sha256'],'original_name':entry['name']})
    return {'layers':[doc]}
