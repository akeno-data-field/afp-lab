'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {create, decodeField, EQUIPMENT_SCHEMA} = require('../../afp_lab/web/planner_state.js');

const clone = value => JSON.parse(JSON.stringify(value));
const physical = id => ({id, label: 'Node ' + id, lat: 35 + id / 10000, lon: 138, antenna_m: 2});
function field() {
  return {name: 'Test field', geography: {origin_lat: 35, origin_lon: 138},
    nodes: [1, 2, 3, 4, 5].map(physical), messages: [{at: 0, src: 1, dst: 2, payload: 'sample'}],
    planner: {field_name: 'Test field', view: {lat: 35, lon: 138, zoom: 13, layer: 'std'}},
    custom: {preserve: ['unchanged']},
    network: {margin_db: 10, nodes: [
      {id: 1, role: 'sensor', profiles: ['radio-a'], demand: {bytes_per_sample: 32, interval_s: 300}},
      {id: 2, role: 'collector', profiles: ['radio-a']},
      {id: 3, role: 'relay', profiles: ['radio-a', 'radio-b']},
      {id: 4, role: 'observation', profiles: ['radio-b'], demand: {bytes_per_sample: 48, interval_s: 120}}
    ]}};
}
function fixture(config = field()) {
  let cfg = clone(config), selected = 1, host = {base: 2, homeId: 1, coverageSourceId: 2};
  const notifications = [];
  const state = create({getConfig: () => cfg, setConfig: value => {cfg = value;},
    getSelectedId: () => selected, setSelectedId: value => {selected = value;},
    getHostState: () => host, setHostState: value => {host = value;},
    onChange: event => notifications.push(event)});
  return {state, notifications, get config() {return cfg;}, set config(value) {cfg = value;},
    get selected() {return selected;}, set selected(value) {selected = value;},
    get host() {return host;}, set host(value) {host = value;}};
}
const networkIds = config => config.network.nodes.map(node => node.id);

test('legacy Fields keep roles, profiles, legacy radio flags and unknown properties unchanged', () => {
  const raw = field();
  raw.nodes[4].relay = true;
  raw.nodes[4].channel = 3;
  const before = clone(raw), decoded = decodeField(raw), f = fixture(raw);
  f.state.resetFromConfig();
  assert.deepEqual(decoded.config, before);
  assert.deepEqual(decoded.installedIds, [1, 2, 3, 4]);
  assert.deepEqual(decoded.optionalCandidateIds, []);
  assert.deepEqual(f.config, before);
  assert.deepEqual([...f.state.installedIds], [1, 2, 3, 4]);
  assert.deepEqual([...f.state.optionalCandidateIds], []);
  assert.equal(f.config.network.nodes.some(node => node.id === 5), false);
  assert.equal(f.state.canUndo(), false);
  assert.deepEqual(raw, before);
});

test('selection and identical edits do not invalidate data or create undo entries', () => {
  const f = fixture(), original = clone(f.config), host = clone(f.host);
  assert.equal(f.state.selectNode(3), true);
  assert.equal(f.state.selectNode(999), false);
  f.state.updateNode(3, {label: 'Node 3'}, {profiles: ['radio-a', 'radio-b']});
  f.state.transact('selection', draft => {draft.selectedId = 4;});
  assert.equal(f.selected, 4);
  assert.deepEqual(f.config, original);
  assert.deepEqual(f.host, host);
  assert.deepEqual(f.notifications, []);
  assert.equal(f.state.canUndo(), false);
});

test('adding a marker invents no role, demand, or radio profiles', () => {
  const f = fixture();
  assert.equal(f.state.addNode(physical(6)), 6);
  assert.equal(f.selected, 6);
  assert.equal(f.config.network.nodes.some(node => node.id === 6), false);
  assert.equal(f.state.isInstalled(6), false);
  f.state.setNetworkNode(6, {role: 'sensor', profiles: []});
  assert.deepEqual(f.config.network.nodes.find(node => node.id === 6), {id: 6, role: 'sensor', profiles: []});
  assert.equal(f.state.isInstalled(6), true);
});

test('a newly added relay candidate is configured, selected and initially inactive', () => {
  const f = fixture();
  f.state.addNode(physical(6), {role: 'relay', profiles: []}, {candidate: true});
  assert.equal(f.selected, 6);
  assert.equal(f.state.isInstalled(6), false);
  assert.equal(f.state.isOptionalCandidate(6), true);
  assert.deepEqual(f.config.network.nodes.find(node => node.id === 6), {id: 6, role: 'relay', profiles: []});
  f.state.undo();
  assert.equal(f.config.nodes.some(node => node.id === 6), false);
  assert.equal(f.config.network.nodes.some(node => node.id === 6), false);
  assert.equal(f.selected, 1);
});

test('comparison selection and the currently installed layout are independent', () => {
  const f = fixture(), original = clone(f.config);
  f.state.setOptionalCandidate(3, true);
  assert.equal(f.state.isInstalled(3), true);
  f.state.setInstalled(3, false);
  assert.equal(f.state.isOptionalCandidate(3), true);
  assert.deepEqual(networkIds(f.state.currentNetworkConfig()), [1, 2, 4]);
  assert.deepEqual(networkIds(f.state.comparisonNetworkConfig()), [1, 2, 3, 4]);
  f.state.setOptionalCandidate(3, false);
  assert.equal(f.state.isInstalled(3), false);
  assert.deepEqual(networkIds(f.state.comparisonNetworkConfig()), [1, 2, 4]);
  assert.deepEqual(f.config, original);
  const projected = f.state.currentNetworkConfig();
  assert.equal(projected.nodes.some(node => node.id === 3), true);
  projected.nodes[0].label = 'Changed only in request';
  assert.equal(f.config.nodes[0].label, 'Node 1');
});

test('sensor, collector, demand-bearing and incomplete demand rows cannot be silently excluded', () => {
  const f = fixture();
  for (const id of [1, 2, 4]) {
    assert.throws(() => f.state.setInstalled(id, false), /required/);
    assert.throws(() => f.state.setOptionalCandidate(id, true), /without demand/);
  }
  assert.equal(f.state.canUndo(), false);
  assert.equal(f.notifications.length, 0);
  f.state.setNetworkNode(3, {role: 'relay', profiles: [], demand: null});
  assert.equal(f.state.optionalEligibility(3), false);
  assert.throws(() => f.state.setInstalled(3, false), /required/);
  assert.throws(() => f.state.addNode(physical(6), {role: 'mobile', profiles: []}, {candidate: true}), /candidates/);
  assert.equal(f.config.nodes.some(node => node.id === 6), false);
});

test('changing an inactive candidate into a data source makes it required in one undo step', () => {
  const f = fixture();
  f.state.setInstalled(3, false);
  f.state.setOptionalCandidate(3, true);
  const before = f.state.snapshot();
  f.state.updateNode(3, {antenna_m: 3}, {role: 'sensor', demand: {bytes_per_sample: 64, interval_s: 60}});
  assert.equal(f.state.isInstalled(3), true);
  assert.equal(f.state.isOptionalCandidate(3), false);
  f.state.undo();
  assert.deepEqual(f.state.snapshot(), before);
  f.state.updateNode(3, {}, {demand: undefined});
  assert.equal(f.state.isInstalled(3), false);
});

test('deleting and undoing restores geometry, role, profiles, demand and host references together', () => {
  const f = fixture();
  f.selected = 4;
  f.host = {base: 4, homeId: 4, coverageSourceId: 4};
  const before = f.state.snapshot();
  assert.equal(f.state.removeNode(4), true);
  assert.equal(f.config.nodes.some(node => node.id === 4), false);
  assert.equal(f.config.network.nodes.some(node => node.id === 4), false);
  assert.equal(f.selected, 1);
  assert.deepEqual(f.host, {base: 1, homeId: null, coverageSourceId: 1});
  assert.deepEqual(f.config.messages, before.config.messages);
  assert.equal(f.state.undo(), true);
  assert.deepEqual(f.state.snapshot(), before);
  assert.equal(f.state.undo(), false);
});

test('invalid transactions and throwing mutators leave live data, membership and history untouched', () => {
  const f = fixture(), before = f.state.snapshot();
  assert.throws(() => f.state.transact('duplicate', draft => {draft.config.nodes.push(physical(1));}), /duplicate/);
  assert.throws(() => f.state.transact('unknown membership', draft => {draft.installedIds.add(999);}), /Unknown installed/);
  assert.throws(() => f.state.transact('required', draft => {draft.installedIds.delete(1);}), /required/);
  assert.throws(() => f.state.transact('throw', draft => {
    draft.config.nodes[0].label = 'Partial';
    draft.hostState.base = 3;
    draft.installedIds.delete(3);
    throw Error('stop');
  }), /stop/);
  assert.deepEqual(f.state.snapshot(), before);
  assert.equal(f.state.canUndo(), false);
  assert.deepEqual(f.notifications, []);
});

test('deletion removes only custom requests referencing the node and undo restores all requests', () => {
  const raw = field();
  raw.messages = [
    {at: 0, src: 1, dst: 2, payload: 'unrelated'},
    {at: 1, src: 4, dst: 2, payload: 'source removed'},
    {at: 2, src: 1, dst: 4, payload: 'destination removed'},
    {at: 3, src: 1, dst: 2, link_dst: 4, payload: 'next hop removed'},
    {at: 4, src: 1, dst: 2, link_dst: 65535, payload: 'broadcast next hop'},
    {at: 5, src: 1, dst: 65535, payload: 'broadcast destination'}
  ];
  const f = fixture(raw);
  f.state.removeNode(4);
  assert.deepEqual(f.config.messages, [raw.messages[0], raw.messages[4], raw.messages[5]]);
  assert.equal(f.notifications.length, 1);
  f.state.undo();
  assert.deepEqual(f.config.messages, raw.messages);
  assert.equal(f.state.canUndo(), false);
});

test('legacy live mutations and nested state operations form a single captured edit', () => {
  const f = fixture(), before = f.state.snapshot();
  const result = f.state.capture('place relay', () => {
    f.config.nodes.push(physical(6));
    f.selected = 6;
    f.host.base = 6;
    f.state.setNetworkNode(6, {role: 'relay', profiles: ['radio-b']});
    f.state.setInstalled(6, false);
    f.state.setOptionalCandidate(6, true);
    return 'native return value';
  });
  assert.equal(result, 'native return value');
  assert.equal(f.state.isInstalled(6), false);
  assert.equal(f.state.isOptionalCandidate(6), true);
  assert.deepEqual(f.notifications, [{label: 'place relay', type: 'change'}]);
  f.state.undo();
  assert.deepEqual(f.state.snapshot(), before);
  assert.equal(f.state.canUndo(), false);
});

test('a failed captured edit rolls back live config, host state and nested operations', () => {
  const f = fixture(), before = f.state.snapshot();
  assert.throws(() => f.state.capture('legacy failure', () => {
    f.config.nodes[0].lat = 36;
    f.selected = 3;
    f.host.homeId = 3;
    f.state.setInstalled(3, false);
    throw Error('native failed');
  }), /native failed/);
  assert.deepEqual(f.state.snapshot(), before);
  assert.equal(f.state.canUndo(), false);
  assert.deepEqual(f.notifications, []);
});

test('captured legacy role handlers include new rows and reconcile required-role changes', () => {
  const f = fixture();
  f.state.capture('assign relay role', () => {f.config.network.nodes.push({id: 5, role: 'relay', profiles: []});});
  assert.equal(f.state.isInstalled(5), true);
  f.state.setInstalled(5, false);
  f.state.setOptionalCandidate(5, true);
  const before = f.state.snapshot();
  f.state.capture('assign sensor role', () => {
    const row = f.config.network.nodes.find(node => node.id === 5);
    row.role = 'sensor';
    row.demand = {bytes_per_sample: 32, interval_s: 300};
  });
  assert.equal(f.state.isInstalled(5), true);
  assert.equal(f.state.isOptionalCandidate(5), false);
  f.state.undo();
  assert.deepEqual(f.state.snapshot(), before);
  f.state.capture('clear role', () => {f.config.network.nodes = f.config.network.nodes.filter(node => node.id !== 5);});
  assert.equal(f.state.isInstalled(5), false);
  assert.equal(f.state.isOptionalCandidate(5), false);
  assert.equal(f.config.nodes.some(node => node.id === 5), true);
  f.state.undo();
  assert.deepEqual(f.state.snapshot(), before);
});

test('capturing a physical deletion removes orphan network data and is fully undoable', () => {
  const f = fixture(), before = f.state.snapshot();
  f.state.capture('native remove', () => {f.config.nodes = f.config.nodes.filter(node => node.id !== 1);});
  assert.equal(f.config.network.nodes.some(node => node.id === 1), false);
  assert.equal(f.state.isInstalled(1), false);
  f.state.undo();
  assert.deepEqual(f.state.snapshot(), before);
});

test('snapshot and collection getters cannot mutate the live planner', () => {
  const f = fixture(), snapshot = f.state.snapshot();
  snapshot.config.nodes[0].label = 'Leaked';
  snapshot.installedIds.clear();
  snapshot.hostState.base = 3;
  f.state.installedIds.clear();
  f.state.optionalCandidateIds.add(3);
  assert.equal(f.config.nodes[0].label, 'Node 1');
  assert.equal(f.state.isInstalled(1), true);
  assert.equal(f.state.isOptionalCandidate(3), false);
  assert.equal(f.host.base, 2);
});

test('exported Field remains active-only while inactive settings survive decode and reset', () => {
  const f = fixture();
  f.state.setInstalled(3, false);
  f.state.setOptionalCandidate(3, true);
  f.state.updateNode(3, {label: 'Saved candidate', antenna_m: 4}, {profiles: ['radio-b']});
  const before = f.state.snapshot(), saveInput = clone(f.config);
  saveInput.planner.field_name = 'Current toolbar title';
  const exported = f.state.exportField(saveInput);
  assert.deepEqual(networkIds(exported), [1, 2, 4]);
  assert.equal(exported.nodes.find(node => node.id === 3).label, 'Saved candidate');
  assert.deepEqual(exported.planner.equipment, {schema: EQUIPMENT_SCHEMA,
    inactive_nodes: [{id: 3, role: 'relay', profiles: ['radio-b']}], optional_ids: [3]});
  assert.deepEqual(f.state.snapshot(), before);
  assert.equal(saveInput.planner.equipment, undefined);
  const decoded = decodeField(exported);
  assert.deepEqual(decoded.config.network.nodes, f.config.network.nodes);
  assert.deepEqual(decoded.installedIds, [1, 2, 4]);
  assert.deepEqual(decoded.optionalCandidateIds, [3]);
  assert.equal(decoded.config.planner.equipment, undefined);
  assert.equal(decoded.config.planner.field_name, 'Current toolbar title');
  assert.equal(exported.planner.equipment.schema, EQUIPMENT_SCHEMA);
  f.state.resetFromConfig(decoded);
  assert.equal(f.state.isInstalled(3), false);
  assert.equal(f.state.isOptionalCandidate(3), true);
  assert.equal(f.state.canUndo(), false);
});

test('equipment import rejects unsupported, overlapping, missing, required and invalid candidate IDs', () => {
  const f = fixture();
  f.state.setInstalled(3, false);
  f.state.setOptionalCandidate(3, true);
  const valid = f.state.exportField();
  const malformed = [
    raw => {raw.planner.equipment.schema = 'future-v2';},
    raw => {delete raw.planner.equipment.inactive_nodes;},
    raw => {raw.planner.equipment.inactive_nodes.push(clone(raw.planner.equipment.inactive_nodes[0]));},
    raw => {raw.network.nodes.push(clone(raw.planner.equipment.inactive_nodes[0]));},
    raw => {raw.planner.equipment.inactive_nodes[0].id = 999;},
    raw => {raw.network.nodes = raw.network.nodes.filter(node => node.id !== 1); raw.planner.equipment.inactive_nodes.push(clone(f.config.network.nodes[0]));},
    raw => {raw.planner.equipment.optional_ids = [1];},
    raw => {raw.planner.equipment.optional_ids = [999];},
    raw => {raw.planner.equipment.optional_ids = [3, 3];}
  ];
  for (const change of malformed) {
    const raw = clone(valid);
    change(raw);
    const before = clone(raw);
    assert.throws(() => decodeField(raw));
    assert.deepEqual(raw, before);
  }
});

test('comparison candidate limits are enforced both during editing and import', () => {
  const raw = field();
  for (let id = 6; id <= 13; id++) {
    raw.nodes.push(physical(id));
    raw.network.nodes.push({id, role: 'relay', profiles: []});
  }
  const f = fixture(raw), ids = [3, 6, 7, 8, 9, 10, 11, 12, 13];
  for (const id of ids.slice(0, 8)) f.state.setOptionalCandidate(id, true);
  const before = f.state.snapshot();
  assert.throws(() => f.state.setOptionalCandidate(13, true), /at most 8/);
  assert.deepEqual(f.state.snapshot(), before);
  raw.planner.equipment = {schema: EQUIPMENT_SCHEMA, inactive_nodes: [], optional_ids: ids};
  assert.throws(() => decodeField(raw), /at most 8/);
});

test('a Field without network settings round-trips without invented network metadata', () => {
  const raw = field();
  delete raw.network;
  const f = fixture(raw), exported = f.state.exportField();
  assert.equal(exported.network, undefined);
  assert.deepEqual(exported.planner.equipment, {schema: EQUIPMENT_SCHEMA, inactive_nodes: [], optional_ids: []});
  assert.deepEqual(decodeField(exported).config, raw);
});

test('one adoption transaction restores opaque evaluation references before its undo notification', () => {
  let config = field(), selected = 1, host = {base: 2, homeId: 1, coverageSourceId: 2};
  const original = clone(config), prior = Object.freeze({run: 'prior', report: Object.freeze({large: ['opaque evidence']})});
  let memento = prior;
  const events = [], restores = [];
  const state = create({getConfig: () => config, setConfig: value => {config = value;},
    getSelectedId: () => selected, setSelectedId: value => {selected = value;},
    getHostState: () => host, setHostState: value => {host = value;}, getMemento: () => memento,
    restoreMemento: (value, event) => {memento = value; restores.push(event.type);},
    onChange: event => events.push({type: event.type, current: memento, config: clone(config)})});
  const adopted = Object.freeze({run: 'adopted', report: Object.freeze({large: ['other evidence']})});
  state.capture('案の採用', () => {
    state.transact('replace layout', draft => {
      draft.installedIds.delete(3); draft.optionalCandidateIds.add(3); draft.selectedId = 3;
      draft.config.nodes[0].antenna_m = 5; draft.hostState.homeId = null;
    });
    memento = adopted;
  }, {forceHistory: true});
  assert.equal(events.length, 1); assert.equal(memento, adopted);
  assert.equal(Object.hasOwn(state.snapshot(), 'memento'), false);
  state.undo();
  assert.deepEqual(config, original); assert.equal(selected, 1);
  assert.deepEqual(host, {base: 2, homeId: 1, coverageSourceId: 2});
  assert.equal(memento, prior); assert.equal(events[1].current, prior);
  assert.deepEqual(restores, ['undo']); assert.equal(state.canUndo(), false);
});

test('an adoption that changes only route evidence can explicitly create one undo entry', () => {
  let config = field(), selected = 1, memento = Object.freeze({assignment: 'old'});
  const old = memento, events = [];
  const state = create({getConfig: () => config, setConfig: value => {config = value;},
    getSelectedId: () => selected, setSelectedId: value => {selected = value;},
    getMemento: () => memento, restoreMemento: value => {memento = value;}, onChange: event => events.push(event)});
  state.transact('route adoption', () => {memento = Object.freeze({assignment: 'new'});}, {forceHistory: true});
  assert.equal(state.canUndo(), true); assert.equal(memento.assignment, 'new');
  state.undo(); assert.equal(memento, old); assert.equal(state.canUndo(), false);
  state.transact('ordinary selection', draft => {draft.selectedId = 2;});
  assert.equal(state.canUndo(), false); assert.equal(events.length, 2);
});

test('throwing mutators and captured adoption errors roll back external evidence and leave no history', () => {
  let config = field(), selected = 1, memento = Object.freeze({run: 'before'});
  const original = clone(config), old = memento, restores = [];
  const state = create({getConfig: () => config, setConfig: value => {config = value;},
    getSelectedId: () => selected, setSelectedId: value => {selected = value;},
    getMemento: () => memento, restoreMemento: (value, event) => {memento = value; restores.push(event.type);}});
  assert.throws(() => state.transact('failed direct', draft => {
    draft.config.nodes[0].antenna_m = 9; memento = Object.freeze({run: 'failed'}); throw Error('adoption failed');
  }, {forceHistory: true}), /adoption failed/);
  assert.deepEqual(config, original); assert.equal(memento, old); assert.equal(state.canUndo(), false);
  assert.throws(() => state.capture('failed capture', () => {
    state.updateNode(1, {antenna_m: 12}); memento = Object.freeze({run: 'also failed'}); throw Error('capture failed');
  }, {forceHistory: true}), /capture failed/);
  assert.deepEqual(config, original); assert.equal(memento, old); assert.equal(state.canUndo(), false);
  assert.deepEqual(restores, ['rollback', 'rollback']);
});

test('a failed memento restore rolls undo back without consuming its history entry', () => {
  let config = field(), selected = 1, memento = Object.freeze({run: 'before'}), fail = true;
  const before = memento;
  const state = create({getConfig: () => config, setConfig: value => {config = value;},
    getSelectedId: () => selected, setSelectedId: value => {selected = value;}, getMemento: () => memento,
    restoreMemento: (value, event) => {memento = value; if (fail && event.type === 'undo') throw Error('restore failed');}});
  state.capture('adopt', () => {state.updateNode(1, {antenna_m: 8}); memento = Object.freeze({run: 'after'});}, {forceHistory: true});
  const after = memento;
  assert.throws(() => state.undo(), /restore failed/);
  assert.equal(config.nodes[0].antenna_m, 8); assert.equal(memento, after); assert.equal(state.canUndo(), true);
  fail = false; state.undo(); assert.equal(config.nodes[0].antenna_m, 2); assert.equal(memento, before);
});

test('first placement sets origin once, and undo restores it', () => {
  const raw=field();raw.nodes=[];delete raw.network;raw.messages=[];
  const f=fixture(raw);const p={...physical(1),lat:34.8,lon:134.5};
  f.state.addNode(p,null,{autoOrigin:true});
  assert.deepEqual(f.config.geography,{origin_lat:34.8,origin_lon:134.5});
  f.state.addNode(physical(2),null,{autoOrigin:true});
  assert.deepEqual(f.config.geography,{origin_lat:34.8,origin_lon:134.5});
  f.state.undo();f.state.undo();assert.deepEqual(f.config.geography,raw.geography);
});
