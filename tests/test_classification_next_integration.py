"""Repository-level tests: real registered DEM/DSM and classification files.
Run only after apply.py in the AFP Lab checkout. No external services.
"""
import json
import importlib.util
import math
import tempfile
import unittest
from pathlib import Path
from afp_lab.classification_layers import register
from afp_lab.environment import resolve_environment, OBSTACLE_MODEL, TERRAIN_MODEL
from afp_lab.propagation import evaluate_link
from afp_lab.surface_import import register_dataset
from tests.test_surface_import import draft_for, write_raster


HAS_CLASSIFICATION = all(importlib.util.find_spec(m) for m in ('shapely', 'rasterio', 'pyproj'))


@unittest.skipUnless(HAS_CLASSIFICATION, 'Optional classification dependencies are not installed')
class NativeClassificationTests(unittest.TestCase):
    def setUp(self):
        import numpy as np
        from affine import Affine
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.store=self.root/'store'
        self.step=math.degrees(1/6371008.8);tr=Affine(self.step,0,-5*self.step,0,-self.step,5*self.step)
        ground=np.zeros((10,40),dtype='float64');surface=ground.copy();surface[:,12:17]=5
        dem=write_raster(self.root/'dem.tif',ground,transform=tr);dsm=write_raster(self.root/'dsm.tif',surface,transform=tr)
        d=register_dataset(draft_for(dem,dsm),self.store)
        self.config={'schema':'afp-environment-v1','ground':{'kind':'registered_dem','dataset_id':d['dataset_id'],'revision_sha256':d['revision_sha256']},'surface':{'kind':'dataset_surface'}}
        self.a={'id':1,'x':.25,'y':.25,'antenna_m':5.};self.b={'id':2,'x':20.25,'y':.25,'antenna_m':1.5}
        self.settings={'frequency_mhz':920.6,'tx_dbm':13.,'sensitivity_dbm':-120.,'extra_loss_db':0.,'antenna_gain_db':0.}
    def ref(self,cls):
        p=self.root/(cls+'.geojson');s=self.step
        geom={'type':'Polygon','coordinates':[[[7*s,-s],[12*s,-s],[12*s,s],[7*s,s],[7*s,-s]]]}
        p.write_text(json.dumps({'type':'FeatureCollection','features':[{'type':'Feature','id':cls,'geometry':geom,'properties':{'class':cls}}]}),encoding='utf-8')
        doc=register(self.store,p,layer_id=cls,role='feature_classification',label=cls,source='synthetic fixture',license='test fixture',acquisition_period='synthetic')
        return {k:doc[k] for k in ('layer_id','revision_sha256')}
    def predict(self,refs=(),model=OBSTACLE_MODEL):
        cfg=dict(self.config,classification_layers=list(refs))
        ctx=resolve_environment(cfg,None,self.store)
        with ctx:
            result=evaluate_link(self.a,self.b,ctx,0,0,10.,self.settings,propagation={'schema':'afp-propagation-v1','model_id':model})
            return result,ctx.snapshot()
    def test_real_registered_classes_different_losses(self):
        generic,_=self.predict();building,bs=self.predict([self.ref('building')]);vegetation,vs=self.predict([self.ref('vegetation')])
        self.assertGreater(building['loss_breakdown']['hard_increment_db'],0)
        self.assertEqual(building['loss_breakdown']['soft_db'],0.)
        self.assertAlmostEqual(vegetation['obstacle_summary']['soft_lengths_m']['vegetation'],5.,places=4)
        self.assertEqual(vegetation['loss_breakdown']['hard_increment_db'],0.)
        self.assertLess(vegetation['loss_breakdown']['soft_db'],generic['loss_breakdown']['soft_db'])
        self.assertTrue(bs['classification']);self.assertTrue(vs['classification'])
        self.assertTrue(any(r['class']=='building' and r['evidence'] for r in building['obstacle_segments']))
    def test_terrain_is_unchanged(self):
        base,_=self.predict(model=TERRAIN_MODEL);other,snap=self.predict([self.ref('building')],model=TERRAIN_MODEL)
        self.assertEqual(base['rssi_dbm'],other['rssi_dbm']);self.assertNotIn('classification',snap)
    def test_pinned_missing_layer_explicit_failure(self):
        ref=self.ref('building');ref['revision_sha256']='0'*64
        with self.assertRaises(ValueError) as e:self.predict([ref])
        self.assertEqual(getattr(e.exception,'code',None),'classification_unavailable')

if __name__=='__main__':unittest.main()
