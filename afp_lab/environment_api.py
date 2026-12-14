"""Local dataset discovery and same-input propagation-model comparisons."""
import copy
import json
import secrets
from contextlib import ExitStack
from datetime import datetime, timezone

from .environment import MODELS, TERRAIN_MODEL, SURFACE_MODEL, P2108_MODEL, OBSTACLE_MODEL
from .environment import normalize_environment, normalize_propagation, canonical_digest
from .field_config import check_field, encode_field_document
from .formats import producer
from .raster_surface import capabilities as raster_capabilities, list_datasets
from . import planning_environment as environment

ENVIRONMENT_ROUTES = ('/api/environment/compare',)
LABELS = {TERRAIN_MODEL: 'DEM terrain', SURFACE_MODEL: 'DSM surface',
          P2108_MODEL: 'DEM + P.2108 terminal clutter', OBSTACLE_MODEL: 'Obstacle-aware (DSM hypotheses)'}


def capabilities():
    raster = raster_capabilities(probe=True)
    from .clutter_p2108 import ensure_available, requirements
    native, reason = None, None
    try:
        native = ensure_available()
    except (ValueError, OSError, RuntimeError) as exc:
        reason = getattr(exc, 'code', 'dependency_unavailable')
    return dict(field_format=dict(format='afp-field', schema_versions=[2]),
                models=[dict(id=TERRAIN_MODEL, label=LABELS[TERRAIN_MODEL], available=True),
                        dict(id=SURFACE_MODEL, label=LABELS[SURFACE_MODEL],
                             available=raster['rasterio_available'],
                             reason=None if raster['rasterio_available'] else 'dependency_unavailable'),
                        dict(id=P2108_MODEL, label=LABELS[P2108_MODEL], available=native is not None,
                             reason=reason),
                        dict(id=OBSTACLE_MODEL, label=LABELS[OBSTACLE_MODEL],
                             available=raster['rasterio_available'],
                             reason=None if raster['rasterio_available'] else 'dependency_unavailable')],
                raster=raster, p2108=dict(available=native is not None,
                                        requirement=requirements(), implementation=native, reason=reason))


def datasets(server):
    from .classification_layers import list_layers
    store = getattr(server, 'environment_store', environment.DEFAULT_STORE)
    return dict(datasets=list_datasets(store), classification_layers=list_layers(store))


def summary(model_id, report, target):
    if target == 'coverage':
        return dict(model_id=model_id, profiles=[dict(profile_id=r['plan']['radio_profile']['id'],
                    cell_count=r['plan']['cell_count'], diagnostics=r.get('diagnostics'), **r['summary']) for r in report['results']])
    return dict(model_id=model_id, **report['summary'])


def handle(server, route, req, *, progress=None):
    if route not in ENVIRONMENT_ROUTES:
        raise ValueError('Unknown environment route')
    config = check_field(req['config'])
    target = req.get('target')
    if target not in ('coverage', 'network'):
        raise ValueError('Model comparison target must be coverage or network')
    models = req.get('models', list(MODELS))
    if (not isinstance(models, list) or not 1 <= len(models) <= len(MODELS)
            or any(not isinstance(m, str) or m not in MODELS for m in models)
            or len(set(models)) != len(models)):
        raise ValueError('Select distinct supported propagation models')
    from .radio_profiles import validate_profile
    profiles = req['profiles']
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 8:
        raise ValueError('Expected 1..8 radio profiles')
    profiles = [validate_profile(p) for p in profiles]
    if len({p['id'] for p in profiles}) != len(profiles):
        raise ValueError('Duplicate radio profile id')
    config['environment'] = normalize_environment(config.get('environment'))
    config['propagation'] = normalize_propagation(config.get('propagation'))
    config['geography'].pop('dem_provider', None)
    results, summaries = [], []
    preflight_only = req.get('preflight_only') is True
    owner = None
    pending_saves = []
    with ExitStack() as resources:
        for index,model_id in enumerate(models,1):
            if progress:progress.phase('preparing',model=model_id,index=index,count=len(models))
            candidate = copy.deepcopy(config)
            candidate['propagation']['model_id'] = model_id
            if model_id != OBSTACLE_MODEL:
                candidate['propagation'].pop('obstacle_profile', None)
            dem = None
            try:
                # Each model keeps its own context, budgets and classifier.
                # A missing context or unsupported frequency remains a visible column.
                if target == 'coverage':
                    from .coverage import plan
                    from .radio_coverage import requests, compare
                    options = req['coverage']
                    # GUI preflight checks model/data readiness, not a soft work
                    # budget. Actual untracked runs still enforce the hard cap.
                    allow_large = preflight_only or environment.interactive_progress(progress)
                    plans = [plan(candidate, r, allow_large=allow_large)
                             for r in requests(candidate, options, profiles, allow_large=allow_large)]
                    if not allow_large and sum(p['profile_sample_count'] for p in plans) > environment.MAX_RADIO_EVALUATIONS:
                        raise ValueError('computation_limit: comparison exceeds 12 million profile samples')
                    for p in plans:
                        environment.preflight_plan(p, receiver=True)
                else:
                    from .network_plan import prepare, evaluate
                    environment.preflight_plan(prepare(candidate, profiles))
                dem = environment.get_environment(candidate, server.cache, server.offline,
                    dem_factory=server.dem_factory,
                    store=getattr(server, 'environment_store', environment.DEFAULT_STORE),
                    **({'shared_raster': owner.raster} if owner is not None else {}))
                if (owner is None and not preflight_only and len(models) > 1
                        and getattr(dem, 'raster', None) is not None):
                    owner = dem
                    resources.callback(environment.close, owner)
                    owner.raster.enable_comparison_cache()
                if model_id == OBSTACLE_MODEL and candidate['environment'].get('classification_layers'):
                    dem.classifier()
                if preflight_only:
                    results.append(dict(model_id=model_id, state='ready'))
                    continue
                if progress:progress.phase('coverage' if target == 'coverage' else 'links')
                report = (compare(candidate, options, profiles, dem, server.source_kind,
                                  **({'progress':progress} if progress else {}))
                          if target == 'coverage' else evaluate(candidate, profiles, dem, server.source_kind,
                                  **({'progress':progress} if progress else {})))
                entry = dict(model_id=model_id, state='complete', report=report)
                if target == 'network':
                    from .network_planner_api import save_plan
                    if progress:pending_saves.append((entry,candidate,report))
                    else:
                        saved = save_plan(server, candidate, report)
                        entry.update(run_id=saved['run_id'], plan_sha256=saved['plan_sha256'])
                results.append(entry)
                summaries.append(summary(model_id, report, target))
            except (ValueError, OSError, RuntimeError) as exc:
                results.append(dict(model_id=model_id, state='unavailable',
                                    reason=getattr(exc, 'code', None) or str(exc), message=str(exc)))
            finally:
                if dem is not owner:
                    environment.close(dem)
    if preflight_only:
        return dict(schema='afp-model-comparison-preflight-v1', results=results)
    if progress:progress.finish()
    for entry,candidate,individual in pending_saves:
        from .network_planner_api import save_plan
        saved=save_plan(server,candidate,individual)
        entry.update(run_id=saved['run_id'],plan_sha256=saved['plan_sha256'])
    report = dict(schema='afp-model-comparison-v1', created_by=producer(), target=target,
                  request_snapshot=dict(field_document=encode_field_document(config),
                                        profiles=profiles, coverage=copy.deepcopy(req.get('coverage')),
                                        models=models), results=results, summary=summaries,
                  interpretation='Each column uses the same physical placements and radio settings. '
                                 'Models are alternative hypotheses, not calibrated accuracy rankings. '
                                 'Unknown points and unavailable models remain explicit.')
    name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + secrets.token_hex(4)
    dest = server.output/'model-comparison'/name
    dest.mkdir(parents=True, exist_ok=False)
    (dest/'comparison.json').write_text(json.dumps(report, ensure_ascii=False, allow_nan=False,
                                                   indent=2)+'\n', encoding='utf-8')
    return dict(run_id=name, report_sha256=canonical_digest(report), report=report,
                directory=str(dest.resolve()))
