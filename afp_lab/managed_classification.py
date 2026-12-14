"""Native-unit cache for the two optional regional classification providers.

Building fragments retain the full z16 tile; no acquisition is clipped to the
calculation AOI. A GSI generation is pinned by its archive validator. WorldCover
uses its immutable 2021 v200 product tiles and can reuse verified registrations.
The existing classification layer reader and RF algorithms are unchanged.
"""
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re
import tempfile

from . import classification_sources as providers
from . import classification_layers as layers
from .ede_job_io import atom, read
from .ede_catalog import tile_bbox

BUILDING = 'gsi-optimal-bvmap-pmtiles-blda-v1'
LAND = 'esa-worldcover-2021-v200'
PROVIDERS = {
    'building': dict(id=BUILDING, label='GSI BldA (z16)', source=providers.GSI_URL,
                     terms_url=providers.GSI_TERMS, documentation=providers.GSI_DOC,
                     unit='z16 tile', license='GSI terms'),
    'land_cover': dict(id=LAND, label='ESA WorldCover 2021 v200 (10 m)',
                       source=providers.WC_BASE, terms_url=providers.WC_DOC,
                       documentation=providers.WC_DOC, unit='3-degree product tile', license='CC BY 4.0'),
}
ROLES = tuple(PROVIDERS)
VERSION = 1
MAX_WC_BYTES = 512 * 1024**2


def selection(value=None):
    if value is None:
        return {role: p['id'] for role, p in PROVIDERS.items()}
    if not isinstance(value, dict) or set(value) != set(ROLES):
        raise ValueError('Expected building and land_cover source selections')
    for role in ROLES:
        if value[role] not in (None, PROVIDERS[role]['id']):
            raise ValueError('Unsupported classification source: ' + role)
    return dict(value)


def cache(explorer):
    return explorer.root / 'managed-classification'


def requested(role, bounds):
    if role == 'building':
        return [tuple(v) for v in providers.tile_range(bounds)]
    return providers.worldcover_names(bounds)


def generation(explorer):
    try:
        g = read(cache(explorer) / 'gsi' / 'active.json')
        if g.get('version') != VERSION or g.get('source') != providers.GSI_URL:
            return None
        if not isinstance(g.get('total'), int) or g['total'] <= 0 or not (g.get('etag') or g.get('last_modified')):
            return None
        return g
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def tile_path(explorer, gen, tile):
    return cache(explorer) / 'gsi' / layers.digest(gen) / ('-'.join(map(str, tile)) + '.json')


def tile_record(explorer, gen, tile):
    if not gen:
        return None
    try:
        path = tile_path(explorer, gen, tile)
        if path.stat().st_size > layers.MAX_BYTES:
            return None
        obj = read(path)
        body = obj['record']
        if (obj['digest'] != layers.digest(body) or body['generation'] != layers.digest(gen)
                or body['tile'] != list(tile) or body['state'] not in ('present', 'no_tile')
                or not isinstance(body['features'], list) or len(body['features']) > layers.MAX_FEATURES):
            return None
        if body['state'] == 'present':
            if not isinstance(body.get('raw_sha256'), str) or not re.fullmatch('[a-f0-9]{64}', body['raw_sha256']):
                return None
        elif body['features'] or body.get('raw_sha256') is not None:
            return None
        return obj
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def tile_features(raw, tile, compression):
    """Decode BldA using the existing PMTiles adapter's WGS84/tile clipping rules."""
    from pmtiles.tile import Compression
    import mapbox_vector_tile
    from shapely.geometry import shape, mapping, box
    from shapely.ops import transform
    if compression == Compression.GZIP:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            data = f.read(32*1024**2 + 1)
    elif compression == Compression.NONE:
        data = raw
    else:
        raise ValueError('Unsupported GSI tile compression')
    if len(data) > 32*1024**2:
        raise ValueError('Decoded tile exceeds budget')
    decoded = mapbox_vector_tile.decode(data, default_options={'y_coord_down': True})
    blda = decoded.get('BldA')
    if not blda:
        return []
    z, x, y = tile
    extent = blda['extent']; n = 2**z
    if not isinstance(extent, int) or extent <= 0:
        raise ValueError('Invalid BldA tile extent')
    def coord(a, b, c=None):
        if not isinstance(a, (int, float)):
            raise TypeError
        return ((x+a/extent)/n*360-180,
                math.degrees(math.atan(math.sinh(math.pi*(1-2*(y+b/extent)/n)))))
    out = []
    for i, f in enumerate(blda['features']):
        g = shape(f['geometry'])
        if g.geom_type not in ('Polygon', 'MultiPolygon'):
            continue
        if not g.is_valid:
            g = g.buffer(0)
        g = g.intersection(box(0, 0, extent, extent))
        if g.is_empty:
            continue
        g = transform(coord, g)
        parts = list(g.geoms) if hasattr(g, 'geoms') and g.geom_type != 'MultiPolygon' else [g]
        for j, part in enumerate(parts):
            if part.geom_type not in ('Polygon', 'MultiPolygon') or part.is_empty or not part.is_valid:
                continue
            out.append({'type':'Feature', 'id':f'{z}/{x}/{y}/{i}/{j}', 'geometry':mapping(part),
                        'properties':{'class':'building', 'original_class':f.get('properties',{}).get('vt_code','BldA'),
                                      'tile_feature_id':f.get('id')}})
            if len(out) > layers.MAX_FEATURES:
                raise ValueError('Building feature limit exceeded')
    return out


def open_gsi(check):
    try:
        from pmtiles.reader import Reader
        from pmtiles.tile import Compression, TileType
    except ImportError as exc:
        raise ValueError('Install classification dependencies: pmtiles mapbox-vector-tile shapely pyproj') from exc
    source = providers.RangeSource(providers.GSI_URL, check)
    reader = Reader(source); header = reader.header()
    if (header['tile_type'] != TileType.MVT or header['max_zoom'] < 16
            or header['internal_compression'] != Compression.GZIP):
        raise ValueError('Unsupported GSI PMTiles format')
    gen = dict(version=VERSION, source=providers.GSI_URL, etag=source.etag,
               last_modified=source.modified, total=source.total)
    if not gen['total'] or not (gen['etag'] or gen['last_modified']):
        raise ValueError('GSI archive revision is not pinned')
    return gen, reader, header['tile_compression']


def gsi_records(explorer, gen, tiles, check):
    out = {}
    for tile in tiles:
        check(); record = tile_record(explorer, gen, tile)
        if record:
            out[tile] = record
    return out


def fetch_gsi_missing(explorer, tiles, check, progress):
    """Do not mix archive generations in one snapshot, including on expansion."""
    if explorer.offline:
        raise ValueError('Planner offline: classification acquisition is disabled')
    old = generation(explorer)
    gen, reader, compression = open_gsi(check)
    records = gsi_records(explorer, gen, tiles, check)
    # Keep old cache until the new generation has at least one complete receipt.
    # If the source changed, retrieve the whole requested set from the new version.
    changed = old is not None and old != gen
    active = cache(explorer) / 'gsi' / 'active.json'
    if records:
        atom(active, gen)
    new = 0
    for i, tile in enumerate(tiles):
        check(); progress('classification-building', i/max(1,len(tiles)),
                          f'GSI BldA {i+1}/{len(tiles)}; cached {len(records)-new}, new {new}'
                          + ('; archive revision changed' if changed else ''))
        if tile in records:
            continue
        raw = reader.get(*tile); check()
        body = dict(generation=layers.digest(gen),tile=list(tile),state='no_tile' if raw is None else 'present',
                    raw_sha256=None if raw is None else hashlib.sha256(raw).hexdigest(),
                    features=[] if raw is None else tile_features(raw,tile,compression))
        obj = {'record':body, 'digest':layers.digest(body)}
        atom(tile_path(explorer, gen, tile), obj)
        atom(active, gen)
        records[tile] = obj; new += 1
    return new, changed


def gsi_snapshot(explorer, gen, records, check, progress):
    present = [r for r in records.values() if r['record']['state']=='present']
    if not present:
        return []
    # One immutable layer per requested tile subset, not one reference per tile.
    key = layers.digest({'version':VERSION,'generation':gen,'tiles':[r['digest'] for _,r in sorted(records.items())]})
    index = cache(explorer) / 'gsi-snapshots' / (key+'.json')
    try:
        cached_ref = read(index)
        doc,_ = layers.load(explorer.store, cached_ref, verify=True)
        if doc.get('source_details',{}).get('managed_snapshot_key') == key:
            return [doc]
    except (OSError, ValueError, TypeError, KeyError):
        pass
    features=[]; receipts=[]; bounds=[]
    for tile, obj in sorted(records.items()):
        check(); body=obj['record']; features.extend(body['features'])
        if len(features)>layers.MAX_FEATURES:
            raise ValueError('Building feature limit exceeded; choose a smaller area')
        receipts.append({'tile':list(tile),'state':body['state'],'sha256':body['raw_sha256'],'cache_sha256':obj['digest']})
        bounds.append(tile_bbox(*tile))
    progress('classification-building',None,'Registering immutable full-tile building layer')
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/'buildings.geojson'
        path.write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False,allow_nan=False),encoding='utf-8')
        check()
        doc=layers.register(explorer.store,path,layer_id='managed-gsi-buildings',role='building_footprint',
                            label='GSI BldA (managed full z16 tiles)',source=providers.GSI_URL,
                            license='GSI terms: '+providers.GSI_TERMS,
                            acquisition_period=gen['last_modified'] or 'Provider revision ETag '+gen['etag'],
                            source_details={'source_profile':BUILDING,'documentation':providers.GSI_DOC,
                                'generation':gen,'managed_snapshot_key':key,'tiles':receipts,
                                'bounds':[min(b[0] for b in bounds),min(b[1] for b in bounds),max(b[2] for b in bounds),max(b[3] for b in bounds)],
                                'tile_clipping':'full native tile; no AOI clipping',
                                'data_date':'Not inferred from HTTP date; see provider documentation'})
    atom(index,ref(doc))
    return [doc]


def wc_url(name):
    return providers.WC_BASE+f'ESA_WorldCover_10m_2021_v200_{name}_Map.tif'


def ref(doc):
    return {k:doc[k] for k in ('layer_id','revision_sha256')}


def wc_matches(doc, name):
    # A manually cropped raster must not count as a full product tile even if
    # someone copied its source metadata. Small georeferencing roundoff is OK.
    w,s,_,_=wc_inner_bounds(name)
    expected=[w-1,s-1,w+2,s+2]
    bounds=doc.get('inspection',{}).get('bounds_wgs84')
    full=isinstance(bounds,list) and len(bounds)==4 and all(
        isinstance(a,(int,float)) and math.isfinite(a) and abs(a-b)<=.001 for a,b in zip(bounds,expected))
    return (full and doc.get('role')=='land_cover' and doc.get('source')==wc_url(name)
            and doc.get('code_map')==layers.WORLD_COVER and doc.get('acquisition_period')=='2021 v200'
            and doc.get('source_details',{}).get('source_profile')==LAND)


def wc_records(explorer, names, check, *, verify):
    # The existing manual WorldCover adapter stores the entire product tile, so
    # those registrations are eligible as well. Arbitrary local rasters are not.
    docs = layers.list_layers(explorer.store); out={}
    for name in names:
        check()
        for doc in docs:
            if not wc_matches(doc,name):
                continue
            try:
                actual,_=layers.load(explorer.store,ref(doc),verify=verify)
                if wc_matches(actual,name):
                    out[name]=actual;break
            except (OSError,ValueError,TypeError,KeyError):
                continue
    return out


def wc_inner_bounds(name):
    m=re.fullmatch(r'([NS])(\d{2})([EW])(\d{3})',name)
    if not m:
        raise ValueError('Invalid WorldCover product tile')
    s,lat,w,lon=m.groups();lat=int(lat)*(-1 if s=='S' else 1);lon=int(lon)*(-1 if w=='W' else 1)
    # Interior subset enumerates exactly this full product tile, not a crop.
    return [lon+1,lat+1,lon+1.1,lat+1.1]


def fetch_wc_missing(explorer,names,records,check,progress):
    if explorer.offline:
        raise ValueError('Planner offline: classification acquisition is disabled')
    total=0;new=0
    for i,name in enumerate(names):
        check();progress('classification-land-cover',i/max(1,len(names)),f'WorldCover {name}; {i+1}/{len(names)}')
        if name in records:
            continue
        if total>=MAX_WC_BYTES:
            raise ValueError('WorldCover acquisition exceeds byte budget')
        docs=providers.fetch_worldcover(explorer.store,wc_inner_bounds(name),'managed-worldcover',check,
                                       lambda _phase,fraction,message: progress('classification-land-cover', (i+(fraction or 0))/max(1,len(names)),message),
                                       max_download_bytes=MAX_WC_BYTES-total)
        matching=[doc for doc in docs if wc_matches(doc,name)]
        if len(matching)!=1:
            raise ValueError('WorldCover product tile did not register as expected')
        actual,path=layers.load(explorer.store,ref(matching[0]),verify=True)
        total+=path.stat().st_size;records[name]=actual;new+=1
    return new


def role_status(explorer,role,selected,bounds,check):
    if selected is None:
        return dict(enabled=False,required=0,cached=0,known_absent=0,missing=0,issue=None)
    try:
        units=requested(role,bounds)
    except ValueError as exc:
        return dict(enabled=True,required=0,cached=0,known_absent=0,missing=0,issue=str(exc))
    if role=='building':
        records=gsi_records(explorer,generation(explorer),units,check)
        absent=sum(r['record']['state']=='no_tile' for r in records.values())
        cached=len(records)-absent
    else:
        cached=len(wc_records(explorer,units,check,verify=False));absent=0
    return dict(enabled=True,required=len(units),cached=cached,known_absent=absent,
                missing=len(units)-cached-absent,issue=None)


def status(explorer,chosen,bounds,check,progress):
    out={}
    for role in ROLES:
        check();progress('classification-status',None,role)
        out[role]=role_status(explorer,role,chosen[role],bounds,check)
    return out


def prepare(explorer,chosen,bounds,mode,check,progress):
    """Return actual immutable refs and honest incomplete-data notices."""
    documents=[]; summaries={}; warnings=[]
    for role in ROLES:
        check();row=role_status(explorer,role,chosen[role],bounds,check)
        row.update(downloaded=0,used=0);summaries[role]=row
        if not row['enabled']:
            continue
        if row['issue']:
            warnings.append(role+': '+row['issue']);continue
        units=requested(role,bounds)
        try:
            if role=='building':
                gen=generation(explorer);records=gsi_records(explorer,gen,units,check)
                if mode=='download' and len(records)<len(units):
                    try:
                        new,changed=fetch_gsi_missing(explorer,units,check,progress)
                        row['downloaded']=new
                        if changed:
                            row['archive_revision_changed']=True
                    except (OSError,ValueError,RuntimeError,ImportError) as exc:
                        check();row['downloaded']=None;warnings.append(role+': '+str(exc)[:500])
                    gen=generation(explorer);records=gsi_records(explorer,gen,units,check)
                absent=sum(r['record']['state']=='no_tile' for r in records.values())
                row.update(cached=len(records)-absent,known_absent=absent,missing=len(units)-len(records))
                docs=gsi_snapshot(explorer,gen,records,check,progress)
                row['used']=row['cached'] if docs else 0
                documents.extend(docs)
            else:
                records=wc_records(explorer,units,check,verify=True)
                if mode=='download' and len(records)<len(units):
                    try:
                        row['downloaded']=fetch_wc_missing(explorer,units,records,check,progress)
                    except (OSError,ValueError,RuntimeError,ImportError) as exc:
                        check();row['downloaded']=None;warnings.append(role+': '+str(exc)[:500])
                row.update(cached=len(records),known_absent=0,missing=len(units)-len(records),used=len(records))
                documents.extend(records[name] for name in units if name in records)
        except (OSError,ValueError,RuntimeError,ImportError) as exc:
            check();row['issue']=str(exc)[:500];warnings.append(role+': '+row['issue'])
        if row['used']<row['required']:
            warnings.append(f"{role}: {row['used']}/{row['required']} requested units available for calculation; unclassified obstacles use the selected unknown policy")
    refs=layers.normalize_refs([ref(doc) for doc in documents])
    return {'references':refs,'layers':documents,'roles':summaries,'warnings':warnings}
