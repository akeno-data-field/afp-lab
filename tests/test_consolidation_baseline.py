import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import sys
from types import ModuleType
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('consolidation_baseline',ROOT/'tools'/'consolidation_baseline.py')
b=importlib.util.module_from_spec(spec); spec.loader.exec_module(b)


def fixture():
    return {'schema':b.SCHEMA,'target':'coverage','created_by':{'version':'old'},
        'request_snapshot':{'field_document':{'format':'afp-field','schema_version':2,'created_by':{'version':'old'},'data':{'environment':{'ground':{'kind':'registered_dem','dataset_id':'test','revision_sha256':'a'*64}}}},'profiles':[{'id':'lora'}],'coverage':{'radius_m':500,'spacing_m':100,'receiver_antenna_m':1},'models':['terrain','dsm']},
        'results':[{'model_id':'terrain','state':'complete','report':{'results':[{'plan':{'radio_profile':{'id':'lora'},'model':'terrain'},'cells':[[{'rssi_dbm':-100.0},{'unknown':'ground_nodata'}]],'summary':{'known':1},'execution_metrics':{'seconds':1}}]}},
                   {'model_id':'dsm','state':'unavailable','reason':'missing DSM'}]}


class BaselineTests(unittest.TestCase):
    def test_snapshot_and_no_mutation(self):
        r=fixture(); q=b.request_from_report(r)
        self.assertEqual(b.ground_from_request(q)['dataset_id'],'test')
        q['coverage']['radius_m']=300
        self.assertEqual(r['request_snapshot']['coverage']['radius_m'],500)
    def test_ignore_producer_and_execution_metrics(self):
        r=fixture(); s=copy.deepcopy(r); s['created_by']['version']='new'; s['request_snapshot']['field_document']['created_by']['version']='new'; s['results'][0]['report']['results'][0]['execution_metrics']['seconds']=100
        self.assertFalse(b.differences(b.result_projection(r),b.result_projection(s)))
    def test_changed_rssi_and_unknown(self):
        r=fixture(); s=copy.deepcopy(r); s['results'][0]['report']['results'][0]['cells'][0][0]['rssi_dbm']=-101; s['results'][0]['report']['results'][0]['cells'][0][1]['unknown']='surface_nodata'
        diff=b.differences(b.result_projection(r),b.result_projection(s))
        self.assertEqual(len(diff),2); self.assertIn('rssi_dbm',diff[0]['path'])
    def test_full_model_gate_rejects_unavailable_or_subset(self):
        r=fixture(); expected=['terrain','dsm']
        self.assertFalse(b.all_models_completed(r,expected))
        r['results'][1]['state']='complete'
        self.assertTrue(b.all_models_completed(r,expected))
        r['request_snapshot']['models']=['terrain']
        self.assertFalse(b.all_models_completed(r,expected))
        self.assertFalse(b.all_models_completed(r,['terrain','dsm','p2108','obstacle']))
    def test_invalid_schema(self):
        r=fixture(); r['schema']='unknown'; self.assertRaises(ValueError,b.request_from_report,r)
    def test_replay_instrumentation(self):
        r=fixture(); req=b.request_from_report(r)
        pkg=ModuleType('afp_lab'); fc=ModuleType('afp_lab.field_config')
        fc.check_field=lambda c:c
        pkg.planning_environment=ModuleType('afp_lab.planning_environment')
        pkg.radio_coverage=ModuleType('afp_lab.radio_coverage')
        pkg.environment_api=ModuleType('afp_lab.environment_api')
        pkg.planning_environment.get_environment=lambda c,*a,**k:object()
        pkg.radio_coverage.compare=lambda c,*a,**k:{'ok':True}
        def handle(server,route,request):
            self.assertTrue(server.offline)
            self.assertEqual(route,'/api/environment/compare')
            c={'propagation':{'model_id':'terrain'}}
            pkg.planning_environment.get_environment(c)
            pkg.radio_coverage.compare(c)
            return {'report':r}
        pkg.environment_api.handle=handle
        with tempfile.TemporaryDirectory() as t, patch.dict(sys.modules,{'afp_lab':pkg,'afp_lab.field_config':fc}):
            got,elapsed,events=b.replay(req,Path(t),Path(t),Path(t),profile=True)
            self.assertEqual(got,r)
            self.assertGreaterEqual(elapsed,0)
            self.assertEqual([e['phase'] for e in events],['environment_init','coverage_evaluation'])
            self.assertTrue((Path(t)/'profile.txt').exists())
    def test_scan(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'model-comparison'/'run01'/'comparison.json'; p.parent.mkdir(parents=True); p.write_text(json.dumps(fixture()),encoding='utf8')
            q=Path(t)/'other'/'run01'/'comparison.json'; q.parent.mkdir(parents=True); q.write_text(json.dumps(fixture()),encoding='utf8')
            self.assertEqual(len(b.find_reports(t)),1)
            self.assertEqual(b.find_reports(t)[0][2],'test')

if __name__=='__main__': unittest.main()
