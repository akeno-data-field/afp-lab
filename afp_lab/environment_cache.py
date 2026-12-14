"""Managed paired-source acquisition for a geographic AOI, independent of RF grid.

The Explorer remains the owner of originals and their receipts. A calculation
materializes an immutable, automatically named registered revision, never a
mutable mosaic or a mixed-source fallback.
"""
from collections import defaultdict
from datetime import datetime, timezone
import os
import shutil
import tempfile

from . import ede_catalog as catalog
from .ede_job_io import atom, read
from .environment_explorer import review_metadata
from .raster_surface import load_manifest, public_snapshot
from .surface_quality import digest, policy

SNAPSHOT_VERSION = 2
ROLES = ('ground', 'surface')


def sources(explorer):
    result = []
    for p in explorer.profiles():
        d = p['data']
        if not d.get('review_metadata'):
            continue  # explicit vertical review remains a manual workflow
        result.append({k: d[k] for k in ('source_id', 'label', 'source', 'license', 'license_url', 'review_metadata')}
                      | {'profile_sha256': digest(p)})
    return result


def receipt_key(profile, asset):
    # Same key as Explorer.download; share the cache without migration.
    return digest({'profile': profile, 'role': asset['role'], 'id': asset['asset_id'], 'url': asset['url']})


def receipt(explorer, profile, asset, *, verify=False):
    path = explorer.root / 'receipts' / (receipt_key(profile, asset) + '.json')
    try:
        e = read(path)
        if (e.get('profile') != profile or any(e.get('asset', {}).get(k) != asset[k]
                for k in ('role', 'asset_id', 'url', 'format'))):
            return None
        if verify:
            explorer.blob_path(e)
        else:
            # Fast on-disk status. Revalidate hash before any use.
            from .environment_explorer import filename
            import re
            if not re.fullmatch(r'[0-9a-f]{64}', e['sha256']):
                return None
            blob = explorer.root / 'blobs' / e['sha256'] / filename(e['name'])
            if not blob.is_file() or blob.stat().st_size != e['bytes']:
                return None
        return e
    except (OSError, ValueError, KeyError, TypeError):
        return None


def pairs(assets):
    by_id = defaultdict(lambda: defaultdict(list))
    for a in assets:
        by_id[a['asset_id']][a['role']].append(a)
    # Do not guess correspondence when IDs are ambiguous or unmatched.
    return [tuple(group[r][0] for r in ROLES) for _, group in sorted(by_id.items())
            if all(len(group[r]) == 1 for r in ROLES)]


def rect_fraction(bounds, rectangles):
    """Approximate footprint coverage: union of clipped WGS84 rectangles.

    This is not native valid-pixel coverage, nor percentage of successful links.
    Longitude/latitude area ratio is appropriate as a local bounding-box proxy.
    """
    w, s, e, n = bounds
    rects = []
    for a, b, c, d in rectangles:
        a, b, c, d = max(w,a), max(s,b), min(e,c), min(n,d)
        if a < c and b < d:
            rects.append((a,b,c,d))
    xs = sorted({x for a,b,c,d in rects for x in (a,c)})
    area = 0.0
    for x0, x1 in zip(xs, xs[1:]):
        intervals = sorted((b,d) for a,b,c,d in rects if a <= x0 and c >= x1)
        if not intervals:
            continue
        lo, hi = intervals[0]
        length = 0.0
        for b,d in intervals[1:]:
            if b <= hi:
                hi = max(hi,d)
            else:
                length += hi-lo
                lo,hi=b,d
        area += (x1-x0)*(length+hi-lo)
    return min(1.0, max(0.0, area/((e-w)*(n-s))))


def _write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.index-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def status(explorer, args, check, progress):
    """Use cached source indexes, fetch only missing indexes (unless refresh)."""
    p = explorer.profile(args['source_id'])
    if not p['data'].get('review_metadata'):
        raise ValueError('Source requires manual vertical review in Explorer')
    area = catalog.bbox(args['bounds'])
    index_stats = {'cached': 0, 'fetched': 0, 'oldest_cached_at': None}
    refresh = args.get('refresh') is True
    def get(url, hosts, limit):
        check(); progress('catalog', None, url)
        # Validate the URL even for a local index-cache hit.
        catalog.url(url, hosts)
        key = digest({'profile': p, 'url': url})
        path = explorer.root / 'managed-index' / (key + '.bin')
        if path.is_file() and (explorer.offline or not refresh):
            if path.stat().st_size > limit:
                raise ValueError('Cached index exceeds size limit')
            when = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            old = index_stats['oldest_cached_at']
            index_stats['oldest_cached_at'] = min(old, when) if old else when
            index_stats['cached'] += 1
            return path.read_bytes()
        if explorer.offline:
            raise ValueError('Index not cached (offline)')
        data = (explorer.fetcher(url, hosts, limit, cancel=check) if explorer.fetcher is catalog.fetch
                else explorer.fetcher(url, hosts, limit))
        check()
        if len(data) > limit:
            raise ValueError('Index exceeds size limit')
        _write_bytes(path, data); index_stats['fetched'] += 1
        return data
    snap = catalog.query(p, area, get)
    check()
    assets = snap['assets']
    paired = pairs(assets)
    on_disk = {receipt_key(p,a): bool(receipt(explorer,p,a)) for a in assets}
    cached = lambda a: on_disk[receipt_key(p,a)]
    stats = {}
    for role in ROLES:
        rr = [a for a in assets if a['role']==role]
        cc = [a for a in rr if cached(a)]
        stats[role] = {'available':len(rr),'cached':len(cc),
                       'published_footprint_fraction':rect_fraction(area,[a['bounds'] for a in rr]),
                       'cached_footprint_fraction':rect_fraction(area,[a['bounds'] for a in cc])}
    plan = {'format':'afp-ede-download-plan','schema_version':1,'profile':p,'catalog':snap}
    key = explorer.new('plans',plan)
    return {'plan_id':key,'plan_sha256':digest(plan),'bounds':area,'source_id':p['data']['source_id'],
            'roles':stats,'pairs':len(paired),'cached_pairs':sum(all(cached(a) for a in pair) for pair in paired),
            'unpaired_assets':len(assets)-2*len(paired),'warnings':snap['warnings'],
            'index':index_stats,'offline':explorer.offline,'completeness':snap['completeness'],
            'assets':[{'role':a['role'],'asset_id':a['asset_id'],'bounds':a['bounds'],'cached':cached(a)} for a in assets]}


def prepare(explorer, args, check, progress):
    plan = explorer.get('plans',args['plan_id'])
    if digest(plan)!=args.get('plan_sha256'):
        raise ValueError('Download plan changed')
    p = catalog.validate_profile(plan['profile'])
    if not p['data'].get('review_metadata'):
        raise ValueError('Source requires manual vertical review')
    mode = args.get('mode')
    if mode not in ('cached','download'):
        raise ValueError('Choose cached or download')
    if args.get('accept_policy') is not True:
        raise ValueError('Confirm the source review and quality policy')
    pol = policy(args.get('quality_policy') if args.get('quality_policy') is not None else {'id':'clamp-v1'})
    paired = pairs(plan['catalog']['assets'])
    chosen = []; entries = []; reused = 0; downloaded = 0
    for i,pair in enumerate(paired):
        check(); progress('cache-check',i/max(1,len(paired)),pair[0]['asset_id'])
        es = [receipt(explorer,p,a,verify=True) for a in pair]
        if mode=='cached' and not all(es):
            continue
        chosen.extend(pair); entries.extend(es)
    if mode=='cached' and args.get('require_all_cached') is True and len(chosen)!=2*len(paired):
        raise ValueError('Cached assets changed during verification; check the acquisition status again before using partial data.')
    if not chosen:
        raise ValueError('No complete DEM/DSM pair available. Download missing data or select another source.')
    missing = [a for a,e in zip(chosen,entries) if e is None]
    if missing:
        if mode!='download' or args.get('accept_terms') is not True:
            raise ValueError('Explicitly accept source and distribution terms before downloading')
        if explorer.offline:
            raise ValueError('Missing assets cannot be downloaded in offline mode')
        # Reuse the existing network safety, receipt and cancellation logic.
        sub = {**plan,'catalog':{**plan['catalog'],'assets':missing}}
        key=explorer.new('plans',sub)
        result=explorer.download({'plan_id':key,'plan_sha256':digest(sub),'accept_terms':True},check,progress)
        downloaded=result['downloaded']
        entries=[e if e is not None else receipt(explorer,p,a,verify=True) for a,e in zip(chosen,entries)]
        if not all(entries):
            raise ValueError('A downloaded asset is missing or changed')
        for item in result['inputs']:
            explorer.record('inputs',item['input_id']).unlink(missing_ok=True)
    reused=len(entries)-downloaded
    metadata=review_metadata(entries)
    if not metadata:
        raise ValueError('Paired source review metadata is not verified')
    # Source ID is the stable registry identity; users never name a region.
    key=digest({'version':SNAPSHOT_VERSION,'profile':p,'policy':pol,
                'assets':[{'id':a['asset_id'],'role':a['role'],'url':a['url'],'sha256':e['sha256']} for a,e in zip(chosen,entries)]})
    index=explorer.root/'managed-snapshots'/(key+'.json')
    check(); progress('snapshot',None,'Check registered snapshot')
    try:
        ref=read(index)
        manifest=load_manifest(explorer.store,ref['dataset_id'],ref['revision_sha256'],verify_files=True)
        return {'dataset':public_snapshot(manifest),'downloaded':downloaded,'reused':reused,'snapshot_reused':True,'pairs':len(chosen)//2,'preparation_stats':{'snapshot_reused':True}}
    except (ValueError,OSError,KeyError,TypeError):
        pass
    dataset,stats=explorer.prepare_managed_dataset(chosen,entries,metadata,pol,check,progress)
    atom(index,{'dataset_id':dataset['dataset_id'],'revision_sha256':dataset['revision_sha256']})
    return {'dataset':dataset,'downloaded':downloaded,'reused':reused,'snapshot_reused':False,
            'pairs':len(chosen)//2,'preparation_stats':stats}
