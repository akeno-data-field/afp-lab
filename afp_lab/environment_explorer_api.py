"""Narrow same-origin Planner routes for the Explorer. Binary uploads are streamed."""
from pathlib import Path
import json
import threading
from urllib.parse import unquote
from .environment_explorer import Explorer, MAX_FILE
from .ede_catalog import validate_profile
from .ede_import_draft import prepare_import
from .surface_quality import policy
from .raster_surface import list_datasets
from .classification_layers import list_layers, preview as classification_preview

_CREATE_LOCK=threading.Lock()
WEB=Path(__file__).with_name('web')
GET_ASSETS={'/environment-explorer':('environment_explorer.html','text/html; charset=utf-8'),
            '/environment_explorer.js':('environment_explorer.js','text/javascript; charset=utf-8'),
            '/environment_explorer.css':('environment_explorer.css','text/css; charset=utf-8')}
POST_ROUTES=('/api/environment/explorer','/api/environment/uploads')


def service(server):
    with _CREATE_LOCK:
        if not hasattr(server,'environment_explorer'):
            server.environment_explorer=Explorer(server.environment_store,offline=server.offline)
        return server.environment_explorer


def get(handler,path):
    if path in GET_ASSETS:
        name,ctype=GET_ASSETS[path];handler._send(200,(WEB/name).read_bytes(),ctype);return True
    return False


def post(handler,route):
    """Called after existing host/origin/token guard, before JSON-only routing."""
    if route not in POST_ROUTES:return False
    try:
        e=service(handler.server);n=int(handler.headers.get('Content-Length','0'))
        if route.endswith('/uploads'):
            if handler.headers.get_content_type()!='application/octet-stream':raise ValueError('Binary upload required')
            if not 1<=n<=MAX_FILE:raise ValueError('Upload exceeds file-size limit')
            handler.connection.settimeout(120)
            result=e.upload(handler.rfile,n,unquote(handler.headers.get('X-AFP-Filename','')))
        else:
            if handler.headers.get_content_type()!='application/json' or not 1<=n<=256_000:raise ValueError('Bounded JSON request required')
            raw=json.loads(handler.rfile.read(n));action=raw['action']
            if action=='overview':result={'sources':e.profiles(),'datasets':list_datasets(e.store),'classification_layers':list_layers(e.store),'jobs':e.jobs(),'offline':e.offline}
            elif action=='managed_sources':
                from .regional_environment import sources
                result={'sources':sources(e)}
            elif action=='classification_preview':result=classification_preview(e.store,raw['ref'],raw['bounds'])
            elif action=='preview_import':result=prepare_import(raw['draft'],e.profile,policy)
            elif action=='validate_profile':result={'profile':validate_profile(raw['profile'])}
            elif action=='save_profile':result={'profile':e.save_profile(raw['profile'])}
            elif action=='start':result=e.start(raw['op'],raw['args'])
            elif action=='status':result=e.status(raw['job_id'])
            elif action=='resume':result=e.resume(raw['job_id'])
            elif action=='cancel':result=e.cancel(raw['job_id'])
            else:raise ValueError('Unsupported Explorer action')
        handler._json(200,result)
    except (ValueError,KeyError,TypeError,OSError,RuntimeError) as exc:
        handler._json(400,{'error':str(exc)})
    return True
