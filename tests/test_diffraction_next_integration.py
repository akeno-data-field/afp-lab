"""Run in the real AFP Lab checkout after Stage C and diffraction extension.
Synthetic DEM/DSM only; no field data, network access, or calibration.
"""
import copy
import math
import unittest
from unittest.mock import patch
from afp_lab import diffraction_engines as de
from afp_lab.coverage import compute, inspect_cell
from afp_lab.environment import EnvironmentContext, normalize_environment, normalize_propagation, TERRAIN_MODEL, SURFACE_MODEL, OBSTACLE_MODEL, P2108_MODEL
from afp_lab.propagation import evaluate_link, propagation_snapshot
from afp_lab.planning_environment import validate_implementation, require_legacy_model
from tests import test_propagation as prior
from tests import test_classification_next_integration as stage_c

SETTINGS=dict(prior.SETTINGS,frequency_mhz=920.6)


def config(model, engine=None):
    v={'schema':'afp-propagation-v1','model_id':model}
    if engine is not None:v['diffraction_engine']=engine
    return v


class Plateau:
    provenance={'fixture':'synthetic plateau'}
    def sample(self,lat,lon):
        y=6371008.8*math.radians(lat)
        return 118. if 80<=y<=260 else 100.


class EngineIntegrationTests(unittest.TestCase):
    def test_legacy_defaults_and_invalid_engine(self):
        old=config(TERRAIN_MODEL)
        self.assertEqual(normalize_propagation(old),normalize_propagation(config(TERRAIN_MODEL,de.SINGLE)))
        self.assertEqual(propagation_snapshot(old)['diffraction'],'single-dominant-knife-edge')
        self.assertNotIn('diffraction_implementation',propagation_snapshot(old))
        for name in ('p526-future',None,[],''):
            with self.assertRaises(ValueError):normalize_propagation(dict(old,diffraction_engine=name))
        new=config(TERRAIN_MODEL,de.DELTA)
        self.assertEqual(propagation_snapshot(new)['diffraction_implementation'],de.descriptor())
        with self.assertRaises(ValueError):validate_implementation(propagation_snapshot(old),{'model':TERRAIN_MODEL,'propagation':new})
        with self.assertRaises(ValueError):require_legacy_model({'environment':normalize_environment(),'propagation':new})

    def test_plateau_and_frozen_comparison(self):
        ctx=EnvironmentContext(normalize_environment(),Plateau())
        field={'geography':dict(SETTINGS,origin_lat=0.,origin_lon=0.,profile_step_m=10.),
               'nodes':[{'id':1,'lat':0.,'lon':0.,'antenna_m':5.,'label':'synthetic'}],
               'messages':[],'environment':ctx.config,'propagation':config(TERRAIN_MODEL)}
        request={'source_id':1,'radius_m':400.,'spacing_m':100.,'receiver_antenna_m':1.,'stable_margin_db':10.}
        frozen=compute(field,request,ctx,source_kind='synthetic_test');before=copy.deepcopy(frozen)
        p=frozen['plan'];row=0;col=p['center_index']
        v=inspect_cell(frozen,row,col,ctx,compare_engines=True)['link']
        self.assertEqual(frozen,before)
        self.assertNotIn('diffraction_evidence',v)
        old,new=v['diffraction_comparison'];self.assertTrue(old['selected']);self.assertFalse(new['selected'])
        self.assertEqual(old['state'],'ok');self.assertEqual(new['state'],'ok')
        self.assertGreater(new['base_diffraction_db'],old['base_diffraction_db'])
        self.assertGreater(new['evidence']['base']['actual']['blocked_length_m'],100.)
        self.assertEqual(v['rssi_dbm'],old['rssi_dbm'])
        newer=copy.deepcopy(field);newer['propagation']=config(TERRAIN_MODEL,de.DELTA)
        fresh=compute(newer,request,ctx,source_kind='synthetic_test')
        self.assertEqual(fresh['plan']['propagation']['diffraction_engine'],de.DELTA)
        actual=inspect_cell(fresh,row,col,ctx,compare_engines=True)['link']
        self.assertEqual(actual['rssi_dbm'],new['rssi_dbm'])
        self.assertEqual(actual['diffraction_comparison'][0]['rssi_dbm'],old['rssi_dbm'])
        self.assertEqual(v['ground_profile'],actual['ground_profile'])
        self.assertEqual(v['los'],actual['los'])

    def test_strict_surface_uses_new_engine_once(self):
        ctx=prior.surface_context(prior.DirectionalSurface())
        v=evaluate_link(prior.A,prior.B,ctx,0,0,10,SETTINGS,propagation=config(SURFACE_MODEL,de.DELTA))
        loss=v['loss_breakdown'];e=v['diffraction_evidence']
        self.assertAlmostEqual(loss['base_diffraction_db'],e['base']['loss_db'],places=5)
        self.assertAlmostEqual(loss['total_loss_db'],loss['fspl_db']+loss['base_diffraction_db'],places=5)
        self.assertEqual(v['los_basis'],'surface');self.assertFalse(v['los'])

    def test_p2108_reference_geometry_uses_new_engine(self):
        ctx=EnvironmentContext(prior.with_clutter(),prior.Ground(ridge=True))
        with patch('afp_lab.clutter_p2108.height_gain',side_effect=[3.,5.]),patch('afp_lab.clutter_p2108.ensure_available',return_value={'fixture':True}):
            v=evaluate_link(prior.A,prior.B,ctx,0,0,10,SETTINGS,propagation=config(P2108_MODEL,de.DELTA))
        self.assertFalse(v['physical_geometry']['los']);self.assertTrue(v['reference_geometry']['los'])
        loss=v['loss_breakdown'];self.assertEqual(loss['clutter_tx_db'],3.);self.assertEqual(loss['clutter_rx_db'],5.)
        self.assertAlmostEqual(loss['base_diffraction_db'],v['diffraction_evidence']['base']['loss_db'],places=5)
        self.assertAlmostEqual(loss['total_loss_db'],loss['fspl_db']+loss['base_diffraction_db']+8.,places=5)

    @unittest.skipUnless(stage_c.HAS_CLASSIFICATION, 'Optional classification dependencies are not installed')
    def test_registered_classified_hard_uses_same_engine(self):
        fixture=stage_c.NativeClassificationTests('test_real_registered_classes_different_losses')
        self.addCleanup(fixture.doCleanups);fixture.setUp()
        from afp_lab.environment import resolve_environment
        def run(cls,engine):
            refs=[] if cls is None else [fixture.ref(cls)]
            with resolve_environment(dict(fixture.config,classification_layers=refs),None,fixture.store) as ctx:
                return evaluate_link(fixture.a,fixture.b,ctx,0,0,10.,fixture.settings,propagation=config(OBSTACLE_MODEL,engine))
        building=run('building',de.DELTA);loss=building['loss_breakdown'];e=building['diffraction_evidence']
        self.assertIsNotNone(e['hard'])
        self.assertAlmostEqual(loss['hard_increment_db'],max(0.,e['hard']['loss_db']-e['ground']['loss_db']),places=5)
        self.assertAlmostEqual(loss['total_loss_db'],sum(loss[k] for k in ('fspl_db','base_diffraction_db','hard_increment_db','soft_db','terminal_building_db','extra_loss_db')),places=5)
        vegetation=run('vegetation',de.DELTA);old=run('vegetation',de.SINGLE)
        self.assertEqual(vegetation['loss_breakdown']['soft_db'],old['loss_breakdown']['soft_db'])
        self.assertEqual(vegetation['obstacle_summary']['soft_lengths_m'],old['obstacle_summary']['soft_lengths_m'])
        self.assertEqual(vegetation['loss_breakdown']['hard_increment_db'],0.)
        generic=run(None,de.DELTA);self.assertIsNotNone(generic['diffraction_evidence']);self.assertGreater(generic['loss_breakdown']['soft_db'],0.)

if __name__=='__main__':unittest.main()
