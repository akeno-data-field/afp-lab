"""Account for nominal application payload on explicitly selected frozen routes.
No DEM, packet simulation, scheduling, throughput or radio-capacity assumption.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

from .network_plan import SCHEMA

ASSIGNMENT = 'afp-network-flow-assignment-v1'
SCHEMA_FLOW = 'afp-network-flow-v1'


def fingerprint(report):
    if not isinstance(report, dict) or report.get('schema') != SCHEMA:
        raise ValueError('Expected afp-network-plan-v1 report')
    return hashlib.sha256(json.dumps(report, sort_keys=True, ensure_ascii=True,
                                    allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def assignment(report, selections):
    """Freeze zero-based candidate indices (or null) against a particular report."""
    return dict(schema=ASSIGNMENT, plan_sha256=fingerprint(report), selections=selections)


def first_candidates(report):
    """Explicitly requested initial what-if, not a recommended network."""
    return assignment(report, {str(d['source_id']): 0 if d['alternatives'] else None
                               for d in report['demands']})


def evaluate(report, chosen):
    digest = fingerprint(report)
    if (not isinstance(chosen, dict) or set(chosen) != {'schema', 'plan_sha256', 'selections'}
            or chosen['schema'] != ASSIGNMENT or chosen['plan_sha256'] != digest):
        raise ValueError('Assignment must match the frozen network plan SHA-256')
    selections = chosen['selections']
    plan = report['plan']
    nodes = {n['id']: dict(id=n['id'], role=n['role'], generated_bps=0.0,
                           assigned_local_bps=0.0, unassigned_local_bps=0.0,
                           incoming_bps=0.0, outgoing_bps=0.0, collector_ingress_bps=0.0,
                           radios={}) for n in plan['nodes']}
    demands = {str(d['source_id']): d for d in report['demands']}
    if not isinstance(selections, dict) or set(selections) != set(demands):
        raise ValueError('Select a candidate index or null for every demand (exact source IDs)')
    links = {(l['a'], l['b'], l['profile_id']): l for l in report['links']}
    profiles = {p['id']: p for p in plan['profiles']}
    flows = {}
    sources = []
    for key, d in demands.items():
        src = d['source_id']; rate = d['demand']['offered_payload_bps']
        if type(rate) not in (float, int) or not math.isfinite(rate) or rate <= 0:
            raise ValueError('Invalid nominal payload demand')
        nodes[src]['generated_bps'] = rate
        idx = selections[key]
        source = dict(source_id=src, candidate_index=idx, offered_payload_bps=rate,
                      assigned_payload_bps=0.0, route_state=d['state'])
        sources.append(source)
        if idx is None:
            nodes[src]['unassigned_local_bps'] = rate
            source['assignment_state'] = 'unassigned' if d['alternatives'] else 'no_candidate'
            continue
        if type(idx) is not int or not 0 <= idx < len(d['alternatives']):
            raise ValueError(f'N{src}: invalid candidate index; diagnostic routes cannot be assigned')
        route = d['alternatives'][idx]
        path = route['nodes']; hops = route['links']
        if (len(path) < 2 or len(set(path)) != len(path) or path[0] != src
                or path[-1] != route['collector_id'] or len(hops) != len(path)-1
                or nodes[path[-1]]['role'] != 'collector'
                or any(nodes[n]['role'] not in ('relay', 'observation') for n in path[1:-1])):
            raise ValueError('Invalid candidate path')
        source.update(assignment_state='assigned', assigned_payload_bps=rate,
                      collector_id=path[-1], nodes=list(path), hops=len(hops))
        nodes[src]['assigned_local_bps'] = rate
        nodes[path[-1]]['collector_ingress_bps'] += rate
        for a, b, h in zip(path, path[1:], hops):
            p = h['profile_id']; k = (a, b, p)
            saved = links.get((min(a,b),max(a,b),p))
            if (h['src'],h['dst']) != (a,b) or not saved or saved['state'] != 'eligible' or h['state'] != 'eligible':
                raise ValueError('Invalid or ineligible candidate hop')
            row = flows.setdefault(k, dict(src=a,dst=b,profile_id=p,technology=profiles[p]['technology'],
                                          margin_db=saved['margin_db'],payload_bps=0.0,source_ids=[]))
            row['payload_bps'] += rate; row['source_ids'].append(src)
            nodes[a]['outgoing_bps'] += rate; nodes[b]['incoming_bps'] += rate
            for n, direction in ((a,'tx_payload_bps'),(b,'rx_payload_bps')):
                radio = nodes[n]['radios'].setdefault(p,dict(profile_id=p,technology=profiles[p]['technology'],
                                                          tx_payload_bps=0.0,rx_payload_bps=0.0))
                radio[direction] += rate
    for n in nodes.values():
        n['radios'] = [n['radios'][p] for p in sorted(n['radios'])]
        # Conservation of modeled payload, not a claim of successful delivery.
        if not math.isclose(n['incoming_bps'] + n['assigned_local_bps'],
                            n['outgoing_bps'] + n['collector_ingress_bps'], rel_tol=1e-12, abs_tol=1e-12):
            raise ValueError('Payload flow does not balance')
    def total(key, rows): return math.fsum(row[key] for row in rows)
    node_rows = [nodes[n] for n in sorted(nodes)]
    link_rows = [flows[k] for k in sorted(flows)]
    summary = dict(offered_payload_bps=total('generated_bps',node_rows),
                   assigned_payload_bps=total('assigned_local_bps',node_rows),
                   unassigned_payload_bps=total('unassigned_local_bps',node_rows),
                   no_candidate_payload_bps=math.fsum(s['offered_payload_bps'] for s in sources if s['assignment_state']=='no_candidate'),
                   collector_ingress_bps=total('collector_ingress_bps',node_rows),
                   hop_payload_bps=total('payload_bps',link_rows),
                   assigned_sources=sum(s['assignment_state']=='assigned' for s in sources),
                   source_count=len(sources), active_directed_links=len(link_rows))
    return dict(schema=SCHEMA_FLOW, source_kind=report['source_kind'],
                assignment=assignment(report,dict(selections)), sources=sources,
                nodes=node_rows, links=link_rows, summary=summary,
                interpretation='Nominal mean application payload under selected lossless, non-aggregated routes. One route per source; null is unassigned. Collector ingress is planned, not delivered. Directed hop totals count forwarded bytes at every hop. No packet overhead, compression, ACKs, retries, airtime, interference, capacity, timing, queues or energy modeled.')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report', required=True, type=Path)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--first', action='store_true', help='Explicitly choose candidate 0 for every source with alternatives')
    group.add_argument('--assignment', type=Path, help='Saved assignment or flow report JSON')
    p.add_argument('--out', required=True, type=Path)
    a = p.parse_args(argv)
    try:
        report = json.loads(a.report.read_text(encoding='utf-8-sig'))
        chosen = first_candidates(report) if a.first else json.loads(a.assignment.read_text(encoding='utf-8-sig'))
        if isinstance(chosen, dict) and chosen.get('schema') == SCHEMA_FLOW:
            chosen = chosen['assignment']
        flow = evaluate(report,chosen)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f:
            json.dump(flow,f,ensure_ascii=False,allow_nan=False,indent=2); f.write('\n')
        for k,v in flow['summary'].items(): print(f'{k}: {v:.6g}')
        print(a.out)
    except (OSError,ValueError,KeyError,TypeError,IndexError) as e:
        p.exit(1,f'Error: {e}\n')


if __name__ == '__main__': main()
