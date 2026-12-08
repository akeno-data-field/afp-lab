import csv
import json
import tempfile
import unittest
from pathlib import Path
from afp_lab.multi_radio_survey import BASE_FIELDS,NEW_FIELDS,read_session,summarize

class TestMultiRadio(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)
        (self.path/'session.json').write_text(json.dumps(dict(schema='afp-field-survey-3',session_id=42,node_id=2,peer_id=1,radio_selection='compare_all')))
    def tearDown(self):self.tmp.cleanup()
    def row(self,mode,cycle,seq,at,result):
        row=dict.fromkeys(BASE_FIELDS+NEW_FIELDS,'')
        row.update(radio_mode=mode,comparison_cycle_id=cycle,seq=seq,elapsed_ms=at,completed_elapsed_ms=at+100,node_id=2,peer_id=1,session_id=42,gnss_valid=0,tx_submitted=int(result in ('SUCCESS','TIMEOUT')),result=result,callback_fault=0,frequency_mhz=923 if mode=='lora' else 2412,channel=0 if mode=='lora' else 1)
        if result=='SUCCESS':row.update(rtt_ms=100,uplink_rssi_dbm=-80,downlink_rssi_dbm=-81)
        return row
    def write(self,rows):
        with (self.path/'survey.csv').open('w',newline='') as f:
            w=csv.DictWriter(f,BASE_FIELDS+NEW_FIELDS);w.writeheader();w.writerows(rows)
    def test_metrics_and_partial(self):
        self.write([self.row('lora',1,1,0,'SUCCESS'),self.row('esp_now',1,1,100,'TIMEOUT'),self.row('esp_now_lr',1,1,200,'TX_ERROR'),self.row('lora',2,2,10000,'TIMEOUT')])
        report=summarize(*read_session(self.path));m=report['modes']
        self.assertEqual(m['lora']['round_trip_success_fraction'],.5);self.assertEqual(m['esp_now']['round_trip_success_fraction'],0);self.assertIsNone(m['esp_now_lr']['round_trip_success_fraction']);self.assertFalse(report['normal_completion_confirmed'])
        (self.path/'completion.json').write_text('{"status":"complete","samples":4}');self.assertTrue(read_session(self.path)[2])
    def test_reject_reordered_modes(self):
        self.write([self.row('esp_now',1,1,0,'SUCCESS')]);self.assertRaises(ValueError,read_session,self.path)
    def test_reject_unknown_as_timeout(self):
        r=self.row('lora',1,1,0,'TIMEOUT');r['tx_submitted']=0;self.write([r]);self.assertRaises(ValueError,read_session,self.path)
    def test_reject_fake_rssi_on_timeout(self):
        r=self.row('lora',1,1,0,'TIMEOUT');r['uplink_rssi_dbm']=-80;self.write([r]);self.assertRaises(ValueError,read_session,self.path)
    def test_compare_espnow(self):
        meta=json.loads((self.path/'session.json').read_text());meta['radio_selection']='compare_espnow'
        (self.path/'session.json').write_text(json.dumps(meta))
        self.write([self.row('esp_now',1,1,0,'SUCCESS'),self.row('esp_now_lr',1,1,100,'TIMEOUT'),self.row('esp_now',2,2,10000,'SUCCESS')])
        report=summarize(*read_session(self.path));self.assertEqual(report['modes']['lora']['recorded'],0);self.assertEqual(report['modes']['esp_now']['known_outcomes'],2)
        self.write([self.row('lora',1,1,0,'SUCCESS')]);self.assertRaises(ValueError,read_session,self.path)
    def test_dynamic_switch_partial_cycles(self):
        meta=json.loads((self.path/'session.json').read_text());meta['radio_selection']='dynamic'
        (self.path/'session.json').write_text(json.dumps(meta))
        rows=[self.row('esp_now',1,1,0,'SUCCESS'),self.row('lora',2,1,100,'SUCCESS'),self.row('esp_now',2,2,200,'TIMEOUT'),self.row('esp_now_lr',3,1,300,'SUCCESS')]
        self.write(rows);report=summarize(*read_session(self.path));self.assertEqual(len(report['cycles']),3)
        self.write(rows+[self.row('lora',3,2,400,'SUCCESS')]);self.assertRaises(ValueError,read_session,self.path)
        self.write(rows+[self.row('lora',5,2,400,'SUCCESS')]);self.assertRaises(ValueError,read_session,self.path)
    def test_missing_gps_not_zero(self):
        self.write([self.row('lora',1,1,0,'SUCCESS')]);self.assertIsNone(read_session(self.path)[1][0]['lat'])
