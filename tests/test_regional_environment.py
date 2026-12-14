"""Regional composition and offline/incremental classification cache tests.
No remote network calls; use synthetic features and categorical rasters.
"""
import importlib.util
import tempfile
import types
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from afp_lab import managed_classification as mc
from afp_lab import regional_environment as region
from afp_lab import classification_layers as cl
from afp_lab import classification_sources as cs
from afp_lab.ede_catalog import tile_bbox
from afp_lab.ede_job_io import atom, read
from afp_lab.surface_quality import digest

NOOP=lambda *args:None
DISABLED={'building':None,'land_cover':None}
BUILDINGS={'building':mc.BUILDING,'land_cover':None}
LAND={'building':None,'land_cover':mc.LAND}
TILE=(16,57960,25740)
TILE2=(16,TILE[1]+1,TILE[2])


def inner(first,last=None):
    a=tile_bbox(*first);b=tile_bbox(*(last or first));eps=1e-7
    return [a[0]+eps,a[1]+eps,b[2]-eps,a[3]-eps]


def gen(tag='a'):
    return dict(version=mc.VERSION,source=cs.GSI_URL,etag='"'+tag+'"',last_modified=None,total=1000)


class FixtureExplorer:
    def __init__(self,store):
        self.store=Path(store);self.root=self.store/'_explorer';self.offline=False;self.counter=0
    def new(self,kind,value):
        self.counter+=1;key=str(self.counter).zfill(32);atom(self.root/kind/(key+'.json'),value);return key
    def get(self,kind,key):return read(self.root/kind/(key+'.json'))


class Reader:
    def __init__(self,absent=()):self.calls=[];self.absent=set(absent)
    def get(self,*tile):
        self.calls.append(tile);return None if tile in self.absent else repr(tile).encode()


def features(raw,tile,compression):
    w,s,e,n=tile_bbox(*tile);dx=(e-w)/4;dy=(n-s)/4
    coords=[[w+dx,s+dy],[e-dx,s+dy],[e-dx,n-dy],[w+dx,n-dy],[w+dx,s+dy]]
    return [{'type':'Feature','id':'/'.join(map(str,tile)), 'geometry':{'type':'Polygon','coordinates':[coords]},'properties':{'class':'building'}}]


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.e=FixtureExplorer(self.t.name)
    def test_selection_and_native_units(self):
        self.assertEqual(mc.selection(),{'building':mc.BUILDING,'land_cover':mc.LAND})
        self.assertEqual(mc.selection(DISABLED),DISABLED)
        with self.assertRaises(ValueError):mc.selection({'building':'https://example.org','land_cover':None})
        self.assertEqual(mc.requested('building',inner(TILE,TILE2)),[TILE,TILE2])
        self.assertEqual(cs.worldcover_names([138.4,35.7,138.5,35.8]),['N33E138'])
        self.assertEqual(cs.worldcover_names(mc.wc_inner_bounds('N33E138')),['N33E138'])
    def test_regional_profile_and_plan_freeze(self):
        profile={'fixture':'elevation-source'}
        source=dict(source_id='test-region',label='test',profile_sha256=digest(profile))
        frozen={'profile':profile,'catalog':{'assets':[]}}
        def elevation_status(explorer,args,check,progress):
            key=explorer.new('plans',frozen)
            return dict(plan_id=key,plan_sha256=digest(frozen),bounds=args['bounds'],pairs=1,cached_pairs=1)
        result=dict(dataset=dict(dataset_id='test-region',revision_sha256='a'*64,quality_policy={'id':'clamp-v1'}),pairs=1)
        with patch.object(region.elevation,'sources',return_value=[source]),patch.object(region.elevation,'status',side_effect=elevation_status),patch.object(region.elevation,'prepare',return_value=result) as prepare:
            p=region.sources(self.e)[0]
            self.assertEqual(set(p['regional_profile']['roles']),{'ground','surface','building','land_cover'})
            s=region.status(self.e,dict(source_id='test-region',bounds=inner(TILE),classification_sources=DISABLED),NOOP,NOOP)
            args=dict(plan_id=s['plan_id'],plan_sha256=s['plan_sha256'],mode='cached',accept_policy=True)
            with self.assertRaises(ValueError):region.prepare(self.e,{**args,'plan_sha256':'bad'},NOOP,NOOP)
            with self.assertRaises(ValueError):region.prepare(self.e,{**args,'mode':'download'},NOOP,NOOP)
            with self.assertRaises(ValueError):region.prepare(self.e,{**args,'accept_policy':False},NOOP,NOOP)
            self.assertEqual(prepare.call_count,0)
            r=region.prepare(self.e,args,NOOP,NOOP)
            self.assertEqual(prepare.call_args.args[1]['plan_id'],self.e.get('regional-plans',s['plan_id'])['elevation_plan_id'])
            self.assertEqual(r['classification']['references'],[])
            snap=r['regional_snapshot'];key=snap['snapshot_sha256']
            self.assertEqual(key,digest({k:v for k,v in snap.items() if k!='snapshot_sha256'}))
            self.assertEqual(read(self.e.root/'managed-regional-snapshots'/(key+'.json'))['elevation']['revision_sha256'],'a'*64)
            self.e.offline=True
            with self.assertRaises(ValueError):region.prepare(self.e,{**args,'mode':'download','accept_terms':True},NOOP,NOOP)
    def test_outside_classification_budget_is_explicit(self):
        rows=mc.status(self.e,BUILDINGS,[138,35,139,36],NOOP,NOOP)
        self.assertTrue(rows['building']['issue']);self.assertFalse(rows['land_cover']['enabled'])
        r=mc.prepare(self.e,BUILDINGS,[138,35,139,36],'cached',NOOP,NOOP)
        self.assertTrue(r['warnings']);self.assertEqual(r['references'],[])


@unittest.skipUnless(importlib.util.find_spec('shapely'),'Optional shapely dependency')
class BuildingTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.e=FixtureExplorer(self.t.name)
    def test_incremental_snapshot_reuse_and_actual_registry(self):
        reader=Reader()
        with patch.object(mc,'open_gsi',return_value=(gen(),reader,None)) as op,patch.object(mc,'tile_features',side_effect=features):
            a=mc.prepare(self.e,BUILDINGS,inner(TILE),'download',NOOP,NOOP)
            self.assertEqual(reader.calls,[TILE]);self.assertEqual(a['roles']['building']['used'],1)
            self.assertEqual(len(a['references']),1)
            # A smaller or identical area in the same tile uses the same snapshot.
            w,s,e,n=inner(TILE);small=[w+(e-w)/4,s+(n-s)/4,e-(e-w)/4,n-(n-s)/4]
            b=mc.prepare(self.e,BUILDINGS,small,'download',NOOP,NOOP)
            self.assertEqual(a['references'],b['references']);self.assertEqual(op.call_count,1)
            c=mc.prepare(self.e,BUILDINGS,inner(TILE,TILE2),'download',NOOP,NOOP)
            self.assertEqual(reader.calls,[TILE,TILE2]);self.assertEqual(c['roles']['building']['downloaded'],1)
            self.assertEqual(len(c['references']),1);self.assertNotEqual(a['references'],c['references'])
            doc,path=cl.load(self.e.store,c['references'][0]);self.assertEqual(doc['inspection']['feature_count'],2)
            self.assertEqual(len(doc['source_details']['tiles']),2)
            cl.load(self.e.store,a['references'][0]);self.assertEqual(op.call_count,2)
            self.e.offline=True
            d=mc.prepare(self.e,BUILDINGS,inner(TILE,TILE2),'cached',NOOP,NOOP)
            self.assertEqual(d['references'],c['references']);self.assertEqual(op.call_count,2)
    def test_absent_vs_empty_and_corrupt_receipt(self):
        reader=Reader([TILE2])
        with patch.object(mc,'open_gsi',return_value=(gen(),reader,None)) as op,patch.object(mc,'tile_features',return_value=[]):
            r=mc.prepare(self.e,BUILDINGS,inner(TILE,TILE2),'download',NOOP,NOOP)
            row=r['roles']['building'];self.assertEqual((row['used'],row['known_absent'],row['missing']),(1,1,0))
            self.assertTrue(r['warnings']);self.assertEqual(r['layers'][0]['inspection']['feature_count'],0)
            self.assertEqual(mc.status(self.e,BUILDINGS,inner(TILE,TILE2),NOOP,NOOP)['building']['known_absent'],1)
            path=mc.tile_path(self.e,gen(),TILE);path.write_text('{}',encoding='utf-8')
            q=mc.prepare(self.e,BUILDINGS,inner(TILE,TILE2),'cached',NOOP,NOOP)
            self.assertEqual(q['references'],[]);self.assertEqual(q['roles']['building']['missing'],1)
            self.assertEqual(op.call_count,1)
    def test_provider_revision_is_not_mixed(self):
        a,b=Reader(),Reader()
        with patch.object(mc,'open_gsi',side_effect=[(gen('a'),a,None),(gen('b'),b,None)]),patch.object(mc,'tile_features',side_effect=features):
            first=mc.prepare(self.e,BUILDINGS,inner(TILE),'download',NOOP,NOOP)
            second=mc.prepare(self.e,BUILDINGS,inner(TILE,TILE2),'download',NOOP,NOOP)
            self.assertEqual(a.calls,[TILE]);self.assertEqual(b.calls,[TILE,TILE2]);self.assertTrue(second['roles']['building']['archive_revision_changed'])
            self.assertEqual(second['layers'][0]['source_details']['generation'],gen('b'))
            self.assertEqual(mc.generation(self.e),gen('b'));cl.load(self.e.store,first['references'][0])
    def test_full_tile_decode_clips_geometry_without_aoi(self):
        # Mock the MVT decoder's output, but run the real shapely conversion.
        from shapely.geometry import shape
        pm=types.ModuleType('pmtiles');pm.__path__=[]
        pt=types.ModuleType('pmtiles.tile');pt.Compression=types.SimpleNamespace(GZIP=2,NONE=1)
        mv=types.ModuleType('mapbox_vector_tile')
        mv.decode=lambda data,**kwargs:{'BldA':{'extent':4096,'features':[
            {'id':1,'geometry':{'type':'Polygon','coordinates':[[[-100,100],[2048,100],[2048,2048],[-100,2048],[-100,100]]]},'properties':{'vt_code':3101}}]}}
        with patch.dict(sys.modules,{'pmtiles':pm,'pmtiles.tile':pt,'mapbox_vector_tile':mv}):
            rows=mc.tile_features(b'synthetic',TILE,pt.Compression.NONE)
        self.assertEqual(len(rows),1);g=shape(rows[0]['geometry']);w,s,e,n=tile_bbox(*TILE)
        self.assertAlmostEqual(g.bounds[0],w,places=10);self.assertAlmostEqual(g.bounds[2],(w+e)/2,places=10)
        self.assertGreater(g.bounds[1],s);self.assertLess(g.bounds[3],n)
        self.assertEqual(rows[0]['properties']['original_class'],3101)
    def test_download_failure_reports_partial_and_cached_does_not_fetch(self):
        with patch.object(mc,'open_gsi',side_effect=OSError('network fixture')) as op:
            r=mc.prepare(self.e,BUILDINGS,inner(TILE),'download',NOOP,NOOP)
            self.assertEqual(r['references'],[]);self.assertTrue(r['warnings']);self.assertIn('network fixture',r['warnings'][0])
            mc.prepare(self.e,BUILDINGS,inner(TILE),'cached',NOOP,NOOP);self.assertEqual(op.call_count,1)


@unittest.skipUnless(importlib.util.find_spec('rasterio'),'Optional rasterio dependency')
class LandTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.e=FixtureExplorer(self.t.name)
    def register(self,name,layer_id):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        path=Path(self.t.name)/(layer_id+'.tif');w,s,e,n=mc.wc_inner_bounds(name)
        with rasterio.open(path,'w',driver='GTiff',height=2,width=2,count=1,dtype='uint8',crs='EPSG:4326',transform=from_origin(w-1,s+2,1.5,1.5)) as ds:
            ds.write(np.full((2,2),10,dtype='uint8'),1)
        return cl.register(self.e.store,path,layer_id=layer_id,role='land_cover',label='WorldCover fixture',source=mc.wc_url(name),license='CC BY 4.0',acquisition_period='2021 v200',code_map=cl.WORLD_COVER,source_details={'source_profile':mc.LAND})
    def test_reuse_manual_worldcover_and_fetch_only_new_tile(self):
        first=self.register('N33E138','existing-land');bounds=[140.99,35.7,141.01,35.8]
        def fetch(store,b,layer_id,check,progress,*,max_download_bytes):
            self.assertEqual(cs.worldcover_names(b),['N33E141']);self.assertLessEqual(max_download_bytes,512*1024**2)
            return [self.register('N33E141','managed-worldcover-n33e141')]
        with patch.object(cs,'fetch_worldcover',side_effect=fetch) as downloader:
            s=mc.status(self.e,LAND,bounds,NOOP,NOOP)['land_cover'];self.assertEqual((s['required'],s['cached']),(2,1))
            r=mc.prepare(self.e,LAND,bounds,'cached',NOOP,NOOP);self.assertEqual(r['references'],[mc.ref(first)]);self.assertEqual(downloader.call_count,0)
            r=mc.prepare(self.e,LAND,bounds,'download',NOOP,NOOP);self.assertEqual(r['roles']['land_cover']['used'],2);self.assertEqual(downloader.call_count,1)
            r2=mc.prepare(self.e,LAND,bounds,'download',NOOP,NOOP);self.assertEqual(r2['references'],r['references']);self.assertEqual(downloader.call_count,1)
            self.assertEqual(r2['warnings'],[])


if __name__=='__main__':unittest.main()
