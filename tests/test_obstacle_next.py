"""Numerical and IO tests independent of real sites or external providers."""
import copy
import json
import math
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from afp_lab import obstacle_loss as model
from afp_lab import ede_job_io as job
from afp_lab.coverage_diagnostics import summarize
from afp_lab.ede_import_draft import prepare_import


def knife(samples, d, wavelength, za, zb, surface=False):
    # Independent scalar implementation of the baseline single-edge equation;
    # repository-level tests below exercise the production evaluator separately.
    values = []
    for s,g,top in samples:
        if 0 < s < d:
            z = (top if surface else g) + s*(d-s)/(2*model.EARTH*(4/3))
            ray = za + (zb-za)*s/d
            radius = math.sqrt(wavelength*s*(d-s)/d)
            values.append((-math.sqrt(2)*(ray-z)/radius,ray>=z))
    v = max(v for v,_ in values)
    return {'diffraction_db':0. if v<=-.78 else 6.9+20*math.log10(math.hypot(v-.1,1)+v-.1),
            'los':all(los for _,los in values)}


def geometry(intervals, *, contacts=(), endpoints=None):
    d=intervals[-1][1]
    return {'distance_m':d,'obstacle_intervals':intervals,'obstacle_contacts':contacts,
            'samples':sorted([(x,g,z) for a,b,g,z in intervals for x in (a,(a+b)/2,b)],key=lambda v:v[0]),
            'endpoints':endpoints or {'a':{'ground_m':intervals[0][2],'surface_m':intervals[0][3]},
                                      'b':{'ground_m':intervals[-1][2],'surface_m':intervals[-1][3]}}}


def run(intervals, heights=(1.5,1.5), policy='generic', frequency=920., **kwargs):
    g=geometry(intervals,**kwargs);d=g['distance_m'];wl=299792458/(frequency*1e6)
    actual=tuple(g['endpoints'][key]['ground_m']+h for key,h in zip(('a','b'),heights))
    ground=knife(g['samples'],d,wl,*actual)
    result=model.evaluate(g,model.normalize_profile({'unknown_policy':policy}),frequency,actual,ground,knife,wl)
    json.dumps(result,allow_nan=False)
    return result


class ObstacleModelTests(unittest.TestCase):
    def test_reference_values(self):
        self.assertAlmostEqual(model.saturated_loss(10,.17,26.5),1.65,places=2)
        self.assertAlmostEqual(model.saturated_loss(50,.17,26.5),7.27,places=2)
        self.assertAlmostEqual(model.saturated_loss(10,.30,30),2.85,places=2)

    def test_open(self):
        result=run([(0.,100.,100.,100.)])
        for key in ('soft_db','hard_increment_db','terminal_building_db','generic_length_m'):
            self.assertEqual(result[key],0.)
        self.assertNotIn('height_only_assumed',result['quality_flags'])

    def test_ten_metre_generic(self):
        result=run([(0.,45.,0.,0.),(45.,55.,0.,5.),(55.,100.,0.,0.)])
        self.assertAlmostEqual(result['generic_length_m'],10.)
        self.assertAlmostEqual(result['soft_db'],model.saturated_loss(10,.3,30))
        self.assertEqual(result['hard_increment_db'],0.)
        self.assertIn('height_only_assumed',result['quality_flags'])

    def test_split_invariant(self):
        a=run([(0.,45.,0.,0.),(45.,55.,0.,5.),(55.,100.,0.,0.)])
        b=run([(0.,45.,0.,0.)]+[(45.+i/2,45.+(i+1)/2,0.,5.) for i in range(20)]+[(55.,100.,0.,0.)])
        self.assertAlmostEqual(a['generic_length_m'],b['generic_length_m'],places=10)
        self.assertAlmostEqual(a['soft_db'],b['soft_db'],places=10)

    def test_shared_edge_not_counted_twice(self):
        rows=list(model.nonoverlapping([(0,10,0,5),(0,10,0,7),(10,20,0,0),(10,10,0,100)],20))
        self.assertEqual(rows,[(0,10,0,7),(10,20,0,0)])

    def test_missing_gap(self):
        with self.assertRaises(model.GeometryError):list(model.nonoverlapping([(0,5,0,1),(6,10,0,1)],10))

    def test_receiver_below_surface(self):
        result=run([(0.,90.,0.,0.),(90.,100.,0.,5.)])
        self.assertTrue(result['endpoint_below_surface']['b'])
        self.assertIn('endpoint_class_assumed',result['quality_flags'])
        self.assertEqual(result['segments'][-1]['role'],'terminal_b')
        self.assertGreater(result['soft_db'],0.)

    def test_raise_both_antennas(self):
        self.assertEqual(run([(0.,100.,0.,5.)],heights=(6.,6.))['soft_db'],0.)

    def test_partial_intersection(self):
        v=model.occupied_length(0.,100.,0.,5.,100.,0.1,10.1)
        self.assertAlmostEqual(v,49.,delta=.02)

    def test_below_ground_not_soft(self):
        result=run([(0.,20.,0.,0.),(20.,80.,10.,15.),(80.,100.,0.,0.)])
        self.assertEqual(result['generic_length_m'],0.)
        self.assertIn('obstructed_ray_proxy',result['quality_flags'])

    def test_hard_sensitivity(self):
        result=run([(0.,45.,0.,0.),(45.,55.,0.,5.),(55.,100.,0.,0.)],policy='unknown-as-hard')
        self.assertGreater(result['hard_increment_db'],0.)
        self.assertEqual(result['soft_db'],0.)
        self.assertEqual(result['terminal_building_db'],0.)

    def test_terminal_run_does_not_double_count(self):
        v=run([(0.,90.,0.,0.),(90.,95.,0.,5.),(95.,100.,0.,5.)],policy='unknown-as-hard')
        self.assertEqual(v['hard_increment_db'],0.)
        self.assertEqual(v['terminal_building_db'],15.)
        self.assertEqual(v['soft_db'],0.)
        v=run([(0.,45.,0.,0.),(45.,55.,0.,5.),(55.,90.,0.,0.),(90.,100.,0.,5.)],policy='unknown-as-hard')
        self.assertGreater(v['hard_increment_db'],0.)
        self.assertEqual(v['terminal_building_db'],15.)

    def test_same_assumed_hard_run_is_outside_model(self):
        with self.assertRaises(model.SameAssumedTerminalObstacle):
            run([(0.,100.,0.,5.)],policy='unknown-as-hard')
        self.assertGreater(run([(0.,100.,0.,5.)])['soft_db'],0.)

    def test_corner_only_hard(self):
        rows=[(0.,100.,0.,0.)]
        generic=run(rows,contacts=[(50.,0.,5.)])
        hard=run(rows,policy='unknown-as-hard',contacts=[(50.,0.,5.)])
        self.assertEqual(generic['soft_db'],0.)
        self.assertGreater(hard['hard_increment_db'],0.)

    def test_hard_increment_not_sum_of_diffs(self):
        rows=[(0.,30.,0.,0.),(30.,40.,8.,13.),(40.,100.,0.,0.)]
        g=geometry(rows);wl=299792458/920e6
        terrain=knife(g['samples'],100,wl,1.5,1.5)['diffraction_db']
        combined=knife(g['samples'],100,wl,1.5,1.5,surface=True)['diffraction_db']
        self.assertAlmostEqual(terrain+run(rows,policy='unknown-as-hard')['hard_increment_db'],combined)

    def test_profile_is_frozen_and_range_checked(self):
        a=model.normalize_profile();b=model.normalize_profile(a)
        self.assertEqual(a,b)
        b['bands']['920']['generic_gamma']=9.
        self.assertEqual(a['bands']['920']['generic_gamma'],.3)
        with self.assertRaises(ValueError):model.band_for(a,868.)
        with self.assertRaises(ValueError):model.normalize_profile({'min_obstacle_height_m':float('nan')})
        with self.assertRaises(ValueError):model.normalize_profile({'unknown_policy':'future'})
        self.assertEqual(model.band_for(a,2412.),model.band_for(a,2484.))


class DiagnosticTests(unittest.TestCase):
    def test_partition(self):
        cells=[[None,{'unknown':'source_location'},{'unknown':'surface_nodata'}],
               [{'reachable':True,'quality_flags':['height_only_assumed']},{'reachable':False}]]
        v=summarize(cells)
        self.assertEqual(v['total_points'],4)
        self.assertEqual(v['evaluable'],3)
        self.assertEqual(v['known'],2)
        self.assertEqual(v['assumed'],1)
        self.assertEqual(v['unknown_reasons'],{'surface_nodata':1})
        self.assertEqual(v['excluded'],1)
        self.assertEqual(v['known_fraction'],2/3)
        self.assertEqual(v['reachable_fraction'],.5)

    def test_zero_denominator(self):
        self.assertIsNone(summarize([[None,{'unknown':'source_location'}]])['known_fraction'])


class JobIOTests(unittest.TestCase):
    def test_permission_error_retry(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'job.json';job.atom(p,{'state':'queued'});actual=job.os.replace
            with patch.object(job.os,'replace',side_effect=[PermissionError('sharing'),PermissionError('sharing'),None]) as fake:
                def replace(a,b):
                    if fake.call_count<3:raise PermissionError('sharing')
                    return actual(a,b)
                fake.side_effect=replace
                job.atom(p,{'state':'complete'})
                self.assertEqual(fake.call_count,3)
            self.assertEqual(job.read(p),{'state':'complete'})
            self.assertFalse(list(Path(t).glob('.write-*')))

    def test_persistent_error_preserves_old_json(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'job.json';job.atom(p,{'state':'queued'})
            with patch.object(job.os,'replace',side_effect=PermissionError('sharing')) as fake, patch.object(job.time,'sleep'):
                with self.assertRaises(PermissionError):job.atom(p,{'state':'complete'})
                self.assertEqual(fake.call_count,7)
            self.assertEqual(job.read(p),{'state':'queued'})
            self.assertFalse(list(Path(t).glob('.write-*')))

    def test_parallel_readers_and_writer(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'job.json';job.atom(p,{'n':0,'text':'a'*2000});errors=[]
            def writer():
                try:
                    for n in range(30):job.atom(p,{'n':n,'text':'a'*2000})
                except BaseException as exc:errors.append(exc)
            def reader():
                try:
                    for _ in range(100):self.assertEqual(len(job.read(p)['text']),2000)
                except BaseException as exc:errors.append(exc)
            threads=[threading.Thread(target=f) for f in (writer,reader,reader,reader)]
            for t in threads:t.start()
            for t in threads:t.join()
            self.assertEqual(errors,[])
            p.unlink()


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.data={'format':'afp-ede-import-draft','schema_version':1,'source_profile_id':'fixture',
                   'dataset':{'id':'demo','roles':['ground','surface'],'height_unit':'m','vertical_reference':{
                        'mode':'relative_same_product','absolute_reference_verified':False,'scope':'this_pair_set_only','evidence':'paired files'},
                       'quality_policy':{'mode':'research_clamp','small_difference_m':.1,'max_correction_m':.5,'reason':'research'}},
                   'confirmations':{'reviewed':True,'license_accepted':True}}
    def lookup(self,ident):
        self.assertEqual(ident,'fixture')
        return {'data':{'label':'Fixture','source':'known source','license':'terms','license_url':'https://example.org/terms','vertical_reference':'relative datum','alignment_evidence':'needs review'}}
    def validate(self,q):
        self.assertIn(q['id'],('strict-v1','research-clamp-v1'))
    def preview(self):return prepare_import(self.data,self.lookup,self.validate)
    def test_preview_does_not_accept_terms(self):
        before=copy.deepcopy(self.data);p=self.preview()
        self.assertEqual(self.data,before)
        self.assertEqual(p['metadata']['alignment_mode'],'relative')
        self.assertIn('absolute reference unverified',p['metadata']['alignment_evidence'])
        self.assertEqual(p['metadata']['source'],'known source')
        self.assertEqual(p['confirmations'],{'reviewed':False,'license_accepted':False})
    def test_invalid_version_scope_and_extra_fields(self):
        for mutation in (lambda d:d.update(schema_version=2),lambda d:d.update(url='https://example.org'),
                         lambda d:d['dataset']['vertical_reference'].update(scope='world'),
                         lambda d:d['dataset']['vertical_reference'].update(absolute_reference_verified=True)):
            before=copy.deepcopy(self.data);mutation(self.data)
            with self.assertRaises(ValueError):self.preview()
            self.data=before


if __name__=='__main__':unittest.main()
