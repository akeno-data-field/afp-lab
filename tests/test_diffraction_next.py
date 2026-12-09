"""Independent numerical/unit checks for the new diffraction engine.
No GIS/native dependencies or network needed. Not ITU conformance vectors.
"""
import math
import unittest
from afp_lab import diffraction_engines as de

W=de.LIGHT_SPEED/920.6e6


def path(d,z):
    return [(d*i/(len(z)-1),h,None) for i,h in enumerate(z)]


def calc(d,z,ht=5.,hr=1.):
    return de.delta_bullington(path(d,z),d,W,z[0]+ht,z[-1]+hr)


class BullingtonTests(unittest.TestCase):
    def test_clear_path(self):
        r=calc(360,[0]*101,30,30)
        self.assertEqual(r['loss_db'],0.)
        self.assertEqual(r['actual']['mode'],'los')
        self.assertEqual(r['actual']['blocked_length_m'],0.)

    def test_single_peak_equivalent_point(self):
        # For a lone symmetric isolated peak, Eq. 54 must put the equivalent
        # point on that peak. Eq. 55 reduces to the familiar knife parameter.
        d=400.;h=16.;a=5.;b=5.
        r=calc(d,[0,0,h,0,0],a,b)['actual']
        v=(h+d*d/(8*de.EARTH_EFFECTIVE_M)-a)*math.sqrt(8/(W*d))
        j=6.9+20*math.log10(math.sqrt((v-.1)**2+1)+v-.1)
        self.assertAlmostEqual(r['point']['distance_m'],d/2,places=10)
        self.assertAlmostEqual(r['knife_db'],j,places=10)
        self.assertAlmostEqual(r['loss_db'],j+(1-math.exp(-j/6))*(10+.02*d/1000),places=10)

    def test_two_ends_control_plateau(self):
        d=360.6
        p=calc(d,[0,18,18,18,0]);one=calc(d,[0,0,18,0,0]);a=p['actual']
        self.assertGreater(p['loss_db'],one['loss_db'])
        self.assertGreater(a['tx_horizon']['distance_m'],0.)
        self.assertLess(a['tx_horizon']['distance_m'],a['rx_horizon']['distance_m'])
        self.assertGreater(a['blocked_length_m'],300.)
        self.assertTrue(a['point']['virtual'])
        self.assertGreater(a['point']['height_m'],18.)

    def test_reciprocity(self):
        z=[91,109,112,97,82,72];d=512.3
        a=calc(d,z,5.,1.);b=calc(d,z[::-1],1.,5.)
        self.assertAlmostEqual(a['loss_db'],b['loss_db'],places=10)
        self.assertAlmostEqual(a['actual']['point']['distance_m']+b['actual']['point']['distance_m'],d,places=10)
        self.assertAlmostEqual(a['actual']['blocked_length_m'],b['actual']['blocked_length_m'],places=10)
        self.assertAlmostEqual(a['effective_antenna_heights_m'][0],b['effective_antenna_heights_m'][1],places=10)

    def test_altitude_offset(self):
        d=360.;z=[-30,-13,-11,-5,-24,-37]
        a=calc(d,z);b=calc(d,[x+1000 for x in z]);self.assertAlmostEqual(a['loss_db'],b['loss_db'],places=9)

    def test_sloping_plane_fit(self):
        d=360.;p=path(d,[20,25,30,35,40])
        r=de.smooth_heights([(s,z) for s,z,_ in p],d,25.,41.)
        for a,b in zip(r,(20.,40.,5.,1.)):self.assertAlmostEqual(a,b,places=10)

    def test_smooth_fit_nonuniform_intervals(self):
        p=[(0.,12.),(1.,12.03),(42.,13.26),(99.,14.97),(100.,15.)]
        r=de.smooth_heights(p,100.,17.,16.)
        for a,b in zip(r,(12.,15.,5.,1.)):self.assertAlmostEqual(a,b,places=10)

    def test_duplicate_native_samples(self):
        p=path(100.,[0.,4.,0.]);dup=[p[0],(50.,2.,None),p[1],p[1],p[2]]
        self.assertEqual(de.delta_bullington(p,100.,W,5.,1.),de.delta_bullington(dup,100.,W,5.,1.))

    def test_dsm_endpoint_is_ground(self):
        p=[(0.,20.,40.),(50.,20.,24.),(100.,20.,22.)]
        r=de.delta_bullington(p,100.,W,25.,21.,surface=True,endpoint_ground=(20.,20.))
        self.assertGreaterEqual(r['effective_antenna_heights_m'][0],5.)
        self.assertGreaterEqual(r['effective_antenna_heights_m'][1],1.)
        self.assertAlmostEqual(r['actual']['maximum_obstruction_m'],1.000147,places=5)

    def test_spherical_identity_on_smooth_ground(self):
        for d,h1,h2 in [(360.,1.,1.),(360.,5.,1.),(1000.,1.,1.),(30000.,1.,1.),(4000.,20.,5.)]:
            with self.subTest(d=d,h1=h1,h2=h2):
                r=calc(d,[0.]*101,h1,h2)
                self.assertAlmostEqual(r['loss_db'],max(r['actual']['loss_db'],r['spherical_earth_db']),places=9)
                self.assertAlmostEqual(r['loss_db'],de.spherical(d,W,h1,h2),places=8)

    def test_spherical_interpolation_against_direct_equations(self):
        # Independent transcription of Eqs. 11–18 and 21–25, using the
        # published trigonometric cubic root rather than the production bisection.
        for d,h1,h2 in [(360.,1.,1.),(360.,5.,1.),(1000.,1.,2.),(200.,.8,.5)]:
            ae=de.EARTH_EFFECTIVE_M; H=h1+h2
            m=d*d/(4*ae*H);c=(h1-h2)/H
            b=2*math.sqrt((1+m)/(3*m))*math.cos(math.pi/3+math.acos(1.5*c*math.sqrt(3*m/(1+m)**3))/3)
            d1=d*(1+b)/2;d2=d-d1
            h=((h1-d1*d1/(2*ae))*d2+(h2-d2*d2/(2*ae))*d1)/d
            hreq=.552*math.sqrt(W*d1*d2/d)
            aem=.5*(d/(math.sqrt(h1)+math.sqrt(h2)))**2
            k=(2*math.pi*aem/W)**(-1/3)*((de.EPSILON-1)**2+(60*W*de.SIGMA)**2)**(-.25)*math.sqrt(de.EPSILON**2+(60*W*de.SIGMA)**2)
            beta=(1+1.6*k**2+.67*k**4)/(1+4.5*k**2+1.53*k**4)
            x=beta*(math.pi/(W*aem*aem))**(1/3)*d
            f=(11+10*math.log10(x)-17.6*x) if x>=1.6 else (-20*math.log10(x)-5.6488*x**1.425)
            g=[]
            for he in [h1,h2]:
                y=2*beta*(math.pi**2/(W*W*aem))**(1/3)*he;B=beta*y
                v=17.6*math.sqrt(B-1.1)-5*math.log10(B-1.1)-8 if B>2 else 20*math.log10(B+.1*B**3)
                g.append(max(v,2+20*math.log10(k)))
            expected=max(0.,(1-h/hreq)*max(0.,-f-sum(g)))
            self.assertAlmostEqual(de.spherical(d,W,h1,h2),expected,places=8)

    def test_horizon_continuity(self):
        ae=de.EARTH_EFFECTIVE_M;h1=2.;h2=3.;d=math.sqrt(2*ae)*(math.sqrt(h1)+math.sqrt(h2))
        a=de.spherical(d*(1-1e-9),W,h1,h2);b=de.spherical(d*(1+1e-9),W,h1,h2)
        self.assertAlmostEqual(a,b,places=5)

    def test_reverse_evidence_shared_base_and_ground(self):
        d=360.6;r=calc(d,[0,18,18,18,0]);value={'ground':r,'base':r,'hard':None}
        rev=de.reverse_evidence(value,d)
        self.assertEqual(rev['ground'],rev['base'])
        self.assertAlmostEqual(rev['base']['actual']['point']['distance_m']+r['actual']['point']['distance_m'],d,places=10)
        self.assertAlmostEqual(rev['base']['actual']['tx_horizon']['distance_m']+r['actual']['rx_horizon']['distance_m'],d,places=10)
        self.assertEqual(rev['base']['loss_db'],r['loss_db'])
        self.assertIs(value['ground'],value['base'])

    def test_invalid_profiles_fail(self):
        for p in [[(0,0,None),(10,0,None)],[(0,0,None),(7,0,None),(6,0,None),(10,0,None)],[(0,0,None),(5,math.nan,None),(10,0,None)]]:
            with self.assertRaises(ValueError):de.delta_bullington(p,10.,W,5.,1.)

    def test_legacy_geometry_not_replaced(self):
        sentinel={'los':False,'fresnel60':False,'profile':[[0,0,5,0]],'diffraction_db':10.,'obstacle_m':50.}
        r=de.evaluate(path(100.,[0.,10.,0.]),100.,W,5.,1.,legacy=lambda *args,**kw:dict(sentinel))
        for key in ('los','fresnel60','profile'):self.assertEqual(r[key],sentinel[key])
        self.assertNotEqual(r['diffraction_db'],sentinel['diffraction_db'])
        self.assertEqual(r['diffraction_db'],r['diffraction_evidence']['loss_db'])

class ObstacleCallbackTests(unittest.TestCase):
    def test_stage_c_hard_increment_and_unchanged_soft(self):
        # Uses the actual Stage B/C loss modules, not a reimplementation of their
        # accounting. The geometry is synthetic and the callback matches AFP.
        from afp_lab import obstacle_loss as B
        from afp_lab.classified_obstacle import evaluate
        from afp_lab.classification_layers import ClassificationPath
        intervals=[(0.,45.,0.,0.),(45.,55.,0.,5.),(55.,100.,0.,0.)]
        geometry={'distance_m':100.,'obstacle_intervals':intervals,'obstacle_contacts':[],
            'samples':sorted((s,g,z) for a,b,g,z in intervals for s in (a,(a+b)/2,b)),
            'endpoints':{'a':{'ground_m':0.,'surface_m':0.},'b':{'ground_m':0.,'surface_m':0.}}}
        def single(samples,d,w,za,zb,surface=False):
            points=[(s, (z if surface else g)+s*(d-s)/(2*de.EARTH_EFFECTIVE_M)-(za+(zb-za)*s/d)) for s,g,z in samples if 0<s<d]
            v=max(h*math.sqrt(2*d/(w*s*(d-s))) for s,h in points)
            return {'diffraction_db':de.knife(v),'los':max(h for s,h in points)<=0}
        called=[]
        def delta(samples,d,w,za,zb,surface=False):
            r=de.evaluate(samples,d,w,za,zb,surface=surface,endpoint_ground=(0.,0.),legacy=single)
            called.append(r['diffraction_db']);return r
        def run(cls,engine):
            e=dict(classification=cls,feature_id='a',original_class=cls,layer_id='fixture',revision_sha256='a'*64,source='synthetic',acquisition_period='test')
            profile=B.normalize_profile();ground=engine(geometry['samples'],100.,W,1.5,1.5)
            return evaluate(geometry,profile,920.6,(1.5,1.5),ground,engine,W,ClassificationPath([(.45,.55,cls,e)],100.))
        hard=run('building',delta)
        self.assertEqual(len(called),2);self.assertAlmostEqual(hard['hard_increment_db'],max(0.,called[1]-called[0]));self.assertEqual(hard['soft_db'],0.)
        self.assertEqual(run('vegetation',delta)['soft_db'],run('vegetation',single)['soft_db'])

if __name__=='__main__':unittest.main()
