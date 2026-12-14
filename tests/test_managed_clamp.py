"""Regression: default clamp, policy-independent preparation, incremental AOI."""
import copy
import io
import importlib.util
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from afp_lab import environment_cache as cache
from afp_lab.surface_quality import classify, policy, report
from tests.test_environment_cache import ASSETS, BOUNDS, PROFILE, CHECK, PROGRESS, fake_query


class ClampPolicyTests(unittest.TestCase):
    def test_unlimited_clamp_keeps_quality_evidence(self):
        p=policy({'id':'clamp-v1'})
        self.assertEqual(p,{'id':'clamp-v1','roundoff_epsilon_m':1e-6,'small_m':.1})
        self.assertEqual(classify(100,101,p),(101,'normal',0.))
        self.assertEqual(classify(100,95,p),(100,'warning',5))
        self.assertEqual(classify(100,99.95,p)[1],'small')
        self.assertIsNone(classify(None,95,p)[0]);self.assertIsNone(classify(100,None,p)[0])
        self.assertIsNone(classify(100,95,policy({'id':'strict-v1'}))[0])
        self.assertIsNone(classify(100,99,policy({'id':'research-clamp-v1','small_m':.1,'max_m':.5,'reason':'fixture'}))[0])
        with self.assertRaises(ValueError):policy({'id':'clamp-v1','max_m':1})


@unittest.skipUnless(importlib.util.find_spec('rasterio') is not None,'Rasterio optional')
class ManagedRasterTests(unittest.TestCase):
    def test_incremental_coverage_and_policy_change(self):
        from afp_lab.environment_explorer import Explorer
        from afp_lab.raster_surface import RasterEnvironment, RasterError, load_manifest
        from afp_lab.terrain import EARTH
        import numpy as np
        from affine import Affine
        import rasterio
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);raw={}
            for a in ASSETS:
                west,south,east,north=a['bounds'];p=root/(a['role']+a['asset_id']+'.tif')
                height=100 if a['role']=='ground' else 95
                with rasterio.open(p,'w',driver='GTiff',height=8,width=8,count=1,dtype='float32',crs='EPSG:4326',transform=Affine((east-west)/8,0,west,0,-(north-south)/8,north)) as ds:
                    ds.write(np.full((8,8),height,dtype='float32'),1)
                b=io.BytesIO()
                with zipfile.ZipFile(b,'w') as z:z.write(p,'tile.tif')
                raw[a['url']]=b.getvalue()
            calls=[]
            def fetch(url,hosts,limit):calls.append(url);return raw.get(url,b'index')
            e=Explorer(root/'store',fetcher=fetch);e.save_profile(PROFILE)
            selected=ASSETS[:2]
            def query(profile,area,fetcher):
                snap=fake_query(profile,area,fetcher);snap['assets']=copy.deepcopy(selected);return snap
            def prep(mode='download',quality=None):
                s=cache.status(e,dict(source_id='fixture-source',bounds=BOUNDS),CHECK,PROGRESS)
                args=dict(plan_id=s['plan_id'],plan_sha256=s['plan_sha256'],mode=mode,accept_terms=True,accept_policy=True)
                if quality is not None:args['quality_policy']=quality
                return cache.prepare(e,args,CHECK,PROGRESS)
            with patch.object(cache.catalog,'query',side_effect=query):
                a=prep();self.assertEqual(a['downloaded'],2);self.assertEqual(a['dataset']['quality_policy']['id'],'clamp-v1')
                self.assertEqual(a['preparation_stats']['prepared_pairs_new'],1)
                self.assertEqual(a['preparation_stats']['normalized_files_new'],2)
                self.assertEqual(a['preparation_stats']['quality_pairs_new'],1)
                self.assertEqual(a['dataset']['quality_report']['counts']['warning'],64)
                self.assertEqual(a['dataset']['quality_report']['max_negative_difference_m'],5)
                self.assertEqual(a['dataset']['quality_report']['counts']['inconsistent'],0)
                # No data correction in the source or normalized rasters.
                d=a['dataset'];ref=(d['dataset_id'],d['revision_sha256'])
                with RasterEnvironment(e.store,*ref) as env:
                    self.assertEqual(env.surface_sample(35.01,138.005),95)
                    p1={'id':1,'x':0,'y':0,'antenna_m':2};p2={'id':2,'x':20,'y':0,'antenna_m':2}
                    r=env.link_samples(p1,p2,35.01,138.005,allow_below_surface=True)
                    self.assertIn('surface_research_clamped',r['quality_flags'])
                    self.assertEqual(max(s for _,_,s in r['samples']),100)
                    self.assertEqual(r['sampling']['max_correction_m'],5)
                selected=ASSETS
                b=prep();self.assertEqual(b['downloaded'],2)
                self.assertEqual(b['preparation_stats']['prepared_pairs_reused'],1)
                self.assertEqual(b['preparation_stats']['prepared_pairs_new'],1)
                self.assertEqual(b['preparation_stats']['normalized_files_new'],2)
                self.assertEqual(b['preparation_stats']['normalized_files_reused'],2)
                self.assertEqual(b['preparation_stats']['quality_pairs_reused'],1)
                self.assertEqual(b['preparation_stats']['quality_pairs_new'],1)
                self.assertEqual(b['dataset']['quality_report']['counts']['warning'],128)
                repeated=prep('cached');self.assertTrue(repeated['snapshot_reused']);self.assertEqual(repeated['dataset']['revision_sha256'],b['dataset']['revision_sha256'])
                strict=prep('cached',{'id':'strict-v1'})
                self.assertEqual(strict['preparation_stats']['prepared_pairs_reused'],2)
                self.assertEqual(strict['preparation_stats']['normalized_files_new'],0)
                self.assertEqual(strict['dataset']['quality_report']['counts']['inconsistent'],128)
                with RasterEnvironment(e.store,strict['dataset']['dataset_id'],strict['dataset']['revision_sha256']) as env:
                    with self.assertRaises(RasterError) as exc:env.link_samples(p1,p2,35.01,138.005,allow_below_surface=True)
                    self.assertEqual(exc.exception.code,'environment_inconsistent')
                self.assertEqual(len(calls),5) # one index and four assets
                load_manifest(e.store,*ref,verify_files=True) # old revision remains valid

    def test_cached_quality_report_matches_standard(self):
        from afp_lab.managed_rasters import PreparedRasters
        from afp_lab.environment_explorer import Explorer
        from afp_lab.raster_surface import file_sha256
        import numpy as np
        from affine import Affine
        import rasterio
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);e=Explorer(root/'store');cache_obj=PreparedRasters(e,CHECK,PROGRESS)
            base=root/'inputs';base.mkdir()
            def write(name,arr):
                f=base/name
                with rasterio.open(f,'w',driver='GTiff',height=2,width=2,count=1,dtype='float64',crs='EPSG:4326',transform=Affine(.001,0,138,0,-.001,35),nodata=float('nan')) as ds:ds.write(np.asarray(arr,dtype='float64'),1)
                return {'path':name,'sha256':file_sha256(f),'crs':'EPSG:4326','transform':[.001,0,138,0,-.001,35],'width':2,'height':2,'bounds_wgs84':[138,34.998,138.002,35]}
            g=write('ground.tif',[[100,100],[100,100]]);s=write('surface.tif',[[99.95,95],[101,float('nan')]])
            p=policy({'id':'clamp-v1'});expected,m=report([g],[s],base,p);(base/m[0]['path']).unlink()
            first,ms=cache_obj.quality_report([g],[s],base,p)
            self.assertEqual(expected,first);self.assertEqual(expected['counts']['warning'],1);self.assertEqual(expected['counts']['small'],1);self.assertEqual(expected['counts']['nodata'],1)
            (base/ms[0]['path']).unlink();second,_=cache_obj.quality_report([g],[s],base,p)
            self.assertEqual(first,second);self.assertEqual(cache_obj.stats['quality_pairs_new'],1);self.assertEqual(cache_obj.stats['quality_pairs_reused'],1)

    def test_normalized_file_cache_ignores_stage_path(self):
        from afp_lab.managed_rasters import PreparedRasters
        from afp_lab.environment_explorer import Explorer
        from afp_lab.raster_surface import file_sha256
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);e=Explorer(root/'store');pc=PreparedRasters(e,CHECK,PROGRESS)
            a=root/'stage-a';b=root/'stage-b';a.mkdir();b.mkdir()
            for path in (a/'raster.tif',b/'raster.tif'):path.write_bytes(b'fixture-normalised-data')
            def descriptor(path):
                return {'source_path':str(path),'source_sha256':file_sha256(path),'source_files':[{'name':path.name,'source_path':str(path),'sha256':file_sha256(path)}],'band':1,'unit_to_m':1.}
            def normalize(entry,dest,**kwargs):
                shutil.copy2(entry['source_path'],dest)
                return {'path':dest.name,'sha256':file_sha256(dest)}
            with patch('afp_lab.managed_rasters._normalise_file',side_effect=normalize) as fn:
                first=pc.normalise_one(descriptor(a/'raster.tif'),root/'first.tif')
                second=pc.normalise_one(descriptor(b/'raster.tif'),root/'second.tif')
                self.assertEqual(first['sha256'],second['sha256']);self.assertEqual(fn.call_count,1)
                self.assertEqual(pc.stats['normalized_files_new'],1);self.assertEqual(pc.stats['normalized_files_reused'],1)
                (b/'raster.tif').write_bytes(b'changed-input')
                pc.normalise_one(descriptor(b/'raster.tif'),root/'third.tif');self.assertEqual(fn.call_count,2)


class TimingTests(unittest.TestCase):
    def test_phase_timing_does_not_change_result(self):
        from afp_lab.calculation_progress import Calculation, record_timing
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);dest=root/'run';dest.mkdir();c=Calculation('a'*32,'/api/coverage')
            c.phase('coverage');c.finish();r={'directory':str(dest),'report':{'stable':True}}
            record_timing(c,r,root)
            self.assertEqual(r['report'],{'stable':True});self.assertIn('coverage',r['calculation_timing']['phases_s']);self.assertIn('saving',r['calculation_timing']['phases_s'])
            self.assertEqual(json.loads((dest/'calculation-timing.json').read_text()),r['calculation_timing'])


if __name__=='__main__':unittest.main()
