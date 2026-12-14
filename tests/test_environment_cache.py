"""Deterministic acquisition tests: no real provider or internet required."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

from afp_lab import environment_cache as cache
from afp_lab import ede_catalog as cat
from afp_lab.ede_job_io import atom, read
from afp_lab.surface_quality import digest

BOUNDS=[138.,35.,138.02,35.02]
PROFILE=cat.envelope(dict(source_id='fixture-source',label='Fixture',source='Synthetic fixture',license='Synthetic',license_url='https://example.org/terms',vertical_reference='Fixture relative reference',alignment_evidence='Fixture',hosts=['example.org'],review_metadata={'mode':'relative','unit':'m','evidence':'Synthetic paired rasters','reference_url':'https://example.org/reference'},catalogs=[{'role':r,'adapter_id':'mvt-asset-index-v1','query_zoom':14,'url_template':f'https://example.org/{r}/{{z}}/{{x}}/{{y}}.pbf','layer':'Grid','id_property':'ID','url_property':'URL'} for r in cache.ROLES]))
ASSETS=[dict(asset_id=i,role=r,url=f'https://example.org/{r}/{i}.zip',format='zip-geotiff',bounds=b) for i,b in [('A',[138.,35.,138.01,35.02]),('B',[138.01,35.,138.02,35.02])] for r in cache.ROLES]
CHECK=lambda:None
PROGRESS=lambda *args:None


def fake_query(profile, area, fetcher):
    fetcher('https://example.org/index.pbf',['example.org'],1024)
    return dict(assets=copy.deepcopy(ASSETS),bounds=area,warnings=[],completeness='not_guaranteed')


class FakeExplorer:
    """Exercise actual cache orchestration, with an in-memory synthetic registry."""
    def __init__(self,root):
        self.store=Path(root);self.root=self.store/'_explorer';self.offline=False
        self.fetch_calls=[];self.register_calls=0;self.download_calls=0
        self.manifests={}
    def profile(self,key):
        if key!=PROFILE['data']['source_id']:raise ValueError('Unknown source')
        return copy.deepcopy(PROFILE)
    def profiles(self):return [self.profile('fixture-source')]
    def fetcher(self,url,hosts,limit):
        self.fetch_calls.append(url);return b'index'
    def record(self,kind,key):return self.root/kind/(key+'.json')
    def get(self,kind,key):return read(self.record(kind,key))
    def new(self,kind,value):
        key=uuid.uuid4().hex;atom(self.record(kind,key),value);return key
    def put(self,a):
        data=a['url'].encode();sha=hashlib.sha256(data).hexdigest();name=a['role']+'-'+a['asset_id']+'.zip';blob=self.root/'blobs'/sha/name;blob.parent.mkdir(parents=True,exist_ok=True);blob.write_bytes(data)
        e=dict(sha256=sha,name=name,bytes=len(data),profile=copy.deepcopy(PROFILE),asset=copy.deepcopy(a));atom(self.root/'receipts'/(cache.receipt_key(PROFILE,a)+'.json'),e);return e
    def blob_path(self,e):
        p=self.root/'blobs'/e['sha256']/e['name']
        if hashlib.sha256(p.read_bytes()).hexdigest()!=e['sha256']:raise ValueError('Hash mismatch')
        return p
    def download(self,args,check,progress):
        self.download_calls+=1;plan=self.get('plans',args['plan_id']);assert digest(plan)==args['plan_sha256'];assert args['accept_terms'] is True
        inputs=[]
        for a in plan['catalog']['assets']:
            self.fetch_calls.append(a['url']);inputs.append({'input_id':self.new('inputs',self.put(a)),'role':a['role']})
        return dict(inputs=inputs,downloaded=len(inputs))
    def inspect(self,args,check,progress):
        entries=[self.get('inputs',x['input_id']) for x in args['inputs']]
        self.assert_pairing(entries)
        dk=self.new('drafts',dict(entries=entries,metadata=args['metadata'],quality=args['quality_policy']))
        return {'draft_id':dk,'ready':True}
    def assert_pairing(self,entries):
        assert cache.review_metadata(entries)
    def register(self,args,check,progress):
        self.register_calls+=1;d=self.get('drafts',args['draft_id']);rev=digest(d);ref=dict(dataset_id=d['metadata']['dataset_id'],revision_sha256=rev,source_assets=d['entries'],quality_policy=d['quality']);self.manifests[rev]=ref
        return {'dataset':ref}
    def prepare_managed_dataset(self,chosen,entries,metadata,pol,check,progress):
        assert cache.review_metadata(entries)
        self.register_calls+=1
        rev=digest({'entries':entries,'metadata':metadata,'quality':pol})
        ref=dict(dataset_id=metadata['dataset_id'],revision_sha256=rev,source_assets=entries,quality_policy=pol)
        self.manifests[rev]=ref
        return ref,{'fixture':True}
    def load_manifest(self,store,dataset_id,rev,**kwargs):
        if rev not in self.manifests:raise ValueError('No manifest')
        return self.manifests[rev]


class CacheUnitTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.e=FakeExplorer(self.temp.name)
        p=patch.object(cache.catalog,'query',side_effect=fake_query);p.start();self.addCleanup(p.stop)
        p=patch.object(cache,'load_manifest',side_effect=self.e.load_manifest);p.start();self.addCleanup(p.stop)
        p=patch.object(cache,'public_snapshot',side_effect=lambda m:m);p.start();self.addCleanup(p.stop)
    def status(self,**more):return cache.status(self.e,dict(source_id='fixture-source',bounds=BOUNDS,**more),CHECK,PROGRESS)
    def prep(self,s,mode,**more):return cache.prepare(self.e,dict(plan_id=s['plan_id'],plan_sha256=s['plan_sha256'],mode=mode,accept_policy=True,**more),CHECK,PROGRESS)
    def test_rect_union_and_pairing(self):
        self.assertAlmostEqual(cache.rect_fraction([0,0,2,2],[[0,0,1,2],[.5,0,1.5,2]]),.75)
        self.assertEqual(cache.rect_fraction([0,0,2,2],[]),0)
        self.assertEqual(len(cache.pairs(ASSETS)),2)
        self.assertEqual(len(cache.pairs(ASSETS+[dict(ASSETS[0],url='https://example.org/duplicate')])),1)
    def test_status_cache_index_and_refresh(self):
        self.e.put(ASSETS[0]);s=self.status();self.assertEqual(s['roles']['ground']['cached'],1);self.assertEqual(s['cached_pairs'],0);self.assertEqual(s['pairs'],2)
        self.assertAlmostEqual(s['roles']['ground']['cached_footprint_fraction'],.5)
        self.assertEqual(s['index']['fetched'],1);self.assertEqual(self.status()['index']['cached'],1)
        self.assertEqual(self.e.fetch_calls,['https://example.org/index.pbf'])
        self.assertEqual(self.status(refresh=True)['index']['fetched'],1)
    def test_cached_only_and_offline_never_download(self):
        for a in ASSETS[:2]:self.e.put(a)
        s=self.status();self.e.offline=True;s=self.status();r=self.prep(s,'cached');self.assertEqual(r['pairs'],1);self.assertEqual(r['downloaded'],0);self.assertEqual(self.e.download_calls,0)
        self.assertEqual(len(self.e.fetch_calls),1);self.assertEqual(r['dataset']['dataset_id'],'fixture-source')
    def test_download_only_missing_then_reuse_snapshot(self):
        self.e.put(ASSETS[0]);s=self.status()
        with self.assertRaisesRegex(ValueError,'accept'):self.prep(s,'download')
        self.assertEqual(self.e.download_calls,0)
        a=self.prep(s,'download',accept_terms=True);self.assertEqual(a['downloaded'],3);self.assertEqual(a['reused'],1);self.assertFalse(a['snapshot_reused']);self.assertEqual(a['pairs'],2)
        b=self.prep(self.status(),'cached');self.assertTrue(b['snapshot_reused']);self.assertEqual(a['dataset']['revision_sha256'],b['dataset']['revision_sha256']);self.assertEqual(self.e.register_calls,1);self.assertEqual(self.e.download_calls,1)
    def test_missing_or_corrupt_pair_not_counted_as_usable(self):
        self.e.put(ASSETS[0]);s=self.status();self.assertEqual(s['cached_pairs'],0)
        with self.assertRaisesRegex(ValueError,'No complete'):self.prep(s,'cached')
        e=self.e.put(ASSETS[1]);p=self.e.blob_path(e);p.write_bytes(b'x'*e['bytes']) # same-size corruption: status is tentative
        s=self.status();self.assertEqual(s['cached_pairs'],1)
        with self.assertRaisesRegex(ValueError,'No complete'):self.prep(s,'cached')
        self.assertEqual(self.e.download_calls,0)
    def test_plan_and_policy_consent_are_required(self):
        s=self.status();s['plan_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'plan changed'):self.prep(s,'cached')
        s=self.status()
        with self.assertRaisesRegex(ValueError,'Confirm'):cache.prepare(self.e,dict(plan_id=s['plan_id'],plan_sha256=s['plan_sha256'],mode='cached'),CHECK,PROGRESS)


@unittest.skipUnless(importlib.util.find_spec('rasterio') is not None,'Rasterio is optional')
class RealExplorerTests(unittest.TestCase):
    def test_download_prepare_registered_raster_and_reuse(self):
        from afp_lab.environment_explorer import Explorer
        from afp_lab.raster_surface import RasterEnvironment
        import numpy as np
        from affine import Affine
        import rasterio
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);raw={}
            for a in ASSETS:
                west,south,east,north=a['bounds'];p=root/(a['role']+a['asset_id']+'.tif')
                with rasterio.open(p,'w',driver='GTiff',height=8,width=8,count=1,dtype='float32',crs='EPSG:4326',transform=Affine((east-west)/8,0,west,0,-(north-south)/8,north)) as ds:ds.write(np.full((8,8),100 if a['role']=='ground' else 103,dtype='float32'),1)
                b=io.BytesIO()
                with zipfile.ZipFile(b,'w') as z:z.write(p,'tile.tif')
                raw[a['url']]=b.getvalue()
            calls=[]
            def fetch(url,hosts,limit):calls.append(url);return raw.get(url,b'index')
            e=Explorer(root/'store',fetcher=fetch);e.save_profile(PROFILE)
            with patch.object(cache.catalog,'query',side_effect=fake_query):
                s=cache.status(e,dict(source_id='fixture-source',bounds=BOUNDS),CHECK,PROGRESS)
                self.assertEqual(s['cached_pairs'],0)
                a=cache.prepare(e,dict(plan_id=s['plan_id'],plan_sha256=s['plan_sha256'],mode='download',accept_terms=True,accept_policy=True),CHECK,PROGRESS)
                self.assertEqual(a['downloaded'],4);self.assertEqual(a['pairs'],2)
                d=a['dataset'];self.assertEqual(d['dataset_id'],'fixture-source')
                with RasterEnvironment(e.store,d['dataset_id'],d['revision_sha256']) as env:
                    self.assertEqual(env.sample(35.01,138.005),100);self.assertEqual(env.surface_sample(35.01,138.015),103)
                e.offline=True;s=cache.status(e,dict(source_id='fixture-source',bounds=BOUNDS),CHECK,PROGRESS)
                self.assertEqual(s['cached_pairs'],2)
                b=cache.prepare(e,dict(plan_id=s['plan_id'],plan_sha256=s['plan_sha256'],mode='cached',accept_policy=True),CHECK,PROGRESS)
                self.assertTrue(b['snapshot_reused']);self.assertEqual(d['revision_sha256'],b['dataset']['revision_sha256']);self.assertEqual(len(calls),5)


if __name__=='__main__':unittest.main()
