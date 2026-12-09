/* Portable workspace inputs and opaque server references. No report is trusted
 * from a workspace file; restoring evidence requires the existing server APIs.
 */
(function (root, factory) {
  'use strict';
  const api = factory(typeof module === 'object' && module.exports
    ? require('./planner_state.js') : root.AFPPlannerState, typeof module === 'object' && module.exports ? require('./environment.js') : root.AFPEnvironment);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AFPPlannerSession = api;
})(typeof globalThis === 'object' ? globalThis : this, function (stateAPI, environment) {
  'use strict';
  const SCHEMA = 'afp-planner-workspace-v2';
  const SUPPORTED = [SCHEMA, 'afp-planner-workspace-v1'];
  const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
  const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const number = (value, min, max) => typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
  const integer = (value, min, max) => Number.isInteger(value) && number(value, min, max);
  const id = value => integer(value, 1, 65534);
  const hash = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
  const run = value => typeof value === 'string' && /^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}$/.test(value);
  const identifier = value => typeof value === 'string' && /^[a-z0-9][a-z0-9_-]{0,63}$/.test(value);
  const requireValue = (condition, message) => { if (!condition) throw Error('作業JSONを確認してください: ' + message); };
  function copy(value, depth = 0) {
    requireValue(depth <= 40, 'データの階層が深すぎます。');
    if (value === null || typeof value === 'string' || typeof value === 'boolean') return value;
    if (typeof value === 'number') { requireValue(Number.isFinite(value), '数値が不正です。'); return value; }
    if (Array.isArray(value)) return value.map(item => copy(item, depth + 1));
    requireValue(object(value), '有限のJSON値だけを保存できます。');
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, copy(item, depth + 1)]));
  }
  function keys(value, required, optional = []) {
    requireValue(object(value) && required.every(key => own(value, key))
      && Object.keys(value).every(key => required.includes(key) || optional.includes(key)), '項目またはスキーマが不正です。');
  }
  function ids(value, limit = 20) {
    requireValue(Array.isArray(value) && value.length <= limit && value.every(id)
      && new Set(value).size === value.length, '機器IDの一覧が不正です。');
    return value;
  }
  const sameIds = (a, b) => a.length === b.length && a.every(value => b.includes(value));
  function shortString(value, max, allowEmpty = false) {
    return typeof value === 'string' && value.length <= max && (allowEmpty || value.length > 0);
  }
  function reference(value, stage = false, withKey = false) {
    keys(value, ['run_id', 'plan_sha256', ...(stage ? ['stage_id'] : []), ...(withKey ? ['input_key'] : [])]);
    requireValue(run(value.run_id) && hash(value.plan_sha256) && (!stage || hash(value.stage_id))
      && (!withKey || shortString(value.input_key, 250000)), '保存された評価への参照が不正です。');
  }
  function model(value, profileIds) {
    if (value === null) return;
    keys(value, ['schema', 'packing', 'planning_limit_pct', 'profiles']);
    requireValue(value.schema === 'afp-network-capacity-model-v1'
      && ['separate_samples', 'ideal_full_payload'].includes(value.packing)
      && number(value.planning_limit_pct, 1, 100) && object(value.profiles), '容量モデルの設定が不正です。');
    const fields = ['radio_group', 'channel_group', 'status', 'source', 'payload_limit_bytes',
      'data_overhead_bytes', 'bit_rate_bps', 'data_fixed_ms', 'ack_wire_bytes', 'ack_fixed_ms', 'tx_start_interval_ms'];
    requireValue(Object.keys(value.profiles).length <= 8, '容量モデルの件数が多すぎます。');
    for (const [profile, row] of Object.entries(value.profiles)) {
      requireValue(profileIds.has(profile), '容量モデルに未定義の無線プロファイルがあります。');
      keys(row, fields);
      requireValue(identifier(row.radio_group) && identifier(row.channel_group)
        && ['hypothesis', 'vendor_reference', 'measured'].includes(row.status)
        && shortString(row.source, 2000) && row.source.trim().length > 0, '容量モデルの根拠・無線機・チャネルを確認してください。');
      for (const [key, min, max] of [['payload_limit_bytes', 1, 1000000], ['data_overhead_bytes', 0, 1000000], ['ack_wire_bytes', 0, 1000000]]) {
        requireValue(integer(row[key], min, max), '容量モデルのフレーム条件が不正です。');
      }
      for (const [key, min, max] of [['bit_rate_bps', 1, 1000000000], ['data_fixed_ms', 0, 60000], ['ack_fixed_ms', 0, 60000], ['tx_start_interval_ms', 0, 600000]]) {
        requireValue(number(row[key], min, max), '容量モデルの時間・速度条件が不正です。');
      }
    }
  }
  function temporal(value, demands) {
    if (value === null) return;
    keys(value, ['schema', 'duration_s', 'phase_policy', 'aggregation_window_s', 'send_spread_s', 'phase_offsets_s']);
    requireValue(value.schema === 'afp-network-temporal-settings-v1'
      && ['synchronous', 'staggered', 'staggered_send', 'explicit'].includes(value.phase_policy)
      && number(value.duration_s, 1, 86400) && number(value.aggregation_window_s, 0, 3600)
      && number(value.send_spread_s, 0, 3600) && object(value.phase_offsets_s), '時間評価の条件が不正です。');
    const offsets = Object.keys(value.phase_offsets_s);
    requireValue(value.phase_policy === 'explicit'
      ? offsets.length === demands.size && offsets.every(key => demands.has(key)) : offsets.length === 0,
    '明示した観測位相とデータ発生源が一致しません。');
    for (const key of offsets) requireValue(number(value.phase_offsets_s[key], 0, demands.get(key).interval_s)
      && value.phase_offsets_s[key] < demands.get(key).interval_s, '観測位相は送信周期より短くしてください。');
  }
  function optimization(value) {
    keys(value, ['schema', 'duration_s', 'aggregation_windows_s', 'send_spreads_s', 'max_delay_s',
      'max_backlog_bytes', 'max_reserved_pct', 'max_evaluations']);
    requireValue(value.schema === 'afp-network-optimization-settings-v1'
      && number(value.duration_s, 1, 86400), '比較の時間設定が不正です。');
    for (const key of ['aggregation_windows_s', 'send_spreads_s']) {
      requireValue(Array.isArray(value[key]) && value[key].length >= 1 && value[key].length <= 4
        && value[key].every(item => number(item, 0, 3600)) && new Set(value[key]).size === value[key].length,
      '比較する時間条件の一覧が不正です。');
    }
    requireValue(integer(value.max_evaluations, value.aggregation_windows_s.length * value.send_spreads_s.length, 1200), '比較の試行上限が不正です。');
    for (const [key, max] of [['max_delay_s', 86400], ['max_backlog_bytes', 10000000000], ['max_reserved_pct', 100]]) {
      requireValue(value[key] === null || number(value[key], 0, max), '比較で満たす条件が不正です。');
    }
  }
  function selectedRows(value, limit) {
    requireValue(Array.isArray(value) && value.length <= limit && new Set(value).size === value.length
      && value.every(item => typeof item === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(item)), '比較で選択した案のIDが不正です。');
  }
  function design(value) {
    if (value === null) return;
    keys(value, ['reference', 'draft', 'checkpoints']);
    if (value.reference !== null) reference(value.reference, true);
    const draft = value.draft;
    keys(draft, ['sig', 'step', 'confirmed', 'optional', 'maxSites', 'layouts', 'routes', 'routeBudget',
      'modelText', 'settings', 'chosen', 'detached', 'stale']);
    requireValue(shortString(draft.sig, 250000) && integer(draft.step, 1, 6)
      && ['confirmed', 'detached', 'stale'].every(key => typeof draft[key] === 'boolean'), '段階設計の状態が不正です。');
    ids(draft.optional, 8);
    requireValue(integer(draft.maxSites, 0, draft.optional.length) && integer(draft.routeBudget, 1, 12), '比較する候補数・経路数が不正です。');
    selectedRows(draft.layouts, 16); selectedRows(draft.routes, 192);
    requireValue(shortString(draft.modelText, 250000, true) && shortString(draft.chosen, 96, true)
      && (!draft.chosen || /^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(draft.chosen)), '比較条件の入力が不正です。');
    optimization(draft.settings);
    requireValue(Array.isArray(value.checkpoints) && value.checkpoints.length <= 200, 'チェックポイントの一覧が不正です。');
    const seen = new Set();
    for (const item of value.checkpoints) {
      keys(item, ['run_id', 'stage_id'], ['label']);
      requireValue(run(item.run_id) && hash(item.stage_id) && (!own(item, 'label') || shortString(item.label, 100, true)), 'チェックポイントへの参照が不正です。');
      const key = item.run_id + ':' + item.stage_id;
      requireValue(!seen.has(key), 'チェックポイントが重複しています。'); seen.add(key);
    }
  }
  function observationOverlay(value) {
    if (value === null) return;
    keys(value, ['run_id', 'report_sha256', 'show', 'track', 'mode', 'selectedRowId', 'expanded']);
    requireValue(run(value.run_id) && hash(value.report_sha256), '実測結果への参照が不正です。');
    requireValue(['show', 'track', 'expanded'].every(key => typeof value[key] === 'boolean')
      && ['all', 'lora', 'esp_now', 'esp_now_lr'].includes(value.mode), '実測の表示条件が不正です。');
    requireValue(value.selectedRowId === null || typeof value.selectedRowId === 'string'
      && /^(lora|esp_now|esp_now_lr):[0-9]{1,10}$/.test(value.selectedRowId), '選択した実測点が不正です。');
  }
  function decode(raw) {
    requireValue(object(raw) && SUPPORTED.includes(raw.schema), '対応していない作業ファイルのバージョンです。');
    keys(raw, ['schema', 'field', 'installed_ids', 'optional_candidate_ids', 'selected_id', 'evaluation', 'operation', 'design'], ['observation_overlay', 'observation_predictions']);
    if (raw.schema === SCHEMA) requireValue(raw.field?.format === 'afp-field' && raw.field.schema_version === 2, 'v2作業ファイルにはField v2が必要です。');
    const value = copy(raw), editing = stateAPI.decodeField(value.field);
    const physical = new Set(editing.config.nodes.map(node => node.id));
    const geography = editing.config.geography;
    requireValue(object(geography) && number(geography.origin_lat, -80, 80) && number(geography.origin_lon, -179, 179)
      && number(geography.profile_step_m ?? 10, 5, 100), '地形原点または断面間隔が不正です。');
    for (const node of editing.config.nodes) requireValue(number(node.lat, -80, 80) && number(node.lon, -179, 179)
      && number(node.antenna_m ?? 2, 0.1, 100), '機器の位置または高さが不正です。');
    ids(value.installed_ids); ids(value.optional_candidate_ids, 8);
    requireValue(sameIds(value.installed_ids, editing.installedIds)
      && sameIds(value.optional_candidate_ids, editing.optionalCandidateIds), 'Fieldと現在案・比較候補の一覧が一致しません。');
    requireValue(value.selected_id === null || id(value.selected_id) && physical.has(value.selected_id), '選択した機器がFieldにありません。');
    if (value.evaluation !== null) reference(value.evaluation, false, true);
    const operation = value.operation;
    keys(operation, ['selections', 'capacity_model', 'capacity_draft', 'temporal_settings']);
    const demands = new Map((environment.unwrapField(value.field).network?.nodes || []).filter(node => object(node.demand)).map(node => [String(node.id), node.demand]));
    if (operation.selections !== null) {
      requireValue(object(operation.selections) && value.evaluation !== null, '経路の選択には評価への参照が必要です。');
      const selected = Object.keys(operation.selections);
      requireValue(selected.length === demands.size && selected.every(key => demands.has(key)
        && (operation.selections[key] === null || integer(operation.selections[key], 0, Number.MAX_SAFE_INTEGER))), '経路の選択とデータ発生源が一致しません。');
    }
    requireValue(operation.capacity_draft === null || shortString(operation.capacity_draft, 250000, true), '編集中の容量モデルが不正です。');
    const profiles = editing.config.network_profiles ?? [];
    requireValue(Array.isArray(profiles) && profiles.length <= 8
      && profiles.every(profile => object(profile) && identifier(profile.id))
      && new Set(profiles.map(profile => profile.id)).size === profiles.length, '無線プロファイルの一覧が不正です。');
    model(operation.capacity_model, new Set(profiles.map(profile => profile.id)));
    temporal(operation.temporal_settings, demands);
    design(value.design);
    if (own(value, 'observation_overlay')) observationOverlay(value.observation_overlay);
    if (own(value, 'observation_predictions') && value.observation_predictions !== null) {
      keys(value.observation_predictions, ['run_id', 'report_sha256']);
      requireValue(run(value.observation_predictions.run_id) && hash(value.observation_predictions.report_sha256) && value.observation_overlay !== null && value.observation_overlay !== undefined, '地点予測の参照が不正です。');
    }
    return {...value, editing};
  }
  function encode(input) {
    requireValue(!own(input, 'schema') || SUPPORTED.includes(input.schema), '対応していない作業ファイルのバージョンです。');
    const {editing: ignored, ...source} = input;
    const {editing, ...value} = decode({...source, schema: SCHEMA, field: environment.encodeField(source.field)});
    return value;
  }
  const isWorkspace = value => object(value) && SUPPORTED.includes(value.schema);
  return {SCHEMA, encode, decode, isWorkspace};
});
