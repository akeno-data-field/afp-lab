"""Cross-language contract: the UI accepts real reports without mutating evidence."""
import copy
import json
import shutil
import subprocess
import unittest

from afp_lab.network_plan import evaluate
from afp_lab.network_design import subset_report
from afp_lab.network_flow import fingerprint, first_candidates
from afp_lab.paths import ROOT, WEB_ROOT
from tests.test_network_plan import FlatDEM


@unittest.skipUnless(shutil.which('node'), 'Node.js is needed for the JavaScript evaluation contract')
class TestPlannerEvaluationContract(unittest.TestCase):
    def test_python_reports_and_adopted_subset_remain_immutable_in_javascript(self):
        raw = json.loads((ROOT/'configs/network_planning/example-field.json').read_text(encoding='utf-8'))
        profiles = json.loads((ROOT/'configs/radio_profiles/initial-comparison.json').read_text(encoding='utf-8'))

        class MissingDEM:
            def sample(self, lat, lon):
                raise ValueError('Offline cache missing contract test')

        cases = []
        for name, dem, margin in (('known', FlatDEM(), 10), ('unknown', MissingDEM(), 10), ('margin', FlatDEM(), 40)):
            field = copy.deepcopy(raw)
            field['network']['margin_db'] = margin
            report = evaluate(field, profiles, dem, 'synthetic_test')
            cases.append(dict(name=name, input=dict(config=field, profiles=profiles), report=report, sha=fingerprint(report)))
        field = copy.deepcopy(raw)
        source = next(n for n in field['network']['nodes'] if n.get('demand'))
        source['profiles'] = ['esp-now-lr-hypothesis']
        for node in field['network']['nodes']:
            if node['id'] != source['id']:
                node['profiles'] = ['lora-jp-hypothesis']
        report = evaluate(field, profiles, FlatDEM(), 'synthetic_test')
        cases.append(dict(name='incompatible', input=dict(config=field, profiles=profiles), report=report, sha=fingerprint(report)))

        # Legacy staged adoption returns a frozen subset report, while map-only
        # candidates may remain in the physical Field. The B bridge accepts it.
        field = copy.deepcopy(raw)
        installed = [n['id'] for n in field['network']['nodes'] if n['id'] != 4]
        field['network']['nodes'] = [n for n in field['network']['nodes'] if n['id'] in installed]
        report = subset_report(cases[0]['report'], installed)
        cases.append(dict(name='adopted-subset', input=dict(config=field, profiles=profiles), report=report, sha=fingerprint(report)))
        for item in cases:
            item['assignment'] = first_candidates(item['report'])
        script = r'''
const fs = require('node:fs');
const assert = require('node:assert/strict');
const api = require(process.argv[1]);
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const seen = new Set(), output = [];
for (const item of cases) {
  assert.equal(api.preflight(item.input).ok, true, item.name);
  const controller = api.create(), ticket = controller.begin(item.input);
  const response = {report: item.report, assignment: item.assignment, run_id: '20261207T000000Z-aabbccdd', directory: 'synthetic-contract'};
  assert.equal(controller.accept(ticket, response), true, item.name);
  assert.equal(controller.finish(ticket), true);
  const record = controller.snapshot().current;
  const frozenJSON = JSON.stringify(record.response);
  for (const result of item.report.demands) seen.add(result.state);
  assert.deepEqual(record.response.report, item.report);
  assert.equal(Object.isFrozen(record.response.report.plan.nodes[0]), true);
  const renamed = JSON.parse(JSON.stringify(item.input));
  renamed.config.nodes[0].label = 'Changed display label';
  assert.equal(controller.syncKey(api.inputKey(renamed)), false);
  assert.equal(controller.snapshot().current, record);
  assert.equal(JSON.stringify(record.response), frozenJSON);
  assert.equal(record.response.assignment.plan_sha256, item.sha);
  output.push({name: item.name, report: record.response.report, assignment: record.response.assignment});
}
assert.deepEqual([...seen].sort(), ['below_margin', 'no_compatible_route', 'predicted_feasible', 'unknown'].sort());
process.stdout.write(JSON.stringify(output));
'''
        result = subprocess.run(
            ['node', '-e', script, str(WEB_ROOT/'planner_evaluation.js')],
            input=json.dumps(cases), text=True, capture_output=True, check=True,
        )
        stored = json.loads(result.stdout)
        self.assertEqual(len(stored), len(cases))
        for item, original in zip(stored, cases):
            # JS JSON serialization may render 10.0 as 10. Keep the server's
            # signature opaque; never recompute it from the displayed report.
            self.assertEqual(item['report'], original['report'], item['name'])
            self.assertEqual(item['assignment'], original['assignment'], item['name'])
            self.assertEqual(item['assignment']['plan_sha256'], fingerprint(original['report']))


if __name__ == '__main__':
    unittest.main()
