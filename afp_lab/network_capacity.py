"""Mean packet and shared-resource demand on a frozen network assignment.
Affine per-frame service hypotheses, not PHY timing, measured capacity or a scheduler.
"""
import argparse
import copy
import json
import math
import re
from pathlib import Path

from .network_flow import SCHEMA_FLOW, evaluate as evaluate_flow, first_candidates
from .paths import CONFIG_ROOT
from .terrain import number

SCHEMA_MODEL = 'afp-network-capacity-model-v1'
SCHEMA = 'afp-network-capacity-v1'
DEFAULT_MODEL = CONFIG_ROOT / 'network_planning' / 'capacity-hypotheses.json'
PACKING = ('separate_samples', 'ideal_full_payload')
FIELDS = {'radio_group', 'channel_group', 'status', 'source', 'payload_limit_bytes',
          'data_overhead_bytes', 'bit_rate_bps', 'data_fixed_ms', 'ack_wire_bytes',
          'ack_fixed_ms', 'tx_start_interval_ms'}


def default_model(report):
    """Select bundled hypotheses by explicit profile ID; never invent missing models."""
    model = json.loads(DEFAULT_MODEL.read_text(encoding='utf-8'))
    ids = {p['id'] for p in report['plan']['profiles']}
    model['profiles'] = {k: v for k, v in model['profiles'].items() if k in ids}
    return model


def validate_model(report, model):
    if (not isinstance(model, dict) or set(model) != {'schema', 'packing', 'planning_limit_pct', 'profiles'}
            or model['schema'] != SCHEMA_MODEL or model['packing'] not in PACKING):
        raise ValueError('Invalid capacity model schema or packing policy')
    limit = number(model['planning_limit_pct'], 'planning_limit_pct', 1, 100)
    rows = model['profiles']
    ids = {p['id'] for p in report['plan']['profiles']}
    if not isinstance(rows, dict) or not set(rows) <= ids:
        raise ValueError('Capacity profiles must reference frozen radio profile IDs')
    result = {}
    for ident, row in rows.items():
        if not isinstance(row, dict) or set(row) != FIELDS:
            raise ValueError(f'{ident}: all capacity model fields required')
        v = dict(row)
        for k in ('radio_group', 'channel_group'):
            if not isinstance(v[k], str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', v[k]):
                raise ValueError(f'{ident}: invalid {k}')
        if v['status'] not in ('hypothesis', 'vendor_reference', 'measured'):
            raise ValueError(f'{ident}: invalid evidence status')
        if not isinstance(v['source'], str) or not v['source'].strip() or len(v['source']) > 2000:
            raise ValueError(f'{ident}: evidence source/assumptions required')
        for k, lo, hi in [('payload_limit_bytes', 1, 1000000), ('data_overhead_bytes', 0, 1000000),
                          ('ack_wire_bytes', 0, 1000000)]:
            if type(v[k]) is not int:
                raise ValueError(f'{ident}: {k} must be integer')
            v[k] = int(number(v[k], k, lo, hi))
        for k, lo, hi in [('bit_rate_bps', 1, 1000000000), ('data_fixed_ms', 0, 60000),
                          ('ack_fixed_ms', 0, 60000), ('tx_start_interval_ms', 0, 600000)]:
            v[k] = number(v[k], k, lo, hi)
        result[ident] = v
    return dict(schema=SCHEMA_MODEL, packing=model['packing'], planning_limit_pct=limit, profiles=result)


def packet_rate(demands, limit, packing):
    if packing == 'ideal_full_payload':
        # Long-run optimistic packing bound; fractional packets/s, not a schedule.
        return math.fsum(d['bytes_per_sample'] / d['interval_s'] for d in demands) / limit
    return math.fsum(math.ceil(d['bytes_per_sample'] / limit) / d['interval_s'] for d in demands)


def evaluate(report, chosen, model=None):
    flow = evaluate_flow(report, chosen)
    model = validate_model(report, default_model(report) if model is None else model)
    models = model['profiles']
    demands = {d['source_id']: d['demand'] for d in report['demands']}
    for d in demands.values():
        if type(d['bytes_per_sample']) is not int:
            raise ValueError('Invalid saved sample size')
        size = number(d['bytes_per_sample'], 'bytes_per_sample', 1, 1_000_000)
        interval = number(d['interval_s'], 'interval_s', .1, 31_536_000)
        if not math.isclose(8 * size / interval, d['offered_payload_bps'], rel_tol=1e-12):
            raise ValueError('Saved payload rate differs from sample demand')
    radios, channels, links = {}, {}, []

    def radio(n, group):
        return radios.setdefault((n, group), dict(node_id=n, radio_group=group,
            profile_ids=set(), tx_frames_per_hour=0., rx_frames_per_hour=0.,
            tx_seconds_per_hour=0., rx_seconds_per_hour=0., tx_spacing_seconds_per_hour=0.))

    def add_frames(tx, rx, frames, seconds, spacing):
        tx['tx_frames_per_hour'] += frames
        rx['rx_frames_per_hour'] += frames
        tx['tx_seconds_per_hour'] += seconds
        rx['rx_seconds_per_hour'] += seconds
        tx['tx_spacing_seconds_per_hour'] += frames * spacing / 1000

    for link in flow['links']:
        ident = link['profile_id']; m = models.get(ident)
        row = dict(link, model_state='modeled' if m is not None else 'unknown')
        links.append(row)
        if m is None:
            continue
        ds = [demands[i] for i in link['source_ids']]
        rate = packet_rate(ds, m['payload_limit_bytes'], model['packing'])
        frames = rate * 3600
        payload_bytes = math.fsum(d['bytes_per_sample'] / d['interval_s'] for d in ds) * 3600
        data_seconds = (payload_bytes + frames * m['data_overhead_bytes']) * 8 / m['bit_rate_bps'] + frames * m['data_fixed_ms'] / 1000
        ack_seconds = frames * (8 * m['ack_wire_bytes'] / m['bit_rate_bps'] + m['ack_fixed_ms'] / 1000)
        ack_frames = frames if (m['ack_wire_bytes'] or m['ack_fixed_ms']) else 0.
        row.update(radio_group=m['radio_group'], channel_group=m['channel_group'],
                   data_frames_per_hour=frames, ack_frames_per_hour=ack_frames,
                   data_airtime_s_per_hour=data_seconds, ack_airtime_s_per_hour=ack_seconds)
        a, b = radio(link['src'], m['radio_group']), radio(link['dst'], m['radio_group'])
        for r in (a, b): r['profile_ids'].add(ident)
        add_frames(a, b, frames, data_seconds, m['tx_start_interval_ms'])
        add_frames(b, a, ack_frames, ack_seconds, m['tx_start_interval_ms'])
        c = channels.setdefault(m['channel_group'], dict(channel_group=m['channel_group'],
            profile_ids=set(), frames_per_hour=0., airtime_seconds_per_hour=0.))
        c['profile_ids'].add(ident)
        c['frames_per_hour'] += frames + ack_frames
        # Count each transmission once, not separately at the receiver.
        c['airtime_seconds_per_hour'] += data_seconds + ack_seconds

    limit = model['planning_limit_pct']
    complete = all(l['model_state'] == 'modeled' for l in links)

    def state(value):
        # Percentages can exceed 100: that is offered demand, not realized usage.
        return 'over_budget' if value > 100 + 1e-9 else 'above_planning_limit' if value > limit + 1e-9 else 'within_planning_limit'

    for r in radios.values():
        r['profile_ids'] = sorted(r['profile_ids'])
        r['occupancy_pct'] = (r['tx_seconds_per_hour'] + r['rx_seconds_per_hour']) / 36
        r['tx_spacing_load_pct'] = r['tx_spacing_seconds_per_hour'] / 36
        r['state'] = state(max(r['occupancy_pct'], r['tx_spacing_load_pct']))
    for c in channels.values():
        c['profile_ids'] = sorted(c['profile_ids'])
        c['airtime_load_pct'] = c['airtime_seconds_per_hour'] / 36
        c['state'] = state(c['airtime_load_pct'])
    rr = [radios[k] for k in sorted(radios)]
    cc = [channels[k] for k in sorted(channels)]
    over = sum(r['state']=='over_budget' for r in rr+cc)
    warn = sum(r['state']=='above_planning_limit' for r in rr+cc)
    summary = dict(modeled_links=sum(l['model_state']=='modeled' for l in links),
                   unknown_links=sum(l['model_state']=='unknown' for l in links),
                   complete_for_assigned_links=complete,
                   assigned_sources=flow['summary']['assigned_sources'], source_count=flow['summary']['source_count'],
                   unassigned_payload_bps=flow['summary']['unassigned_payload_bps'],
                   max_radio_occupancy_pct=max((r['occupancy_pct'] for r in rr),default=None),
                   max_tx_spacing_load_pct=max((r['tx_spacing_load_pct'] for r in rr),default=None),
                   max_channel_airtime_load_pct=max((c['airtime_load_pct'] for c in cc),default=None),
                   over_budget_resources=over, above_planning_limit_resources=warn,
                   state=('no_assigned_links' if not links else 'incomplete' if not complete else
                          'over_budget' if over else 'above_planning_limit' if warn else 'within_planning_limit'))
    return dict(schema=SCHEMA, source_kind=report['source_kind'], assignment=flow['assignment'],
                model=copy.deepcopy(model), flow_summary=flow['summary'], summary=summary,
                links=links, radios=rr, channels=cc,
                interpretation='Mean offered frame and affine RF airtime demand, assuming one data attempt and at most one modeled ACK per data frame. Shared radio_group is local to each node; TX+RX on a half-duplex resource. channel_group is a single assumed contention domain with no spatial reuse. TX spacing budget is separate, not airtime; sum of modeled per-frame intervals. Partial results omit unknown links. Ideal packing is an optimistic long-run lower bound, not an implementable batch schedule. No retries, actual PHY framing, background traffic, interference, queueing, timing, latency, energy, regulatory or delivery guarantee.')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report', type=Path, required=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--first', action='store_true')
    g.add_argument('--assignment', type=Path, help='Assignment, flow report or capacity report')
    p.add_argument('--model', type=Path, help='Explicit capacity model JSON; overrides saved model')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args(argv)
    try:
        report = json.loads(a.report.read_text(encoding='utf-8-sig'))
        chosen = first_candidates(report) if a.first else json.loads(a.assignment.read_text(encoding='utf-8-sig'))
        model = chosen['model'] if chosen.get('schema') == SCHEMA else None
        if chosen.get('schema') in (SCHEMA, SCHEMA_FLOW): chosen = chosen['assignment']
        if a.model: model = json.loads(a.model.read_text(encoding='utf-8-sig'))
        result = evaluate(report, chosen, model)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f:
            json.dump(result,f,ensure_ascii=False,allow_nan=False,indent=2); f.write('\n')
        for k,v in result['summary'].items(): print(f'{k}: {v}')
        print(a.out)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as e:
        p.exit(1,f'Error: {e}\n')


if __name__ == '__main__': main()
