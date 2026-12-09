"""Saved-reference restoration and read-only candidate preview use frozen evidence."""
import copy
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from afp_lab.network_flow import fingerprint
from afp_lab.network_optimize import default_settings
from afp_lab.network_planner_api import handle
from afp_lab.network_temporal import evaluate as evaluate_temporal
from afp_lab.planner import PlannerServer
from afp_lab.field_config import decode_field_document
from tests.test_network_plan import FlatDEM, ROOT


class TestNetworkWorkspace(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        self.profiles = json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))

    def make_run(self, directory):
        server = SimpleNamespace(output=Path(directory), cache=Path(directory)/'cache',
                                 offline=True, dem_factory=FlatDEM, source_kind='synthetic_test')
        base = handle(server, '/api/network-plan', dict(config=self.raw, profiles=self.profiles))

        def no_dem():
            raise AssertionError('Restoration/preview must not construct DEM')

        server.dem_factory = no_dem
        return server, base

    def design(self, server, base, diagnostic=False):
        def post(action, **kwargs):
            return handle(server, '/api/network-plan/design', dict(run_id=base['run_id'], action=action, **kwargs))
        connectivity = post('connectivity', optional=[4], max_sites=1)
        capacity = post('capacity', parent=connectivity['stage_id'], selected=['I000'], route_budget=1)
        settings = dict(default_settings(), **({'max_delay_s': 0} if diagnostic else {}))
        temporal = post('temporal', parent=capacity['stage_id'], selected=[capacity['artifact']['rows'][0]['id']], settings=settings)
        return post, connectivity, capacity, temporal

    @staticmethod
    def stored_bytes(directory):
        return {str(path.relative_to(directory)): path.read_bytes() for path in Path(directory).rglob('*') if path.is_file()}

    def test_restore_validates_reference_without_terrain_or_new_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            server, base = self.make_run(tmp)
            self.assertEqual(base['plan_sha256'], fingerprint(base['report']))
            before = self.stored_bytes(tmp)
            request = dict(run_id=base['run_id'], plan_sha256=base['plan_sha256'])
            restored = handle(server, '/api/network-plan/restore', request)
            self.assertEqual(restored['report'], base['report'])
            self.assertEqual(restored['plan_sha256'], base['plan_sha256'])
            self.assertEqual(restored['directory'], base['directory'])
            restored_field = decode_field_document(restored['field'])
            self.assertEqual(restored_field['network'], self.raw['network'])
            self.assertEqual(restored_field['network_profiles'], self.profiles)
            # Returned dictionaries are fresh, not mutable references to a cache.
            restored['report']['plan']['nodes'][0]['label'] = 'local display change'
            self.assertEqual(handle(server, '/api/network-plan/restore', request)['report'], base['report'])
            self.assertEqual(self.stored_bytes(tmp), before)

    def test_restore_rejects_missing_wrong_and_tampered_references(self):
        with tempfile.TemporaryDirectory() as tmp:
            server, base = self.make_run(tmp)
            request = dict(run_id=base['run_id'], plan_sha256=base['plan_sha256'])
            for value in ('../escape', '', 1, None):
                with self.subTest(run_id=value), self.assertRaisesRegex(ValueError, 'run ID'):
                    handle(server, '/api/network-plan/restore', dict(request, run_id=value))
            for value in ('../escape', '', 1, None, 'f'*64):
                with self.subTest(sha=value), self.assertRaisesRegex(ValueError, 'SHA-256'):
                    handle(server, '/api/network-plan/restore', dict(request, plan_sha256=value))
            with self.assertRaises(FileNotFoundError):
                handle(server, '/api/network-plan/restore', dict(request, run_id='20000101T000000Z-00000000'))
            field_path = Path(base['directory'])/'field.json'
            field = json.loads(field_path.read_text(encoding='utf-8'))
            original = copy.deepcopy(field)
            field['data']['nodes'][0]['antenna_m'] += 1
            field_path.write_text(json.dumps(field), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Field differs'):
                handle(server, '/api/network-plan/restore', request)
            field_path.write_text(json.dumps(original), encoding='utf-8')
            report_path = Path(base['directory'])/'network-plan.json'
            report = json.loads(report_path.read_text(encoding='utf-8'))
            report['plan']['nodes'][0]['label'] = 'tampered evidence'
            report_path.write_text(json.dumps(report), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                handle(server, '/api/network-plan/restore', request)

    def test_preview_reuses_actual_candidate_then_explicit_adopt_saves_same_subset(self):
        with tempfile.TemporaryDirectory() as tmp:
            server, base = self.make_run(tmp)
            post, connectivity, capacity, temporal = self.design(server, base)
            row = next(row for row in temporal['artifact']['rows'] if row['state'] == 'meets_model_conditions')
            before = self.stored_bytes(tmp)
            with (patch('afp_lab.network_planner_api.save_plan', side_effect=AssertionError('preview must not save')),
                 patch('afp_lab.network_planner_api.evaluate_capacity', side_effect=AssertionError('preview must not evaluate capacity')),
                 patch('afp_lab.network_planner_api.evaluate_temporal', side_effect=AssertionError('preview must not evaluate time'))):
                preview = post('preview', stage_id=temporal['stage_id'], candidate_id=row['id'])
            self.assertEqual(self.stored_bytes(tmp), before)
            self.assertTrue(preview['preview'])
            self.assertTrue(preview['adoptable'])
            self.assertEqual(preview['run_id'], base['run_id'])
            self.assertEqual(preview['source_run_id'], base['run_id'])
            self.assertEqual(preview['source_plan_sha256'], base['plan_sha256'])
            self.assertEqual(preview['stage_id'], temporal['stage_id'])
            self.assertEqual(preview['candidate_id'], row['id'])
            self.assertEqual(preview['candidate'], row)
            self.assertEqual(preview['assignment']['plan_sha256'], fingerprint(preview['report']))
            self.assertEqual(preview['plan_sha256'], preview['assignment']['plan_sha256'])
            self.assertEqual(preview['routes'], capacity['artifact']['rows'][0]['routes'])
            preview_field = decode_field_document(preview['field'])
            self.assertEqual([n['id'] for n in preview_field['network']['nodes']], row['installed'])
            self.assertEqual(preview_field['nodes'], self.raw['nodes'])
            adopted = post('adopt', stage_id=temporal['stage_id'], candidate_id=row['id'])
            self.assertNotEqual(adopted['run_id'], base['run_id'])
            self.assertNotIn('preview', adopted)
            for key in ('plan_sha256', 'report', 'field', 'assignment', 'settings', 'model', 'candidate', 'routes',
                        'source_run_id', 'source_plan_sha256', 'stage_id', 'candidate_id', 'adoptable'):
                self.assertEqual(adopted[key], preview[key], key)
            self.assertEqual(len(list((Path(tmp)/'network').iterdir())), 2)
            replay = evaluate_temporal(adopted['report'], adopted['assignment'], adopted['model'], adopted['settings'])
            for key in ('generated_samples', 'delivered_samples', 'pending_samples', 'unassigned_samples'):
                self.assertEqual(replay['summary'][key], row['metrics'][key])
            self.assertEqual(replay['summary']['delay']['max_s'], row['metrics']['max_delay_s'])
            restored = handle(server, '/api/network-plan/restore', dict(run_id=adopted['run_id'], plan_sha256=adopted['plan_sha256']))
            self.assertEqual(restored['report'], adopted['report'])

    def test_diagnostic_preview_is_read_only_and_cannot_be_adopted(self):
        with tempfile.TemporaryDirectory() as tmp:
            server, base = self.make_run(tmp)
            post, _, _, temporal = self.design(server, base, diagnostic=True)
            candidate = temporal['artifact']['representatives'][0]['id']
            before = self.stored_bytes(tmp)
            preview = post('preview', stage_id=temporal['stage_id'], candidate_id=candidate)
            self.assertFalse(preview['adoptable'])
            self.assertEqual(preview['candidate']['state'], 'diagnostic')
            self.assertTrue(preview['candidate']['violations'])
            with self.assertRaisesRegex(ValueError, 'ineligible'):
                post('adopt', stage_id=temporal['stage_id'], candidate_id=candidate)
            self.assertEqual(self.stored_bytes(tmp), before)

    def test_preview_rejects_wrong_stage_candidate_and_modified_parent(self):
        with tempfile.TemporaryDirectory() as tmp:
            server, base = self.make_run(tmp)
            post, connectivity, capacity, temporal = self.design(server, base)
            candidate = temporal['artifact']['representatives'][0]['id']
            with self.assertRaisesRegex(ValueError, 'stage ID'):
                post('preview', stage_id='../escape', candidate_id=candidate)
            with self.assertRaisesRegex(ValueError, 'temporal design stage'):
                post('preview', stage_id=capacity['stage_id'], candidate_id=candidate)
            with self.assertRaisesRegex(ValueError, 'unknown or ineligible'):
                post('preview', stage_id=temporal['stage_id'], candidate_id='unknown')
            with self.assertRaises(FileNotFoundError):
                post('preview', stage_id='f'*64, candidate_id=candidate)
            path = Path(base['directory'])/'design'/(connectivity['stage_id']+'.json')
            changed = copy.deepcopy(connectivity['artifact'])
            changed['summary']['connected'] += 1
            path.write_text(json.dumps(changed), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'identity or plan'):
                post('preview', stage_id=temporal['stage_id'], candidate_id=candidate)

    def test_http_restore_keeps_same_origin_token_and_shared_lock_guards(self):
        with tempfile.TemporaryDirectory() as tmp, PlannerServer(
                ('127.0.0.1', 0), Path(tmp)/'cache', Path(tmp)/'out',
                dem_factory=FlatDEM, source_kind='synthetic_test') as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post(route, body, token=server.token, origin=server.origin):
                    request = urllib.request.Request(server.origin+route, data=json.dumps(body).encode(),
                        headers={'Content-Type': 'application/json', 'Origin': origin, 'X-AFP-Token': token})
                    with urllib.request.urlopen(request) as response:
                        return json.load(response)
                base = post('/api/network-plan', dict(config=self.raw, profiles=self.profiles))
                request = dict(run_id=base['run_id'], plan_sha256=base['plan_sha256'])
                for overrides in ({'token': 'bad'}, {'origin': 'https://invalid.example'}):
                    with self.subTest(overrides=overrides), self.assertRaises(urllib.error.HTTPError) as caught:
                        post('/api/network-plan/restore', request, **overrides)
                    self.assertEqual(caught.exception.code, 403)
                    caught.exception.close()
                server.run_lock.acquire()
                try:
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        post('/api/network-plan/restore', request)
                    self.assertEqual(caught.exception.code, 409)
                    caught.exception.close()
                finally:
                    server.run_lock.release()
                restored = post('/api/network-plan/restore', request)
                self.assertEqual(restored['report'], base['report'])
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    post('/api/network-plan/restore', dict(request, plan_sha256='0'*64))
                self.assertEqual(caught.exception.code, 400)
                caught.exception.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    unittest.main()
