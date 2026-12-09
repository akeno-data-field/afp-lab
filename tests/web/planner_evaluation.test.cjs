'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {create, inputKey, preflight, summarizeReport} = require('../../afp_lab/web/planner_evaluation.js');
const clone = value => JSON.parse(JSON.stringify(value));
const sha = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');

// Entirely synthetic coordinates and API records; no field observations or user locations.
function input() {
  const profiles = ['radio-p', 'radio-q'].map(id => ({id, technology: 'esp_now', status: 'hypothesis', source: 'Synthetic unit-test hypothesis',
    settings: {frequency_mhz: 2412, tx_dbm: 0, sensitivity_dbm: -100, extra_loss_db: 10, antenna_gain_db: 0}}));
  const config = {name: 'Synthetic field', geography: {origin_lat: 0, origin_lon: 0, profile_step_m: 10},
    nodes: [1, 2, 3, 4, 5].map(id => ({id, label: 'Synthetic ' + id, lat: id / 10000, lon: 0, antenna_m: 2})),
    messages: [], network: {margin_db: 10, nodes: [1, 2, 3, 4].map(id => ({id, role: 'sensor', profiles: [id === 4 ? 'radio-q' : 'radio-p'],
      demand: {bytes_per_sample: 32, interval_s: 300}})).concat([{id: 5, role: 'collector', profiles: ['radio-p']}])}};
  return {config, profiles};
}
function response(request = input()) {
  const normalizedDemand = demand => demand ? {...clone(demand), offered_payload_bps: 8 * demand.bytes_per_sample / demand.interval_s} : null;
  const plan = {model: 'fspl-dominant-knife-edge-v1', origin_lat: request.config.geography.origin_lat,
    origin_lon: request.config.geography.origin_lon, profile_step_m: request.config.geography.profile_step_m ?? 10,
    margin_db: request.config.network.margin_db, profiles: clone(request.profiles),
    nodes: request.config.network.nodes.map(node => ({...clone(request.config.nodes.find(p => p.id === node.id)), ...clone(node), demand: normalizedDemand(node.demand)}))};
  const links = [[1, 2, 'unknown', null], [1, 3, 'below_margin', 5], [1, 5, 'eligible', 20],
    [2, 3, 'below_margin', 5], [2, 5, 'unknown', null], [3, 5, 'below_margin', 5]].map(([a, b, state, margin_db]) =>
    ({a, b, profile_id: 'radio-p', technology: 'esp_now', state, margin_db, rssi_dbm: margin_db === null ? null : margin_db - 100, distance_m: 100}));
  const path = source => {
    const link = links.find(link => link.a === source && link.b === 5);
    return {nodes: [source, 5], collector_id: 5, hops: 1, bottleneck_margin_db: link.margin_db,
      links: [{src: source, dst: 5, profile_id: link.profile_id, technology: link.technology, state: link.state, margin_db: link.margin_db}]};
  };
  const states = ['predicted_feasible', 'unknown', 'below_margin', 'no_compatible_route'];
  const demands = states.map((state, index) => ({source_id: index + 1, state, demand: normalizedDemand(request.config.network.nodes[index].demand),
    alternatives: index === 0 ? [path(1)] : [], diagnostic_path: index === 1 || index === 2 ? path(index + 1) : null}));
  const report = {schema: 'afp-network-plan-v1', source_kind: 'synthetic_test', plan, links, demands, tiles: {},
    summary: {demand_count: 4, link_count: links.length, ...Object.fromEntries(states.map(state => [state, 1]))}, interpretation: {demand: 'No capacity or timing calculation in this report.'}};
  return {run_id: '20260101T000000Z-1234abcd', directory: 'synthetic-output', report,
    assignment: {schema: 'afp-network-flow-assignment-v1', plan_sha256: sha(report), selections: {'1': 0, '2': null, '3': null, '4': null}}};
}

test('freshness key ignores names and view state but includes every physical validation input', () => {
  const original = input(), renamed = clone(original);
  renamed.config.name = 'Renamed plan';
  renamed.config.nodes.forEach(node => {node.label = 'New name'; node.channel = 3; node.relay = true;});
  renamed.config.planner = {view: {lat: 1, lon: 2, zoom: 9}, field_name: 'Another title'};
  assert.equal(inputKey(renamed), inputKey(original));
  for (const change of [
    value => {value.config.nodes[0].lat += 0.001;},
    value => {value.config.nodes[0].antenna_m = 3;},
    value => {value.config.network.nodes[0].demand.interval_s = 60;},
    value => {value.config.network.margin_db = 15;},
    value => {value.config.geography.profile_step_m = 20;},
    value => {value.config.geography.dem_provider = 'different-provider';},
    value => {value.profiles[0].settings.tx_dbm = 1;}
  ]) {
    const edited = clone(original); change(edited);
    assert.notEqual(inputKey(edited), inputKey(original));
  }
  const unused = clone(original);
  unused.config.nodes.push({id: 6, lat: 0.002, lon: 0, antenna_m: 2});
  const before = inputKey(unused);
  unused.config.nodes[5].lat = 0.003;
  assert.notEqual(inputKey(unused), before);
});

test('key ordering is deterministic and does not reorder input data', () => {
  const original = input(), reordered = clone(original), saved = clone(original);
  reordered.config.nodes.reverse();
  reordered.config.network.nodes.reverse();
  reordered.profiles.reverse();
  assert.equal(inputKey(reordered), inputKey(original));
  assert.deepEqual(original, saved);
});

test('preflight identifies editable setup problems without modifying or silently repairing requirements', () => {
  const ready = input();
  assert.deepEqual(preflight(ready), {ok: true, issues: []});
  const invalid = clone(ready);
  invalid.config.network.nodes[0].profiles = [];
  delete invalid.config.network.nodes[0].demand;
  invalid.config.network.nodes[1].profiles = ['not-defined'];
  invalid.config.network.nodes[2].demand.interval_s = 0;
  invalid.config.network.nodes[4].role = 'relay';
  const before = clone(invalid), result = preflight(invalid);
  assert.equal(result.ok, false);
  for (const code of ['no_profiles', 'missing_demand', 'unknown_profile', 'invalid_demand', 'missing_collector']) assert.ok(result.issues.some(issue => issue.code === code), code);
  assert.ok(result.issues.every(issue => typeof issue.message === 'string' && own(issue, 'nodeId')));
  assert.deepEqual(invalid, before);
});
function own(value, key) { return Object.prototype.hasOwnProperty.call(value, key); }

test('duplicate IDs and missing physical nodes are preflight errors rather than connectivity failures', () => {
  const value = input();
  value.config.nodes.push(clone(value.config.nodes[0]));
  value.config.network.nodes.push(clone(value.config.network.nodes[0]));
  value.config.network.nodes[1].id = 99;
  value.profiles.push(clone(value.profiles[0]));
  const codes = new Set(preflight(value).issues.map(issue => issue.code));
  for (const code of ['duplicate_node', 'duplicate_network_node', 'missing_node', 'duplicate_profile']) assert.ok(codes.has(code));
  assert.equal(codes.has('unknown'), false);
});

test('summary keeps missing terrain, insufficient margin, and incompatible routes distinct', () => {
  const report = response().report, before = clone(report), summary = summarizeReport(report);
  assert.equal(summary.total, 4);
  assert.equal(summary.knownFeasible, 1);
  assert.equal(summary.allKnownFeasible, false);
  assert.deepEqual(summary.counts, {predicted_feasible: 1, unknown: 1, below_margin: 1, no_compatible_route: 1});
  assert.deepEqual(summary.issues.map(issue => [issue.source_id, issue.state]), [[2, 'unknown'], [3, 'below_margin'], [4, 'no_compatible_route']]);
  assert.equal(summary.issues[0].diagnostic_path.bottleneck_margin_db, null);
  assert.equal(summary.issues[1].diagnostic_path.bottleneck_margin_db, 5);
  assert.equal(summary.issues[2].diagnostic_path, null);
  assert.equal(own(summary, 'capacity'), false);
  assert.equal(own(summary, 'temporal'), false);
  summary.issues[0].diagnostic_path.nodes[0] = 999;
  assert.deepEqual(report, before);
});

test('malformed API records are rejected, including duplicated sources and contradictory success', () => {
  for (const change of [
    report => {report.schema = 'unknown-version';},
    report => {report.plan.nodes.push(clone(report.plan.nodes[0]));},
    report => {report.demands.push(clone(report.demands[0]));},
    report => {report.demands.pop();},
    report => {report.demands[0].alternatives = [];},
    report => {report.demands[1].state = 'timeout';},
    report => {report.demands[1].diagnostic_path = null;},
    report => {delete report.plan.nodes[0].demand.offered_payload_bps;},
    report => {report.demands[1].state = 'below_margin';},
    report => {report.demands[0].alternatives[0].links[0].src = 3;},
    report => {report.summary.predicted_feasible = 4;}
  ]) {
    const report = response().report; change(report);
    assert.throws(() => summarizeReport(report), /形式が不正/);
  }
});

test('rename preserves the successful frozen report and assignment SHA', () => {
  const request = input(), originalResponse = response(request), reportSha = sha(originalResponse.report), assignmentSha = originalResponse.assignment.plan_sha256;
  const controller = create(), ticket = controller.begin(request);
  assert.equal(controller.accept(ticket, originalResponse), true);
  assert.equal(controller.finish(ticket), true);
  const record = controller.snapshot().current;
  request.config.nodes[0].label = 'Renamed after evaluation';
  assert.equal(controller.syncKey(inputKey(request)), false);
  assert.equal(controller.snapshot().status, 'current');
  assert.equal(controller.snapshot().current, record);
  assert.equal(sha(record.response.report), reportSha);
  assert.equal(record.response.assignment.plan_sha256, assignmentSha);
  assert.equal(record.response.report.plan.nodes[0].label, 'Synthetic 1');
  assert.ok(Object.isFrozen(record.response.report.plan.nodes[0]));
  assert.throws(() => {record.response.report.plan.nodes[0].label = 'Cannot write';}, TypeError);
  originalResponse.report.plan.nodes[0].label = 'Changed outside controller';
  assert.equal(record.response.report.plan.nodes[0].label, 'Synthetic 1');
});

test('pending input is frozen, and a rename does not invalidate its matching response', () => {
  const request = input(), controller = create(), ticket = controller.begin(request), expected = response(request);
  request.config.nodes[0].label = 'Renamed during request';
  assert.equal(controller.syncKey(inputKey(request)), false);
  assert.equal(ticket.inputSnapshot.config.nodes[0].label, 'Synthetic 1');
  assert.ok(Object.isFrozen(ticket.inputSnapshot.config.nodes));
  assert.equal(controller.accept(ticket, expected), true);
});

test('an edited input rejects late responses and keeps the last successful result separate', () => {
  const request = input(), controller = create();
  const completed = controller.begin(request);
  controller.accept(completed, response(request)); controller.finish(completed);
  const previous = controller.snapshot().lastSuccessful;
  const pending = controller.begin(request);
  const edited = clone(request); edited.config.nodes[0].lat += 0.001;
  assert.equal(controller.syncKey(inputKey(edited)), true);
  assert.equal(controller.snapshot().status, 'stale');
  assert.equal(controller.snapshot().current, null);
  assert.equal(controller.snapshot().pending, null);
  assert.equal(controller.snapshot().lastSuccessful, previous);
  assert.equal(controller.accept(pending, response(request)), false);
  assert.equal(controller.fail(pending, Error('Old failure')), false);
  assert.equal(controller.finish(pending), false);
  assert.equal(controller.snapshot().lastSuccessful, previous);
});

test('A to B to A changes invalidate an outstanding A generation even though the key returns', () => {
  const a = input(), b = clone(a); b.config.nodes[0].lat += 0.001;
  const controller = create(), old = controller.begin(a);
  controller.syncKey(inputKey(b));
  controller.syncKey(inputKey(a));
  assert.equal(controller.snapshot().inputKey, old.inputKey);
  assert.ok(controller.snapshot().generation > old.generation);
  assert.equal(controller.accept(old, response(a)), false);
  assert.equal(controller.snapshot().status, 'unevaluated');
});

test('loading a Field resets generation even when its input key is identical', () => {
  const request = input(), controller = create(), old = controller.begin(request);
  controller.reset(inputKey(request));
  assert.equal(controller.accept(old, response(request)), false);
  assert.equal(controller.finish(old), false);
  const fresh = controller.begin(request);
  controller.accept(fresh, response(request)); controller.finish(fresh);
  assert.ok(controller.snapshot().lastSuccessful);
  controller.reset(inputKey(request));
  assert.equal(controller.snapshot().current, null);
  assert.equal(controller.snapshot().lastSuccessful, null);
  assert.equal(controller.snapshot().status, 'unevaluated');
});

test('an older finally or failure cannot release or replace a newer pending request', () => {
  const request = input(), controller = create();
  const old = controller.begin(request), newer = controller.begin(request);
  assert.equal(controller.finish(old), false);
  assert.equal(controller.fail(old, Error('old error')), false);
  assert.equal(controller.accept(old, {malformed: 'ignored because outdated'}), false);
  assert.equal(controller.snapshot().pending, newer);
  assert.equal(controller.snapshot().status, 'running');
  assert.equal(controller.accept(newer, response(request)), true);
  assert.equal(controller.accept(newer, response(request)), false);
  assert.equal(controller.fail(newer, Error('already succeeded')), false);
  assert.equal(controller.finish(newer), true);
  assert.equal(controller.finish(newer), false);
  assert.equal(controller.snapshot().status, 'current');
});

test('API or response errors remain errors, never terrain-unknown results', () => {
  const request = input(), controller = create(), completed = controller.begin(request);
  controller.accept(completed, response(request)); controller.finish(completed);
  const previous = controller.snapshot().lastSuccessful, retry = controller.begin(request);
  const invalid = response(request); invalid.report.demands[1].state = 'timeout';
  let failure;
  try { controller.accept(retry, invalid); } catch (error) { failure = error; }
  assert.ok(failure);
  assert.equal(controller.fail(retry, failure), true);
  assert.equal(controller.finish(retry), true);
  assert.equal(controller.snapshot().status, 'error');
  assert.match(controller.snapshot().error.message, /形式が不正/);
  assert.equal(controller.snapshot().current, null);
  assert.equal(controller.snapshot().lastSuccessful, previous);
});

test('accept checks demand and physical conditions against the frozen request', () => {
  const request = input();
  for (const change of [
    value => {value.report.plan.nodes[0].lat += 0.001;},
    value => {value.report.plan.margin_db = 12;},
    value => {value.report.plan.profiles[0].settings.tx_dbm = 1;},
    value => {value.report.plan.nodes[0].demand.interval_s = 60; value.report.demands[0].demand.interval_s = 60;}
  ]) {
    const controller = create(), ticket = controller.begin(request), wrong = response(request);
    change(wrong);
    assert.throws(() => controller.accept(ticket, wrong), /request/);
    assert.equal(controller.snapshot().current, null);
  }
});

test('frequent unchanged-key reads share frozen records and generate no change notifications', () => {
  const changes = [], request = input(), controller = create({onChange: value => changes.push(value)});
  const ticket = controller.begin(request); controller.accept(ticket, response(request)); controller.finish(ticket);
  const count = changes.length, first = controller.snapshot();
  for (let i = 0; i < 10; i++) {
    assert.equal(controller.syncKey(inputKey(request)), false);
    assert.equal(controller.snapshot().current, first.current);
    assert.equal(controller.snapshot().lastSuccessful, first.lastSuccessful);
  }
  assert.equal(changes.length, count);
});

test('undo restores a completed matching record without reviving an outstanding request', () => {
  const controller = create(), original = input();
  const first = controller.begin(original); controller.accept(first, response(original)); controller.finish(first);
  const saved = controller.snapshot().current;
  const pending = controller.begin(original), generation = controller.snapshot().generation;
  const renamed = clone(original); renamed.config.nodes[0].label = 'Current display label';
  assert.equal(controller.restore(saved, renamed), true);
  assert.equal(controller.snapshot().current, saved);
  assert.equal(controller.snapshot().status, 'current'); assert.equal(controller.snapshot().pending, null);
  assert.ok(controller.snapshot().generation > generation);
  assert.equal(controller.accept(pending, response(original)), false);
  assert.equal(controller.fail(pending, Error('late failure')), false);
  assert.equal(controller.finish(pending), false);
});

test('workspace-supplied report copies and mismatched undo records cannot be restored as current', () => {
  const controller = create(), original = input(), ticket = controller.begin(original);
  controller.accept(ticket, response(original)); controller.finish(ticket);
  const record = controller.snapshot().current, unchanged = controller.snapshot();
  assert.equal(controller.restore(clone(record), original), false);
  const another = create(); assert.equal(another.restore(record, original), false);
  const moved = clone(original); moved.config.nodes[0].lat += 0.001;
  assert.equal(controller.restore(record, moved), false);
  assert.equal(controller.snapshot().current, unchanged.current);
  assert.equal(controller.snapshot().generation, unchanged.generation);
  assert.equal(controller.restore(null, moved), true);
  assert.equal(controller.snapshot().current, null); assert.equal(controller.snapshot().lastSuccessful, null);
  assert.equal(controller.snapshot().status, 'unevaluated');
});

test('versioned environmental reports preserve graph contracts and reject a different snapshot', () => {
  const environment=require('../../afp_lab/web/environment.js'), request=input();environment.ensure(request.config);
  request.config.environment.ground={kind:'registered_dem',dataset_id:'synthetic_pair',revision_sha256:'a'.repeat(64)};
  request.config.environment.surface={kind:'dataset_surface'};request.config.propagation.model_id='surface-dominant-knife-edge-v1';
  for(const p of request.profiles)request.config.propagation.extra_loss_policy[p.id]={settings:clone(p.settings),action:'omit',basis:'unspecified',note:''};
  const result=response(request);result.report.schema='afp-network-plan-v2';result.report.source_kind='registered_raster';
  result.report.plan.model=request.config.propagation.model_id;result.report.plan.environment=clone(request.config.environment);result.report.plan.propagation=clone(request.config.propagation);
  result.assignment.plan_sha256=sha(result.report);
  assert.equal(summarizeReport(result.report).counts.unknown,1);
  const controller=create(),ticket=controller.begin(request);controller.accept(ticket,result);controller.finish(ticket);
  const bad=clone(result);bad.report.plan.environment.ground.revision_sha256='b'.repeat(64);bad.assignment.plan_sha256=sha(bad.report);
  const next=controller.begin(request);assert.throws(()=>controller.accept(next,bad),/environment/);
  assert.throws(()=>summarizeReport({...result.report,schema:'afp-network-plan-v99'}),/schema/);
});
