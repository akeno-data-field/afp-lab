"""Workspace delivery and real JavaScript Field-export / Python-evaluation contract.

These are HTTP and serialization tests, not browser/DOM interaction tests.
"""
import copy
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path

from afp_lab.field_config import check_field, decode_field_document
from afp_lab.network_plan import evaluate, prepare
from afp_lab.planner import PlannerServer
from afp_lab.paths import ROOT, WEB_ROOT
from tests.test_network_plan import FlatDEM


class BootstrapParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.stylesheets = []
        self.current_script = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script':
            self.current_script = dict(src=attrs.get('src'), body='')
            self.scripts.append(self.current_script)
        elif tag == 'link' and attrs.get('rel') == 'stylesheet':
            self.stylesheets.append(attrs.get('href'))

    def handle_data(self, data):
        if self.current_script is not None:
            self.current_script['body'] += data

    def handle_endtag(self, tag):
        if tag == 'script':
            self.current_script = None


class TestPlannerWorkspace(unittest.TestCase):
    @contextmanager
    def server(self, config=None):
        with tempfile.TemporaryDirectory() as tmp, PlannerServer(
                ('127.0.0.1', 0), Path(tmp)/'cache', Path(tmp)/'runs',
                offline=True, dem_factory=FlatDEM, source_kind='synthetic_test',
                config=config) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server
            finally:
                server.shutdown()
                thread.join()

    def test_assets_and_bootstrap_load_before_initial_field(self):
        with self.server() as server:
            with urllib.request.urlopen(server.origin + '/') as response:
                html = response.read().decode('utf-8')
            page = BootstrapParser()
            page.feed(html)
            sources = [script['src'] for script in page.scripts]
            for asset in ('/planner_evaluation.js', '/network_planner.js', '/planner_state.js',
                          '/planner_session.js', '/planner_workspace.js', '/planner_comparison.js',
                          '/planner_tools.js'):
                self.assertEqual(sources.count(asset), 1)
            self.assertLess(sources.index('/planner_evaluation.js'), sources.index('/network_planner.js'))
            self.assertLess(sources.index('/network_planner.js'), sources.index('/planner_state.js'))
            self.assertLess(sources.index('/planner_state.js'), sources.index('/planner_session.js'))
            self.assertLess(sources.index('/planner_session.js'), sources.index('/planner_workspace.js'))
            self.assertLess(sources.index('/planner_workspace.js'), sources.index('/planner_comparison.js'))
            self.assertLess(sources.index('/planner_comparison.js'), sources.index('/planner_tools.js'))
            startup = [index for index, script in enumerate(page.scripts)
                       if re.search(r"\bfetch\s*\(\s*['\"]/api/config['\"]", script['body'])]
            self.assertEqual(len(startup), 1)
            self.assertLess(sources.index('/planner_tools.js'), startup[0])
            self.assertIn('/planner_workspace.css', page.stylesheets)
            for asset, content_type in (
                    ('planner_evaluation.js', 'text/javascript'),
                    ('planner_state.js', 'text/javascript'),
                    ('planner_session.js', 'text/javascript'),
                    ('planner_workspace.js', 'text/javascript'),
                    ('planner_comparison.js', 'text/javascript'),
                    ('planner_tools.js', 'text/javascript'),
                    ('planner_workspace.css', 'text/css')):
                with self.subTest(asset=asset), urllib.request.urlopen(server.origin + '/' + asset) as response:
                    self.assertEqual(response.headers.get_content_type(), content_type)
                    self.assertEqual(response.headers.get_content_charset(), 'utf-8')
                    self.assertEqual(response.headers.get('X-Content-Type-Options'), 'nosniff')
                    self.assertEqual(response.read(), (WEB_ROOT/asset).read_bytes())

    def test_workspace_assets_do_not_enable_arbitrary_file_routes(self):
        with self.server() as server:
            for path in ('/../AGENTS.md', '/%2e%2e/AGENTS.md',
                         '/planner_state.js/../planner.py',
                         '/planner_evaluation.js/../../planner.py',
                         '/planner_session.js/../../planner.py',
                         '/planner_workspace.js/../../planner.py',
                         '/planner_comparison.js/../../planner.py',
                         '/planner_tools.js/../../planner.py',
                         '/planner_workspace.css/../planner.py', '/web/planner_state.js'):
                with self.subTest(path=path):
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        urllib.request.urlopen(server.origin + path)
                    self.assertEqual(caught.exception.code, 404)
                    caught.exception.close()

    @unittest.skipUnless(shutil.which('node'), 'Node.js is needed for the real JavaScript export contract')
    def test_javascript_export_keeps_inactive_equipment_out_of_python_evaluation(self):
        source = ROOT/'configs/network_planning/example-field.json'
        script = r'''
const fs = require('node:fs');
const api = require(process.argv[1]);
let cfg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
let selected = 4;
const state = api.create({
  getConfig: () => cfg, setConfig: value => { cfg = value; },
  getSelectedId: () => selected, setSelectedId: value => { selected = value; }
});
state.resetFromConfig();
state.setInstalled(4, false);
state.setOptionalCandidate(4, true);
const exported = state.exportField();
process.stdout.write(JSON.stringify({ exported, editing: cfg, decoded: api.decodeField(exported) }));
'''
        result = subprocess.run(
            [shutil.which('node'), '-e', script, str(WEB_ROOT/'planner_state.js'), str(source)],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        exported = data['exported']
        original = json.loads(source.read_text(encoding='utf-8'))
        profiles = json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))
        inactive = next(node for node in original['network']['nodes'] if node['id'] == 4)
        self.assertEqual(exported['nodes'], original['nodes'])
        self.assertIn(4, [node['id'] for node in data['editing']['network']['nodes']])
        self.assertNotIn(4, [node['id'] for node in exported['network']['nodes']])
        equipment = exported['planner']['equipment']
        self.assertEqual(equipment['schema'], 'afp-planner-equipment-v1')
        self.assertEqual(equipment['inactive_nodes'], [inactive])
        self.assertEqual(equipment['optional_ids'], [4])
        self.assertEqual(check_field(copy.deepcopy(exported)), exported)

        # Real editor decode restores the complete equipment record for future edits.
        decoded = data['decoded']
        self.assertEqual(next(node for node in decoded['config']['network']['nodes'] if node['id'] == 4), inactive)
        self.assertNotIn('equipment', decoded['config'].get('planner', {}))

        # The ordinary evaluator sees only the active network; physical map markers remain.
        plan = prepare(exported, profiles)
        self.assertNotIn(4, [node['id'] for node in plan['nodes']])
        report = evaluate(exported, profiles, FlatDEM(), 'synthetic_test')
        self.assertNotIn(4, [node['id'] for node in report['plan']['nodes']])
        self.assertTrue(all(4 not in (link['a'], link['b']) for link in report['links']))
        active_only = copy.deepcopy(original)
        active_only['network']['nodes'] = [node for node in active_only['network']['nodes'] if node['id'] != 4]
        self.assertEqual(report, evaluate(active_only, profiles, FlatDEM(), 'synthetic_test'))

        with self.server(config=exported) as server:
            with urllib.request.urlopen(server.origin + '/api/config') as response:
                loaded = json.load(response)
            self.assertEqual(decode_field_document(loaded['config']), exported)
            request = urllib.request.Request(
                server.origin + '/api/network-plan',
                data=json.dumps(dict(config=loaded['config'], profiles=profiles)).encode('utf-8'),
                headers={'Content-Type': 'application/json', 'Origin': server.origin,
                         'X-AFP-Token': loaded['token']})
            with urllib.request.urlopen(request) as response:
                evaluated = json.load(response)
            self.assertEqual(evaluated['report'], report)
            saved = decode_field_document(json.loads((Path(evaluated['directory'])/'field.json').read_text(encoding='utf-8')))
            self.assertEqual(saved['planner']['equipment'], equipment)
            self.assertIn(4, [node['id'] for node in saved['nodes']])
            self.assertNotIn(4, [node['id'] for node in saved['network']['nodes']])


if __name__ == '__main__':
    unittest.main()
