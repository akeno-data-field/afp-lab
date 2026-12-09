"""Synthetic, public-coordinate-independent Stage C tests."""
import copy
import importlib.util
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from afp_lab import obstacle_loss as B
from afp_lab.classification_layers import (ClassificationPath, ClassificationContext, register,
    load, normalize_refs, list_layers, preview, WORLD_COVER, ALGORITHM)
from afp_lab.classification_sources import tile_range, worldcover_names, RangeSource
from afp_lab.classified_obstacle import evaluate


def knife(samples,d,wavelength,za,zb,surface=False):
    vals=[]
    for s,g,t in samples:
        if 0<s<d:
            z=(t if surface else g)+s*(d-s)/(2*B.EARTH*(4/3));ray=za+(zb-za)*s/d;rad=math.sqrt(wavelength*s*(d-s)/d)
            vals.append((-math.sqrt(2)*(ray-z)/rad,ray>=z))
    v=max(x[0] for x in vals)
    return dict(diffraction_db=0 if v<=-.78 else 6.9+20*math.log10(math.hypot(v-.1,1)+v-.1),los=all(x[1] for x in vals))


def ev(cls,ident='1',original=None):
    return dict(classification=cls,feature_id=ident,original_class=original or cls,layer_id='synthetic',revision_sha256='a'*64,source='synthetic',acquisition_period='test')


def run(intervals,raw,policy='generic',heights=(1.5,1.5)):
    d=intervals[-1][1];wl=299792458/920e6
    g=dict(distance_m=d,obstacle_intervals=intervals,obstacle_contacts=[],samples=sorted([(x,y,z) for a,b,y,z in intervals for x in (a,(a+b)/2,b)]),endpoints={'a':{'ground_m':intervals[0][2],'surface_m':intervals[0][3]},'b':{'ground_m':intervals[-1][2],'surface_m':intervals[-1][3]}})
    abs_height=(intervals[0][2]+heights[0],intervals[-1][2]+heights[1]);ground=knife(g['samples'],d,wl,*abs_height)
    return evaluate(g,B.normalize_profile({'unknown_policy':policy}),920,abs_height,ground,knife,wl,ClassificationPath(raw,d))


class LossTests(unittest.TestCase):
    intervals=[(0.,45.,0.,0.),(45.,55.,0.,5.),(55.,100.,0.,0.)]
    def test_building(self):
        r=run(self.intervals,[(.45,.55,'building',ev('building'))]);self.assertGreater(r['hard_increment_db'],0);self.assertEqual(r['soft_db'],0);self.assertEqual(r['terminal_building_db'],0)
    def test_vegetation(self):
        r=run(self.intervals,[(.45,.55,'vegetation',ev('vegetation'))]);self.assertAlmostEqual(r['soft_lengths_m']['vegetation'],10);self.assertAlmostEqual(r['soft_db'],1.65,places=2);self.assertEqual(r['hard_increment_db'],0)
    def test_unknown(self):
        r=run(self.intervals,[]);self.assertAlmostEqual(r['generic_length_m'],10);self.assertAlmostEqual(r['soft_db'],2.85,places=2);self.assertIn('height_only_assumed',r['quality_flags'])
    def test_unknown_as_hard_keeps_vegetation_soft(self):
        r=run(self.intervals,[(.45,.55,'vegetation',ev('vegetation'))],policy='unknown-as-hard');self.assertEqual(r['hard_increment_db'],0);self.assertGreater(r['soft_db'],0)
    def test_priority_conflict(self):
        r=run(self.intervals,[(.45,.55,'vegetation',ev('vegetation')),(.45,.55,'building',ev('building'))]);self.assertIn('classification_conflict',r['quality_flags']);self.assertEqual(r['soft_db'],0);self.assertGreater(r['hard_increment_db'],0)
    def test_split_at_non_native_boundary(self):
        r=run(self.intervals,[(.47,.53,'vegetation',ev('vegetation'))]);self.assertAlmostEqual(r['soft_lengths_m']['vegetation'],6);self.assertAlmostEqual(r['generic_length_m'],4)
    def test_duplicate_footprints_no_double_count(self):
        r=run(self.intervals,[(.45,.55,'building',ev('building','1')),(.45,.55,'building',ev('building','2'))]);self.assertAlmostEqual(r['class_lengths_m']['building'],10);self.assertEqual(r['soft_db'],0)
    def test_clear_height_with_footprint_conflict(self):
        r=run([(0,100,0,0)],[(.4,.6,'building',ev('building'))]);self.assertIn('building_footprint_low_dsm',r['quality_flags']);self.assertEqual(r['hard_increment_db'],0)
    def test_terminal_building(self):
        r=run([(0,90,0,0),(90,100,0,5)],[(.9,1,'building',ev('building'))]);self.assertEqual(r['terminal_building_db'],15);self.assertEqual(r['hard_increment_db'],0);self.assertEqual(r['soft_db'],0)
    def test_terminal_vegetation(self):
        r=run([(0,90,0,0),(90,100,0,5)],[(.9,1,'vegetation',ev('vegetation'))]);self.assertEqual(r['terminal_building_db'],0);self.assertAlmostEqual(r['soft_lengths_m']['vegetation'],10)
    def test_same_terminal_building(self):
        with self.assertRaises(B.SameAssumedTerminalObstacle):run([(0,100,0,5)],[(0,1,'building',ev('building'))])
    def test_contact_no_soft_length(self):
        r=run(self.intervals,[(.5,.5,'building',ev('building'))]);self.assertGreater(r['hard_increment_db'],0);self.assertAlmostEqual(r['generic_length_m'],10)
    def test_soft_length_invariant(self):
        r=run(self.intervals,[(.45,.5,'vegetation',ev('vegetation')),(.5,.55,'vegetation',ev('vegetation'))]);self.assertAlmostEqual(r['soft_lengths_m']['vegetation'],10);self.assertAlmostEqual(r['soft_db'],1.65,places=2)
    def test_high_antenna_no_soft(self):
        r=run(self.intervals,[(.45,.55,'vegetation',ev('vegetation'))],heights=(8,8));self.assertEqual(r['soft_db'],0)
    def test_below_ground_not_vegetation(self):
        r=run([(0,20,0,0),(20,80,10,15),(80,100,0,0)],[(.2,.8,'vegetation',ev('vegetation'))]);self.assertEqual(r['soft_db'],0)
    def test_source_tile_bounds(self):
        self.assertEqual(worldcover_names([138.4,35.7,138.5,35.8]),['N33E138']);self.assertTrue(1<=len(tile_range([139.75,35.68,139.77,35.69]))<=128)
        with self.assertRaises(ValueError):tile_range([0,0,1,1])


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ('shapely', 'rasterio', 'pyproj')),
                     'Optional classification dependencies are not installed')
class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.dir=Path(self.t.name);self.store=self.dir/'store'
        self.meta=dict(layer_id='test',label='synthetic',source='unit test',license='test fixture',acquisition_period='synthetic')
    def geo(self):
        p=self.dir/'test.geojson';p.write_text(json.dumps({'type':'FeatureCollection','features':[{'type':'Feature','id':'a','properties':{'class':'building'},'geometry':{'type':'Polygon','coordinates':[[[.004,-.001],[.006,-.001],[.006,.001],[.004,.001],[.004,-.001]]]}}]}));return p
    def reg(self,p,role='building_footprint',**kwargs):return register(self.store,p,role=role,**(self.meta|kwargs))
    @staticmethod
    def ref(doc):return {k:doc[k] for k in ('layer_id','revision_sha256')}
    def test_geojson_registry_and_exact_intersection(self):
        p=self.geo();doc=self.reg(p);self.assertEqual(doc,self.reg(p));self.assertEqual(len(list_layers(self.store)),1)
        context=ClassificationContext(self.store,[self.ref(doc)]);self.addCleanup(context.close)
        path=context.path({'x':0,'y':0},{'x':math.radians(.01)*B.EARTH,'y':0},0,0,1000.)
        self.assertAlmostEqual(path.cuts[1],400.);self.assertAlmostEqual(path.cuts[2],600.);self.assertEqual(path.at(500)['cls'],'building');self.assertEqual(path.at(200)['cls'],'unknown_obstacle');self.assertEqual(path.at(500)['evidence'][0]['feature_id'],'a')
    def test_modified_asset_refused(self):
        doc=self.reg(self.geo());_,path=load(self.store,self.ref(doc));path.write_text('{}');
        with self.assertRaises(ValueError):load(self.store,self.ref(doc))
    def test_revision_changes_for_metadata(self):
        p=self.geo();a=self.reg(p);b=self.reg(p,label='updated');self.assertNotEqual(a['revision_sha256'],b['revision_sha256']);self.assertEqual(len(list_layers(self.store)),2)
        with self.assertRaises(ValueError):normalize_refs([self.ref(a),self.ref(b)])
    def test_preview_vector(self):
        doc=self.reg(self.geo());r=preview(self.store,self.ref(doc),[0,-.002,.01,.002]);self.assertTrue(r['preview_only']);self.assertEqual(len(r['preview']['features']),1)
    def test_categorical_raster(self):
        import numpy as np, rasterio
        from rasterio.transform import from_origin
        p=self.dir/'cat.tif'
        with rasterio.open(p,'w',driver='GTiff',height=1,width=4,count=1,dtype='uint8',crs='EPSG:4326',transform=from_origin(0,.001,.001,.002),nodata=255) as ds:ds.write(np.array([[40,10,255,50]],dtype='uint8'),1)
        doc=self.reg(p,'land_cover',code_map=WORLD_COVER);context=ClassificationContext(self.store,[self.ref(doc)]);self.addCleanup(context.close)
        path=context.path({'x':0,'y':0},{'x':math.radians(.004)*B.EARTH,'y':0},0,0,400.)
        self.assertAlmostEqual(path.cuts[1],100);self.assertEqual(path.at(150)['cls'],'vegetation');self.assertEqual(path.at(250)['evidence'][0]['original_class'],'nodata_or_outside');self.assertEqual(path.at(350)['cls'],'unknown_obstacle')
        self.assertTrue(preview(self.store,self.ref(doc),[0,-.001,.004,.001])['preview']['features'])
        context.close();_,asset=load(self.store,self.ref(doc));asset.unlink() # closed readers, Windows check on user's machine
    def test_reject_ambiguous_raster_class_building(self):
        from afp_lab.classification_layers import mapping
        with self.assertRaises(ValueError):mapping({'50':'building'})
    def test_no_path_traversal(self):
        with self.assertRaises(ValueError):normalize_refs([{'layer_id':'../bad','revision_sha256':'a'*64}])


class RangeTests(unittest.TestCase):
    class Fake:
        def __init__(self,status=206,etag='"a"',content_range='bytes 0-2/100',data=b'abc'):
            self.status=status;self.headers={'ETag':etag,'Content-Range':content_range};self.data=data
        def geturl(self):return 'https://example.org/map'
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def read(self,n):return self.data[:n]
    def test_range_reject_full_file(self):
        with patch('afp_lab.classification_sources.urlopen',return_value=self.Fake(status=200)):
            with self.assertRaises(ValueError):RangeSource('https://example.org/map')(0,3)
    def test_range_revision_change(self):
        with patch('afp_lab.classification_sources.urlopen',side_effect=[self.Fake(),self.Fake(etag='"b"',content_range='bytes 3-5/100')]):
            source=RangeSource('https://example.org/map');self.assertEqual(source(0,3),b'abc');self.assertEqual(source(0,3),b'abc')
            with self.assertRaises(ValueError):source(3,3)

if __name__=='__main__':unittest.main()
