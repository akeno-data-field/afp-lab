'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {create: createState} = require('../../afp_lab/web/planner_state.js');
const {encode, decode, isWorkspace, SCHEMA} = require('../../afp_lab/web/planner_session.js');
const environment = require('../../afp_lab/web/environment.js');
const clone = value => JSON.parse(JSON.stringify(value));

function workspace() {
  let config = {name: 'Synthetic workspace', geography: {origin_lat: 0, origin_lon: 0, profile_step_m: 10},
    nodes: [1, 2, 3].map(id => ({id, label: 'Synthetic ' + id, lat: id / 10000, lon: 0, antenna_m: 2})), messages: [],
    network_profiles: [{id: 'radio-a', technology: 'esp_now', status: 'hypothesis', source: 'Synthetic fixture',
      settings: {frequency_mhz: 2412, tx_dbm: 0, sensitivity_dbm: -100, extra_loss_db: 10, antenna_gain_db: 0}}],
    network: {margin_db: 10, nodes: [{id: 1, role: 'sensor', profiles: ['radio-a'], demand: {bytes_per_sample: 32, interval_s: 300}},
      {id: 2, role: 'collector', profiles: ['radio-a']}, {id: 3, role: 'relay', profiles: ['radio-a']}]}};
  let selected = 3;
  const state = createState({getConfig: () => config, setConfig: value => {config = value;},
    getSelectedId: () => selected, setSelectedId: value => {selected = value;}});
  state.setInstalled(3, false); state.setOptionalCandidate(3, true);
  return {field: environment.encodeField(state.exportField()), installed_ids: [1, 2], optional_candidate_ids: [3], selected_id: 3,
    evaluation: {run_id: '20260101T000000Z-aabbccdd', plan_sha256: 'a'.repeat(64), input_key: 'opaque-client-input-key'},
    operation: {selections: {'1': 0}, capacity_model: {schema: 'afp-network-capacity-model-v1', packing: 'separate_samples',
      planning_limit_pct: 50, profiles: {'radio-a': {radio_group: 'wifi', channel_group: 'test-channel', status: 'hypothesis',
        source: 'Synthetic capacity fixture', payload_limit_bytes: 200, data_overhead_bytes: 48, bit_rate_bps: 1000000,
        data_fixed_ms: 0.5, ack_wire_bytes: 14, ack_fixed_ms: 0.2, tx_start_interval_ms: 0}}},
      capacity_draft: '{ unfinished draft', temporal_settings: {schema: 'afp-network-temporal-settings-v1', duration_s: 600,
        phase_policy: 'synchronous', aggregation_window_s: 0, send_spread_s: 10, phase_offsets_s: {}}},
    design: {reference: {run_id: '20260101T000000Z-11223344', plan_sha256: 'b'.repeat(64), stage_id: 'c'.repeat(64)},
      draft: {sig: 'saved-comparison-input-key', step: 6, confirmed: true, optional: [3], maxSites: 1,
        layouts: ['I000', 'I001'], routes: ['I000-R0', 'I001-R1'], routeBudget: 12, modelText: '',
        settings: {schema: 'afp-network-optimization-settings-v1', duration_s: 600, aggregation_windows_s: [0, 10, 60],
          send_spreads_s: [0, 10], max_delay_s: null, max_backlog_bytes: null, max_reserved_pct: null, max_evaluations: 720},
        chosen: 'I001-C0002', detached: false, stale: false},
      checkpoints: [{run_id: '20260101T000000Z-11223344', stage_id: 'c'.repeat(64), label: 'Synthetic checkpoint'}]}};
}

test('workspace roundtrip preserves current equipment, unused candidates, drafts and opaque evidence references', () => {
  const input = workspace(), original = clone(input), encoded = encode(input), decoded = decode(encoded);
  assert.equal(encoded.schema, SCHEMA); assert.equal(isWorkspace(encoded), true);
  assert.deepEqual(decoded.field, input.field);
  assert.deepEqual(decoded.editing.installedIds, [1, 2]);
  assert.deepEqual(decoded.editing.optionalCandidateIds, [3]);
  assert.deepEqual(decoded.editing.config.network.nodes.map(node => node.id), [1, 2, 3]);
  assert.deepEqual(decoded.operation, input.operation);
  assert.deepEqual(decoded.design, input.design);
  assert.equal(decoded.evaluation.plan_sha256, 'a'.repeat(64));
  assert.deepEqual(encode(decoded), encoded);
  assert.deepEqual(input, original);
});

test('incomplete editing drafts can be saved before a connectivity run exists', () => {
  const input = workspace();
  input.evaluation = null; input.operation.selections = null; input.operation.capacity_model = null;
  input.field.data.network.nodes[0].profiles = []; delete input.field.data.network.nodes[0].demand;
  input.design.reference = null; Object.assign(input.design.draft, {step: 2, layouts: [], routes: [], chosen: ''});
  const result = decode(encode(input));
  assert.deepEqual(result.field.data.network.nodes[0].profiles, []);
  assert.equal(Object.hasOwn(result.field.data.network.nodes[0], 'demand'), false);
  assert.equal(result.evaluation, null); assert.equal(result.design.reference, null);
  assert.equal(result.design.draft.step, 2);
});

test('legacy Fields and unsupported workspace versions are not silently interpreted as workspaces', () => {
  const input = workspace(), encoded = encode(input);
  assert.equal(isWorkspace(input.field), false);
  assert.throws(() => decode(input.field), /バージョン/);
  assert.throws(() => decode({...encoded, schema: 'afp-planner-workspace-v99'}), /バージョン/);
  assert.throws(() => encode({...input, schema: 'afp-planner-workspace-v99'}), /バージョン/);
  assert.equal(isWorkspace({schema: 'afp-network-design-workflow-v1'}), false);
});

test('conflicting membership and missing selections are rejected without modifying the source', () => {
  const original = encode(workspace());
  for (const mutate of [
    value => {value.installed_ids.push(3);},
    value => {value.installed_ids.push(1);},
    value => {value.optional_candidate_ids = [];},
    value => {value.selected_id = 99;},
    value => {value.field.data.nodes[0].lat = 999;},
    value => {value.field.data.planner.equipment.inactive_nodes.push(value.field.data.network.nodes[0]);}
  ]) {
    const invalid = clone(original); mutate(invalid); const snapshot = clone(invalid);
    assert.throws(() => decode(invalid)); assert.deepEqual(invalid, snapshot);
  }
  assert.deepEqual(decode(original).installed_ids, [1, 2]);
});

test('report bytes, foreign reference fields and malformed saved IDs cannot become trusted results', () => {
  const original = encode(workspace());
  for (const mutate of [
    value => {value.report = {schema: 'afp-network-plan-v1'};},
    value => {value.evaluation.report = {};},
    value => {value.evaluation.run_id = '../../private';},
    value => {value.evaluation.plan_sha256 = 'https://example.invalid/result';},
    value => {value.evaluation.stage_id = 'd'.repeat(64);},
    value => {value.design.reference.stage_id = '../stage';},
    value => {value.design.stages = [{artifact: {}}];}
  ]) {const invalid = clone(original); mutate(invalid); assert.throws(() => decode(invalid));}
});

test('route selections remain tied to a saved plan and its exact source set', () => {
  for (const mutate of [
    value => {value.evaluation = null;},
    value => {value.operation.selections = {'3': 0};},
    value => {value.operation.selections = {};},
    value => {value.operation.selections = {'1': -1};},
    value => {value.operation.selections = {'1': 0.5};}
  ]) {const invalid = workspace(); mutate(invalid); assert.throws(() => encode(invalid));}
  const value = workspace(); value.operation.selections['1'] = null;
  assert.deepEqual(decode(encode(value)).operation.selections, {'1': null});
});

test('capacity and temporal settings are checked while unapplied model text is preserved', () => {
  for (const mutate of [
    value => {value.field.data.network_profiles = {};},
    value => {value.field.data.network_profiles = [null];},
    value => {value.operation.capacity_model.profiles.unknown = value.operation.capacity_model.profiles['radio-a'];},
    value => {value.operation.capacity_model.profiles['radio-a'].bit_rate_bps = 0;},
    value => {value.operation.temporal_settings.duration_s = 0;},
    value => {value.operation.temporal_settings.phase_offsets_s = {'1': 1};},
    value => {value.operation.temporal_settings.phase_policy = 'explicit'; value.operation.temporal_settings.phase_offsets_s = {'1': 300};},
    value => {value.operation.temporal_settings.duration_s = Infinity;}
  ]) {const invalid = workspace(); mutate(invalid); assert.throws(() => encode(invalid));}
  const input = workspace(); input.operation.temporal_settings.phase_policy = 'explicit'; input.operation.temporal_settings.phase_offsets_s = {'1': 5};
  const result = decode(encode(input));
  assert.equal(result.operation.capacity_draft, '{ unfinished draft');
  assert.deepEqual(result.operation.temporal_settings.phase_offsets_s, {'1': 5});
});

test('stale comparison references retain deliberate selections without overwriting the current Field', () => {
  const input = workspace(); input.design.draft.stale = true;
  // A saved comparison may refer to a former site; only an explicit server
  // resume can reopen that comparison's Field. The current Field stays intact.
  input.design.draft.optional = [7];
  const result = decode(encode(input));
  assert.deepEqual(result.design.draft.optional, [7]);
  assert.deepEqual(result.editing.config.nodes.map(node => node.id), [1, 2, 3]);
  assert.deepEqual(result.design.draft.routes, ['I000-R0', 'I001-R1']);
  assert.deepEqual(result.design.checkpoints, input.design.checkpoints);
});

test('invalid comparison state and duplicate checkpoints reject the complete workspace', () => {
  for (const mutate of [
    value => {value.design.draft.step = 7;},
    value => {value.design.draft.maxSites = 2;},
    value => {value.design.draft.optional = [3, 3];},
    value => {value.design.draft.layouts = ['I000', 'I000'];},
    value => {value.design.draft.settings.max_evaluations = 1;},
    value => {value.design.checkpoints.push(clone(value.design.checkpoints[0]));}
  ]) {const invalid = workspace(); mutate(invalid); assert.throws(() => encode(invalid));}
});

test('decoded and encoded workspaces do not retain mutable aliases into their input', () => {
  const input = workspace(), encoded = encode(input), decoded = decode(encoded);
  decoded.field.data.nodes[0].label = 'Edited decoded label';
  decoded.editing.config.network.nodes[0].demand.bytes_per_sample = 99;
  decoded.design.draft.routes.length = 0;
  decoded.operation.capacity_model.profiles['radio-a'].bit_rate_bps = 123;
  assert.equal(encoded.field.data.nodes[0].label, 'Synthetic 1');
  assert.equal(encoded.field.data.network.nodes[0].demand.bytes_per_sample, 32);
  assert.equal(encoded.design.draft.routes.length, 2);
  assert.equal(input.operation.capacity_model.profiles['radio-a'].bit_rate_bps, 1000000);
});

test('a single unconfigured site can save an observation reference without a network evaluation', () => {
  const input = workspace();
  input.field.data.nodes = [input.field.data.nodes[0]];
  delete input.field.data.network; delete input.field.data.network_profiles; delete input.field.data.planner;
  input.installed_ids = []; input.optional_candidate_ids = []; input.selected_id = 1;
  input.evaluation = null; input.design = null;
  input.operation = {selections: null, capacity_model: null, capacity_draft: null, temporal_settings: null};
  input.observation_overlay = {run_id: '20261208T120000Z-aabbccdd', report_sha256: 'd'.repeat(64),
    show: true, track: true, mode: 'esp_now_lr', selectedRowId: 'esp_now_lr:12', expanded: false};
  const encoded = encode(input), restored = decode(encoded);
  assert.deepEqual(restored.observation_overlay, input.observation_overlay);
  assert.deepEqual(restored.field.data.nodes, input.field.data.nodes);
  assert.equal(restored.evaluation, null);
  assert.equal(restored.field.data.network, undefined);
  assert.deepEqual(encode(restored), encoded);
});

test('observation workspace references reject embedded data and malformed identities', () => {
  const original = workspace();
  original.observation_overlay = {run_id: '20261208T120000Z-aabbccdd', report_sha256: 'd'.repeat(64),
    show: true, track: true, mode: 'lora', selectedRowId: null, expanded: true};
  for (const mutate of [
    value => {value.run_id = '../observations';},
    value => {value.report_sha256 = 'unknown';},
    value => {value.report = {rows: []};},
    value => {value.mode = 'wifi';},
    value => {value.show = 1;},
    value => {value.selectedRowId = 'lora:<script>';}
  ]) {const invalid = clone(original); mutate(invalid.observation_overlay); assert.throws(() => encode(invalid));}
  const restored = decode(encode(original)); restored.observation_overlay.show = false;
  assert.equal(original.observation_overlay.show, true);
  assert.equal(decode(encode({...original, observation_overlay: null})).observation_overlay, null);
});

test('environment and separate prediction references survive workspace serialization', () => {
  const input=workspace();environment.ensure(input.field.data);
  input.field.data.environment.sites['1']={clutter:environment.defaultClutter('URBAN')};
  input.observation_overlay={run_id:'20260101T000000Z-11223344',report_sha256:'d'.repeat(64),show:true,track:true,mode:'lora',selectedRowId:'lora:1',expanded:false};
  input.observation_predictions={run_id:'20260101T000000Z-55667788',report_sha256:'e'.repeat(64)};
  const saved=decode(encode(input));
  assert.deepEqual(saved.editing.config.environment,input.field.data.environment);
  assert.deepEqual(saved.observation_predictions,input.observation_predictions);
  assert.notEqual(saved.observation_predictions.report_sha256,saved.observation_overlay.report_sha256);
  assert.throws(()=>encode({...input,observation_overlay:null}),/地点予測/);
  assert.throws(()=>encode({...input,observation_predictions:{...input.observation_predictions,report:{}}}),/作業JSON/);
});

test('workspace v1 imports lightly but all new saves identify Field and workspace v2', () => {
  const old=workspace();old.schema='afp-planner-workspace-v1';old.field=old.field.data;
  const read=decode(old);assert.equal(read.editing.config.nodes.length,3);
  const saved=encode(read);assert.equal(saved.schema,'afp-planner-workspace-v2');assert.equal(saved.field.schema_version,2);
  assert.throws(()=>decode({...old,schema:'afp-planner-workspace-v2'}),/Field v2/);
});
