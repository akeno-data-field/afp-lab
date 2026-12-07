import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from afp_lab.espnow_survey import HEADER, POINT_HEADER, parse, read_points, summarize, main


def table(rows, header=HEADER):
    s=io.StringIO();w=csv.writer(s);w.writerow(header);w.writerows(rows);return s.getvalue()


def row(seq, result='SUCCESS', **kw):
    values=dict(boot_id=10,session_id=20,point_id=1,seq=seq,mode='esp_now' if seq%2 else 'esp_now_lr',
        elapsed_ms=(seq-1)*2000,channel=1,tx_cap_qdbm=78,result=result,mac_status=1,
        uplink_rssi_dbm=-85,downlink_rssi_dbm=-90,rtt_ms=12,fixed_boot_id=100)
    if result!='SUCCESS':
        values.update(uplink_rssi_dbm='',downlink_rssi_dbm='',rtt_ms='',fixed_boot_id='',mac_status=0 if result=='TIMEOUT' else '')
    values.update(kw)
    return [values[k] for k in HEADER]


class TestEspNowSurvey(unittest.TestCase):
    def test_complete_pair_counts(self):
        r=summarize(parse(table([row(n,'TIMEOUT' if n in (1,4,5,6) else 'SUCCESS') for n in range(1,21)])))['points'][0]
        self.assertTrue(r['complete_record_count'])
        self.assertEqual(r['pairs'],dict(both=7,normal_only=1,lr_only=1,neither=1,unknown=0))
        self.assertEqual(r['modes']['esp_now']['round_trip_success_fraction'],.8)
        self.assertEqual(r['modes']['esp_now_lr']['downlink_rssi_median_dbm'],-90)

    def test_partial_and_local_error(self):
        r=summarize(parse(table([row(1,'LOCAL_ERROR'),row(2,'SUCCESS'),row(3,'CALLBACK_TIMEOUT'),row(4,'TIMEOUT')])))['points'][0]
        self.assertFalse(r['complete_record_count']);self.assertEqual(r['pairs']['unknown'],10)
        m=r['modes']['esp_now'];self.assertEqual(m['submitted'],1);self.assertIsNone(m['round_trip_success_fraction']);self.assertIsNone(m['uplink_rssi_median_dbm'])

    def test_dump_and_coordinate_identity(self):
        rows=parse('BOOT\n=== CSV BEGIN ===\n'+table([row(1),row(2),row(1,session_id=21,boot_id=11)])+'=== CSV END ===\n')
        pts=read_points(table([[10,20,1,35.1,138.1,1.5]],POINT_HEADER))
        r=summarize(rows,pts)['points'];self.assertEqual(len(r),2);self.assertEqual(r[0]['point']['antenna_m'],1.5);self.assertIsNone(r[1]['point'])
        with self.assertRaises(ValueError):summarize(rows,{(99,88,1):{}})

    def test_reject_invalid_data(self):
        for bad in ([row(1),row(1)], [row(1,mode='esp_now_lr')], [row(1,'TIMEOUT',rtt_ms=12)], [row(1,fixed_boot_id='')], [row(1,downlink_rssi_dbm='NaN')], [row(1,'LOCAL_ERROR',mac_status=1)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):parse(table(bad))
        with self.assertRaises(ValueError):parse('=== CSV BEGIN ===\n'+table([row(1)]))
        with self.assertRaises(ValueError):read_points(table([[10,20,1,'NaN',138.1,1.5]],POINT_HEADER))

    def test_reboot_and_radio_settings(self):
        r=summarize(parse(table([row(1),row(2,fixed_boot_id=101)])))['points'][0]
        self.assertTrue(r['fixed_reboot_observed'])
        with self.assertRaises(ValueError):summarize(parse(table([row(1),row(2,channel=6)])))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'survey.csv';o=Path(d)/'report.json';f.write_text(table([row(1),row(2,'TIMEOUT')]))
            main([str(f),'--out',str(o)])
            self.assertEqual(json.loads(o.read_text())['schema'],'afp-espnow-survey-v1')

    def test_predictions(self):
        # Shared terrain and radio code; no online data or live radio needed.
        class FlatDEM:
            def sample(self,lat,lon):return 700.0
        from afp_lab.espnow_survey import add_predictions
        raw=dict(geography=dict(origin_lat=35.0,origin_lon=138.0,profile_step_m=10),nodes=[dict(id=2,lat=35.0,lon=138.0,antenna_m=2)],messages=[])
        profiles=[dict(id=m,technology=m,status='hypothesis',source='synthetic test',settings=dict(frequency_mhz=2412,tx_dbm=13,sensitivity_dbm=s,extra_loss_db=15,antenna_gain_db=0)) for m,s in [('esp_now',-97),('esp_now_lr',-101)]]
        r=summarize(parse(table([row(1),row(2,'TIMEOUT')])),{(10,20,1):dict(lat=35.001,lon=138.0,antenna_m=1.5)})
        add_predictions(r,raw,2,profiles,FlatDEM(),'synthetic_test')
        a,b=[r['points'][0]['predictions'][m] for m in ('esp_now','esp_now_lr')]
        self.assertEqual(a['link']['rssi_dbm'],b['link']['rssi_dbm']);self.assertAlmostEqual(b['link']['margin_db']-a['link']['margin_db'],4)
        self.assertIsNone(b['observed_minus_hypothesis_db']['down'])
        self.assertAlmostEqual(a['observed_minus_hypothesis_db']['up'],-85-a['link']['rssi_dbm'],places=3)


if __name__=='__main__':unittest.main()
