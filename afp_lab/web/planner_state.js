/* Shared, DOM-free editing state for the map planner. Evaluation stays in Python.
 *
 * create({getConfig, setConfig, getSelectedId, setSelectedId,
 *         getHostState?, setHostState?, getMemento?, restoreMemento?, onChange?, historyLimit?})
 * keeps the host's cfg and selected ID authoritative. snapshot() returns copies
 * of {config, selectedId, installedIds:Set, optionalCandidateIds:Set, hostState}.
 * transact(label, fn) edits that draft; capture(label, fn) captures synchronous
 * legacy live mutations, including nested state calls, as one undo operation.
 * Both return fn's value. Selection alone emits no mutation notification.
 * A third argument {forceHistory:true} records an explicit adoption even when
 * only its evaluation/route conditions changed. Optional mementos are opaque,
 * immutable references kept in history, never copied into frame snapshots.
 * restoreMemento(value,{type,label}) runs after config/host rollback or undo,
 * before the onChange notification. It must restore synchronously.
 *
 * addNode(node, networkNode?, {candidate?, installed?, optionalCandidate?})
 * returns the new ID. updateNode(id, physicalChanges?, networkChanges?) merges
 * fields; undefined network changes keep metadata, null removes it, and an
 * undefined property in networkChanges removes that property (e.g. demand).
 * setNetworkNode(id, value|null) replaces the complete network row.
 *
 * exportField(fullInputConfig?) projects active network rows and stores unused
 * rows in versioned planner.equipment metadata, without changing the live cfg.
 * decodeField(raw) returns {config, installedIds:Array, optionalCandidateIds:Array}
 * for resetFromConfig(decoded). A legacy Field infers no optional candidates.
 */
(function (root, factory) {
  'use strict';
  const api = factory(typeof module === 'object' && module.exports ? require('./environment.js') : root.AFPEnvironment);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AFPPlannerState = api;
})(typeof globalThis === 'object' ? globalThis : this, function (environment) {
  'use strict';

  const EQUIPMENT_SCHEMA = 'afp-planner-equipment-v1';
  const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
  const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const optional = node => !!node && ['observation', 'relay'].includes(node.role) && !own(node, 'demand');
  const rows = config => config.network ? config.network.nodes : [];
  const byId = (config, id) => rows(config).find(node => node.id === id);
  const validId = id => Number.isInteger(id) && id >= 1 && id <= 65534;

  // These are JSON fields, not DOM objects. Reject values JSON would silently alter.
  function copy(value) {
    if (value === null || typeof value === 'string' || typeof value === 'boolean' || value === undefined) return value;
    if (typeof value === 'number' && Number.isFinite(value)) return value;
    if (Array.isArray(value)) return value.map(copy);
    if (object(value)) return Object.fromEntries(Object.entries(value).filter(([, item]) => item !== undefined).map(([key, item]) => [key, copy(item)]));
    throw Error('Planner data must contain finite JSON values');
  }
  function equal(a, b) {
    if (a === b) return true;
    if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || Array.isArray(a) !== Array.isArray(b)) return false;
    const keys = Object.keys(a);
    return keys.length === Object.keys(b).length && keys.every(key => own(b, key) && equal(a[key], b[key]));
  }
  const sameSet = (a, b) => a.size === b.size && [...a].every(id => b.has(id));
  function idSet(value, label) {
    if (!(value instanceof Set) && !Array.isArray(value)) throw Error(label + ' must be an array or Set');
    const result = new Set(value);
    const count = value instanceof Set ? value.size : value.length;
    if (result.size !== count || [...result].some(id => !validId(id))) throw Error('Invalid or duplicate ' + label);
    return result;
  }
  function validateConfig(config) {
    if (!object(config) || !Array.isArray(config.nodes) || config.nodes.length > 20) throw Error('Expected a Field with up to 20 nodes');
    const ids = new Set();
    for (const node of config.nodes) {
      if (!object(node) || !validId(node.id) || ids.has(node.id)) throw Error('Invalid or duplicate node ID');
      ids.add(node.id);
    }
    if (config.network === undefined) return;
    if (!object(config.network) || !Array.isArray(config.network.nodes)) throw Error('network.nodes must be an array');
    const networkIds = new Set();
    for (const node of rows(config)) {
      if (!object(node) || !ids.has(node.id) || networkIds.has(node.id)) throw Error('Unknown or duplicate network node ID');
      networkIds.add(node.id);
    }
  }
  function validateMembership(config, installedIds, optionalCandidateIds) {
    const networkIds = new Set(rows(config).map(node => node.id));
    for (const id of installedIds) if (!networkIds.has(id)) throw Error('Unknown installed node ID');
    if (optionalCandidateIds.size > 8) throw Error('Select at most 8 optional candidates');
    for (const id of optionalCandidateIds) if (!networkIds.has(id) || !optional(byId(config, id))) throw Error('Only observation/relay nodes without demand can be optional candidates');
    for (const node of rows(config)) if (!optional(node) && !installedIds.has(node.id)) throw Error('Cannot exclude a required or unconfigured network node');
  }

  /** Expand only this versioned UI metadata. Legacy Fields are left unchanged. */
  function decodeField(raw) {
    const config = copy(raw?.format || raw?.schema_version ? environment.unwrapField(raw) : raw);
    if (config?.schema) throw Error('Unsupported Field schema');
    environment.validateVersions(config);
    validateConfig(config);
    const installedIds = rows(config).map(node => node.id);
    if (!config.planner || !own(config.planner, 'equipment')) return {config, installedIds, optionalCandidateIds: []};
    const data = config.planner.equipment;
    if (!object(data) || data.schema !== EQUIPMENT_SCHEMA || Object.keys(data).some(key => !['schema', 'inactive_nodes', 'optional_ids'].includes(key))) throw Error('Unsupported planner.equipment schema');
    if (!Array.isArray(data.inactive_nodes) || !Array.isArray(data.optional_ids)) throw Error('Invalid planner.equipment lists');
    const physicalIds = new Set(config.nodes.map(node => node.id)), seen = new Set(installedIds);
    if (data.inactive_nodes.length && !config.network) throw Error('Inactive equipment requires network settings');
    for (const node of data.inactive_nodes) {
      if (!object(node) || !physicalIds.has(node.id) || seen.has(node.id)) throw Error('Unknown, duplicate, or overlapping inactive node ID');
      if (!optional(node)) throw Error('A required or unconfigured node cannot be inactive');
      seen.add(node.id);
      config.network.nodes.push(copy(node));
    }
    if (config.network) config.network.nodes.sort((a, b) => a.id - b.id);
    const optionalCandidateIds = idSet(data.optional_ids, 'optional candidate IDs');
    validateMembership(config, new Set(installedIds), optionalCandidateIds);
    delete config.planner.equipment;
    return {config, installedIds, optionalCandidateIds: [...optionalCandidateIds]};
  }

  function create(options) {
    for (const key of ['getConfig', 'setConfig', 'getSelectedId', 'setSelectedId']) if (typeof options?.[key] !== 'function') throw Error(key + ' callback is required');
    const getHostState = options.getHostState || (() => ({}));
    const setHostState = options.setHostState || (() => {});
    const getMemento = options.getMemento || (() => undefined);
    const restoreMemento = options.restoreMemento || (() => {});
    for (const callback of [getMemento, restoreMemento]) if (typeof callback !== 'function') throw Error('Memento callbacks must be functions');
    const notify = options.onChange || (() => {});
    const historyLimit = options.historyLimit ?? 40;
    if (!Number.isInteger(historyLimit) || historyLimit < 1) throw Error('historyLimit must be a positive integer');
    let installedIds = new Set(), optionalCandidateIds = new Set();
    const history = [], captures = [];

    function snapshot() {
      return {config: copy(options.getConfig()), selectedId: options.getSelectedId() ?? null,
        installedIds: new Set(installedIds), optionalCandidateIds: new Set(optionalCandidateIds), hostState: copy(getHostState())};
    }
    function copyContext(context) {
      return {config: copy(context.config), selectedId: context.selectedId,
        installedIds: new Set(context.installedIds), optionalCandidateIds: new Set(context.optionalCandidateIds), hostState: copy(context.hostState)};
    }
    function reconcile(context, before) {
      const config = context.config;
      // A legacy physical deletion also removes its network metadata in the same edit.
      if (before?.config && object(config) && Array.isArray(config.nodes)) {
        const physicalIds = new Set(config.nodes.map(node => node.id));
        const deleted = new Set(before.config.nodes.filter(node => !physicalIds.has(node.id)).map(node => node.id));
        if (Array.isArray(config.network?.nodes)) config.network.nodes = config.network.nodes.filter(node => !deleted.has(node.id));
        if (config.environment?.sites) for (const id of deleted) delete config.environment.sites[String(id)];
        if (deleted.size && Array.isArray(config.messages)) config.messages = config.messages.filter(message =>
          !message || !['src', 'dst', 'link_dst'].some(key => deleted.has(message[key])));
      }
      validateConfig(config);
      context.installedIds = idSet(context.installedIds, 'installed IDs');
      context.optionalCandidateIds = idSet(context.optionalCandidateIds, 'optional candidate IDs');
      const networkIds = new Set(rows(config).map(node => node.id));
      for (const key of ['installedIds', 'optionalCandidateIds']) {
        for (const id of context[key]) if (!networkIds.has(id) && before && byId(before.config, id)) context[key].delete(id);
      }
      for (const node of rows(config)) {
        const prior = before && byId(before.config, node.id);
        if (!optional(node) && prior && optional(prior)) {
          context.installedIds.add(node.id);
          context.optionalCandidateIds.delete(node.id);
        } else if (!optional(node) && !prior) context.installedIds.add(node.id);
      }
      validateMembership(config, context.installedIds, context.optionalCandidateIds);
      const physicalIds = new Set(config.nodes.map(node => node.id));
      if (context.selectedId !== null && !physicalIds.has(context.selectedId)) context.selectedId = config.nodes[0]?.id ?? null;
      if (object(context.hostState)) {
        for (const key of ['homeId', 'base', 'coverageSourceId']) {
          if (own(context.hostState, key) && context.hostState[key] !== null && !physicalIds.has(context.hostState[key])) context.hostState[key] = key === 'homeId' ? null : config.nodes[0]?.id ?? null;
        }
      }
      return context;
    }
    function contentChanged(before, after) {
      return !equal(before.config, after.config) || !sameSet(before.installedIds, after.installedIds)
        || !sameSet(before.optionalCandidateIds, after.optionalCandidateIds) || !equal(before.hostState, after.hostState);
    }
    function apply(context) {
      if (!equal(options.getConfig(), context.config)) options.setConfig(copy(context.config));
      installedIds = new Set(context.installedIds);
      optionalCandidateIds = new Set(context.optionalCandidateIds);
      options.setSelectedId(context.selectedId);
      if (!equal(getHostState(), context.hostState)) setHostState(copy(context.hostState));
    }
    function record(label, before, after, memento, forceHistory = false) {
      if ((!forceHistory && !contentChanged(before, after)) || captures.length) return;
      history.push({label, context: copyContext(before), memento});
      if (history.length > historyLimit) history.shift();
      notify({label, type: 'change'});
    }
    function rejectAsync(value) {
      if (value && typeof value.then === 'function') throw Error('Planner edits must be synchronous');
    }
    function restoreExtra(value, type, label) { rejectAsync(restoreMemento(value, {type, label})); }
    function transact(label, mutator, settings = {}) {
      const before = snapshot(), draft = copyContext(before), memento = getMemento();
      let result;
      try {
        result = mutator(draft);
        rejectAsync(result);
        reconcile(draft, before);
        // A nested state edit can explicitly leave a newly added candidate inactive.
        for (const frame of captures) for (const node of rows(draft.config)) {
          if (!byId(before.config, node.id) || before.installedIds.has(node.id) !== draft.installedIds.has(node.id)) frame.explicitInstalled.add(node.id);
        }
        apply(draft);
      } catch (error) { apply(before); restoreExtra(memento, 'rollback', label); throw error; }
      record(label, before, draft, memento, settings.forceHistory === true);
      return result;
    }
    /** Capture synchronous native handlers that still mutate the live Field. */
    function capture(label, callback, settings = {}) {
      const before = snapshot(), memento = getMemento(), frame = {explicitInstalled: new Set()};
      captures.push(frame);
      let result, after;
      try {
        result = callback();
        rejectAsync(result);
        after = snapshot();
        // Legacy metadata additions retain their existing default of being included.
        for (const node of rows(after.config)) if (!byId(before.config, node.id) && !frame.explicitInstalled.has(node.id)) after.installedIds.add(node.id);
        reconcile(after, before);
        apply(after);
      } catch (error) {
        apply(before);
        restoreExtra(memento, 'rollback', label);
        throw error;
      } finally { captures.pop(); }
      record(label, before, after, memento, settings.forceHistory === true);
      return result;
    }
    function resetFromConfig(settings = {}) {
      const config = own(settings, 'config') ? copy(settings.config) : copy(options.getConfig());
      validateConfig(config);
      const context = {config, selectedId: own(settings, 'selectedId') ? settings.selectedId : options.getSelectedId() ?? null,
        installedIds: idSet(settings.installedIds ?? rows(config).map(node => node.id), 'installed IDs'),
        optionalCandidateIds: idSet(settings.optionalCandidateIds ?? [], 'optional candidate IDs'),
        hostState: copy(settings.hostState ?? getHostState())};
      // Reset is strict: imported metadata must not silently drop required equipment.
      validateMembership(config, context.installedIds, context.optionalCandidateIds);
      reconcile(context);
      apply(context);
      history.length = 0;
      notify({label: 'load', type: 'reset'});
    }
    function nodeIn(context, id) {
      const node = context.config.nodes.find(item => item.id === id);
      if (!node) throw Error('Unknown node ID');
      return node;
    }
    function ensureNetwork(config) {
      if (!config.network) config.network = {margin_db: 10, nodes: []};
      return config.network;
    }
    function replaceNetwork(context, id, value) {
      nodeIn(context, id);
      if (value === null) {
        if (context.config.network) context.config.network.nodes = rows(context.config).filter(node => node.id !== id);
        context.installedIds.delete(id);
        context.optionalCandidateIds.delete(id);
        return;
      }
      if (!object(value) || own(value, 'id') && value.id !== id) throw Error('Network node ID must match its physical node');
      const network = ensureNetwork(context.config), existed = !!byId(context.config, id);
      network.nodes = network.nodes.filter(node => node.id !== id);
      network.nodes.push({...copy(value), id});
      network.nodes.sort((a, b) => a.id - b.id);
      if (!existed) context.installedIds.add(id);
    }
    function setNetworkNode(id, value) {
      return transact('network', context => replaceNetwork(context, id, value));
    }
    function updateNode(id, physicalChanges = {}, networkChanges) {
      return transact('edit', context => {
        const node = nodeIn(context, id);
        if (!object(physicalChanges) || own(physicalChanges, 'id') && physicalChanges.id !== id) throw Error('Node ID cannot be changed');
        Object.assign(node, copy(physicalChanges));
        if (networkChanges === null) replaceNetwork(context, id, null);
        else if (networkChanges !== undefined) {
          if (!object(networkChanges)) throw Error('Network changes must be an object');
          const next = {...copy(byId(context.config, id) || {id})};
          for (const [key, value] of Object.entries(networkChanges)) {
            if (value === undefined) delete next[key]; else next[key] = copy(value);
          }
          replaceNetwork(context, id, next);
        }
      });
    }
    function addNode(node, networkNode = null, settings = {}) {
      return transact('add', context => {
        if (!object(node) || !validId(node.id) || context.config.nodes.some(item => item.id === node.id)) throw Error('Invalid or duplicate node ID');
        if(settings.autoOrigin && !context.config.nodes.length){
          context.config.geography.origin_lat=node.lat;context.config.geography.origin_lon=node.lon;
        }
        context.config.nodes.push(copy(node));
        context.selectedId = node.id;
        if (networkNode !== null) replaceNetwork(context, node.id, networkNode);
        const included = settings.installed ?? !settings.candidate;
        const candidate = settings.optionalCandidate ?? !!settings.candidate;
        if ((!included || candidate) && !optional(byId(context.config, node.id))) throw Error('Only demand-free observation/relay nodes can be candidates');
        if (!included) context.installedIds.delete(node.id);
        if (candidate) context.optionalCandidateIds.add(node.id);
        return node.id;
      });
    }
    function removeNode(id) {
      if (!options.getConfig().nodes.some(node => node.id === id)) return false;
      return transact('remove', context => {
        context.config.nodes = context.config.nodes.filter(node => node.id !== id);
        if (context.config.network) context.config.network.nodes = rows(context.config).filter(node => node.id !== id);
        context.installedIds.delete(id);
        context.optionalCandidateIds.delete(id);
        return true;
      });
    }
    function setInstalled(id, included) {
      return transact('installed', context => {
        const node = byId(context.config, id);
        if (!node) throw Error('Configure a network role before including this node');
        if (!included && !optional(node)) throw Error('Cannot exclude a required or unconfigured network node');
        if (included) context.installedIds.add(id); else context.installedIds.delete(id);
      });
    }
    function setOptionalCandidate(id, included) {
      return transact('candidate', context => {
        if (!optional(byId(context.config, id))) throw Error('Only observation/relay nodes without demand can be optional candidates');
        if (included) context.optionalCandidateIds.add(id); else context.optionalCandidateIds.delete(id);
      });
    }
    function projectedConfig(comparison, inputConfig = options.getConfig()) {
      const config = copy(inputConfig);
      validateConfig(config);
      const included = new Set(installedIds);
      if (comparison) for (const id of optionalCandidateIds) included.add(id);
      for (const node of rows(config)) if (!optional(node)) included.add(node.id);
      if (config.network) config.network.nodes = rows(config).filter(node => included.has(node.id));
      return config;
    }
    function exportField(inputConfig = options.getConfig()) {
      const config = copy(inputConfig);
      validateConfig(config);
      validateMembership(config, installedIds, optionalCandidateIds);
      const inactive = rows(config).filter(node => !installedIds.has(node.id));
      if (config.network) config.network.nodes = rows(config).filter(node => installedIds.has(node.id));
      if (config.planner !== undefined && !object(config.planner)) throw Error('planner must be an object');
      config.planner = {...config.planner, equipment: {schema: EQUIPMENT_SCHEMA, inactive_nodes: copy(inactive), optional_ids: [...optionalCandidateIds].sort((a, b) => a - b)}};
      return config;
    }
    function undo() {
      if (!history.length) return false;
      if (captures.length) throw Error('Cannot undo during an edit');
      const entry = history[history.length - 1], before = snapshot(), memento = getMemento();
      try { apply(entry.context); restoreExtra(entry.memento, 'undo', entry.label); }
      catch (error) { apply(before); restoreExtra(memento, 'rollback', entry.label); throw error; }
      history.pop();
      notify({label: entry.label, type: 'undo'});
      return true;
    }
    function selectNode(id) {
      const selectedId = id ?? null;
      if (selectedId !== null && !options.getConfig().nodes.some(node => node.id === selectedId)) return false;
      options.setSelectedId(selectedId);
      return true;
    }

    const api = {snapshot, resetFromConfig, transact, capture, addNode, updateNode, setNetworkNode, removeNode,
      setInstalled, setOptionalCandidate, selectNode, undo, canUndo: () => history.length > 0,
      isInstalled: id => installedIds.has(id), isOptionalCandidate: id => optionalCandidateIds.has(id),
      optionalEligibility: id => optional(byId(options.getConfig(), id)),
      currentNetworkConfig: input => projectedConfig(false, input), comparisonNetworkConfig: input => projectedConfig(true, input), exportField,
      get installedIds() { return new Set(installedIds); }, get optionalCandidateIds() { return new Set(optionalCandidateIds); },
      get selectedId() { return options.getSelectedId() ?? null; }};
    if (options.getConfig()) {
      validateConfig(options.getConfig());
      installedIds = new Set(rows(options.getConfig()).map(node => node.id));
    }
    return api;
  }
  return {create, decodeField, EQUIPMENT_SCHEMA};
});
