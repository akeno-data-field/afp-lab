"""Immutable optional classification layers. Provider codes are normalized here.
No network during prediction. GeoJSON uses RFC7946 lon/lat; categorical TIFF
retains its native grid and integer codes (nearest cell, no interpolation).
"""
import bisect
import hashlib
import json
import math
import re
import shutil
import tempfile
from collections import OrderedDict
from pathlib import Path

SCHEMA = 'afp-classification-layer-v1'
ALGORITHM = 'classification-path-v1'
CLASSES = ('building', 'vegetation', 'greenhouse', 'unknown_obstacle')
ROLES = ('building_footprint', 'land_cover', 'feature_classification')
MAX_BYTES = 256 * 1024**2
MAX_FEATURES = 100_000
MAX_CUTS = 100_000
WORLD_COVER = {'10':'vegetation','95':'vegetation'}  # trees / mangroves; not all shrubs/crops


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()


def normalize_refs(value):
    if not isinstance(value,list) or len(value)>8: raise ValueError('Expected up to 8 classification layer references')
    out=[]; seen=set()
    for ref in value:
        if (not isinstance(ref,dict) or set(ref)!={'layer_id','revision_sha256'} or
            not isinstance(ref['layer_id'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',ref['layer_id']) or
            not isinstance(ref['revision_sha256'],str) or not re.fullmatch(r'[a-f0-9]{64}',ref['revision_sha256'])): raise ValueError('Invalid classification reference')
        if ref['layer_id'] in seen: raise ValueError('Select only one revision per classification layer')
        seen.add(ref['layer_id']); out.append(dict(ref))
    return sorted(out,key=lambda r:r['layer_id'])


def root(store): return Path(store)/'_classification'


def bounded_text(value,name,limit=3000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit: raise ValueError('Required classification metadata: '+name)
    return value.strip()


def mapping(value):
    if not isinstance(value,dict) or len(value)>4096: raise ValueError('Expected integer code mapping')
    if any(not isinstance(k,str) or not re.fullmatch(r'-?(0|[1-9][0-9]{0,9})',k) or v not in CLASSES[1:] for k,v in value.items()):
        raise ValueError('Land-cover mapping may identify vegetation/greenhouse/unknown, not individual building outlines')
    return dict(value)


def vector_features(path,role):
    from shapely.geometry import shape
    data=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if data.get('type')!='FeatureCollection' or 'crs' in data or not isinstance(data.get('features'),list) or len(data['features'])>MAX_FEATURES:
        raise ValueError('Expected bounded RFC7946 GeoJSON FeatureCollection (WGS84)')
    out=[]
    for i,f in enumerate(data['features']):
        if f.get('type')!='Feature': raise ValueError('Invalid GeoJSON Feature')
        g=shape(f['geometry']); props=f.get('properties') or {}
        if g.geom_type not in ('Polygon','MultiPolygon') or g.is_empty or not g.is_valid or g.has_z:
            raise ValueError('Classification features must be valid 2D polygons; points and lines are not assumed areas')
        w,s,e,n=g.bounds
        if not (-180<=w<=e<=180 and -85<=s<=n<=85) or e-w>180: raise ValueError('Invalid/unsupported feature bounds')
        cls='building' if role=='building_footprint' else props.get('class')
        if cls not in CLASSES: raise ValueError('Explicit common feature class required')
        ident=str(f.get('id',i))[:128]
        original=props.get('original_class',props.get('vt_code',cls))
        out.append((g,cls,ident,str(original)[:128]))
    return out


def inspect(path,role):
    if role=='land_cover':
        import rasterio
        from rasterio.warp import transform_bounds
        with rasterio.open(path) as ds:
            if ds.driver!='GTiff' or ds.count!=1 or ds.crs is None or ds.dtypes[0][0] not in ('i','u') or ds.width*ds.height>2_000_000_000:
                raise ValueError('Classification raster must be one-band integer GeoTIFF with CRS')
            if abs(ds.transform.determinant)<1e-25: raise ValueError('Invalid raster transform')
            return {'bounds_wgs84':list(transform_bounds(ds.crs,'EPSG:4326',*ds.bounds,densify_pts=21)),
                    'crs':str(ds.crs),'dtype':ds.dtypes[0],'width':ds.width,'height':ds.height,'nodata':ds.nodata}
    features=vector_features(path,role)
    if not features: return {'bounds_wgs84':None,'feature_count':0,'crs':'EPSG:4326'}
    bs=[v[0].bounds for v in features]
    return {'bounds_wgs84':[min(b[0] for b in bs),min(b[1] for b in bs),max(b[2] for b in bs),max(b[3] for b in bs)],
            'feature_count':len(features),'crs':'EPSG:4326'}


def register(store,path,*,layer_id,role,label,source,license,acquisition_period,code_map=None,source_details=None):
    path=Path(path)
    if role not in ROLES or not path.is_file() or not 0<path.stat().st_size<=MAX_BYTES: raise ValueError('Classification role or file size invalid')
    normalize_refs([{'layer_id':layer_id,'revision_sha256':'0'*64}])
    meta={k:bounded_text(v,k) for k,v in dict(label=label,source=source,license=license,acquisition_period=acquisition_period).items()}
    cmap=mapping(code_map or {}) if role=='land_cover' else {}
    if role=='land_cover' and not cmap: raise ValueError('Supply categorical code mapping (e.g. WorldCover 2021)')
    info=inspect(path,role)
    # Copy original bytes, never modify existing elevation datasets.
    name='data.tif' if role=='land_cover' else 'data.geojson'
    doc=dict(schema=SCHEMA,layer_id=layer_id,role=role,**meta,algorithm=ALGORITHM,code_map=cmap,asset_sha256=sha(path),asset=name,inspection=info,source_details=source_details or {})
    rev=digest(doc); dest=root(store)/layer_id/rev; dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists():
        stage=Path(tempfile.mkdtemp(prefix='.part-',dir=dest.parent))
        try:
            shutil.copyfile(path,stage/name)
            if sha(stage/name)!=doc['asset_sha256']: raise ValueError('Asset changed during copy')
            (stage/'manifest.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
            try: stage.rename(dest)
            except OSError:
                if not dest.is_dir(): raise
        finally:
            if stage.exists(): shutil.rmtree(stage)
    return load(store,{'layer_id':layer_id,'revision_sha256':rev})[0]


def load(store,ref,verify=True):
    ref=normalize_refs([ref])[0]; folder=root(store)/ref['layer_id']/ref['revision_sha256']
    doc=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    if (doc.get('schema')!=SCHEMA or doc.get('algorithm')!=ALGORITHM or doc.get('layer_id')!=ref['layer_id'] or
        doc.get('role') not in ROLES or doc.get('asset') not in ('data.tif','data.geojson') or digest(doc)!=ref['revision_sha256']):
        raise ValueError('Classification revision changed or unsupported')
    path=folder/doc['asset']
    if not path.is_file() or (verify and sha(path)!=doc['asset_sha256']): raise ValueError('Classification original is missing or changed')
    return {**doc,'revision_sha256':ref['revision_sha256']},path


def list_layers(store):
    out=[]
    for p in sorted(root(store).glob('*/*/manifest.json')):
        try: doc,_=load(store,{'layer_id':p.parent.parent.name,'revision_sha256':p.parent.name},verify=False); out.append(doc)
        except (ValueError,OSError,KeyError): continue
    return out


def evidence(doc,cls,original,feature_id=None):
    return dict(layer_id=doc['layer_id'],revision_sha256=doc['revision_sha256'],source=doc['source'],
                acquisition_period=doc['acquisition_period'],original_class=original,classification=cls,
                **({'feature_id':feature_id} if feature_id is not None else {}))


def line_parts(g):
    if g.is_empty: return
    if g.geom_type in ('LineString','Point'): yield g
    elif hasattr(g,'geoms'):
        for part in g.geoms: yield from line_parts(part)


class VectorLayer:
    def __init__(self,doc,path):
        from shapely.strtree import STRtree
        self.doc=doc; self.rows=vector_features(path,doc['role']); self.tree=STRtree([r[0] for r in self.rows])
        self.ids={id(row[0]):i for i,row in enumerate(self.rows)}  # shapely 1 compatibility
    def intervals(self,lonlat):
        from shapely.geometry import LineString,Point
        line=LineString(lonlat); out=[]
        for item in self.tree.query(line):
            i=self.ids[id(item)] if hasattr(item,'geom_type') else int(item)
            geom,cls,fid,orig=self.rows[i]
            for part in line_parts(geom.intersection(line)):
                t=[line.project(Point(p),normalized=True) for p in part.coords]
                out.append((min(t),max(t),cls,evidence(self.doc,cls,orig,fid)))
                if len(out)>MAX_CUTS: raise ValueError('Classification vector intersection limit exceeded')
        return out
    def close(self): pass


class RasterLayer:
    def __init__(self,doc,path):
        import rasterio
        from pyproj import Transformer
        self.doc=doc; self.ds=rasterio.open(path); self.blocks=OrderedDict()
        try: self.transform=Transformer.from_crs('EPSG:4326',self.ds.crs,always_xy=True)
        except Exception: self.ds.close(); raise
    def close(self): self.blocks.clear(); self.ds.close()
    def cell(self,r,c):
        if not (0<=r<self.ds.height and 0<=c<self.ds.width): return None
        from rasterio.windows import Window
        key=(r//256,c//256)
        if key not in self.blocks:
            rr,cc=key[0]*256,key[1]*256
            self.blocks[key]=self.ds.read(1,window=Window(cc,rr,min(256,self.ds.width-cc),min(256,self.ds.height-rr)),masked=True)
            if len(self.blocks)>32:self.blocks.popitem(last=False)
        else:self.blocks.move_to_end(key)
        v=self.blocks[key][r%256,c%256]
        return None if getattr(v,'mask',False) else int(v)
    def intervals(self,lonlat):
        (x0,y0),(x1,y1)=lonlat; inv=~self.ds.transform
        def p(t):
            v=inv*self.transform.transform(x0+(x1-x0)*t,y0+(y1-y0)*t)
            if not all(math.isfinite(k) for k in v):raise ValueError('Invalid classification projection')
            return v
        # Adaptively linearize transformed path to 0.05 pixel error.
        def split(a,b,u,v,depth):
            probes=[(a+(b-a)*f,p(a+(b-a)*f),f) for f in (.25,.5,.75)]
            if max(abs(w[j]-(u[j]+(v[j]-u[j])*f)) for _,w,f in probes for j in (0,1))<=.05:
                yield a,b,u,v; return
            if depth>=16: raise ValueError('Classification projection tolerance exceeded')
            m,w,_=probes[1]; yield from split(a,m,u,w,depth+1);yield from split(m,b,w,v,depth+1)
        out=[]; count=0
        for a,b,u,v in split(0.,1.,p(0.),p(1.),0):
            cuts={0.,1.}
            for j in (0,1):
                if v[j]==u[j]: continue
                first=max(0,math.floor(min(u[j],v[j]))+1);last=min((self.ds.width,self.ds.height)[j],math.ceil(max(u[j],v[j])))
                if last-first>MAX_CUTS:raise ValueError('Classification raster intersection limit exceeded')
                cuts.update(t for k in range(first,last+1) if 0<(t:=(k-u[j])/(v[j]-u[j]))<1)
            cuts=sorted(cuts);count+=len(cuts)
            if count>MAX_CUTS: raise ValueError('Classification raster intersection limit exceeded')
            for lo,hi in zip(cuts,cuts[1:]):
                m=(lo+hi)/2; c,r=(math.floor(u[j]+(v[j]-u[j])*m) for j in (0,1))
                val=self.cell(r,c);cls=self.doc['code_map'].get(str(val),'unknown_obstacle')
                ev=evidence(self.doc,cls,'nodata_or_outside' if val is None else val)
                out.append((a+(b-a)*lo,a+(b-a)*hi,cls,ev))
        return out


class ClassificationPath:
    """Overlay feature and categorical intervals using a sweep. Unknown remains evidence, not clear sky."""
    def __init__(self,raw,d):
        self.distance=d; events={0.:[[],[]],d:[[],[]]}; self.rows=[];self.contacts={}
        for a,b,cls,ev in raw:
            a=max(0.,min(d,a*d)); b=max(0.,min(d,b*d))
            if b<=a:
                self.contacts.setdefault(a,[]).append((cls,ev));continue
            i=len(self.rows);self.rows.append((cls,ev));events.setdefault(a,[[],[]])[0].append(i);events.setdefault(b,[[],[]])[1].append(i)
            if len(self.rows)>MAX_CUTS:raise ValueError('Classification path too complex')
        self.cuts=sorted(events);self.decisions=[];active=set()
        for a in self.cuts[:-1]:
            starts,ends=events[a];active.difference_update(ends);active.update(starts)
            self.decisions.append(self.choose([self.rows[i] for i in sorted(active)]))
    @staticmethod
    def choose(rows):
        priority={'building':0,'greenhouse':1,'vegetation':2,'unknown_obstacle':3}
        ordered=sorted(rows,key=lambda v:priority[v[0]])
        cls=ordered[0][0] if ordered else 'unknown_obstacle'
        ev=[x[1] for x in ordered]
        return dict(cls=cls,evidence=ev,conflict_flags=['classification_conflict'] if len({x[0] for x in rows if x[0]!='unknown_obstacle'})>1 else [])
    def at(self,s,contact=False):
        i=max(0,min(len(self.decisions)-1,bisect.bisect_right(self.cuts,s)-1));v=self.decisions[i]
        if contact:
            extra=self.contacts.get(s,[])
            if i>0 and self.cuts[i]==s:extra=extra+[(e['classification'],e) for e in self.decisions[i-1]['evidence']]
            if extra:return self.choose([(e['classification'],e) for e in v['evidence']]+extra)
        return v
    def split(self,intervals):
        for a,b,g,top in intervals:
            k=bisect.bisect_right(self.cuts,a);j=bisect.bisect_left(self.cuts,b)
            cuts=[a,*self.cuts[k:j],b]
            for lo,hi in zip(cuts,cuts[1:]):yield lo,hi,g,top,self.at((lo+hi)/2)


class ClassificationContext:
    def __init__(self,store,refs):
        self.layers=[]
        try:
            for ref in normalize_refs(refs):
                doc,path=load(store,ref)
                self.layers.append(RasterLayer(doc,path) if doc['role']=='land_cover' else VectorLayer(doc,path))
        except Exception:
            self.close();raise
    def close(self):
        for layer in self.layers:layer.close()
        self.layers.clear()
    def snapshot(self):return [l.doc for l in self.layers]
    def path(self,a,b,lat0,lon0,d):
        radius=6371008.8;scale=radius*math.cos(math.radians(lat0))
        line=[(lon0+math.degrees(n['x']/scale),lat0+math.degrees(n['y']/radius)) for n in (a,b)]
        raw=[]
        for layer in self.layers:
            raw.extend(layer.intervals(line))
            if len(raw)>MAX_CUTS:raise ValueError('Classification path budget exceeded')
        return ClassificationPath(raw,d)


def preview(store,ref,bounds):
    """Bounded display-only preview; never used as a prediction input."""
    from .classification_sources import area
    from shapely.geometry import box,mapping as geo_mapping
    bounds=area(bounds);doc,path=load(store,ref);roi=box(*bounds);features=[]
    if doc['role']!='land_cover':
        for g,cls,fid,orig in vector_features(path,doc['role']):
            if not g.intersects(roi):continue
            cut=g.intersection(roi)
            if cut.geom_type not in ('Polygon','MultiPolygon') or cut.is_empty:continue
            cut=cut.simplify(0.000002,preserve_topology=True)
            features.append({'type':'Feature','geometry':geo_mapping(cut),'properties':{'class':cls,'original_class':orig}})
            if len(features)>=3000:raise ValueError('Preview contains too many features; zoom to a smaller area')
    else:
        import numpy as np
        import rasterio
        from rasterio.warp import reproject,Resampling
        from rasterio.transform import from_bounds
        from rasterio.features import shapes
        tr=from_bounds(*bounds,128,128);out=np.full((128,128),-2147483648,dtype='int32')
        with rasterio.open(path) as ds:
            reproject(rasterio.band(ds,1),out,src_transform=ds.transform,src_crs=ds.crs,src_nodata=ds.nodata,
                      dst_transform=tr,dst_crs='EPSG:4326',dst_nodata=-2147483648,resampling=Resampling.nearest)
        labels=np.zeros(out.shape,dtype='uint8');classes=['vegetation','greenhouse']
        for code,cls in doc['code_map'].items():
            if cls in classes:labels[out==int(code)]=classes.index(cls)+1
        for geom,v in shapes(labels,mask=labels>0,transform=tr):
            features.append({'type':'Feature','geometry':geom,'properties':{'class':classes[int(v)-1]}})
            if len(features)>=3000:raise ValueError('Preview too complex; zoom to a smaller area')
    value={'type':'FeatureCollection','features':features}
    if len(json.dumps(value))>3_000_000:raise ValueError('Preview too large; zoom to a smaller area')
    return {'preview':value,'role':doc['role'],'label':doc['label'],'revision_sha256':doc['revision_sha256'],'preview_only':True}
