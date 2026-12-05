"""Public synthetic fixtures only. Real private rides are never part of the repository."""
import csv, io, json, math, tempfile, unittest, zipfile
from pathlib import Path
from afp_lab import observations as o

class FlatDEM:
    provenance={'fixture':'synthetic-flat'}
    def sample(self,lat,lon): return 100.0

class FakeTerrain:
    # Test double: analytic free space with 15 dB loss. Not a real DEM.
    xy=staticmethod(o.xy)
    @staticmethod
    def propagation_settings(g):return dict(frequency_mhz=g.get('frequency_mhz',923),tx_dbm=13,sensitivity_dbm=-120,extra_loss_db=15,antenna_gain_db=0)
    @staticmethod
    def link_profile(a,b,dem,lat0,lon0,step):return [100.0,100.0,100.0]
    @staticmethod
    def path_model(a,b,profile,**settings):
        d=math.dist((a['x'],a['y']),(b['x'],b['y']));fs=o.fspl(d,settings['frequency_mhz'])
        return dict(profile=[[0,100,105,0],[d/2,100,103,2],[d,100,101,0]],distance_m=d,los=True,diffraction_db=0,min_fresnel_ratio=1,fresnel60=True,fspl_db=round(fs,3),rssi_dbm=round(settings['tx_dbm']-fs-15,3))

def fixture(power=None,fixed=None,delta=0):
    m={'schema':'afp-field-survey-2','session_id':17,'node_id':2,'peer_id':1,'radio':{'registers_00_to_05_hex':'0000702000C3','profile_source':'esp32_nvs_readback','live_radio_configuration_verified':False}}
    if power is not None:m['radio'].update(tx_dbm=power,tx_power_source='recorded_nominal_setting')
    f=io.StringIO();w=csv.writer(f);w.writerow(['elapsed_ms','seq','session_id','node_id','peer_id','result','gnss_valid','lat','lon','uplink_rssi_dbm','downlink_rssi_dbm','rtt_ms','fixed_boot_id'])
    w.writerow([0,1,17,2,1,'SUCCESS',1,35.001,139,-90,-100+delta,1172,99]);w.writerow([10000,2,17,2,1,'SUCCESS',1,35.002,139,-110,-120+delta,1172,99]);w.writerow([20000,3,17,2,1,'TIMEOUT',1,35.003,139,'','','','']);w.writerow([30000,4,17,2,1,'SUCCESS',0,'','',-50,-60+delta,1172,99]);w.writerow([40000,5,17,2,1,'TX_ERROR',0,'','','','','',''])
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('test/session.json',json.dumps(m));z.writestr('test/survey.csv',f.getvalue());z.writestr('test/completion.json','{"status":"complete","samples":5}')
        if fixed:z.writestr('test/fixed_radio.json',json.dumps(fixed))
    return out.getvalue()

def fixed(boot=99,tx=None):
    r={'registers_00_to_05_hex':'0000702100C3','profile_source':'esp32_nvs_readback','live_radio_configuration_verified':False}
    if tx is not None:r.update(tx_dbm=tx,tx_power_source='recorded_nominal_setting')
    return dict(schema='afp-fixed-radio-v1',node_id=1,boot_id=boot,radio=r)

CFG={'geography':{'origin_lat':35.,'origin_lon':139.,'frequency_mhz':923,'profile_step_m':10},'nodes':[{'id':1,'lat':35.,'lon':139.,'antenna_m':5}]}
OPTS=dict(source_id=1,receiver_antenna_m=1,down_tx_dbm=13)

def run(raw=None,**kwargs):return o.evaluate(raw or fixture(),'test',CFG,dict(OPTS,**kwargs),FlatDEM(),model=FakeTerrain,source_kind='synthetic_test')

class ObservationTests(unittest.TestCase):
    def test_auto_metadata_and_unknown_power(self):
        r=o.preview(fixture())[0];self.assertEqual(r['radio']['reg03'],'0x20');self.assertEqual(r['radio']['frequency_mhz'],920.6);self.assertIsNone(r['up_power']);self.assertIsNone(r['down_power']);self.assertEqual(r['counts']['success_pct'],75)
    def test_loss_math_and_timeout(self):
        r=run();a,b,c,d,e=r['rows'];self.assertEqual(a['down_link_loss_db'],113);self.assertIsNone(a['up_link_loss_db']);self.assertIsNone(c['down_link_loss_db']);self.assertIsNotNone(c['down_predicted_rssi_dbm']);self.assertIsNone(d.get('distance_m'));self.assertEqual(d['down_link_loss_db'],73);self.assertEqual(r['settings']['frequency_mhz'],920.6);self.assertAlmostEqual(a['down_excess_loss_db'],113-a['fspl_db'],places=3)
    def test_fixed_boot_match(self):
        r=run(fixture(fixed=fixed(tx=13)));self.assertEqual(r['tx']['down']['source'],'recorded_nominal_setting');self.assertEqual(r['fixed_radio']['reg03'],'0x21')
        with self.assertRaises(ValueError):run(fixture(fixed=fixed(boot=77)))
        with self.assertRaises(ValueError):run(fixture(fixed=fixed(tx=0)))
    def test_mobile_power_provenance(self):
        r=run(fixture(power=13));self.assertEqual(r['rows'][0]['up_link_loss_db'],103);self.assertEqual(r['tx']['up']['source'],'recorded_nominal_setting')
        with self.assertRaises(ValueError):run(fixture(power=13),up_tx_dbm=7)
    def test_radial(self):
        r=run();p=r['radial_candidates']['directions']['down']['largest_absolute_deltas'][0];self.assertAlmostEqual(p['extra_delta_db'],20-20*math.log10(2),places=2)
    def test_compare_no_reuse(self):
        a=run(fixture(delta=0),down_tx_dbm=0);b=run(fixture(delta=10),down_tx_dbm=13);r=o.compare(a,b);self.assertEqual(r['summary']['pairs'],3);self.assertEqual(r['summary']['downlink_rssi_dbm_median_delta'],10);self.assertEqual(r['summary']['down_link_loss_db_median_delta'],3);self.assertEqual(len({p['b_seq'] for p in r['pairs']}),3)
    def test_save_private_original(self):
        raw=fixture();r=run(raw)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'report';o.save_report(p,raw,r);self.assertEqual((p/'original.zip').read_bytes(),raw);self.assertEqual(json.loads((p/'observation.json').read_text())['archive_sha256'],r['archive_sha256']);self.assertIn('Hypothesis', (p/'report.md').read_text());self.assertIn('down_link_loss_db', (p/'measurements.csv').read_text(encoding='utf-8-sig'))
    def test_unsafe_zip(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:z.writestr('../bad.txt','x')
        with self.assertRaises(ValueError):o.preview(b.getvalue())
        with self.assertRaises(ValueError):o.preview(b'bad')
    def test_real_terrain_module_if_available(self):
        try:from afp_lab import terrain
        except ImportError:self.skipTest('Existing repository terrain module unavailable in standalone package')
        r=o.evaluate(fixture(),'test',CFG,OPTS,FlatDEM(),model=terrain,source_kind='synthetic_test');self.assertEqual(r['summary']['SUCCESS'],3);self.assertEqual(r['rows'][0]['prediction_status'],'ok')

if __name__=='__main__':unittest.main()
