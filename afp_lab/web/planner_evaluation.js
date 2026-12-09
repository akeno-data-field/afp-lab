/* Current network evaluation state. No DOM, transport, RF model, or route choice.
 * inputKey is a client freshness key, never a replacement for saved report SHAs.
 */
(function (root, factory) {
  'use strict';
  const api = factory(typeof module === 'object' && module.exports ? require('./environment.js') : root.AFPEnvironment);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AFPPlannerEvaluation = api;
})(typeof globalThis === 'object' ? globalThis : this, function (environment) {
  'use strict';
  const SCHEMAS = ['afp-network-plan-v1', 'afp-network-plan-v2'];
  const STATES = ['predicted_feasible', 'unknown', 'below_margin', 'no_compatible_route'];
  const ROLES = ['sensor', 'observation', 'relay', 'collector', 'mobile'];
  const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
  const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const finite = (value, min, max) => typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
  const validId = id => Number.isInteger(id) && id >= 1 && id <= 65534;
  const copy = value => JSON.parse(JSON.stringify(value));
  function freeze(value) {
    if (value && typeof value === 'object' && !Object.isFrozen(value)) {
      for (const item of Object.values(value)) freeze(item);
      Object.freeze(value);
    }
    return value;
  }
  function ordered(value) {
    if (Array.isArray(value)) return value.map(ordered);
    if (!object(value)) return value;
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key])]));
  }
  const stable = value => JSON.stringify(ordered(value));
  const sortIds = list => [...list].sort((a, b) => String(a?.id).localeCompare(String(b?.id), 'en', {numeric: true}));

  /** The server validates all physical nodes, including unused map markers. */
  function inputKey(input) {
    const config = input?.config?.format ? environment.unwrapField(input.config) : input?.config || {}, geography = config.geography || {};
    const network = object(config.network) ? {...config.network} : config.network ?? null;
    if (Array.isArray(network?.nodes)) network.nodes = sortIds(network.nodes).map(node => object(node)
      ? {...node, profiles: Array.isArray(node.profiles) ? [...node.profiles].sort() : node.profiles} : node);
    const nodes = Array.isArray(config.nodes) ? sortIds(config.nodes).map(node => object(node)
      ? {id: node.id, lat: node.lat, lon: node.lon, antenna_m: node.antenna_m ?? 2} : node) : null;
    return stable({geography: {origin_lat: geography.origin_lat, origin_lon: geography.origin_lon,
      dem_provider: geography.dem_provider ?? 'gsi_dem', profile_step_m: geography.profile_step_m ?? 10},
      environment: environment.activeInput(config, input?.profiles), nodes, network, profiles: Array.isArray(input?.profiles) ? sortIds(input.profiles) : input?.profiles ?? null});
  }

  function validDemand(demand) {
    return object(demand) && Number.isInteger(demand.bytes_per_sample) && finite(demand.bytes_per_sample, 1, 1000000)
      && finite(demand.interval_s, 0.1, 31536000);
  }
  /** Helpful draft checks; the existing Python prepare() remains authoritative. */
  function preflight(input) {
    const issues = [];
    const issue = (code, message, nodeId = null) => issues.push({code, nodeId, message});
    const config = input?.config?.format ? environment.unwrapField(input.config) : input?.config;
    if (!object(config)) return {ok: false, issues: [{code: 'invalid_input', nodeId: null, message: '配置の設定を読み込んでください。'}]};
    const geography = config.geography;
    if (!object(geography) || !finite(geography.origin_lat, -80, 80) || !finite(geography.origin_lon, -179, 179)
      || !finite(geography.profile_step_m ?? 10, 5, 100)) issue('invalid_geometry', '地形原点と断面の計算間隔を確認してください。');
    const physical = new Set();
    if (!Array.isArray(config.nodes) || config.nodes.length > 20) issue('invalid_input', '端末は20台以内の配置にしてください。');
    for (const node of Array.isArray(config.nodes) ? config.nodes : []) {
      if (!object(node) || !validId(node.id)) { issue('invalid_node', '端末IDを確認してください。'); continue; }
      if (physical.has(node.id)) issue('duplicate_node', '端末IDが重複しています。', node.id);
      physical.add(node.id);
      if (!finite(node.lat, -80, 80) || !finite(node.lon, -179, 179) || !finite(node.antenna_m ?? 2, 0.1, 100)) issue('invalid_geometry', '位置と設置高さを確認してください。', node.id);
    }
    const profileIds = new Set(), profiles = Array.isArray(input?.profiles) ? input.profiles : [];
    if (!profiles.length) issue('profiles_missing', '評価に使う無線プロファイルを読み込んでください。');
    if (profiles.length > 8) issue('invalid_profile', '無線プロファイルは8件以内にしてください。');
    for (const profile of profiles) {
      if (!object(profile) || typeof profile.id !== 'string' || !profile.id) { issue('invalid_profile', '無線プロファイルのIDを確認してください。'); continue; }
      if (profileIds.has(profile.id)) issue('duplicate_profile', '無線プロファイルのIDが重複しています。');
      profileIds.add(profile.id);
      if (!['lora', 'esp_now', 'esp_now_lr'].includes(profile.technology) || !object(profile.settings)
        || !['frequency_mhz', 'tx_dbm', 'sensitivity_dbm', 'extra_loss_db', 'antenna_gain_db'].every(key => Number.isFinite(profile.settings[key]))) issue('invalid_profile', '無線プロファイルの方式と数値設定を確認してください。');
    }
    const network = config.network;
    if (!object(network) || !Array.isArray(network.nodes)) {
      issue('network_missing', '端末の用途・通信方式・データ需要を設定してください。');
      return {ok: false, issues};
    }
    if (network.nodes.length < 2 || network.nodes.length > 20) issue('network_size', '現在案に2〜20台の機器を含めてください。');
    if (!finite(network.margin_db, 0, 40)) issue('invalid_margin', '必要な通信の余裕は0〜40 dBで設定してください。');
    const configured = new Set();
    let collectors = 0, sources = 0;
    for (const node of network.nodes) {
      if (!object(node) || !validId(node.id)) { issue('invalid_node', '通信網の端末IDを確認してください。'); continue; }
      if (configured.has(node.id)) issue('duplicate_network_node', '通信網の端末IDが重複しています。', node.id);
      configured.add(node.id);
      if (!physical.has(node.id)) issue('missing_node', '通信網の設定に対応する地図上の端末がありません。', node.id);
      if (!ROLES.includes(node.role)) issue('missing_role', '機器の用途を設定してください。', node.id);
      if (node.role === 'collector') collectors++;
      if (!Array.isArray(node.profiles) || !node.profiles.length) issue('no_profiles', '対応する通信方式を選んでください。', node.id);
      else {
        if (new Set(node.profiles).size !== node.profiles.length) issue('duplicate_node_profile', '対応する通信方式が重複しています。', node.id);
        if (node.profiles.some(id => !profileIds.has(id))) issue('unknown_profile', '未定義の無線プロファイルを確認してください。', node.id);
      }
      if (own(node, 'demand')) {
        if (node.role === 'collector') issue('collector_demand', '収集拠点の設定から自身のデータ需要を外してください。', node.id);
        else sources++;
        if (!validDemand(node.demand)) issue('invalid_demand', 'データ量と送信周期を確認してください。', node.id);
      } else if (['sensor', 'mobile'].includes(node.role)) issue('missing_demand', '自身のデータ量と送信周期を設定してください。', node.id);
    }
    if (!collectors) issue('missing_collector', '収集拠点を1台以上、現在案に含めてください。');
    if (!sources) issue('missing_source', 'データを送る観測端末を1台以上、現在案に含めてください。');
    issues.push(...environment.preflight(config, profiles));
    return {ok: issues.length === 0, issues};
  }

  const requireResult = (condition, reason) => { if (!condition) throw Error('評価結果の形式が不正です: ' + reason); };
  const linkKey = (a, b, profile) => JSON.stringify([Math.min(a, b), Math.max(a, b), profile]);
  /** Count demand results, never infer capacity, timing, or measured delivery. */
  function summarizeReport(report) {
    requireResult(object(report) && SCHEMAS.includes(report.schema), 'schema');
    requireResult(['gsi_dem', 'registered_raster', 'synthetic_test'].includes(report.source_kind), 'source_kind');
    requireResult(object(report.plan) && Array.isArray(report.plan.nodes) && Array.isArray(report.plan.profiles), 'plan');
    requireResult(Object.hasOwn(environment.MODELS, report.plan.model), 'model');
    if (report.schema.endsWith('-v2')) requireResult(object(report.plan.environment) && object(report.plan.propagation), 'environment snapshot');
    requireResult(Array.isArray(report.links) && Array.isArray(report.demands) && object(report.summary), 'result lists');
    const nodes = new Map(), profiles = new Set(), expected = new Set(), links = new Map();
    for (const profile of report.plan.profiles) {
      requireResult(object(profile) && typeof profile.id === 'string' && profile.id && !profiles.has(profile.id), 'duplicate or missing profile ID');
      profiles.add(profile.id);
    }
    for (const node of report.plan.nodes) {
      requireResult(object(node) && validId(node.id) && !nodes.has(node.id) && ROLES.includes(node.role), 'duplicate or invalid node');
      requireResult(Array.isArray(node.profiles) && node.profiles.length > 0 && new Set(node.profiles).size === node.profiles.length && node.profiles.every(id => profiles.has(id)), 'node profiles');
      requireResult(own(node, 'demand') && (node.demand === null || validDemand(node.demand)
        && finite(node.demand.offered_payload_bps, 0, Infinity)), 'node demand');
      if (node.demand !== null) { requireResult(node.role !== 'collector', 'collector demand'); expected.add(node.id); }
      else requireResult(!['sensor', 'mobile'].includes(node.role), 'missing source demand');
      nodes.set(node.id, node);
    }
    requireResult(expected.size > 0 && [...nodes.values()].some(node => node.role === 'collector'), 'missing demands or collector');
    for (const link of report.links) {
      requireResult(object(link) && nodes.has(link.a) && nodes.has(link.b) && link.a !== link.b && profiles.has(link.profile_id)
        && ['eligible', 'unknown', 'below_margin'].includes(link.state), 'link');
      const key = linkKey(link.a, link.b, link.profile_id);
      requireResult(!links.has(key), 'duplicate link');
      requireResult(link.state === 'unknown' ? link.margin_db === null : Number.isFinite(link.margin_db), 'link margin');
      links.set(key, link);
    }
    function validatePath(path, source, feasible) {
      requireResult(object(path) && Array.isArray(path.nodes) && Array.isArray(path.links) && path.nodes.length >= 2
        && path.links.length === path.nodes.length - 1 && path.hops === path.links.length, 'path structure');
      requireResult(path.nodes[0] === source && path.nodes.every(id => nodes.has(id)) && new Set(path.nodes).size === path.nodes.length
        && path.collector_id === path.nodes[path.nodes.length - 1] && nodes.get(path.collector_id).role === 'collector', 'path endpoints');
      for (let i = 0; i < path.links.length; i++) {
        const segment = path.links[i];
        requireResult(object(segment) && segment.src === path.nodes[i] && segment.dst === path.nodes[i + 1], 'path segment');
        const link = links.get(linkKey(segment.src, segment.dst, segment.profile_id));
        requireResult(!!link && segment.state === link.state && segment.margin_db === link.margin_db, 'path link identity');
        if (feasible) requireResult(segment.state === 'eligible', 'noneligible alternative');
      }
    }
    const counts = Object.fromEntries(STATES.map(state => [state, 0])), seen = new Set(), issues = [];
    for (const demand of report.demands) {
      requireResult(object(demand) && expected.has(demand.source_id) && !seen.has(demand.source_id), 'duplicate or unexpected demand source');
      requireResult(STATES.includes(demand.state) && Array.isArray(demand.alternatives), 'demand state');
      const expectedDemand = nodes.get(demand.source_id).demand;
      requireResult(validDemand(demand.demand) && demand.demand.bytes_per_sample === expectedDemand.bytes_per_sample
        && demand.demand.interval_s === expectedDemand.interval_s
        && demand.demand.offered_payload_bps === expectedDemand.offered_payload_bps, 'demand values');
      const feasible = demand.state === 'predicted_feasible';
      requireResult(feasible ? demand.alternatives.length > 0 : demand.alternatives.length === 0, 'state and alternatives disagree');
      for (const route of demand.alternatives) validatePath(route, demand.source_id, true);
      if (['unknown', 'below_margin'].includes(demand.state)) {
        validatePath(demand.diagnostic_path, demand.source_id, false);
        const segmentStates = demand.diagnostic_path.links.map(link => link.state);
        requireResult(demand.state === 'unknown'
          ? segmentStates.includes('unknown') && !segmentStates.includes('below_margin')
          : segmentStates.includes('below_margin'), 'diagnostic reason');
      } else requireResult(demand.diagnostic_path === null, 'unexpected diagnostic path');
      seen.add(demand.source_id);
      counts[demand.state]++;
      if (!feasible) issues.push({source_id: demand.source_id, state: demand.state, diagnostic_path: copy(demand.diagnostic_path)});
    }
    requireResult(seen.size === expected.size && report.summary.demand_count === seen.size && report.summary.link_count === report.links.length
      && STATES.every(state => report.summary[state] === counts[state]), 'summary or demand set');
    return {total: seen.size, knownFeasible: counts.predicted_feasible, counts, issues,
      allKnownFeasible: counts.predicted_feasible === seen.size};
  }

  function matchesInput(report, input) {
    const config = input?.config?.format ? environment.unwrapField(input.config) : input?.config, configured = config?.network?.nodes;
    requireResult(Array.isArray(configured) && Array.isArray(config.nodes) && Array.isArray(input.profiles), 'request snapshot');
    const expected = new Map(configured.map(node => [node.id, node])), physical = new Map(config.nodes.map(node => [node.id, node]));
    requireResult(expected.size === configured.length && report.plan.nodes.length === expected.size, 'request node set');
    for (const node of report.plan.nodes) {
      const original = expected.get(node.id), position = physical.get(node.id);
      requireResult(!!original && !!position && node.role === original.role && stable([...node.profiles].sort()) === stable([...original.profiles].sort()), 'request node role or profiles');
      requireResult(node.lat === position.lat && node.lon === position.lon && node.antenna_m === (position.antenna_m ?? 2), 'request node position');
      if (own(original, 'demand')) requireResult(validDemand(original.demand) && node.demand !== null
        && node.demand.bytes_per_sample === original.demand.bytes_per_sample && node.demand.interval_s === original.demand.interval_s, 'request demand');
      else requireResult(node.demand === null, 'unexpected request demand');
    }
    const geography = config.geography || {};
    requireResult(report.plan.origin_lat === geography.origin_lat && report.plan.origin_lon === geography.origin_lon
      && report.plan.profile_step_m === (geography.profile_step_m ?? 10) && report.plan.margin_db === config.network.margin_db, 'request evaluation conditions');
    requireResult(stable(sortIds(report.plan.profiles)) === stable(sortIds(input.profiles)), 'request radio profiles');
    requireResult(environment.stable(environment.activeInput(report.plan, input.profiles)) === environment.stable(environment.activeInput(config, input.profiles)), 'request environment');
  }

  /** Transport ownership belongs to the caller; invalidating a ticket stops publication only. */
  function create(options = {}) {
    const notify = typeof options.onChange === 'function' ? options.onChange : () => {};
    let generation = 0, sequence = 0, key = null, status = 'unevaluated';
    let pending = null, settled = false, current = null, lastSuccessful = null, error = null;
    // Only in-memory records accepted by this controller are eligible for undo.
    // A workspace file holds references; it cannot supply trusted report bytes.
    const acceptedRecords = new WeakSet();
    function snapshot() { return Object.freeze({status, inputKey: key, generation, pending, current, lastSuccessful, error}); }
    function changed() { notify(snapshot()); }
    function invalidate(nextKey) {
      generation++;
      key = nextKey;
      pending = null;
      settled = false;
      current = null;
      error = null;
      status = lastSuccessful ? 'stale' : 'unevaluated';
    }
    function syncKey(nextKey) {
      if (nextKey === key) return false;
      invalidate(nextKey);
      changed();
      return true;
    }
    function reset(nextKey = null) {
      invalidate(nextKey);
      lastSuccessful = null;
      status = 'unevaluated';
      changed();
      return true;
    }
    function begin(input, suppliedKey = inputKey(input)) {
      const inputSnapshot = freeze(copy(input));
      if (suppliedKey !== key) invalidate(suppliedKey);
      pending = freeze({id: ++sequence, generation, inputKey: suppliedKey, inputSnapshot});
      settled = false;
      current = null;
      error = null;
      status = 'running';
      changed();
      return pending;
    }
    function matches(ticket) {
      return !!ticket && !!pending && ticket.id === pending.id && ticket.generation === generation
        && ticket.generation === pending.generation && ticket.inputKey === key && ticket.inputKey === pending.inputKey;
    }
    function accept(ticket, response) {
      if (!matches(ticket) || settled) return false;
      requireResult(object(response) && typeof response.run_id === 'string' && /^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}$/.test(response.run_id)
        && typeof response.directory === 'string', 'response');
      const summary = summarizeReport(response.report);
      matchesInput(response.report, pending.inputSnapshot);
      const saved = freeze(copy(response));
      current = freeze({ticket: pending, inputKey: key, inputSnapshot: pending.inputSnapshot, response: saved, summary});
      acceptedRecords.add(current);
      lastSuccessful = current;
      settled = true;
      status = 'current';
      error = null;
      changed();
      return true;
    }
    function fail(ticket, failure) {
      if (!matches(ticket) || settled) return false;
      const message = typeof failure?.message === 'string' ? failure.message : typeof failure === 'string' ? failure : '評価に失敗しました。';
      error = Object.freeze({message});
      settled = true;
      current = null;
      status = 'error';
      changed();
      return true;
    }
    function finish(ticket) {
      if (!matches(ticket)) return false;
      pending = null;
      settled = false;
      if (status === 'running') status = lastSuccessful ? 'stale' : 'unevaluated';
      changed();
      return true;
    }
    function restore(record, input) {
      const nextKey = inputKey(input);
      if (record === null) return reset(nextKey);
      if (!object(record) || !acceptedRecords.has(record) || record.inputKey !== nextKey) return false;
      matchesInput(record.response.report, input);
      invalidate(nextKey);
      current = record;
      lastSuccessful = record;
      status = 'current';
      changed();
      return true;
    }
    return {snapshot, syncKey, reset, begin, accept, fail, finish, restore};
  }
  return {create, inputKey, preflight, summarizeReport};
});
