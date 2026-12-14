"""Compare explicit radio hypotheses on the same terrain grid; JSON in/out, no RF transmissions."""
import argparse
import json
from pathlib import Path

from .coverage import plan, compute, endpoint, link, cell_values, missing_data
from .field_config import load_field, check_field
from .providers import create_dem, provider_ids
from .radio_profiles import validate_profile
from .formats import producer
from .coverage_diagnostics import summarize
from . import planning_environment as environment

MAX_PROFILES = 8


def requests(raw, request, profiles, *, allow_large=False):
    """Validate every comparison before accessing elevation data."""
    raw = check_field(raw)
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= MAX_PROFILES:
        raise ValueError(f'Expected 1..{MAX_PROFILES} radio profiles')
    if not isinstance(request, dict) or 'radio_profile' in request or 'directional_power' in request:
        raise ValueError('Comparison request must not override profiles or use directional_power')
    normalized = [validate_profile(p) for p in profiles]
    if len({p['id'] for p in normalized}) != len(normalized):
        raise ValueError('Duplicate radio profile id')
    result = [dict(request, radio_profile=p) for p in normalized]
    for req in result:
        plan(raw, req, allow_large=allow_large)
    return result


def compare(raw, request, profiles, dem, source_kind='gsi_dem', progress=None, *, dataset_store=None):
    """Use identical geometry, model and DEM provider for each radio hypothesis."""
    raw = check_field(raw)
    if source_kind not in environment.SOURCE_KINDS:
        raise ValueError('Invalid terrain source')
    if environment.configured(raw):
        return compare_environment(raw, request, profiles, dem, source_kind, progress, dataset_store)
    validated = requests(raw, request, profiles)
    if hasattr(progress, 'phase'):
        total = sum(plan(raw, req)['cell_count'] for req in validated)
        offset = 0
        reports = []
        for req in validated:
            def update(done, count):
                progress(offset+done, total)
            update.phase = progress.phase  # opt into per-cell checks
            reports.append(compute(raw, req, dem, source_kind, update))
            offset += reports[-1]['plan']['cell_count']
        return dict(schema='afp-radio-comparison-v1',
                    interpretation='Deterministic link-budget predictions, not measured delivery probabilities.', results=reports)
    return dict(schema='afp-radio-comparison-v1',
                interpretation='Deterministic link-budget predictions, not measured delivery probabilities.',
                results=[compute(raw, req, dem, source_kind, progress)
                         for req in validated])


def compare_environment(raw, request, profiles, dem, source_kind, progress, store):
    """Evaluate radios at each cell while its native geometry is still cached."""
    allow_large = environment.interactive_progress(progress)
    validated = requests(raw, request, profiles, allow_large=allow_large)
    plans = [plan(raw, req, allow_large=allow_large) for req in validated]
    for p in plans:
        environment.preflight_plan(p, receiver=True)
    with environment.resolved(raw, dem, store) as context:
        with environment.interactive_coverage(context, progress, plans[0]):
            return _compare_resolved(raw, validated, plans, context, source_kind, progress)


def _compare_resolved(raw, validated, plans, dem, source_kind, progress):
    kind = environment.actual_source(dem, source_kind)
    results, metrics = [], []
    for p in plans:
        results.append(dict(schema='afp-coverage-v2', source_kind=kind, plan=p,
            cells=[[None for _ in range(p['size'])] for _ in range(p['size'])],
            summary=dict(known=0, unknown=0, reachable=0, stable=0), tiles={}, attribution=''))
        metrics.append(dict(profile_evaluations=0, pairs=[]))
    done = 0
    for row in range(plans[0]['size']):
        for col in range(plans[0]['size']):
            b = endpoint(plans[0], row, col)
            if b is None:
                continue
            for p, report, work in zip(plans, results, metrics):
                if row == p['center_index'] and col == p['center_index']:
                    report['cells'][row][col] = {'unknown': 'source_location'}
                    report['summary']['unknown'] += 1
                    continue
                try:
                    value = link(p, b, dem)
                except ValueError as exc:
                    if not missing_data(exc):
                        raise
                    report['cells'][row][col] = {'unknown': environment.unknown_reason(exc) or 'dem_unavailable'}
                    report['summary']['unknown'] += 1
                else:
                    report['cells'][row][col] = cell_values(p, value)
                    summary = report['summary']
                    summary['known'] += 1
                    summary['reachable'] += value['reachable']
                    summary['stable'] += value['margin_db'] >= p['stable_margin_db']
                    environment.account(work, value, p['source']['id'], b['id'], p['radio_profile']['id'],
                                        interactive=getattr(dem, 'interactive_budget', False))
            if (not getattr(dem, 'interactive_budget', False) and
                    sum(m['profile_evaluations'] for m in metrics) > environment.MAX_RADIO_EVALUATIONS):
                raise ValueError('computation_limit: radio comparison exceeds 12 million evaluations')
            done += 1
            if progress and (hasattr(progress,'phase') or done % 250 == 0 or done == plans[0]['cell_count']):
                progress(done, plans[0]['cell_count'])
            environment.coverage_step(dem, progress, plans[0], b)
    for report, req, work in zip(results, validated, metrics):
        report['tiles'] = dict(getattr(dem, 'provenance', {}))
        report['diagnostics'] = summarize(report['cells'])
        environment.decorate(report, raw, req, dem, work)
    return dict(schema='afp-radio-comparison-v2', created_by=producer(),
                interpretation='Same environment and physical sites; model predictions, not measured delivery probabilities.',
                results=results)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', required=True, type=Path)
    p.add_argument('--profiles', required=True, type=Path)
    p.add_argument('--source-id', required=True, type=int)
    p.add_argument('--radius-m', type=float, default=1000)
    p.add_argument('--spacing-m', type=float, default=50)
    p.add_argument('--receiver-antenna-m', type=float, default=1.5)
    p.add_argument('--stable-margin-db', type=float, default=10)
    p.add_argument('--cache', type=Path, default=Path('dem-cache'))
    p.add_argument('--offline', action='store_true')
    p.add_argument('--environment-store',type=Path,default=environment.DEFAULT_STORE)
    p.add_argument('--out', required=True, type=Path)
    a = p.parse_args(argv)
    try:
        raw = load_field(a.config)
        profiles = json.loads(a.profiles.read_text(encoding='utf-8-sig'))
        request = dict(source_id=a.source_id, radius_m=a.radius_m, spacing_m=a.spacing_m,
                       receiver_antenna_m=a.receiver_antenna_m, stable_margin_db=a.stable_margin_db)
        requests(raw, request, profiles)
        if a.out.exists():
            raise ValueError('Output already exists; choose a new file')
        dem = (environment.get_environment(raw,a.cache,a.offline,store=a.environment_store)
               if environment.configured(raw) else create_dem(provider_ids(raw)[1], a.cache, a.offline))
        try:
            report = compare(raw, request, profiles, dem, dataset_store=a.environment_store)
        finally:
            environment.close(dem)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        with a.out.open('x', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.write('\n')
        print(a.out)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        p.exit(1, f'Error: {exc}\n')


if __name__ == '__main__':
    main()
