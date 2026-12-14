"""Bounded official-source acquisition adapters for classification layers.
Network access is confined to explicit EDE jobs; normalized GeoJSON is frozen.
"""
import gzip
import hashlib
import io
import json
import math
import re
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlsplit
from .classification_layers import register, MAX_BYTES, MAX_FEATURES, WORLD_COVER

GSI_URL='https://cyberjapandata.gsi.go.jp/xyz/optimal_bvmap-v1/optimal_bvmap-v1.pmtiles'
GSI_DOC='https://github.com/gsi-cyberjapan/optimal_bvmap'
GSI_TERMS='https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html'
WC_DOC='https://esa-worldcover.org/en/data-access'
WC_BASE='https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/'


def area(value):
    if not isinstance(value,(list,tuple)) or len(value)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in value):raise ValueError('Invalid bounds')
    w,s,e,n=value
    if not (-180<=w<e<=180 and -85<=s<n<=85 and e-w<=1 and n-s<=1):raise ValueError('Select local bounds no larger than one degree')
    return w,s,e,n


class RangeSource:
    """Reject a full-file response; pin strong ETag or Last-Modified across requests."""
    def __init__(self,url,check=lambda:None):
        self.url=url;self.check=check;self.etag=None;self.modified=None;self.total=None;self.bytes=0;self.cache={};self.requests=0
    def __call__(self,offset,length):
        self.check();key=(offset,length)
        if key in self.cache:return self.cache[key]
        if not (0<=offset and 0<length<=16*1024**2) or self.bytes+length>64*1024**2 or self.requests>=2000:raise ValueError('PMTiles range budget exceeded')
        headers={'Range':f'bytes={offset}-{offset+length-1}','Accept-Encoding':'identity','User-Agent':'AFP-Lab classification research'}
        if self.etag:headers['If-Match']=self.etag
        elif self.modified:headers['If-Unmodified-Since']=self.modified
        with urlopen(Request(self.url,headers=headers),timeout=30) as r:
            if r.status!=206 or urlsplit(r.geturl()).netloc!=urlsplit(self.url).netloc:raise ValueError('PMTiles server does not support safe Range requests; no full download attempted')
            cr=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers.get('Content-Range',''))
            if not cr or tuple(map(int,cr.groups()[:2]))!=(offset,offset+length-1):raise ValueError('Unexpected PMTiles Content-Range')
            etag=r.headers.get('ETag');modified=r.headers.get('Last-Modified');total=int(cr.group(3))
            if etag and etag.startswith('W/'):etag=None
            if self.total is None:
                if not etag and not modified:raise ValueError('PMTiles server provides no revision validator')
                self.total=total;self.etag=etag;self.modified=modified
            elif total!=self.total or (self.etag and etag!=self.etag) or (not self.etag and modified!=self.modified):raise ValueError('PMTiles source changed during acquisition')
            data=r.read(length+1)
            if len(data)!=length:raise ValueError('Truncated PMTiles range')
        self.requests+=1;self.bytes+=length;self.cache[key]=data
        return data


def tile_range(bounds,z=16):
    w,s,e,n=area(bounds);N=2**z
    def x(lon):return max(0,min(N-1,int((lon+180)/360*N)))
    def y(lat):return max(0,min(N-1,int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*N)))
    tiles=[(z,i,j) for i in range(x(w),x(e)+1) for j in range(y(n),y(s)+1)]
    if len(tiles)>128:raise ValueError('Select a smaller area (at most 128 z16 tiles)')
    return tiles


def fetch_gsi(store,bounds,layer_id,check,progress):
    try:
        from pmtiles.reader import Reader
        from pmtiles.tile import Compression,TileType
        import mapbox_vector_tile
        from shapely.geometry import shape,mapping,box
        from shapely.ops import transform
    except ImportError as exc:raise ValueError('Install classification dependencies: python -m pip install pmtiles mapbox-vector-tile shapely pyproj') from exc
    tiles=tile_range(bounds);source=RangeSource(GSI_URL,check);reader=Reader(source);header=reader.header()
    if header['tile_type']!=TileType.MVT or header['max_zoom']<16 or header['internal_compression']!=Compression.GZIP:raise ValueError('Unsupported GSI PMTiles format')
    features=[];receipts=[];roi=box(*area(bounds));n=2**16
    for index,(z,x,y) in enumerate(tiles):
        check();progress('classification',index/len(tiles),f'GSI BldA {index+1}/{len(tiles)}')
        raw=reader.get(z,x,y)
        if raw is None:
            receipts.append({'tile':[z,x,y],'state':'no_tile'});continue
        receipts.append({'tile':[z,x,y],'sha256':hashlib.sha256(raw).hexdigest()})
        if header['tile_compression']==Compression.GZIP:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:data=f.read(32*1024**2+1)
        elif header['tile_compression']==Compression.NONE:data=raw
        else:raise ValueError('Unsupported GSI tile compression')
        if len(data)>32*1024**2:raise ValueError('Decoded tile exceeds budget')
        decoded=mapbox_vector_tile.decode(data,default_options={'y_coord_down':True})
        layer=decoded.get('BldA')
        if not layer:continue
        extent=layer['extent']
        def coord(a,b,c=None):
            # shapely.ops.transform can call with arrays or scalars; request scalar fallback.
            if not isinstance(a,(int,float)):raise TypeError
            lon=(x+a/extent)/n*360-180;lat=math.degrees(math.atan(math.sinh(math.pi*(1-2*(y+b/extent)/n))))
            return lon,lat
        for i,f in enumerate(layer['features']):
            g=shape(f['geometry'])
            if g.geom_type not in ('Polygon','MultiPolygon'):continue
            if not g.is_valid:g=g.buffer(0)
            g=g.intersection(box(0,0,extent,extent))
            if g.is_empty:continue
            g=transform(coord,g).intersection(roi)
            parts=list(g.geoms) if hasattr(g,'geoms') and g.geom_type!='MultiPolygon' else [g]
            for j,p in enumerate(parts):
                if p.geom_type not in ('Polygon','MultiPolygon') or p.is_empty or not p.is_valid:continue
                props=f.get('properties',{});fid=f'{z}/{x}/{y}/{i}/{j}'
                features.append({'type':'Feature','id':fid,'geometry':mapping(p),'properties':{'class':'building','original_class':props.get('vt_code','BldA'),'tile_feature_id':f.get('id')}})
                if len(features)>MAX_FEATURES:raise ValueError('Building feature limit exceeded')
    if not any('sha256' in r for r in receipts):raise ValueError('No GSI tiles obtained for the requested area')
    check();progress('classification',.99,'Registering immutable building layer')
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/'buildings.geojson';p.write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False,allow_nan=False),encoding='utf-8')
        doc=register(store,p,layer_id=layer_id,role='building_footprint',label='GSI BldA (PMTiles z16)',source=GSI_URL,
                     license='GSI terms: '+GSI_TERMS,acquisition_period=source.modified or 'Provider revision ETag '+source.etag,
                     source_details={'source_profile':'gsi-optimal-bvmap-pmtiles-blda-v1','documentation':GSI_DOC,'etag':source.etag,'last_modified':source.modified,'bounds':list(bounds),'zoom':16,'tiles':receipts,'tile_clipping':'clip to tile and requested bounds; contiguous building runs may merge adjacent footprints','data_date':'Not inferred from HTTP date; see provider documentation'})
    return [doc]


def worldcover_names(bounds):
    w,s,e,n=area(bounds)
    out=[]
    for lat in range(3*math.floor(s/3),3*math.floor(math.nextafter(n,-math.inf)/3)+1,3):
        for lon in range(3*math.floor(w/3),3*math.floor(math.nextafter(e,-math.inf)/3)+1,3):
            tile=f'{"N" if lat>=0 else "S"}{abs(lat):02d}{"E" if lon>=0 else "W"}{abs(lon):03d}'
            out.append(tile)
    return out


def fetch_worldcover(store,bounds,layer_id,check,progress,*,max_download_bytes=512*1024**2):
    if type(max_download_bytes) is not int or not 0<max_download_bytes<=512*1024**2:raise ValueError('Invalid WorldCover download budget')
    names=worldcover_names(bounds);docs=[];downloaded=0
    with tempfile.TemporaryDirectory() as td:
        for i,tile in enumerate(names):
            check();url=WC_BASE+f'ESA_WorldCover_10m_2021_v200_{tile}_Map.tif';p=Path(td)/(tile+'.tif');progress('classification',i/len(names),'WorldCover '+tile)
            with urlopen(Request(url,headers={'Accept-Encoding':'identity','User-Agent':'AFP-Lab classification research'}),timeout=60) as r, p.open('wb') as f:
                if r.status!=200 or urlsplit(r.geturl()).netloc!=urlsplit(url).netloc:raise ValueError('Unexpected WorldCover download response')
                size=0;etag=r.headers.get('ETag');modified=r.headers.get('Last-Modified')
                while True:
                    check();block=r.read(1024*1024)
                    if not block:break
                    size+=len(block);downloaded+=len(block)
                    if size>MAX_BYTES or downloaded>max_download_bytes:raise ValueError('WorldCover acquisition exceeds byte budget')
                    f.write(block)
            check();doc=register(store,p,layer_id=(layer_id+'-'+tile.lower()),role='land_cover',label='ESA WorldCover 2021 '+tile,
                     source=url,license='CC BY 4.0; '+WC_DOC,acquisition_period='2021 v200',code_map=WORLD_COVER,
                     source_details={'source_profile':'esa-worldcover-2021-v200','etag':etag,'last_modified':modified,'documentation':WC_DOC,'classification_rule':'10 tree cover / 95 mangroves only; other codes unknown as obstacles'})
            docs.append(doc);p.unlink()
    return docs
