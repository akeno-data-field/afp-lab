"""HTTP responses must not keep the shared experiment lock held after work finishes."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

from afp_lab import planner


class TestPlannerLock(unittest.TestCase):
    @contextmanager
    def running_server(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(planner, 'read_template', return_value={}), planner.PlannerServer(
                ('127.0.0.1', 0), Path(tmp)/'cache', Path(tmp)/'out',
                dem_factory=object, source_kind='synthetic_test') as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server
            finally:
                server.shutdown()
                thread.join()

    @staticmethod
    def post(server, route, body):
        request = urllib.request.Request(server.origin+route, data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Origin': server.origin, 'X-AFP-Token': server.token})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as response:
            with response:
                return response.code, json.load(response)

    def test_completed_response_does_not_block_next_request(self):
        # Pause the first handler *after* writing the full response, but before
        # returning from _json. This deterministically reproduces the CI race.
        route = '/api/network-plan/restore'
        response_sent = threading.Event()
        resume_handler = threading.Event()
        handler_resumed = threading.Event()
        original = planner.Handler._json
        with self.running_server() as server:
            def dispatch(srv, path, req):
                self.assertTrue(srv.run_lock.locked())
                if req.get('invalid'):
                    raise ValueError('Invalid saved reference')
                return {'restored': True}

            def pause_after_response(handler, status, obj):
                original(handler, status, obj)
                if handler.path == route and status == 200:
                    response_sent.set()
                    resume_handler.wait(10)
                    handler_resumed.set()

            with patch.object(planner, 'handle_network_plan', side_effect=dispatch), patch.object(planner.Handler, '_json', pause_after_response):
                try:
                    self.assertEqual(self.post(server, route, {}), (200, {'restored': True}))
                    self.assertTrue(response_sent.wait(5), 'First response was not sent')
                    self.assertEqual(self.post(server, route, {'invalid': True}),
                                     (400, {'error': 'Invalid saved reference'}))
                finally:
                    resume_handler.set()
                    self.assertTrue(handler_resumed.wait(5), 'First handler did not resume')

    def test_success_responses_unlocked_and_busy_guard_preserved(self):
        with self.running_server() as server, ExitStack() as stack:
            sent = []
            computed = []
            original = planner.Handler._json

            def observe_response(handler, status, obj):
                sent.append((status, server.run_lock.locked()))
                original(handler, status, obj)

            def compute(*args, **kwargs):
                computed.append(server.run_lock.locked())
                return {'ok': True}

            stack.enter_context(patch.object(planner.Handler, '_json', observe_response))
            routes = [(planner.OBS_ROUTES[0], 'handle_observation'),
                      (planner.RADIO_ROUTES[0], 'handle_radio_comparison'),
                      (planner.NETWORK_ROUTES[0], 'handle_network_plan'),
                      (planner.ENVIRONMENT_ROUTES[0], 'handle_environment'),
                      (planner.PREDICTION_ROUTES[0], 'handle_prediction')]
            if getattr(planner, 'OVERLAY_ROUTES', ()):
                routes.append((planner.OVERLAY_ROUTES[0], 'handle_survey_overlay'))
            for route, name in routes:
                stack.enter_context(patch.object(planner, name, side_effect=compute))
            for name in ('check_config', 'coverage_plan'):
                stack.enter_context(patch.object(planner, name))
            for name in ('compute_coverage', 'inspect_cell', 'run_layout'):
                stack.enter_context(patch.object(planner, name, side_effect=compute))

            # A competing operation still gets HTTP 409 and does not dispatch.
            with server.run_lock:
                for route, _ in routes:
                    with self.subTest(busy=route):
                        self.assertEqual(self.post(server, route, {})[0], 409)
            self.assertEqual(computed, [])

            for route, _ in routes:
                with self.subTest(route=route):
                    self.assertEqual(self.post(server, route, {})[0], 200)
                    self.assertEqual(sent[-1], (200, False))
                    self.assertTrue(computed[-1])
            # Legacy coverage, profile inspection and layout use the same lock.
            field = dict(geography=dict(origin_lat=35,origin_lon=138),nodes=[],messages=[])
            status, coverage = self.post(server, '/api/coverage', {'config': field, 'coverage': {}})
            self.assertEqual(status, 200)
            self.assertEqual(sent[-1], (200, False))
            self.assertTrue(computed[-1])
            self.assertEqual(self.post(server, '/api/coverage/profile',
                                       {'run_id': coverage['run_id'], 'row': 0, 'col': 0})[0], 200)
            self.assertEqual(sent[-1], (200, False))
            self.assertTrue(computed[-1])
            self.assertEqual(self.post(server, '/api/run', {'config': field})[0], 200)
            self.assertEqual(sent[-1], (200, False))
            self.assertTrue(computed[-1])
            self.assertEqual(len(computed), len(routes)+3)


if __name__ == '__main__':
    unittest.main()
