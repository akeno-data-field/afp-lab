"""Run in the actual 9b6cafe checkout AFTER applying the candidate.
No private coordinates, live providers, or existing data are used.
"""
import importlib.util
import math
from pathlib import Path
import tempfile
import unittest

from afp_lab.environment import resolve_environment, TERRAIN_MODEL, SURFACE_MODEL, OBSTACLE_MODEL
from afp_lab.propagation import evaluate_link, PropagationError
from afp_lab.surface_import import register_dataset
from tests.test_surface_import import draft_for, write_raster


@unittest.skipUnless(importlib.util.find_spec('rasterio'), 'Rasterio optional dependency is unavailable')
class NativeObstacleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.settings = {'frequency_mhz': 923., 'tx_dbm': 13., 'sensitivity_dbm': -120.,
                         'extra_loss_db': 0., 'antenna_gain_db': 0.}
        self.a = {'id': 1, 'x': .25, 'y': .25, 'antenna_m': 5.}
        self.b = {'id': 2, 'x': 20.25, 'y': .25, 'antenna_m': 1.5}

    def context(self, obstacle_slice=None, *, missing=False):
        import numpy as np
        from affine import Affine
        step=math.degrees(1 / 6371008.8)
        tr=Affine(step,0,-5*step,0,-step,5*step)
        ground=np.zeros((10,40),dtype='float64');surface=ground.copy()
        if obstacle_slice is not None:surface[:,obstacle_slice]=5.
        if missing:surface[:,15]=float('nan')
        dem=write_raster(self.root/'dem.tif',ground,transform=tr)
        dsm=write_raster(self.root/'dsm.tif',surface,transform=tr)
        store=self.root/'store'
        registered=register_dataset(draft_for(dem,dsm),store)
        cfg={'schema':'afp-environment-v1', 'ground':{'kind':'registered_dem',
              'dataset_id':registered['dataset_id'],'revision_sha256':registered['revision_sha256']},
              'surface':{'kind':'dataset_surface'}}
        ctx=resolve_environment(cfg,None,store)
        self.addCleanup(ctx.close)
        return ctx

    def predict(self, ctx, model, policy=None):
        p={'schema':'afp-propagation-v1','model_id':model}
        if policy:p['obstacle_profile']={'unknown_policy':policy}
        return evaluate_link(self.a,self.b,ctx,0,0,10.,self.settings,propagation=p)

    def test_clear_native_path(self):
        ctx=self.context()
        a=self.predict(ctx,TERRAIN_MODEL);b=self.predict(ctx,OBSTACLE_MODEL)
        self.assertEqual(a['rssi_dbm'],b['rssi_dbm'])
        self.assertEqual(b['loss_breakdown']['soft_db'],0.)
        self.assertEqual(b['loss_breakdown']['hard_increment_db'],0.)
        self.assertEqual(b['schema'],'afp-link-prediction-v3')

    def test_low_receiver_generic_vs_strict(self):
        ctx=self.context(slice(20,30))
        with self.assertRaises(PropagationError) as raised:self.predict(ctx,SURFACE_MODEL)
        self.assertEqual(raised.exception.code,'endpoint_surface_ambiguous')
        generic=self.predict(ctx,OBSTACLE_MODEL)
        self.assertTrue(generic['obstacle_summary']['endpoint_below_surface']['b'])
        self.assertGreater(generic['loss_breakdown']['soft_db'],0.)
        self.assertEqual(generic['physical_geometry']['rx']['antenna_m'],1.5)
        hard=self.predict(ctx,OBSTACLE_MODEL,'unknown-as-hard')
        self.assertEqual(hard['loss_breakdown']['terminal_building_db'],15.)
        self.assertEqual(hard['loss_breakdown']['hard_increment_db'],0.)

    def test_interior_native_column(self):
        ctx=self.context(slice(12,17))
        generic=self.predict(ctx,OBSTACLE_MODEL)
        self.assertAlmostEqual(generic['obstacle_summary']['generic_length_m'],5.,places=4)
        hard=self.predict(ctx,OBSTACLE_MODEL,'unknown-as-hard')
        self.assertGreater(hard['loss_breakdown']['hard_increment_db'],0.)
        self.assertEqual(hard['loss_breakdown']['soft_db'],0.)

    def test_nodata_stays_unknown(self):
        ctx=self.context(missing=True)
        with self.assertRaises(PropagationError) as raised:self.predict(ctx,OBSTACLE_MODEL)
        self.assertEqual(raised.exception.code,'surface_nodata')
        self.assertTrue(raised.exception.is_unknown)


if __name__=='__main__': unittest.main()
