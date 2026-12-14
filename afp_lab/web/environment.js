/* Versioned Field documents and propagation inputs. No DOM or network access. */
(function(root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AFPEnvironment = api;
})(typeof globalThis === 'object' ? globalThis : this, function() {
  'use strict';
  const VERSION = '0.9.0';
  const MODELS = {
    'fspl-dominant-knife-edge-v1': '地形のみ',
    'terrain-p2108-height-v1': '周辺環境で補正（P.2108）',
    'surface-dominant-knife-edge-v1': '地表面を使う（DSM）',
    'obstacle-aware-hybrid-v1': '障害物を考慮する（DSM推定）',
  };
  const DIFFRACTION_ENGINES = {'single-dominant-knife-edge-v1':'単一卓越ナイフエッジ（従来）','p526-16-delta-bullington-land-v1':'Delta-Bullington（P.526-16・陸地仮定）'};
  const diffractionId = value => value?.propagation?.diffraction_engine ?? 'single-dominant-knife-edge-v1';
  const diffractionLabel = value => DIFFRACTION_ENGINES[diffractionId(value)] || diffractionId(value);
  const CLUTTER = {
    WATER_SEA: ['水面・海面', 10], OPEN_RURAL: ['開けた農村部', 10],
    SUBURBAN: ['郊外', 10], URBAN: ['都市', 15],
    TREES_FOREST: ['樹木・森林', 15], DENSE_URBAN: ['密集市街地', 20],
  };
  const SETTINGS = ['frequency_mhz', 'tx_dbm', 'sensitivity_dbm', 'extra_loss_db', 'antenna_gain_db'];
  const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  function copy(value) {
    if (value === null || typeof value === 'string' || typeof value === 'boolean') return value;
    if (finite(value)) return value;
    if (Array.isArray(value)) return value.map(copy);
    if (object(value)) return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, copy(item)]));
    throw Error('有限のJSON値を指定してください。');
  }
  function ordered(value) {
    if (Array.isArray(value)) return value.map(ordered);
    if (!object(value)) return value;
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key])]));
  }
  const stable = value => JSON.stringify(ordered(value));
  function keys(value, allowed, required = allowed) {
    if (!object(value) || Object.keys(value).some(key => !allowed.includes(key)) || required.some(key => !own(value, key))) throw Error('対応していない設定項目または不足があります。');
  }
  function unwrapField(value, {allowInternal = true} = {}) {
    if (!object(value)) throw Error('Field JSONを指定してください。');
    if (own(value, 'format') || own(value, 'schema_version')) {
      keys(value, ['format', 'schema_version', 'created_by', 'data']);
      if (value.format !== 'afp-field' || value.schema_version !== 2) throw Error('このField形式・バージョンには対応していません。');
      if (!object(value.created_by) || typeof value.created_by.application !== 'string' || typeof value.created_by.version !== 'string') throw Error('Fieldの作成アプリ情報が不正です。');
      value = value.data;
    } else {
      if (own(value, 'schema')) throw Error('このファイル形式・バージョンには対応していません。');
      if (!allowInternal && (own(value, 'environment') || own(value, 'propagation'))) throw Error('環境設定を含むFieldは対応するv2形式で保存してください。');
    }
    if (!object(value) || !object(value.geography) || !Array.isArray(value.nodes) || !Array.isArray(value.messages)) throw Error('Fieldにgeography、nodes、messagesが必要です。');
    validateVersions(value);
    return copy(value);
  }
  function encodeField(config) {
    const data = unwrapField(config);
    return {format: 'afp-field', schema_version: 2, created_by: {application: 'afp-lab', version: VERSION}, data};
  }
  function modelId(config) { return config?.propagation?.model_id || 'fspl-dominant-knife-edge-v1'; }
  function defaults() {
    return {environment: {schema: 'afp-environment-v1', ground: {kind: 'gsi_dem'}, surface: null, sites: {}, receiver_clutter: null},
      propagation: {schema: 'afp-propagation-v1', model_id: 'fspl-dominant-knife-edge-v1', extra_loss_policy: {},
        surface_sampling: {algorithm: 'native-cell-entry-mid-exit-v1', curve_tolerance_cells: .1, max_transform_depth: 24}}};
  }
  function newFieldDefaults() {
    const result=defaults();
    result.propagation.diffraction_engine='p526-16-delta-bullington-land-v1';
    return result;
  }
  // Only new GUI evaluations materialize implicit decisions. Old stored
  // documents/reports and the engine's historical semantics stay unchanged.
  function preparePrediction(config, profiles, {force=false}={}) {
    const result=copy(config);
    if(!result.environment&&!force)return result;
    ensure(result);
    const policies=result.propagation.extra_loss_policy ||= {};
    for(const p of profiles){
      if(!p.settings.extra_loss_db)continue;
      const policy=own(policies,p.id)?policies[p.id]:null;
      if(!policy||policy.action==='omit'&&!policyMatches(policy,p.settings)){
        // Own property even for IDs such as __proto__; no prototype setters.
        Object.defineProperty(policies,p.id,{enumerable:true,configurable:true,writable:true,value:{settings:settingsSnapshot(p.settings),action:'omit',basis:'unspecified',note:'Default effective extra loss 0 dB'}});
      }
      // Explicit retain decisions (including stale ones) must be reviewed,
      // never silently overwritten. A stale omission may safely be renewed.
    }
    return result;
  }
  function validateVersions(config) {
    if (config.environment !== undefined && (!object(config.environment) || config.environment.schema !== 'afp-environment-v1')) throw Error('未対応の環境設定バージョンです。');
    if (config.propagation !== undefined && (!object(config.propagation) || config.propagation.schema !== 'afp-propagation-v1' || !own(MODELS, config.propagation.model_id))) throw Error('未対応の伝搬設定・モデルです。');
    if (!own(DIFFRACTION_ENGINES, diffractionId(config)) || config.propagation?.diffraction_engine === null) throw Error('未対応の回折方式です。');
    if ((config.environment === undefined) !== (config.propagation === undefined)) throw Error('環境設定と伝搬設定を一緒に指定してください。');
    if (config.environment?.sites && (!object(config.environment.sites) || Object.keys(config.environment.sites).some(id => !config.nodes.some(node => String(node.id) === id)))) throw Error('環境設定が存在しない局を参照しています。');
  }
  function ensure(config) {
    validateVersions(config);
    if (!config.environment) Object.assign(config, defaults());
    if (config.geography) delete config.geography.dem_provider;
    return config;
  }
  function defaultClutter(type) {
    if (!own(CLUTTER, type)) throw Error('周辺環境の分類を選んでください。');
    return {type, reference_height_m: CLUTTER[type][1], street_width_m: 27, basis: 'standard_default', note: ''};
  }
  function clutterIssue(value) {
    if (!value) return '周辺環境が未設定です。';
    if (!own(CLUTTER, value.type) || !finite(value.reference_height_m) || value.reference_height_m <= 0 || !finite(value.street_width_m) || value.street_width_m <= 0) return '周辺分類、代表高さR、街路幅を確認してください。';
    return null;
  }
  function settingsSnapshot(settings) { return Object.fromEntries(SETTINGS.map(key => [key, settings[key]])); }
  function policyMatches(policy, settings) {
    return object(policy?.settings) && SETTINGS.every(key => policy.settings[key] === settings[key]);
  }
  function activeInput(config, profiles = null) {
    const value = config?.format ? unwrapField(config) : config || {}, model = modelId(value), env = value.environment || defaults().environment;
    const result = {model_id: model, ground: env.ground};
    if(diffractionId(value)!=='single-dominant-knife-edge-v1') result.diffraction_engine=diffractionId(value);
    if (['surface-dominant-knife-edge-v1','obstacle-aware-hybrid-v1'].includes(model)) {
      result.surface = env.surface; result.surface_sampling = value.propagation?.surface_sampling || defaults().propagation.surface_sampling;
    }
    if (model === 'obstacle-aware-hybrid-v1') { result.obstacle_profile = value.propagation?.obstacle_profile || {}; result.classification_layers = env.classification_layers || []; }
    if (model === 'terrain-p2108-height-v1') {
      const normalize = c => c ? {type: c.type, reference_height_m: c.reference_height_m, street_width_m: ['WATER_SEA', 'OPEN_RURAL'].includes(c.type) ? null : c.street_width_m} : null;
      result.sites = Object.fromEntries(Object.entries(env.sites || {}).map(([id, site]) => [id, normalize(site?.clutter)]));
      result.receiver_clutter = normalize(env.receiver_clutter);
    }
    const policies = value.propagation?.extra_loss_policy || {};
    result.extra_loss_policy = Object.fromEntries(Object.entries(policies).filter(([id]) => !profiles || profiles.some(p => p.id === id && p.settings.extra_loss_db !== 0)).map(([id, p]) => [id, {settings: p.settings, action: p.action}]));
    return result;
  }
  function preflight(config, profiles = [], {sourceIds, receiver = false} = {}) {
    const issues = [], issue = (code, message, nodeId = null) => issues.push({code, message, nodeId});
    try { validateVersions(config); } catch(error) { issue('environment_format', error.message); return issues; }
    if (!config.environment) return issues;
    const model = modelId(config), env = config.environment;
    if (!['gsi_dem', 'registered_dem'].includes(env.ground?.kind)) issue('ground_missing', '地面データを選んでください。');
    if (env.ground?.kind === 'registered_dem' && (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(env.ground.dataset_id || '') || !/^[a-f0-9]{64}$/.test(env.ground.revision_sha256 || ''))) issue('dataset_missing', '登録済みデータセットと版を選んでください。');
    if (['surface-dominant-knife-edge-v1','obstacle-aware-hybrid-v1'].includes(model) && (env.ground?.kind !== 'registered_dem' || env.surface?.kind !== 'dataset_surface')) issue('surface_missing', 'DSMには登録済みDEM＋DSMペアが必要です。');
    if (model === 'terrain-p2108-height-v1') {
      const ids = sourceIds || config.network?.nodes?.map(node => node.id) || config.nodes.map(node => node.id);
      for (const id of ids) { const message = clutterIssue(env.sites?.[id]?.clutter); if (message) issue('clutter_context_missing', `N${id}: ${message}`, id); }
      if (receiver) { const message = clutterIssue(env.receiver_clutter); if (message) issue('clutter_context_missing', '評価受信点: ' + message); }
      for (const p of profiles) if (p.settings.frequency_mhz < 30 || p.settings.frequency_mhz > 3000) issue('model_out_of_range', `${p.id}: P.2108は30〜3000 MHzに対応します。`);
    }
    if (model === 'obstacle-aware-hybrid-v1') for (const p of profiles) {
      const f=p.settings.frequency_mhz;
      if (!(f>=900&&f<=930||f>=2400&&f<=2500)) issue('model_out_of_range', `${p.id}: DSM推定は900–930 / 2400–2500 MHzのみ対応します。`);
    }
    for (const p of profiles) {
      if (!p.settings.extra_loss_db) continue;
      const policy = config.propagation?.extra_loss_policy?.[p.id];
      if(model==='fspl-dominant-knife-edge-v1'&&!policy)continue;
      if (!policyMatches(policy, p.settings) || !['retain', 'omit'].includes(policy.action) || policy.action === 'retain' && (policy.basis !== 'non_clutter' || !policy.note?.trim())) issue('extra_loss_policy_missing', `${p.id}: 追加損失の扱いと根拠を指定してください。`);
    }
    return issues;
  }
  function requireReady(config, profiles, options) {
    const issues = preflight(config, profiles, options);
    if (issues.length) throw Error(issues.map(i => i.message).join(' '));
  }
  function sourceLabel(sourceKind) { return {gsi_dem: 'GSI DEM', registered_raster: '登録済みDEM / DSM', synthetic_test: '人工テストデータ'}[sourceKind] || sourceKind || 'データ不明'; }
  function summary(value) {
    const model = value?.propagation?.model_id || value?.model_id || value?.model || modelId(value), ground = value?.environment?.ground;
    return `${MODELS[model] || model}${ground?.dataset_id ? ' / ' + ground.dataset_id + ' / ' + ground.revision_sha256.slice(0, 10) : ''} / ${diffractionLabel(value)}`;
  }
  const reasons = {computation_limit:'計算量の安全制限を超過（個別経路・旧形式など）。半径・格子間隔・データ条件を確認してください',surface_context_missing:'DSM未選択：環境データを探す・取り込むからDEMとDSMを選択してください', extra_loss_unconfirmed:'既存の追加損失の扱いを指定してください', extra_loss_policy_stale:'無線条件が変わりました。追加損失の扱いを確認してください', classification_unavailable:'登録済み分類データ・依存ライブラリを確認してください', ground_nodata: '地面標高が欠損', surface_nodata: 'DSMが欠損', surface_outside_coverage: 'DSMの登録範囲外', ground_outside_coverage: 'DEMの登録範囲外', same_assumed_hard_obstacle: '同一hard仮定区間内の両端点（適用範囲外）', environment_inconsistent: 'DEMとDSMが不整合', endpoint_surface_ambiguous: 'アンテナがDSM上面より低く空間を確定できない', geometry_resolution_failed: '経路の分解能を確保できない', clutter_context_missing: '周辺環境が未設定', model_out_of_range: 'モデルの適用範囲外', source_location: '基準局の位置', dem_unavailable: '地面標高を取得できない', source_context_mismatch: '測定時の固定局条件と不一致'};
  const reasonLabel = reason => reasons[reason] || reason || '不明';
  function lossText(link) {
    const b = link?.loss_breakdown;
    if (!b) return link ? `回折 ${Number(link.diffraction_db).toFixed(1)} dB` : '';
    return [['fspl_db', '自由空間'], ['base_diffraction_db', '基礎回折'], ['hard_increment_db','hard回折増分'], ['soft_db','植生・generic等の透過近似'], ['terminal_building_db','端点仮定損失'], ['clutter_tx_db', '端点A補正'], ['clutter_rx_db', '端点B補正'], ['extra_loss_db', '実効追加損失'], ['total_loss_db', '総損失']].filter(([key]) => finite(b[key])).map(([key, label]) => `${label} ${b[key].toFixed(2)} dB`).join(' / ');
  }
  return {VERSION, MODELS, DIFFRACTION_ENGINES, diffractionId, diffractionLabel, CLUTTER, SETTINGS, copy, stable, unwrapField, encodeField, modelId, defaults, newFieldDefaults, preparePrediction, ensure, validateVersions, defaultClutter, clutterIssue, settingsSnapshot, policyMatches, activeInput, preflight, requireReady, sourceLabel, summary, reasonLabel, lossText};
});
