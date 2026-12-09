/* Single-station field observations share the coverage map. Importing never
 * creates network roles/demand or runs terrain prediction. Saved runs are
 * immutable; workspace files retain only verified server references. */
(function(root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.AFPSurveyOverlayModel = api;
})(typeof globalThis === 'object' ? globalThis : this, function() {
  'use strict';
  const modes = ['lora', 'esp_now', 'esp_now_lr'];
  const names = {lora: 'LoRa', esp_now: 'ESP-NOW', esp_now_lr: 'ESP-NOW LR'};
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const located = row => finite(row?.lat) && finite(row?.lon);
  const rowId = row => row.row_id || `${row.radio_mode}:${row.seq}`;
  function rowsFor(report, mode) { return (report?.rows || []).filter(row => row.radio_mode === mode); }
  function countRows(rows) {
    const counts = {total: rows.length, SUCCESS: 0, TIMEOUT: 0, TX_ERROR: 0, TX_REJECTED: 0, positioned: 0};
    for (const row of rows) {
      if (Object.hasOwn(counts, row.result)) counts[row.result]++;
      if (located(row)) counts.positioned++;
    }
    counts.known = counts.SUCCESS + counts.TIMEOUT;
    counts.success_pct = counts.known ? 100 * counts.SUCCESS / counts.known : null;
    return counts;
  }
  function sameSource(a, b) {
    if (!a || !b) return null;
    return a.id === b.id && ['lat', 'lon', 'antenna_m'].every(key => finite(a[key]) && finite(b[key]) && Math.abs(a[key] - b[key]) < 1e-9);
  }
  function frequencies(report, mode) {
    return [...new Set(rowsFor(report, mode).map(row => row.frequency_mhz).filter(finite))];
  }
  function conditionMessages(report, context, mode) {
    if (!report) return [];
    const messages = [], source = sameSource(report.source, context?.source);
    if (source === false) messages.push('測定時の固定局と、表示・計算対象の地点または高さが異なります。実測は測定時の条件のままです。');
    if (!report.source) messages.push('測定時の固定局は未関連付けです。実測点・経路を表示しています。');
    else if (!context?.source) messages.push('予測対象の地点が選ばれていません。実測は保存した固定局の条件で表示しています。');
    if (context?.active) {
      const profile = context.displayedProfile;
      if (!profile) messages.push('背景は複数方式の集計です。実測は選択した一方式を表示しています。');
      else if (profile.technology !== mode) messages.push('背景の予測と実測の通信方式が異なります。');
      else {
        const values = frequencies(report, mode);
        if (values.some(value => Math.abs(value - profile.settings.frequency_mhz) > .01)) {const f=profile.settings.frequency_mhz,same=values.every(v=>((v>=900&&v<=930&&f>=900&&f<=930)||(v>=2400&&v<=2500&&f>=2400&&f<=2500)));messages.push(`${same?'参考（同じ周波数帯）':'周波数の違い'}：予測 ${f} MHz / 実測 ${values.join('・')} MHz。厳密な比較では測定周波数を反映できます。`);}
      }
    }
    return messages;
  }
  function validateReference(value) {
    return value && /^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}$/.test(value.run_id || '')
      && /^[a-f0-9]{64}$/.test(value.report_sha256 || '');
  }
  function joinPredictions(report, prediction, sourceReference) {
    if (prediction?.schema !== 'afp-observation-predictions-v2' || !Array.isArray(prediction.rows) || prediction.rows.length > 4000) throw Error('未対応の地点予測形式です。');
    const ref = prediction.source_ref;
    if (!ref || ref.run_id !== sourceReference.run_id || ref.report_sha256 !== sourceReference.report_sha256) throw Error('地点予測が別の実測を参照しています。');
    const ids = new Set(report.rows.map(rowId)), byId = new Map();
    for (const row of prediction.rows) {
      if (!ids.has(row.row_id) || byId.has(row.row_id) || !row.prediction || typeof row.prediction !== 'object') throw Error('地点予測の行参照が不正です。');
      const p = row.prediction;
      if (!p.unknown && (!finite(p.rssi_dbm) || !finite(p.distance_m))) throw Error('地点予測の数値が不正です。');
      byId.set(row.row_id, p);
    }
    return {...report, rows: report.rows.map(row => ({...row, prediction: byId.get(rowId(row)) || {unknown: 'mode_not_evaluated'}})), prediction_context: prediction.prediction_context};
  }
  function trackSegments(report) {
    if (Array.isArray(report?.track_segments)) return report.track_segments;
    const segments = []; let segment = [], previous = null;
    for (const point of report?.track || []) {
      if (!Array.isArray(point) || !finite(point[0]) || !finite(point[1]) || !finite(point[2])) {
        if (segment.length) segments.push(segment);
        segment=[]; previous=null; continue;
      }
      if (previous && (point[2]-previous[2]>30000 || point[2]<previous[2])) {segments.push(segment);segment=[];}
      segment.push(point);previous=point;
    }
    if (segment.length) segments.push(segment);
    return segments;
  }
  function requestGate() {
    let generation = 0;
    return {advance: () => ++generation, owns: ticket => ticket === generation};
  }
  return {modes, names, finite, located, rowId, rowsFor, countRows, sameSource, frequencies, conditionMessages, validateReference, joinPredictions, trackSegments, requestGate};
});

(() => {
  'use strict';
  if (typeof document === 'undefined') return;
  const host = document.querySelector('#mrPanel > .body');
  if (!host) return;
  const model = window.AFPSurveyOverlayModel, el = id => document.getElementById(id);
  const panel = document.createElement('details');
  panel.id = 'soPanel'; panel.className = 'so-panel';
  panel.innerHTML = `<summary>実測を重ねる <span class="small">固定局一つと測定ログから</span></summary>
    <p class="small">Field SurveyのZIPを選び、測定記録を地図へ重ねます。実測だけでも開けます。</p>
    <div class="so-fields"><label>測定ログ（ZIP・8 MBまで）<input id="soFile" type="file" accept=".zip,application/zip"></label>
    <label>測定セッション<select id="soSession" disabled><option value="">ZIPを選んでください</option></select></label></div>
    <p id="soPreview" class="small"></p>
    <label>測定した固定局の地点<select id="soSource"><option value="">未関連付け（実測だけを見る）</option></select></label>
    <details class="so-conditions"><summary>測定の補足・稼働状態</summary>
      <p class="small">選んだ地点と高さを測定時の条件として保存します。機器IDだけで実験時の設置場所は確定しません。</p>
      <label>測定中の固定局の稼働<select id="soOperating"><option value="unknown">未確認</option><option value="confirmed_on">稼働を確認した</option><option value="possibly_off">停止していた可能性がある</option></select></label>
    </details>
    <div class="coverage-actions"><button id="soImport" class="primary" type="button" disabled>実測を重ねる</button><button id="soSaved" type="button">保存した実測を開く</button></div>
    <div id="soSavedControls" class="so-fields" hidden><label>保存済みの実測<select id="soSavedList"></select></label><button id="soOpenSaved" type="button">選んだ実測を開く</button></div>
    <p id="soStatus" class="status" role="status">通信網の役割や通信量を設定せずに読み込めます。</p>
    <div id="soResult" hidden><p id="soSummary" class="so-summary"></p><p id="soSnapshot" class="small"></p>
      <details class="so-conditions"><summary>記録された条件・地点ごとの予測</summary>
        <p id="soRecorded" class="small"></p><p id="soProvenance" class="small"></p><p id="soPredictionContext" class="small"></p>
        <p class="small">測定時の地点が未関連付け、または指定を直したい場合は、上の「測定した固定局の地点」と稼働状態を選んで保存できます。</p>
        <button id="soBind" type="button">測定時の地点・稼働状態を関連付ける</button>
        <div class="coverage-actions"><button id="soUseFrequency" type="button">測定周波数を予測の入力に反映</button><button id="soPredict" type="button">作業中の配置で実測地点を予測</button></div>
        <p id="soPredictionInput" class="small"></p>
        <p class="small">地点予測は選択中の方式で計算し、別の評価結果として保存します。送信出力は予測プロファイルの仮定を使います。</p>
      </details>
      <div class="coverage-actions"><button id="soDownload" type="button">実測・評価JSONを保存</button><button id="soClear" type="button">実測の表示を閉じる</button></div>
    </div>`;
  host.insertBefore(panel, el('mrOutput'));
  const launch = document.createElement('button'); launch.id = 'soLaunch'; launch.type = 'button'; launch.textContent = '実測を重ねる';
  const launchActions = document.createElement('div'); launchActions.className = 'coverage-actions'; launchActions.append(launch); host.insertBefore(launchActions,panel);
  const toolbar = document.createElement('div'); toolbar.id = 'soMapTools'; toolbar.className = 'mapfooter so-map-tools'; toolbar.hidden = true;
  toolbar.innerHTML = `<div class="so-map-controls"><label>実測の方式<select id="soMode"></select></label><label class="check"><input id="soShow" type="checkbox" checked>実測点</label><label class="check"><input id="soTrack" type="checkbox" checked>測定経路</label><button id="soFit" type="button">実測範囲を表示</button><button id="soReturn" type="button">実測の記録・条件</button></div>
    <p id="soMapSummary" class="small"></p><p id="soMismatch" class="small" role="status"></p>
    <div class="so-legend small"><span class="so-success">● 往復成功</span><span class="so-timeout">× 応答なし</span><span class="so-error">◆ 送信エラー</span><span>経路の線は測位記録です。測定のない場所の通信結果は補間しません。</span></div>`;
  map.closest('.mapwrap').after(toolbar);
  const inspector = document.createElement('section'); inspector.id = 'soInspector'; inspector.className = 'body so-inspector'; inspector.hidden = true;
  inspector.innerHTML = '<div class="so-detail-head"><h3>選んだ実測地点</h3><button id="soDeselect" type="button">選択を解除</button></div><p id="soPointHeading" class="small"></p><dl id="soPointValues" class="so-point-values"></dl><p id="soPointNote" class="small"></p>';
  map.closest('section').append(inspector);
  const canvas = document.createElement('canvas'); canvas.id = 'soCanvas'; canvas.className = 'coverage-layer'; canvas.style.zIndex = '3'; canvas.style.display = 'none'; canvas.setAttribute('aria-hidden', 'true'); map.insertBefore(canvas, overlay);
  const style = document.createElement('style');
  style.textContent = `.so-panel{border:1px solid var(--line);border-radius:8px;padding:13px;margin:14px 0;background:#f8faf8}.so-panel>summary{font-size:14px}.so-panel>summary .small{font-weight:400;margin-left:8px}.so-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;align-items:end}.so-panel input[type=file]{font-size:12px}.so-conditions{margin-top:12px}.so-summary{font-weight:600;font-size:13px}.so-map-controls{display:flex;gap:12px;flex-wrap:wrap;align-items:center}.so-map-controls>label:first-child{display:flex;gap:6px;align-items:center}.so-map-controls select{width:auto;min-width:140px;margin:0}.so-map-tools{display:block;background:#fafcf9}.so-map-tools p{margin:7px 0}.so-legend{display:flex;gap:12px;flex-wrap:wrap}.so-success{color:#176c58}.so-timeout{color:#a63f34}.so-error{color:#9a6317}.so-detail-head{display:flex;justify-content:space-between;gap:12px;align-items:center}.so-detail-head h3{margin:0}.so-inspector{border-top:1px solid var(--line);background:#f8faf8}.so-point-values{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:8px 0}.so-point-values>div{padding:8px;border:1px solid var(--line);border-radius:6px;background:white}.so-point-values dt{font-size:11px;color:var(--muted)}.so-point-values dd{font-size:13px;margin:4px 0 0;font-weight:600}#soMismatch{color:#986018}#soRecorded,#soPredictionInput,#soPredictionContext{white-space:pre-wrap}@media(max-width:650px){.so-fields{grid-template-columns:1fr}.so-point-values{grid-template-columns:repeat(2,minmax(0,1fr))}}`;
  document.head.append(style);

  let archive = null, sessions = [], run = null, predictionRun = null, joinedReport = null, selectedRow = null, sourceChoices = new Map(), sourcesKey = '', working = false;
  const gate = model.requestGate(), copy = value => JSON.parse(JSON.stringify(value));
  let predictionGeneration = 0, lastPredictionKey = null;
  const viewedReport = () => joinedReport || run?.report;
  function predictionInputKey() {
    const c = context();
    return window.AFPEnvironment.stable([cfg?.nodes?.map(n => [n.id,n.lat,n.lon,n.antenna_m]), cfg?.geography, window.AFPEnvironment.activeInput(cfg), c.draftSource?.id, c.draftReceiverAntennaM ?? c.receiverAntennaM, eligibleProfiles()]);
  }
  function observePredictionInputs() {
    let key; try { key = predictionInputKey(); } catch(_) { key = null; }
    if (key !== lastPredictionKey) { lastPredictionKey = key; predictionGeneration++; }
  }
  function setPredictions(value) {
    if (!run || !model.validateReference(value)) throw Error('地点予測の保存参照が不正です。');
    joinedReport = model.joinPredictions(run.report, value.report, run); predictionRun = value;
    renderReport(); drawCoverage();
  }

  const modesIn = report => model.modes.filter(mode => report.rows.some(row => row.radio_mode === mode));
  const context = () => window.AFPCoverage?.overlayContext?.() || {};
  const mode = () => el('soMode').value;
  const format = (value, digits = 1, unit = '') => model.finite(value) ? value.toFixed(digits) + unit : '—';
  const when = value => {
    if (!value) return '時刻記録なし';
    const date = new Date(value);
    return Number.isNaN(date.valueOf()) ? '時刻形式を確認' : new Intl.DateTimeFormat('ja-JP', {year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'}).format(date);
  };
  const resultNames = {SUCCESS:'往復成功', TIMEOUT:'応答なし', TX_ERROR:'送信エラー', TX_REJECTED:'送信受付なし'};
  function info(message, kind = '') { el('soStatus').textContent = message; el('soStatus').className = 'status' + (kind ? ' ' + kind : ''); }
  function sourceCopy(source) {
    return source ? {id:source.id,label:source.label || '',lat:source.lat,lon:source.lon,antenna_m:source.antenna_m ?? 2} : null;
  }
  function populateSources(selectContext = false) {
    const c = context(), choices = new Map();
    if (run?.report.source) choices.set('measured', sourceCopy(run.report.source));
    if (c.active && c.source) choices.set('frozen', sourceCopy(c.source));
    for (const node of cfg?.nodes || []) choices.set('node:' + node.id, sourceCopy(node));
    const signature = JSON.stringify([...choices]), previous = el('soSource').value;
    if (signature !== sourcesKey) {
      sourcesKey = signature; sourceChoices = choices;
      el('soSource').replaceChildren(new Option('未関連付け（実測だけを見る）',''), ...[...choices].map(([key, value]) => new Option(`${key === 'frozen' ? '表示中の予測地点：' : key === 'measured' ? '測定時に保存した地点：' : ''}N${value.id} ${value.label} / ${value.antenna_m} m`, key)));
      el('soSource').value = choices.has(previous) ? previous : '';
    }
    if (selectContext) {
      const candidate = c.active ? 'frozen' : 'node:' + c.source?.id;
      el('soSource').value = choices.has(candidate) ? candidate : '';
    }
  }
  function selectedSession() { return sessions.find(session => session.key === el('soSession').value); }
  function renderPreview() {
    const s = selectedSession();
    el('soPreview').textContent = s ? `${when(s.first_utc)} 〜 ${s.last_utc ? when(s.last_utc) : '終了時刻記録なし'} / ${(s.modes || []).map(m => model.names[m]).join('・')} / ${s.counts.total}件（位置あり ${s.counts.positioned}件） / ${s.complete ? '正常終了を記録' : '正常終了は未確認'}` : '';
    updateAvailability();
  }
  function eligibleProfiles() {
    const c = context(), all = (c.profiles || []).filter(p => p.technology === mode()), chosen = (c.selectedProfiles || []).filter(p => p.technology === mode());
    if (chosen.length === 1) return chosen;
    if (all.length === 1) return all;
    return [];
  }
  function updateAvailability() {
    const blocked = busy || working, present = !!run;
    el('soFile').disabled = blocked;
    el('soSession').disabled = blocked || sessions.length === 0;
    el('soSource').disabled = blocked;
    el('soOperating').disabled = blocked;
    el('soImport').disabled = blocked || !archive || !selectedSession();
    el('soSaved').disabled = blocked;
    el('soOpenSaved').disabled = blocked || !el('soSavedList').value;
    el('soPredict').disabled = blocked || !present || !context().draftSource || eligibleProfiles().length !== 1;
    el('soBind').disabled = blocked || !present || !sourceChoices.has(el('soSource').value);
    el('soUseFrequency').disabled = blocked || !present;
    el('soDownload').disabled = !present;
  }
  function active() {
    const tool = window.AFPTools?.current?.();
    return !!run && context().rangeMode === 'profiles' && !map.classList.contains('np-active')
      && !window.AFPNetwork?.isPreviewing?.() && (tool == null || tool === 'coverage');
  }
  function successText(counts) {
    const c = counts;
    return `往復成功 ${c.SUCCESS} / ${c.known} 試行${c.success_pct == null ? '' : ` (${c.success_pct.toFixed(1)}%)`}・応答なし ${c.TIMEOUT}・送信エラー ${c.TX_ERROR + c.TX_REJECTED}`;
  }
  function recordedText() {
    if (!run) return '';
    const r = run.report.recorded_profiles?.[mode()] || {}, freq = model.frequencies(run.report, mode());
    const parts = [model.names[mode()], (freq.length ? freq : [r.frequency_mhz]).filter(model.finite).join(' / ') + ' MHz'];
    if (model.finite(r.sf)) parts.push('SF ' + r.sf);
    if (model.finite(r.bw_khz)) parts.push('BW ' + r.bw_khz + ' kHz');
    if (r.tx_setting_dbm != null) parts.push('測定側の記録されたTX設定 ' + r.tx_setting_dbm + ' dBm');
    if (r.tx_setting_source) parts.push('出所：' + r.tx_setting_source);
    return parts.join(' / ');
  }
  function renderReport() {
    populateSources(); el('soResult').hidden = !run;
    if (!run) { toolbar.hidden = true; inspector.hidden = true; updateAvailability(); return; }
    const report = run.report, c = context(), rows = model.rowsFor(report, mode()), counts = model.countRows(rows);
    const title = `${model.names[mode()]} / ${successText(counts)}`;
    el('soSummary').textContent = title;
    el('soMapSummary').textContent = `${title} / 位置あり ${counts.positioned}件・位置なし ${counts.total - counts.positioned}件`;
    const conditionNotes=model.conditionMessages(report,c,mode());el('soMismatch').textContent=conditionNotes.join(' ');el('soMismatch').style.color=conditionNotes.every(x=>x.startsWith('参考（同じ周波数帯）'))?'var(--muted)':'';
    const source = report.source;
    el('soSnapshot').textContent = `${report.session_key || ''} / ${report.normal_completion_confirmed ? '正常終了を記録' : '正常終了は未確認'}。` + (source ? ` 測定時の地点：N${source.id} ${source.label || ''} / ${format(source.lat,6)}, ${format(source.lon,6)} / 高さ ${source.antenna_m} m。` : ' 測定時の固定局は未関連付けです。');
    el('soRecorded').textContent = recordedText();
    const operating = report.source_operating_state || 'unknown';
    el('soProvenance').textContent = `固定局の稼働：${{confirmed_on:'稼働を確認した（取り込み時の指定）',possibly_off:'停止していた可能性がある',unknown:'未確認'}[operating] || '未確認'}。応答なしは往復試験の結果です。数値のRSSIに置き換えません。TXの設定値・ドライバ上限は実測RF出力ではありません。`;
    const prediction = report.prediction_context;
    el('soPredictionContext').textContent = !prediction ? '実測地点の予測はまだ計算していません。背景地図は格子中心の予測です。' : `地点予測：保存時の配置・環境条件による評価。現在の入力を変更しても保存値は変わりません。${prediction.source_matches_measurement === true ? '関連付けた測定時の地点・高さと一致します。' : prediction.source_matches_measurement === false ? '測定時とは異なる配置案です。過去の実測との誤差は算出しません。' : '測定時の地点が未関連付けのため、過去の実測との誤差は算出しません。'}`;
    const profile = eligibleProfiles()[0], current = c.draftSource;
    el('soPredictionInput').textContent = current && profile ? `次の地点予測：作業中の N${current.id} ${current.label || ''} / 高さ ${current.antenna_m ?? 2} m → ${c.draftReceiverAntennaM ?? c.receiverAntennaM} m / ${profile.id} / ${profile.settings.frequency_mhz} MHz / TX仮定 ${profile.settings.tx_dbm} dBm。表示中の背景が保存済みの条件であれば、別の評価になります。` : '地点予測には、作業中の基準地点と、この方式のプロファイルを一つ選んでください。';
    toolbar.hidden = !active(); renderPoint(); updateAvailability();
  }
  function metric(label, value) {
    const row = document.createElement('div'), name = document.createElement('dt'), text = document.createElement('dd');
    name.textContent = label; text.textContent = value; row.append(name,text); el('soPointValues').append(row);
  }
  function renderPoint() {
    const row = viewedReport()?.rows.find(value => model.rowId(value) === selectedRow);
    inspector.hidden = !active() || !el('soShow').checked || !row || row.radio_mode !== mode();
    if (inspector.hidden) return;
    el('soPointHeading').textContent = `${model.names[row.radio_mode]} / ${when(row.utc)} / 経過 ${format(row.elapsed_ms / 1000,1,'秒')} / ${model.rowId(row)}`;
    el('soPointValues').replaceChildren();
    metric('試験結果', resultNames[row.result] || row.result);
    metric('固定局 → 測定側 RSSI', format(row.downlink_rssi_dbm,1,' dBm'));
    metric('測定側 → 固定局 RSSI', format(row.uplink_rssi_dbm,1,' dBm'));
    metric('往復時間', format(row.rtt_ms,1,' ms'));
    metric('位置', model.located(row) ? `${format(row.lat,6)}, ${format(row.lon,6)}` : '位置記録なし');
    metric('GNSS高度', format(row.alt_m,1,' m'));
    const p = row.prediction;
    let note = row.result === 'TIMEOUT' ? '応答なしだけでは、片方向の電波到達や固定局の稼働状態は確定できません。' : '';
    if (p && !p.unknown) {
      metric('地点予測 RSSI（仮説）', format(p.rssi_dbm,1,' dBm'));
      metric('予測の距離', format(p.distance_m,0,' m'));
      if (p.loss_breakdown) metric('予測の損失内訳', window.AFPEnvironment.lossText(p));
      const residual = p.observed_minus_hypothesis_db?.down;
      if (model.finite(residual) && viewedReport().prediction_context?.source_matches_measurement === true) metric('固定局 → 測定側：実測 − 仮説', format(residual,1,' dB'));
      note += ' 地点予測は保存時の条件です。送信出力・アンテナ条件の仮定を含み、受信できた試行だけにRSSIがあります。';
    } else if (p?.unknown) note += ' 地点予測なし：' + ({missing_coordinates:'位置記録なし',profile_frequency_mismatch:'測定と予測の周波数が異なる',dem_unavailable:'地形データなし',separation_under_1m:'基準点に近すぎる',mode_not_evaluated:'この方式は未評価',recorded_frequency_unknown:'測定時の周波数が不明',outside_field_extent:'地形計算範囲の外'}[p.unknown] || window.AFPEnvironment.reasonLabel(p.unknown)) + '。';
    else note += ' この実測地点の予測は未計算です。背景は格子中心の予測なので、数値の差には使っていません。';
    el('soPointNote').textContent = note + ' GNSS高度とアンテナの地上高は別の量です。';
  }
  function strokePoint(ctx, row, x, y) {
    ctx.lineWidth = 2; ctx.strokeStyle = 'white';
    if (row.result === 'SUCCESS') { ctx.fillStyle = '#176c58'; ctx.beginPath(); ctx.arc(x,y,5,0,Math.PI*2); ctx.fill(); ctx.stroke(); }
    else if (row.result === 'TIMEOUT') {
      ctx.lineWidth = 5; ctx.beginPath(); ctx.moveTo(x-4,y-4);ctx.lineTo(x+4,y+4);ctx.moveTo(x-4,y+4);ctx.lineTo(x+4,y-4);ctx.stroke();
      ctx.strokeStyle = '#b2483a'; ctx.lineWidth = 2.5; ctx.stroke();
    } else { ctx.fillStyle = '#ad751b';ctx.beginPath();ctx.moveTo(x,y-6);ctx.lineTo(x+6,y);ctx.lineTo(x,y+6);ctx.lineTo(x-6,y);ctx.closePath();ctx.fill();ctx.stroke(); }
  }
  function draw() {
    const shown = active(), points = shown && el('soShow').checked, track = shown && el('soTrack').checked;
    canvas.style.display = points || track ? '' : 'none'; toolbar.hidden = !shown;
    if (!shown || !center) { inspector.hidden = true; return; }
    const w = map.clientWidth, h = map.clientHeight, dpr = Math.min(2,window.devicePixelRatio || 1);
    if (!w || !h) return;
    if (canvas.width !== Math.round(w*dpr) || canvas.height !== Math.round(h*dpr)) {canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}
    const ctx = canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    const report = viewedReport();
    if (track) {
      ctx.strokeStyle='#536b80';ctx.globalAlpha=.6;ctx.lineWidth=1.5;ctx.beginPath();
      for (const segment of model.trackSegments(report)) {
        let first=true;
        for (const p of segment) {
          if (!Array.isArray(p) || !model.finite(p[0]) || !model.finite(p[1])) {first=true;continue;}
          const [x,y] = screen(p[0],p[1]);
          if (first) ctx.moveTo(x,y); else ctx.lineTo(x,y);
          first=false;
        }
      }
      ctx.stroke();ctx.globalAlpha=1;
    }
    if (points) {
      const source=report.source, chosen=report.rows.find(row=>model.rowId(row)===selectedRow);
      if (source && model.located(chosen) && chosen.radio_mode===mode()) {
        const a=screen(source.lat,source.lon),b=screen(chosen.lat,chosen.lon);ctx.setLineDash([5,4]);ctx.strokeStyle='#34516b';ctx.lineWidth=1.5;ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();ctx.setLineDash([]);
      }
      for (const row of model.rowsFor(report,mode())) {
        if (!model.located(row)) continue;
        const [x,y]=screen(row.lat,row.lon);if (x < -10 || x > w+10 || y < -10 || y > h+10) continue;
        strokePoint(ctx,row,x,y);
        if (model.rowId(row)===selectedRow) {ctx.strokeStyle='#203b60';ctx.lineWidth=2;ctx.beginPath();ctx.arc(x,y,10,0,Math.PI*2);ctx.stroke();}
      }
      if (source && model.located(source)) {
        const [x,y]=screen(source.lat,source.lon);ctx.strokeStyle='#34516b';ctx.lineWidth=2;ctx.strokeRect(x-10,y-10,20,20);ctx.font='11px system-ui';ctx.fillStyle='#203b60';ctx.fillText('測定時 N'+source.id,x+14,y-12);
      }
    }
    renderPoint();
  }
  function fitReport() {
    if (!run) return;
    const points = viewedReport().rows.filter(model.located).map(row=>[row.lat,row.lon]);
    if (run.report.source) points.push([run.report.source.lat,run.report.source.lon]);
    if (!points.length) {info('位置情報のある測定がありません。測定件数と記録は保持しています。');return;}
    for (let z=18;z>=8;z--) {
      const projected=points.map(p=>project(p[0],p[1],z)),xs=projected.map(p=>p[0]),ys=projected.map(p=>p[1]);
      const l=Math.min(...xs),r=Math.max(...xs),t=Math.min(...ys),b=Math.max(...ys);
      if ((r-l<map.clientWidth*.82 && b-t<map.clientHeight*.78)||z===8) {zoom=z;center=unproject((l+r)/2,(t+b)/2,z);break;}
    }
    updateMap();
  }
  function setRun(value, {syncMode=true}={}) {
    if (!model.validateReference(value) || value.report?.schema !== 'afp-observation-overlay-v1' || !Array.isArray(value.report.rows) || value.report.rows.length>4000) throw Error('保存済み実測の形式を確認してください。');
    const modes=modesIn(value.report);if (!modes.length) throw Error('表示できる通信方式がありません。');
    const old=mode(), displayed=context().displayedProfile?.technology;
    run=value;predictionRun=null;joinedReport=null;selectedRow=null;
    populateSources();el('soSource').value=run.report.source?'measured':'';
    el('soOperating').value=['unknown','confirmed_on','possibly_off'].includes(run.report.source_operating_state)?run.report.source_operating_state:'unknown';
    el('soMode').replaceChildren(...modes.map(m=>new Option(model.names[m],m)));
    el('soMode').value=modes.includes(displayed)?displayed:modes.includes(old)?old:modes[0];
    el('soShow').checked=true;
    if (syncMode) window.AFPCoverage?.selectTechnology?.(mode());
    renderReport();drawCoverage();
  }
  async function perform(message, action, success) {
    if (busy || working) return false;
    const ticket=gate.advance();working=true;setBusy(true);info(message);
    try { const response=await action();if (!gate.owns(ticket)) return false;await success(response);return true; }
    catch (error) {if (gate.owns(ticket)) info(error.message || '読み込みに失敗しました。','error');return false;}
    finally {working=false;setBusy(false);updateAvailability();}
  }
  async function previewFile() {
    const file=el('soFile').files[0];if (!file || busy || working) return;
    archive=null;sessions=[];el('soSession').replaceChildren(new Option('測定記録を確認しています…',''));el('soPreview').textContent='';updateAvailability();
    await perform('測定記録を確認しています…', async()=>{
      if (!file.size || file.size>8_000_000) throw Error('ZIPは8 MB以下にしてください。');
      const bytes=new Uint8Array(await file.arrayBuffer());let binary='';
      for(let i=0;i<bytes.length;i+=32768)binary+=String.fromCharCode(...bytes.subarray(i,i+32768));
      const encoded=btoa(binary), response=await covPost('/api/observation/overlay-preview',{zip:encoded});
      return {encoded,response};
    }, ({encoded,response})=>{
      archive=encoded;sessions=response.sessions;
      el('soSession').replaceChildren(...sessions.map(s=>new Option(`${when(s.first_utc)} / ${(s.modes || []).map(m=>model.names[m]).join('・')} / ${s.counts.total}件 / ${s.key}`,s.key)));
      populateSources(true);renderPreview();info(`${sessions.length}件の測定が見つかりました。重ねる測定と固定局の地点を選んでください。`);
    });
    el('soFile').value='';
  }
  async function importSession() {
    const session=selectedSession();if (!session || !archive) return;
    const request={zip:archive,session_key:session.key,source:copy(sourceChoices.get(el('soSource').value)||null),source_operating_state:el('soOperating').value};
    await perform('実測を取り込んでいます…',()=>covPost('/api/observation/overlay-import',request),response=>{
      setRun(response);fitReport();info('実測を重ねました。地図の点を選ぶと、その試行の結果を確認できます。','ok');
    });
  }
  async function openSaved(id) {
    if (!id) return false;
    return perform('保存した実測を開いています…',()=>covPost('/api/observation/overlay-open',{run_id:id}),response=>{
      setRun(response);fitReport();info('保存時の実測と条件を開きました。予測は自動で再計算していません。','ok');
    });
  }
  async function evaluatePoints() {
    if (!run) return;
    let request;
    try {
      const c=context(),source=c.draftSource,profiles=eligibleProfiles();
      if (!source || profiles.length!==1) throw Error('作業中の基準地点と、この方式のプロファイルを一つ選んでください。');
      request={run_id:run.run_id,report_sha256:run.report_sha256,config:makeConfig(false),source_id:source.id,antenna_m:c.draftReceiverAntennaM ?? c.receiverAntennaM,profiles:copy(profiles)};
      request.config=window.AFPEnvironment.preparePrediction(request.config,profiles);
      window.AFPEnvironment.requireReady(request.config,profiles,{sourceIds:[source.id],receiver:true});
    } catch(error) {info(error.message,'error');return;}
    observePredictionInputs(); const generation = predictionGeneration, sourceReference = run;
    await perform('選んだ方式の実測地点で予測しています…',()=>covPost('/api/observation-overlay/predict',request),response=>{
      observePredictionInputs();
      if (sourceReference !== run || generation !== predictionGeneration) { info('計算中に条件が変わりました。保存した地点予測は現在の入力に適用していません。'); return; }
      setPredictions(response);info('元の実測を保持し、地点予測を別の評価結果として保存しました。','ok');
    });
  }
  async function bindSource() {
    if (!run) return;
    const request={run_id:run.run_id,report_sha256:run.report_sha256,source:copy(sourceChoices.get(el('soSource').value)||null),source_operating_state:el('soOperating').value};
    await perform('測定時の地点を関連付けています…',()=>covPost('/api/observation/overlay-bind',request),response=>{
      setRun(response,{syncMode:false});info('指定した地点・稼働状態を、別の実測記録として保存しました。地点予測は必要に応じて再計算してください。','ok');
    });
  }
  function clear({quiet=false}={}) {
    gate.advance();archive=null;sessions=[];run=null;predictionRun=null;joinedReport=null;selectedRow=null;
    el('soSession').replaceChildren(new Option('ZIPを選んでください',''));el('soPreview').textContent='';el('soMode').replaceChildren();
    renderReport();draw();if (!quiet) info('実測の表示を閉じました。保存した記録は「保存した実測を開く」から戻せます。');
  }
  function open({sourceId}={}) {
    if (window.AFPCoverage?.open(sourceId,'profiles')===false) return false;
    panel.open=true;populateSources(true);renderReport();panel.scrollIntoView({block:'nearest'});return true;
  }
  function captureDisplay() {
    if (!run) return null;
    return {run_id:run.run_id,report_sha256:run.report_sha256,show:el('soShow').checked,track:el('soTrack').checked,mode:mode(),selectedRowId:selectedRow,expanded:panel.open};
  }
  function capturePredictions() {
    return predictionRun ? {run_id: predictionRun.run_id, report_sha256: predictionRun.report_sha256} : null;
  }
  async function restorePredictions(value) {
    if (!value) { predictionRun = null; joinedReport = null; renderReport(); return true; }
    if (!run || !model.validateReference(value)) throw Error('地点予測の参照を確認してください。');
    const ticket = gate.advance(), sourceReference = run;
    const response = await covPost('/api/observation-overlay/prediction-open', {run_id:value.run_id,report_sha256:value.report_sha256});
    if (!gate.owns(ticket) || run !== sourceReference) return false;
    if (response.report_sha256 !== value.report_sha256) throw Error('保存された地点予測の内容が一致しません。');
    setPredictions(response); return true;
  }
  async function restoreDisplay(value) {
    const ticket=gate.advance();
    if (!value) {clear({quiet:true});return true;}
    if (!model.validateReference(value)) {clear({quiet:true});info('作業に保存された実測への参照を確認できません。','error');return false;}
    try {
      const response=await covPost('/api/observation/overlay-open',{run_id:value.run_id,report_sha256:value.report_sha256});
      if (!gate.owns(ticket)) return false;
      if (response.report_sha256!==value.report_sha256) throw Error('保存された実測の内容が一致しません。');
      setRun(response,{syncMode:false});
      if (modesIn(run.report).includes(value.mode)) el('soMode').value=value.mode;
      el('soShow').checked=value.show===true;el('soTrack').checked=value.track===true;panel.open=value.expanded===true;
      selectedRow=viewedReport().rows.some(row=>model.rowId(row)===value.selectedRowId)?value.selectedRowId:null;
      window.AFPCoverage?.showMeasuredOnly?.();
      renderReport();drawCoverage();info('作業に保存した実測への参照を確認して開きました。','ok');return true;
    } catch(error) {
      if (gate.owns(ticket)) {run=null;selectedRow=null;renderReport();draw();info('実測を復元できません：'+error.message,'error');}
      return false;
    }
  }
  el('soFile').onchange=previewFile;el('soSession').onchange=renderPreview;el('soImport').onclick=importSession;
  el('soSource').onchange=updateAvailability;
  el('soSaved').onclick=()=>perform('保存した実測を確認しています…',()=>covPost('/api/observation/overlay-list',{}),response=>{
    const records=response.reports || [];el('soSavedList').replaceChildren(...records.map(r=>new Option(`${when(r.first_utc)} / ${r.session_id} / ${r.summary?.total ?? r.counts?.total ?? ''}件 / ${r.run_id}`,r.run_id)));el('soSavedControls').hidden=false;info(records.length?`${records.length}件の保存済み実測`:'保存した実測はまだありません。');
  });
  el('soOpenSaved').onclick=()=>openSaved(el('soSavedList').value);el('soSavedList').onchange=updateAvailability;
  el('soPredict').onclick=evaluatePoints;
  el('soBind').onclick=bindSource;
  launch.onclick=()=>open({});
  el('soUseFrequency').onclick=()=>{
    if (!run) return;
    try {const recorded=run.report.recorded_profiles?.[mode()];if(!model.finite(recorded?.frequency_mhz))throw Error('この方式の測定周波数を一つに確定できません。記録された条件を確認してください。');const changed=window.AFPCoverage?.useObservationSettings?.(run.report.recorded_profiles,mode());renderReport();info(changed?'選択方式の記録周波数を反映しました。既存の予測は変更しません。':'周波数の変更はありません。');}
    catch(error){info(error.message,'error');}
  };
  el('soMode').onchange=()=>{selectedRow=null;window.AFPCoverage?.selectTechnology?.(mode());renderReport();drawCoverage();};
  el('soShow').onchange=()=>{renderPoint();drawCoverage();};el('soTrack').onchange=()=>drawCoverage();
  el('soFit').onclick=()=>{window.AFPCoverage?.activate?.('profiles');window.AFPCoverage?.selectTechnology?.(mode());fitReport();};
  el('soReturn').onclick=()=>open({});el('soClear').onclick=()=>clear();el('soDeselect').onclick=()=>{selectedRow=null;renderPoint();drawCoverage();};
  el('soDownload').onclick=()=>{
    if (!run) return;const blob=new Blob([JSON.stringify(run.report,null,2)+'\n'],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='field-observation-'+run.run_id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),0);
  };
  const predictionDownload = document.createElement('button'); predictionDownload.type = 'button'; predictionDownload.textContent = '地点予測JSONを保存';
  el('soDownload').after(predictionDownload);
  predictionDownload.onclick = () => { if (!predictionRun) return info('地点予測を先に計算してください。'); const url=URL.createObjectURL(new Blob([JSON.stringify(predictionRun.report,null,2)+'\n'],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='observation-predictions-'+predictionRun.run_id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),0); };
  const beforeDraw=drawCoverage;drawCoverage=function(){beforeDraw();draw();};
  const beforeSelect=selectCoveragePoint;selectCoveragePoint=function(pos){
    if (!active() || !el('soShow').checked) return beforeSelect(pos);
    const [x,y]=screen(pos.lat,pos.lon);let closest=null,distance=12;
    for(const row of model.rowsFor(viewedReport(),mode())) {
      if(!model.located(row))continue;const [a,b]=screen(row.lat,row.lon),d=Math.hypot(a-x,b-y);
      if(d<distance){closest=row;distance=d;}
    }
    selectedRow=closest?model.rowId(closest):null;renderPoint();drawCoverage();
    if (!closest) return beforeSelect(pos);
    inspector.scrollIntoView({block:'nearest'});
  };
  const beforeBusy=setBusy;setBusy=function(value){beforeBusy(value);updateAvailability();};
  const beforeRefresh=refresh;refresh=function(){const result=beforeRefresh();observePredictionInputs();populateSources();renderReport();return result;};
  const beforeRead=readConfig;readConfig=function(...args){clear({quiet:true});return beforeRead(...args);};
  window.addEventListener('afp:coverage-change',()=>{
    const displayed=context().displayedProfile?.technology;
    if(run && displayed && modesIn(run.report).includes(displayed) && displayed!==mode()){el('soMode').value=displayed;selectedRow=null;}
    observePredictionInputs();renderReport();draw();
  });
  window.AFPSurveyOverlay={open,clear,reset:()=>clear({quiet:true}),captureDisplay,restoreDisplay,capturePredictions,restorePredictions,state:()=>({run_id:run?.run_id || null,report_sha256:run?.report_sha256 || null,mode:mode(),active:active(),selectedRowId:selectedRow})};
  populateSources();updateAvailability();
})();
