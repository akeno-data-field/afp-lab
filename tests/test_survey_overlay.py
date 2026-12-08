"""Public synthetic sessions; private field rides are verified outside the repo."""
import base64
import copy
import csv
import io
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

from afp_lab import survey_overlay as overlay
from afp_lab.multi_radio_survey import BASE_FIELDS, NEW_FIELDS, read_session, read_session_data
from afp_lab.radio_planner_api import default_profiles
from tests.test_observations import fixture as legacy_fixture


class FlatDEM:
    provenance = {'fixture': 'flat'}
    def sample(self, lat, lon):
        return 100.0


def session_v3():
    meta = dict(schema='afp-field-survey-3', session_id=42, node_id=2, peer_id=1,
                radio_selection='compare_all', firmware_revision='synthetic-test',
                radio={'registers_00_to_05_hex': '0000702100C3'}, e220_version_register=18,
                esp_now={'tx_cap_qdbm': 80, 'phy_verified': False})
    rows = []
    for index, mode in enumerate(('lora', 'esp_now', 'esp_now_lr')):
        row = dict.fromkeys(BASE_FIELDS + NEW_FIELDS, '')
        row.update(radio_mode=mode, comparison_cycle_id=1, seq=7, elapsed_ms=index*1000,
                   completed_elapsed_ms=index*1000+100, node_id=2, peer_id=1,
                   session_id=42, gnss_valid=1, lat=35.001+index*.001, lon=139,
                   alt_m=105, alt_valid=1, tx_submitted=1,
                   result='TIMEOUT' if index == 1 else 'SUCCESS', callback_fault=0,
                   frequency_mhz=920.6 if mode == 'lora' else 2412,
                   channel=0 if mode == 'lora' else 1, utc_valid=1,
                   utc=f'2026-01-01T00:00:0{index}Z', tx_setting_dbm=13 if mode == 'lora' else 20,
                   tx_setting_source='e220_versioned_readback' if mode == 'lora' else 'esp32_driver_cap')
        if row['result'] == 'SUCCESS':
            row.update(rtt_ms=100, uplink_rssi_dbm=-80, downlink_rssi_dbm=-81)
        rows.append(row)
    return meta, rows


def csv_text(rows, fields=BASE_FIELDS + NEW_FIELDS):
    target = io.StringIO(newline='')
    writer = csv.DictWriter(target, fields)
    writer.writeheader()
    writer.writerows(rows)
    return target.getvalue()


def archive(*, mixed=False, meta=None, rows=None, complete=True, track=None, events=None):
    default_meta, default_rows = session_v3()
    meta = default_meta if meta is None else meta
    rows = default_rows if rows is None else rows
    target = io.BytesIO()
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as output:
        if mixed:
            with zipfile.ZipFile(io.BytesIO(legacy_fixture())) as old:
                for name in old.namelist():
                    output.writestr(name, old.read(name))
        output.writestr('ride/session.json', json.dumps(meta))
        output.writestr('ride/survey.csv', csv_text(rows))
        if complete:
            output.writestr('ride/completion.json', json.dumps({'status': 'complete', 'samples': len(rows)}))
        if track is not None:
            output.writestr('ride/track.csv', csv_text(track, ('elapsed_ms', 'lat', 'lon', 'gnss_valid')))
        if events is not None:
            output.writestr('ride/events.csv', csv_text(events, ('elapsed_ms', 'event', 'detail', 'lat', 'lon', 'gnss_valid', 'utc')))
    return target.getvalue()


SOURCE = dict(id=1, label='Test station', lat=35., lon=139., antenna_m=5)
CONFIG = dict(geography=dict(origin_lat=35., origin_lon=139., profile_step_m=10),
              nodes=[SOURCE], messages=[])


def profiles():
    result = default_profiles()
    result[0]['settings']['frequency_mhz'] = 920.6
    return result


class SurveyOverlayTests(unittest.TestCase):
    def test_mixed_preview_and_no_implicit_station(self):
        raw = archive(mixed=True)
        sessions = overlay.preview(raw)
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sessions[0]['modes'], ['lora', 'esp_now', 'esp_now_lr'])
        self.assertEqual(sessions[0]['counts']['total'], 3)
        report = overlay.import_report(raw, 'ride')
        self.assertIsNone(report['source'])
        self.assertEqual(report['source_association'], 'unbound')
        self.assertEqual(report['source_operating_state'], 'unknown')
        self.assertTrue(report['normal_completion_confirmed'])
        self.assertEqual(report['recorded_profiles']['lora']['sf'], 9)
        self.assertEqual(report['recorded_profiles']['esp_now']['tx_cap_qdbm'], 80)
        self.assertFalse(report['recorded_profiles']['esp_now']['phy_verified'])

    def test_schema_one_is_also_accepted(self):
        raw = legacy_fixture()
        target = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as old, zipfile.ZipFile(target, 'w') as new:
            for name in old.namelist():
                data = old.read(name)
                if name.endswith('session.json'):
                    meta = json.loads(data); meta['schema'] = 'afp-field-survey-1'
                    data = json.dumps(meta).encode()
                new.writestr(name, data)
        self.assertEqual(overlay.preview(target.getvalue())[0]['modes'], ['lora'])

    def test_sequence_identity_and_cli_share_validation(self):
        meta, rows = session_v3()
        report = overlay.import_report(archive(), 'ride')
        self.assertEqual([r['row_id'] for r in report['rows']], ['lora:7', 'esp_now:7', 'esp_now_lr:7'])
        parsed = read_session_data(meta, csv_text(rows), {'status': 'complete', 'samples': 3})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path/'session.json').write_text(json.dumps(meta))
            (path/'survey.csv').write_text(csv_text(rows))
            (path/'completion.json').write_text('{"status":"complete","samples":3}')
            self.assertEqual(read_session(path), parsed)
        rows.append(dict(rows[0], comparison_cycle_id=2, elapsed_ms=3000, completed_elapsed_ms=3100))
        with self.assertRaisesRegex(ValueError, 'Duplicate radio/sequence'):
            overlay.preview(archive(rows=rows))

    def test_missing_positions_and_timeouts_remain_unknown(self):
        _, rows = session_v3()
        rows[0].update(gnss_valid=0, lat='', lon='')
        report = overlay.import_report(archive(rows=rows, complete=False), 'ride')
        self.assertIsNone(report['rows'][0]['lat'])
        self.assertIsNone(report['rows'][0]['alt_m'])
        self.assertIsNone(report['rows'][1]['downlink_rssi_dbm'])
        self.assertIsNone(report['rows'][1]['rtt_ms'])
        self.assertFalse(report['normal_completion_confirmed'])
        self.assertEqual(report['summary']['positioned'], 2)

    def test_interrupted_completion_file_is_unconfirmed(self):
        for key, raw in (('ride', archive()), ('test', legacy_fixture())):
            target = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(raw)) as original, zipfile.ZipFile(target, 'w') as replacement:
                for name in original.namelist():
                    replacement.writestr(name, b'{"status":' if name.endswith('completion.json') else original.read(name))
            report = overlay.import_report(target.getvalue(), key)
            self.assertFalse(report['normal_completion_confirmed'])
            self.assertIsNone(report['completion'])
            self.assertTrue(any('Invalid completion.json' in message for message in report['warnings']))

    def test_track_gaps_and_markers(self):
        track = [dict(elapsed_ms=0, lat=35.001, lon=139, gnss_valid=1),
                 dict(elapsed_ms=1000, lat='', lon='', gnss_valid=0),
                 dict(elapsed_ms=2000, lat=35.002, lon=139, gnss_valid=1)]
        events = [dict(elapsed_ms=1000, event='marker', detail='<b>not HTML</b>', lat='', lon='', gnss_valid=0, utc='')]
        report = overlay.import_report(archive(track=track, events=events), 'ride')
        self.assertEqual(len(report['track_segments']), 2)
        self.assertEqual(len(report['track']), 2)
        self.assertEqual(report['events'][0]['detail'], '<b>not HTML</b>')
        self.assertIsNone(report['events'][0]['lat'])

    def test_archive_limits_and_unsafe_paths(self):
        with patch.object(overlay.legacy, 'MAX_ROWS', 2):
            with self.assertRaisesRegex(ValueError, 'limit'):
                overlay.preview(archive())
        target = io.BytesIO()
        with zipfile.ZipFile(target, 'w') as zipped:
            zipped.writestr('../session.json', '{}')
        with self.assertRaisesRegex(ValueError, 'Unsafe ZIP'):
            overlay.preview(target.getvalue())
        with self.assertRaisesRegex(ValueError, 'ZIP'):
            overlay.preview(b'not zip')

    def test_invalid_optional_metadata_is_a_validation_error(self):
        meta, _ = session_v3()
        for value in (None, [], 'invalid'):
            with self.assertRaisesRegex(ValueError, 'esp_now metadata'):
                overlay.preview(archive(meta=dict(meta, esp_now=value)))
        self.assertEqual(overlay.legacy.radio({'registers_00_to_05_hex': '00          '}), {})

    def test_row_frequency_is_not_overwritten_by_cached_registers(self):
        _, rows = session_v3()
        rows[0]['frequency_mhz'] = 921.0
        value = overlay.import_report(archive(rows=rows), 'ride')['recorded_profiles']['lora']
        self.assertEqual(value['frequency_mhz'], 921.0)
        self.assertEqual(value['register_frequency_mhz'], 920.6)

    def test_exact_prediction_subset_and_frequency_mismatch(self):
        report = overlay.import_report(archive(), 'ride', SOURCE)
        result = overlay.evaluate_report(report, CONFIG, 1, 1.5, profiles()[:1], FlatDEM(), 'synthetic_test')
        self.assertNotIn('prediction_context', report)
        self.assertTrue(result['prediction_context']['source_matches_measurement'])
        prediction = result['rows'][0]['prediction']
        self.assertGreater(prediction['distance_m'], 100)
        self.assertIsNotNone(prediction['observed_minus_hypothesis_db']['down'])
        self.assertEqual(result['rows'][1]['prediction']['unknown'], 'mode_not_evaluated')
        wrong = profiles()[:1]; wrong[0]['settings']['frequency_mhz'] = 923
        result = overlay.evaluate_report(report, CONFIG, 1, 1.5, wrong, FlatDEM())
        self.assertEqual(result['rows'][0]['prediction']['unknown'], 'profile_frequency_mismatch')

    def test_different_or_unbound_source_has_no_model_error(self):
        for source in (None, dict(SOURCE, antenna_m=2), dict(SOURCE, id=99)):
            report = overlay.import_report(archive(), 'ride', source)
            result = overlay.evaluate_report(report, CONFIG, 1, 1.5, profiles(), FlatDEM())
            self.assertIs(result['prediction_context']['source_matches_measurement'], None if source is None else False)
            self.assertNotIn('observed_minus_hypothesis_db', result['rows'][0]['prediction'])
            self.assertEqual(result['source'], source)

    def test_bind_creates_a_new_snapshot_and_clears_predictions(self):
        def no_dem():
            raise AssertionError('Binding a station must not create DEM')
        with tempfile.TemporaryDirectory() as tmp:
            server = SimpleNamespace(output=Path(tmp), dem_factory=FlatDEM, source_kind='synthetic_test')
            imported = overlay.handle(server, '/api/observation/overlay-import', dict(
                zip=base64.b64encode(archive()).decode(), session_key='ride'))
            evaluated = overlay.handle(server, '/api/observation/overlay-evaluate', dict(
                run_id=imported['run_id'], config=CONFIG, source_id=1, antenna_m=1.5, profiles=profiles()))
            prior = (Path(evaluated['directory'])/'observation.json').read_bytes()
            server.dem_factory = no_dem
            bound = overlay.handle(server, '/api/observation/overlay-bind', dict(
                run_id=evaluated['run_id'], report_sha256=evaluated['report_sha256'],
                source=SOURCE, source_operating_state='confirmed_on'))
            self.assertNotEqual(bound['run_id'], evaluated['run_id'])
            self.assertEqual(bound['report']['source'], SOURCE)
            self.assertEqual(bound['report']['source_operating_state'], 'confirmed_on')
            self.assertEqual(bound['report']['parent_run_id'], evaluated['run_id'])
            self.assertNotIn('prediction_context', bound['report'])
            self.assertTrue(all('prediction' not in row for row in bound['report']['rows']))
            self.assertEqual((Path(evaluated['directory'])/'observation.json').read_bytes(), prior)
            with self.assertRaisesRegex(ValueError, 'fingerprint'):
                overlay.handle(server, '/api/observation/overlay-bind', dict(
                    run_id=bound['run_id'], report_sha256='wrong', source=SOURCE))

    def test_unknown_dem_does_not_fabricate_prediction(self):
        class MissingDEM:
            provenance = {}
            def sample(self, lat, lon):
                raise ValueError('Offline cache missing fixture')
        report = overlay.import_report(archive(), 'ride', SOURCE)
        result = overlay.evaluate_report(report, CONFIG, 1, 1.5, profiles(), MissingDEM())
        self.assertEqual(result['rows'][0]['prediction']['unknown'], 'dem_unavailable')
        self.assertNotIn('rssi_dbm', result['rows'][0]['prediction'])

    def test_api_import_has_no_dem_and_snapshots_are_verified(self):
        def no_dem():
            raise AssertionError('Import/open/list must not create DEM')
        with tempfile.TemporaryDirectory() as tmp:
            server = SimpleNamespace(output=Path(tmp), dem_factory=no_dem, source_kind='synthetic_test')
            raw = archive()
            request = dict(zip=base64.b64encode(raw).decode(), session_key='ride', source=SOURCE,
                           source_operating_state='possibly_off')
            imported = overlay.handle(server, '/api/observation/overlay-import', request)
            original = (Path(imported['directory'])/'observation.json').read_bytes()
            self.assertEqual((Path(imported['directory'])/'original.zip').read_bytes(), raw)
            self.assertEqual(imported['report']['source_operating_state'], 'possibly_off')
            opened = overlay.handle(server, '/api/observation/overlay-open',
                                    {'run_id': imported['run_id'], 'report_sha256': imported['report_sha256']})
            self.assertEqual(opened, imported)
            with self.assertRaisesRegex(ValueError, 'fingerprint'):
                overlay.handle(server, '/api/observation/overlay-open', {'run_id': imported['run_id'], 'report_sha256': 'bad'})
            entries = overlay.handle(server, '/api/observation/overlay-list', {})['reports']
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]['first_utc'], '2026-01-01T00:00:00Z')
            self.assertEqual(entries[0]['last_utc'], '2026-01-01T00:00:02Z')
            self.assertEqual(entries[0]['firmware_revision'], 'synthetic-test')
            server.dem_factory = FlatDEM
            evaluated = overlay.handle(server, '/api/observation/overlay-evaluate', dict(
                run_id=imported['run_id'], report_sha256=imported['report_sha256'],
                config=CONFIG, source_id=1, antenna_m=1.5, profiles=profiles()))
            self.assertNotEqual(evaluated['run_id'], imported['run_id'])
            self.assertEqual(evaluated['report']['parent_run_id'], imported['run_id'])
            self.assertEqual((Path(imported['directory'])/'observation.json').read_bytes(), original)
            self.assertEqual(evaluated['report']['source'], SOURCE)
            (Path(imported['directory'])/'original.zip').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'ZIP fingerprint'):
                overlay.handle(server, '/api/observation/overlay-evaluate', dict(
                    run_id=imported['run_id'], config=CONFIG, source_id=1, antenna_m=1.5, profiles=profiles()))

    def test_preflight_and_work_limit_before_dem(self):
        def no_dem():
            raise AssertionError('Invalid evaluation must not create DEM')
        report = overlay.import_report(archive(), 'ride', SOURCE)
        with self.assertRaisesRegex(ValueError, 'Exactly one profile'):
            overlay.evaluate_report(report, CONFIG, 1, 1.5, [profiles()[0]]*2, dem_factory=no_dem)
        with patch.object(overlay, 'MAX_SAMPLES', 1):
            with self.assertRaisesRegex(ValueError, 'profile-sample limit'):
                overlay.evaluate_report(report, CONFIG, 1, 1.5, profiles(), dem_factory=no_dem)

    def test_http_routes_and_token(self):
        from afp_lab.planner import PlannerServer
        def no_dem():
            raise AssertionError('No DEM for an overlay')
        with tempfile.TemporaryDirectory() as tmp, PlannerServer(('127.0.0.1', 0), tmp,
                Path(tmp)/'out', dem_factory=no_dem, source_kind='synthetic_test', config=CONFIG) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post(path, data, token=server.token):
                    request = urllib.request.Request(server.origin+path, data=json.dumps(data).encode(),
                        headers={'Content-Type': 'application/json', 'Origin': server.origin, 'X-AFP-Token': token})
                    with urllib.request.urlopen(request) as response:
                        return json.load(response)
                data = {'zip': base64.b64encode(archive(mixed=True)).decode()}
                self.assertEqual(len(post('/api/observation/overlay-preview', data)['sessions']), 2)
                with self.assertRaises(urllib.error.HTTPError) as error:
                    post('/api/observation/overlay-preview', data, 'bad')
                self.assertEqual(error.exception.code, 403); error.exception.close()
                imported = post('/api/observation/overlay-import', dict(data, session_key='ride'))
                self.assertIsNone(imported['report']['source'])
                self.assertEqual(post('/api/observation/overlay-open', {'run_id': imported['run_id']})['report_sha256'],
                                 imported['report_sha256'])
                with self.assertRaises(urllib.error.HTTPError) as error:
                    post('/api/observation/overlay-open', {'run_id': '../secret'})
                self.assertEqual(error.exception.code, 400); error.exception.close()
            finally:
                server.shutdown(); thread.join()


if __name__ == '__main__':
    unittest.main()
