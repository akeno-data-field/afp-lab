import copy
import io
import json
import math
import tempfile
import unittest
import zipfile
from pathlib import Path
import importlib.util

from afp_lab import ede_catalog as cat
from afp_lab.environment_explorer import Explorer, safe_member
from afp_lab.raster_surface import RasterEnvironment, RasterError, load_manifest
from afp_lab.surface_quality import classify, policy
from afp_lab.surface_import import register_dataset
from afp_lab.terrain import EARTH
from tests.test_surface_import import draft_for, write_raster

HAS_RASTER = importlib.util.find_spec('rasterio') is not None
HAS_PIL = importlib.util.find_spec('PIL') is not None


def var(n):
    out=bytearray()
    while n>=128:out.append((n&127)|128);n>>=7
    out.append(n);return bytes(out)


def fld(n,v):
    return var(n*8+2)+var(len(v))+v if isinstance(v,bytes) else var(n*8)+var(v)


def fixture_mvt():
    tags=bytes([0,0,1,1]);coords=[9,0,0,26,200,0,0,200,199,0,15]
    f=fld(2,tags)+fld(3,3)+fld(4,b''.join(var(v) for v in coords))
    layer=fld(1,b'Grid')+fld(2,f)+fld(3,b'MESH_NO')+fld(3,b'URL')+fld(4,fld(1,b'A01'))+fld(4,fld(1,b'https://example.org/A01.zip'))+fld(5,4096)+fld(15,2)
    return fld(3,layer)


class CatalogTests(unittest.TestCase):
    def test_mvt_generic_properties(self):
        a=cat.decode_mvt(fixture_mvt(),14,14493,6446,'Grid','MESH_NO','URL')[0]
        self.assertEqual(a['asset_id'],'A01');self.assertEqual(a['url'],'https://example.org/A01.zip')
        self.assertLess(a['bounds'][0],a['bounds'][2])
    def test_xyz_and_bounds(self):
        self.assertEqual(cat.parse_xyz(b'16/57287/25996\n15/1/2\n',16),{(16,57287,25996)})
        with self.assertRaises(ValueError):cat.parse_xyz(b'unknown index',16)
        with self.assertRaises(ValueError):cat.tile_range([-180,-80,180,80],16)
    def test_profile_unknown_version_and_host(self):
        with tempfile.TemporaryDirectory() as t:
            profiles=Explorer(t).profiles();self.assertEqual(len(profiles),2)
            p=copy.deepcopy(profiles[0]);p['schema_version']=99
            with self.assertRaises(ValueError):cat.validate_profile(p)
        with self.assertRaises(ValueError):cat.url('https://localhost/x',['example.org'])
    def test_zip_escape(self):
        for name in ('../outside.tif','/absolute.tif','C:/outside.tif','a/../../bad.tif'):
            with self.assertRaises(ValueError):safe_member(zipfile.ZipInfo(name))
    def test_quality_policy(self):
        p=policy({'id':'research-clamp-v1','small_m':.1,'max_m':.5,'reason':'fixture'})
        self.assertEqual(classify(10,9.95,p)[1],'small')
        self.assertEqual(classify(10,9.7,p)[1],'warning')
        self.assertIsNone(classify(10,9.4,p)[0]);self.assertIsNone(classify(10,9.95,policy())[0])


@unittest.skipUnless(HAS_RASTER and HAS_PIL,'optional raster and image dependencies')
class NumericImageTests(unittest.TestCase):
    def test_signed_png_and_northwest_point(self):
        import numpy as np
        from PIL import Image
        import rasterio
        with tempfile.TemporaryDirectory() as t:
            a=np.zeros((256,256,4),dtype=np.uint8);a[:,:,3]=255;a[0,0,:3]=[255,255,156];a[0,1,:3]=[0,0,200];a[0,2,3]=0
            b=io.BytesIO();Image.fromarray(a).save(b,format='PNG');dest=Path(t)/'decode.tif'
            cat.decode_image(b.getvalue(),dest,(16,57287,25996),{'tile_size':256,'sample_location':'northwest-point'},{'encoding':'signed-rgb24','scale_m':.01})
            with rasterio.open(dest) as ds:
                v=ds.read(1,masked=True);self.assertAlmostEqual(v[0,0],-1);self.assertAlmostEqual(v[0,1],2);self.assertTrue(v.mask[0,2])
                span=2*cat.WORLD/2**16;self.assertAlmostEqual(ds.xy(0,0)[0],-cat.WORLD+57287*span,places=6)
    def test_lossless_webp_and_lossy_rejection(self):
        from PIL import Image
        import numpy as np
        img=Image.fromarray(np.full((256,256,3),15,dtype=np.uint8));settings={'tile_size':256,'sample_location':'pixel-center'};d={'encoding':'signed-rgb24','scale_m':.01}
        with tempfile.TemporaryDirectory() as t:
            b=io.BytesIO();img.save(b,format='WEBP',lossless=True);cat.decode_image(b.getvalue(),Path(t)/'ok.tif',(1,0,0),settings,d)
            b=io.BytesIO();img.save(b,format='WEBP',lossless=False)
            with self.assertRaises(ValueError):cat.decode_image(b.getvalue(),Path(t)/'bad.tif',(1,0,0),settings,d)


@unittest.skipUnless(HAS_RASTER,'optional raster dependency')
class RegistryTests(unittest.TestCase):
    def test_zip_review_register_and_repeat_revision(self):
        import numpy as np
        from affine import Affine
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);step=math.degrees(1/EARTH);tr=Affine(step,0,-5*step,0,-step,5*step)
            a=np.zeros((10,20),dtype='float64');b=a.copy();b[:,10]=-.25
            dem=write_raster(root/'ground.tif',a,transform=tr);dsm=write_raster(root/'surface.tif',b,transform=tr)
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:
                for role,f in [('DEM',dem),('DSM2',dsm)]:
                    inner=io.BytesIO()
                    with zipfile.ZipFile(inner,'w') as z2:z2.write(f,'tile.tif')
                    z.writestr(role+'/tile.zip',inner.getvalue())
            e=Explorer(root/'store');raw=buf.getvalue();u=e.upload(io.BytesIO(raw),len(raw),'regional.zip')
            args={'inputs':[{'input_id':u['input_id'],'role':'auto'}], 'metadata':{'dataset_id':'test','unit':'m','vertical_reference':'fixture','alignment_evidence':'fixture','alignment_mode':'relative','source':'fixture','license':'fixture'},'quality_policy':{'id':'research-clamp-v1','small_m':.1,'max_m':.5,'reason':'test'}}
            r=e.inspect(args,lambda:None,lambda *x:None);self.assertTrue(r['ready']);self.assertEqual(r['quality_report']['counts']['warning'],10)
            d=e.register({'draft_id':r['draft_id'],'accept_policy':True},lambda:None,lambda *x:None)['dataset'];self.assertEqual(d['schema'],'afp-environment-dataset-v2')
            r2=e.inspect(args,lambda:None,lambda *x:None);d2=e.register({'draft_id':r2['draft_id'],'accept_policy':True},lambda:None,lambda *x:None)['dataset'];self.assertEqual(d['revision_sha256'],d2['revision_sha256'])
            with RasterEnvironment(e.store,d['dataset_id'],d['revision_sha256']) as env:
                v=env.link_samples({'id':1,'x':.25,'y':.25,'antenna_m':2},{'id':2,'x':10.25,'y':.25,'antenna_m':2},0,0)
                self.assertIn('surface_research_clamped',v['quality_flags']);self.assertEqual(max(s for _,_,s in v['samples']),0)
    def test_finer_ground_nodata(self):
        import numpy as np
        from affine import Affine
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);s=math.degrees(1/EARTH)
            a=np.zeros((20,40));a[:,13]=float('nan');b=np.zeros((10,20))
            dem=write_raster(root/'dem.tif',a,transform=Affine(s/2,0,-5*s,0,-s/2,5*s),nodata=float('nan'))
            dsm=write_raster(root/'dsm.tif',b,transform=Affine(s,0,-5*s,0,-s,5*s))
            d=register_dataset(draft_for(dem,dsm),root/'store',quality_policy={'id':'strict-v1'})
            with RasterEnvironment(root/'store',d['dataset_id'],d['revision_sha256']) as e:
                with self.assertRaises(RasterError) as err:e.link_samples({'id':1,'x':.25,'y':.25,'antenna_m':2},{'id':2,'x':10.25,'y':.25,'antenna_m':2},0,0)
                self.assertEqual(err.exception.code,'ground_nodata')
    def test_mock_download_and_cache(self):
        with tempfile.TemporaryDirectory() as t:
            count=[]
            def fake(url,hosts,limit):
                count.append(url)
                return b'16/57287/25996\n' if url.endswith('.txt') else b'fixture-image'
            e=Explorer(t,fetcher=fake);p=e.query({'source_id':'gsj-hyogo-dem-dsm','bounds':cat.tile_bbox(16,57287,25996)},lambda:None,lambda *x:None)
            self.assertEqual(p['asset_count'],2);args={'plan_id':p['plan_id'],'plan_sha256':p['plan_sha256'],'accept_terms':True}
            self.assertEqual(e.download(args,lambda:None,lambda *x:None)['downloaded'],2)
            n=len(count);self.assertEqual(e.download(args,lambda:None,lambda *x:None)['reused'],2);self.assertEqual(len(count),n)

    @unittest.skipUnless(HAS_PIL, 'optional image dependency')
    def test_paired_download_review_requires_matching_receipts_and_explicit_registration(self):
        from PIL import Image
        from afp_lab.environment_explorer import review_metadata
        def fake(url,hosts,limit):
            if url.endswith('.txt'):return b'16/57287/25996\n'
            im=Image.new('RGB',(512,512),(0,4,20 if 'hyogodem' in url else 120))
            out=io.BytesIO();im.save(out,format='PNG');return out.getvalue()
        noop=lambda *args:None
        with tempfile.TemporaryDirectory() as t:
            e=Explorer(t,fetcher=fake)
            plan=e.query({'source_id':'gsj-hyogo-dem-dsm','bounds':cat.tile_bbox(16,57287,25996)},noop,noop)
            result=e.download({'plan_id':plan['plan_id'],'plan_sha256':plan['plan_sha256'],'accept_terms':True},noop,noop)
            meta=result['review_metadata'];self.assertEqual(meta['alignment_mode'],'profile_relative')
            entries=[e.get('inputs',v['input_id']) for v in result['inputs']]
            self.assertIsNone(review_metadata(entries[:1]));self.assertIsNone(review_metadata(entries+[{}]))
            altered=copy.deepcopy(entries);altered[1]['profile']['data']['label']='different';self.assertIsNone(review_metadata(altered))
            args=dict(inputs=result['inputs'],metadata=meta,quality_policy={'id':'strict-v1'})
            with self.assertRaisesRegex(ValueError,'paired download'):
                e.inspect(dict(args,inputs=result['inputs'][:1]),noop,noop)
            with self.assertRaisesRegex(ValueError,'paired download'):
                e.inspect(dict(args,metadata=dict(meta,alignment_evidence='unsupported')),noop,noop)
            draft=e.inspect(args,noop,noop);self.assertTrue(draft['ready']);self.assertGreater(draft['quality_report']['counts']['valid'],0)
            with self.assertRaisesRegex(ValueError,'Explicitly confirm'):
                e.register({'draft_id':draft['draft_id'],'accept_policy':False},noop,noop)
            e.register({'draft_id':draft['draft_id'],'accept_policy':True},noop,noop)

    def test_builtin_review_only_inherited_for_matching_local_provider(self):
        from afp_lab.environment_explorer import with_builtin_review
        with tempfile.TemporaryDirectory() as t:
            e=Explorer(t);builtin=e.profile('gsj-hyogo-dem-dsm');old=copy.deepcopy(builtin)
            old['data'].pop('review_metadata');e.save_profile(old)
            self.assertEqual(e.profile('gsj-hyogo-dem-dsm')['data']['review_metadata'],builtin['data']['review_metadata'])
            self.assertNotIn('review_metadata',json.loads((e.root/'sources'/'gsj-hyogo-dem-dsm.json').read_text(encoding='utf-8'))['data'])
            old['data']['decoder']['scale_m']=1
            self.assertNotIn('review_metadata',with_builtin_review(old,builtin)['data'])
