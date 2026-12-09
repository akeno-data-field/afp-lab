"""Reason counts and explicit denominators; retain old summary fields."""
from collections import Counter


def summarize(cells):
    reasons = Counter()
    known = reachable = assumed = excluded = 0
    for row in cells:
        for cell in row:
            if cell is None:
                continue
            reason = cell.get('unknown')
            if reason == 'source_location':
                excluded += 1
            elif reason:
                reasons[reason] += 1
            else:
                known += 1
                reachable += bool(cell['reachable'])
                assumed += 'height_only_assumed' in cell.get('quality_flags', ())
    unknown = sum(reasons.values())
    eligible = known + unknown
    return {'total_points':eligible+excluded,'evaluable':eligible,'known':known,
            'assumed':assumed,'unknown':unknown,'unknown_reasons':dict(sorted(reasons.items())),
            'excluded':excluded,'excluded_reasons':{'source_location':excluded} if excluded else {},
            'reachable':reachable,'known_fraction':known/eligible if eligible else None,
            'reachable_fraction':reachable/known if known else None}
