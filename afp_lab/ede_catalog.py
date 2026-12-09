"""Declarative environmental asset catalogs; no regional branches in raster code."""
import gzip
import io
import ipaddress
import math
import re
import socket
import urllib.parse
import urllib.request
from .surface_quality import digest

PROFILE_FORMAT = 'afp-environment-source'
WORLD = 20037508.342789244
MAX_ASSETS = 2000
MAX_INDEX = 128 * 1024 * 1024


def envelope(data):
    return {'format': PROFILE_FORMAT, 'schema_version': 1, 'required_features': [], 'data': data}


def validate_profile(value):
    if not isinstance(value, dict) or value.get('format') != PROFILE_FORMAT or value.get('schema_version') != 1 or value.get('required_features', []) != []:
        raise ValueError('Unsupported source profile format or required feature')
    d = value.get('data')
    if not isinstance(d, dict): raise ValueError('Missing profile data')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', str(d.get('source_id',''))):
        raise ValueError('Invalid source ID')
    for key in ('label', 'source', 'license', 'license_url', 'vertical_reference', 'alignment_evidence'):
        if not isinstance(d.get(key), str) or not d[key].strip(): raise ValueError('Missing profile '+key)
    review=d.get('review_metadata')
    if review is not None:
        if (not isinstance(review,dict) or set(review)!={'mode','unit','evidence','reference_url'}
                or review['mode']!='relative' or review['unit']!='m'
                or not isinstance(review['evidence'],str) or not 1<=len(review['evidence'].strip())<=1500
                or not isinstance(review['reference_url'],str)):
            raise ValueError('Invalid source relative review metadata')
        evidence_url=urllib.parse.urlsplit(review['reference_url'])
        if evidence_url.scheme!='https' or not evidence_url.hostname or evidence_url.username or evidence_url.password:
            raise ValueError('Review evidence requires a public HTTPS reference')
    lp=urllib.parse.urlsplit(d['license_url'])
    if lp.scheme!='https' or not lp.hostname or lp.username or lp.password:raise ValueError('License link must be a public HTTPS URL')
    hosts = d.get('hosts', [])
    if not isinstance(hosts,list) or not hosts or any(not isinstance(h,str) or not re.fullmatch(r'[a-zA-Z0-9.-]+',h) for h in hosts):
        raise ValueError('Declare approved HTTPS hosts')
    if not isinstance(d.get('catalogs'), list) or len(d['catalogs']) != 2 or any(not isinstance(c,dict) for c in d['catalogs']) or {c.get('role') for c in d['catalogs']} != {'ground','surface'}:
        raise ValueError('Declare one ground and one surface catalog')
    for c in d['catalogs']:
        kind=c.get('adapter_id')
        if kind == 'mvt-asset-index-v1':
            for k in ('url_template','layer','id_property','url_property'):
                if not isinstance(c.get(k),str) or not c[k]: raise ValueError('Missing catalog '+k)
            zoom(c.get('query_zoom')); url(c['url_template'].format(z=1,x=0,y=0),hosts)
        elif kind == 'xyz-id-list-v1':
            url(c.get('url'),hosts);url(c['asset_template'].format(z=1,x=0,y=0),hosts)
            if not isinstance(d.get('grid'),dict) or not isinstance(d.get('decoder'),dict): raise ValueError('Missing numeric tile grid/decoder')
            zoom(d['grid'].get('analysis_zoom'))
            if d['grid'].get('crs')!='EPSG:3857' or d['grid'].get('scheme')!='xyz' or d['grid'].get('sample_location') not in ('northwest-point','pixel-center') or d['grid'].get('tile_size') not in (256,512):
                raise ValueError('Unsupported XYZ matrix or sample location')
            if d['decoder'].get('encoding')!='signed-rgb24': raise ValueError('Unsupported numeric encoding')
        else: raise ValueError('Unsupported catalog adapter')
    return value


def zoom(z):
    if type(z) is not int or not 0 <= z <= 24: raise ValueError('Invalid tile zoom')
    return z


def url(value, hosts):
    if not isinstance(value,str) or len(value)>4096: raise ValueError('Invalid asset URL')
    p=urllib.parse.urlsplit(value)
    if p.scheme!='https' or p.hostname not in hosts or p.username or p.password or p.port not in (None,443) or p.fragment:
        raise ValueError('Asset URL not within approved HTTPS hosts: '+str(p.hostname))
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError('Redirects are not permitted; update the source profile URL')


def fetch(value, hosts, limit=MAX_INDEX, cancel=lambda:None):
    """Bound response size; only explicit public HTTPS host names; no redirects."""
    value=url(value,hosts); host=urllib.parse.urlsplit(value).hostname
    if any(not ipaddress.ip_address(r[4][0]).is_global for r in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)):
        raise ValueError('Non-public address is not an allowed source')
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({}))
    req=urllib.request.Request(value,headers={'User-Agent':'AFP-Lab-Environment-Explorer/1','Accept-Encoding':'identity'})
    with opener.open(req,timeout=30) as response:
        data=bytearray()
        while True:
            cancel(); chunk=response.read(min(1024*1024,limit+1-len(data)))
            if not chunk:break
            data+=chunk
            if len(data)>limit:raise ValueError('Remote asset exceeds configured size limit')
    return bytes(data)


def bbox(value):
    if not isinstance(value,list) or len(value)!=4 or any(type(v) not in (float,int) or not math.isfinite(v) for v in value): raise ValueError('Expected [west,south,east,north]')
    w,s,e,n=map(float,value)
    if not -180<=w<e<=180 or not -85.05112878<=s<n<=85.05112878: raise ValueError('Unsupported or empty map extent')
    return [w,s,e,n]


def tile_xy(lon,lat,z):
    n=2**z
    return ((lon+180)/360*n,(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n)


def lonlat(x,y,z):
    n=2**z
    return [x/n*360-180,math.degrees(math.atan(math.sinh(math.pi*(1-2*y/n))))]


def tile_bbox(z,x,y):
    w,n=lonlat(x,y,z);e,s=lonlat(x+1,y+1,z);return [w,s,e,n]


def tile_range(bounds,z,limit=MAX_ASSETS):
    w,s,e,n=bbox(bounds); l,t=tile_xy(w,n,z); r,b=tile_xy(e,s,z); end=2**z-1
    a,c=max(0,math.floor(l)),min(end,math.floor(r));d,f=max(0,math.floor(t)),min(end,math.floor(b))
    if (c-a+1)*(f-d+1)>limit:raise ValueError('Area too large; zoom in or use a smaller bounding box')
    return [(z,x,y) for x in range(a,c+1) for y in range(d,f+1)]


def intersects(a,b):return a[0]<=b[2] and a[2]>=b[0] and a[1]<=b[3] and a[3]>=b[1]


def varint(data,i):
    value=0
    for shift in range(0,70,7):
        if i>=len(data):raise ValueError('Truncated protobuf')
        b=data[i];i+=1;value|=(b&127)<<shift
        if b<128:return value,i
    raise ValueError('Oversized protobuf integer')


def fields(data):
    i=0
    while i<len(data):
        key,i=varint(data,i); num,wire=key>>3,key&7
        if num==0:raise ValueError('Invalid protobuf field')
        if wire==0:value,i=varint(data,i)
        elif wire in (1,5):
            size=8 if wire==1 else 4; value=data[i:i+size]; i+=size
        elif wire==2:
            size,i=varint(data,i);value=data[i:i+size];i+=size
        else:raise ValueError('Unsupported protobuf wire type')
        if i>len(data):raise ValueError('Truncated protobuf field')
        yield num,value


def packed(data):
    i=0;out=[]
    while i<len(data):v,i=varint(data,i);out.append(v)
    return out


def decode_mvt(data,z,x,y,layer,id_property,url_property):
    """Read polygon feature bounds from MVT; bounds are catalog candidates, not coverage guarantees."""
    if data.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:data=f.read(32*1024*1024+1)
    if len(data)>32*1024*1024:raise ValueError('Vector tile too large')
    out=[]; found=False
    for key,raw in fields(data):
        if key!=3:continue
        fs=list(fields(raw)); names=[v.decode('utf-8') for k,v in fs if k==1]
        if names!=[layer]:continue
        found=True; keys=[v.decode('utf-8') for k,v in fs if k==3]
        values=[]
        for k,v in fs:
            if k!=4:continue
            vv=list(fields(v)); values.append(vv[0][1].decode('utf-8') if vv and vv[0][0]==1 else None)
        extent=next((v for k,v in fs if k==5),4096)
        if not isinstance(extent,int) or not 1<=extent<=2**24:raise ValueError('Invalid MVT extent')
        for k,rawf in fs:
            if k!=2:continue
            ff=list(fields(rawf)); tags=packed(b''.join(v for k,v in ff if k==2)); typ=next((v for k,v in ff if k==3),0)
            if len(tags)%2 or any(a>=len(keys) or b>=len(values) for a,b in zip(tags[::2],tags[1::2])):raise ValueError('Invalid MVT feature tags')
            props={keys[a]:values[b] for a,b in zip(tags[::2],tags[1::2])}
            if typ!=3 or not props.get(id_property) or not props.get(url_property):continue
            cmds=packed(b''.join(v for k,v in ff if k==4));i=0;px=py=0; pts=[]
            while i<len(cmds):
                v=cmds[i];i+=1;op,count=v&7,v>>3
                if not count or op not in (1,2,7):raise ValueError('Invalid MVT geometry')
                if op==7:continue
                if i+2*count>len(cmds):raise ValueError('Truncated MVT geometry')
                for _ in range(count):
                    dx,dy=cmds[i:i+2];i+=2;px+=(dx>>1)^-(dx&1);py+=(dy>>1)^-(dy&1)
                    pts.append(lonlat(x+px/extent,y+py/extent,z))
            if pts:
                out.append({'asset_id':props[id_property],'url':props[url_property], 'bounds':[min(p[0] for p in pts),min(p[1] for p in pts),max(p[0] for p in pts),max(p[1] for p in pts)]})
    # Empty tiles are valid; unexpected nonempty layers are not interpreted as absence.
    if data and not found:raise ValueError('Expected vector tile layer was not present')
    return out


def parse_xyz(data,z):
    # Accept the conventional z/x/y listing, with whitespace/comma separators
    # and optional image extension. Other nonempty records must be investigated.
    ids=set(); invalid=0
    for raw in data.decode('utf-8-sig').splitlines():
        line=raw.strip()
        if not line or line.startswith('#'):continue
        m=re.fullmatch(r'(\d+)[/,\s]+(\d+)[/,\s]+(\d+)(?:\.(?:png|webp))?',line)
        if not m:
            invalid+=1;continue
        a,b,c=map(int,m.groups())
        if a==z and 0<=b<2**z and 0<=c<2**z:ids.add((a,b,c))
    if invalid:raise ValueError(f'Unrecognized tile ID list records: {invalid}')
    return ids


def query(profile, area, fetcher=fetch):
    p=validate_profile(profile)['data']; area=bbox(area); assets={}; warnings=[]; evidence=[]
    from hashlib import sha256
    for c in p['catalogs']:
        role=c['role']; kind=c['adapter_id']
        if kind=='mvt-asset-index-v1':
            for z,x,y in tile_range(area,c['query_zoom'],limit=128):
                source=c['url_template'].format(z=z,x=x,y=y)
                try:
                    raw=fetcher(source,p['hosts'],MAX_INDEX)
                    evidence.append({'role':role,'url':source,'sha256':sha256(raw).hexdigest()})
                    candidates=decode_mvt(raw,z,x,y,c['layer'],c['id_property'],c['url_property'])
                except (OSError,ValueError,RuntimeError) as exc:
                    warnings.append(f'{role} {z}/{x}/{y}: {exc}');continue
                for a in candidates:
                    if not intersects(a['bounds'],area):continue
                    try:url(a['url'],p['hosts'])
                    except ValueError as exc:warnings.append(f'{role} {a["asset_id"]}: {exc}');continue
                    a.update(role=role,format='zip-geotiff')
                    key=(role,a['asset_id'],a['url'])
                    if key in assets:
                        b=assets[key]['bounds']; a['bounds']=[min(b[0],a['bounds'][0]),min(b[1],a['bounds'][1]),max(b[2],a['bounds'][2]),max(b[3],a['bounds'][3])]
                    assets[key]=a
        else:
            z=p['grid']['analysis_zoom']
            try:
                raw=fetcher(c['url'],p['hosts'],MAX_INDEX);evidence.append({'role':role,'url':c['url'],'sha256':sha256(raw).hexdigest()})
                available=parse_xyz(raw,z)
            except (OSError,ValueError,RuntimeError) as exc:
                warnings.append(f'{role} index: {exc}');continue
            for ident in tile_range(area,z):
                if ident not in available:continue
                z,x,y=ident; a=dict(role=role,asset_id=f'{z}/{x}/{y}',tile=list(ident),url=c['asset_template'].format(z=z,x=x,y=y),bounds=tile_bbox(z,x,y),format='numeric-image')
                assets[role,a['asset_id'],a['url']]=a
        if len(assets)>MAX_ASSETS:raise ValueError('Too many assets; reduce area')
    result=sorted(assets.values(),key=lambda a:(a['role'],a['asset_id'],a['url']))
    return dict(schema='afp-ede-catalog-v1',profile_sha256=digest(profile),bounds=area,assets=result,
                evidence=evidence,warnings=warnings,completeness='not_guaranteed')


def decode_image(raw, target, tile, grid, decoder):
    """Recover numeric samples, not displayed colors. Preserve NW sample position."""
    import numpy as np
    from PIL import Image
    import rasterio
    from rasterio.transform import Affine
    if raw[:4]==b'RIFF' and raw[8:12]==b'WEBP':
        pos=12;lossless=False
        while pos+8<=len(raw):
            tag=raw[pos:pos+4];size=int.from_bytes(raw[pos+4:pos+8],'little');pos+=8+size+(size%2)
            if tag==b'VP8L':lossless=True
            if tag in (b'VP8 ',b'ANIM',b'ANMF'):raise ValueError('Lossy or animated WebP cannot encode numeric elevations')
        if not lossless:raise ValueError('Expected lossless WebP')
    elif not raw.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Not a numeric PNG or WebP')
    z,x,y=tile;size=grid['tile_size']
    with Image.open(io.BytesIO(raw)) as im:
        if im.size!=(size,size) or im.mode not in ('RGB','RGBA') or getattr(im,'n_frames',1)!=1:raise ValueError('Unsupported numeric image dimensions or channels')
        v=np.asarray(im.convert('RGBA')).astype(np.int32)
    if decoder['encoding']!='signed-rgb24':raise ValueError('Unsupported decoder')
    if not np.isin(v[:,:,3],[0,255]).all():raise ValueError('Invalid partial alpha in numeric image')
    q=v[:,:,0]*65536+v[:,:,1]*256+v[:,:,2];q=np.where(q>=2**23,q-2**24,q)
    scale=decoder['scale_m'];offset=decoder.get('offset_m',0)
    if type(scale) not in (float,int) or not math.isfinite(scale) or scale<=0 or type(offset) not in (float,int) or not math.isfinite(offset):raise ValueError('Invalid numeric scale/offset')
    data=q.astype(np.float64)*scale+offset;valid=v[:,:,3]==255
    for rgb in decoder.get('invalid_rgb',[]):valid &= ~(v[:,:,:3]==rgb).all(axis=2)
    valid &= np.isfinite(data);data[~valid]=np.nan
    span=2*WORLD/(2**z);step=span/size;left=-WORLD+x*span;top=WORLD-y*span
    point=grid['sample_location']=='northwest-point'
    transform=Affine(step,0,left-step/2 if point else left,0,-step,top+step/2 if point else top)
    with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
        with rasterio.open(target,'w',driver='GTiff',width=size,height=size,count=1,dtype='float64',crs='EPSG:3857',transform=transform,nodata=float('nan'),compress='deflate') as dst:
            dst.write(data,1);dst.write_mask(valid.astype('uint8')*255);dst.set_band_unit(1,'m');dst.update_tags(AREA_OR_POINT='Point' if point else 'Area')
    return {'valid':int(valid.sum()),'nodata':int(valid.size-valid.sum())}
