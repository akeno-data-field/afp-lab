/* Environment controls and section rendering use the same editable Field. */
(() => {
  'use strict';
  const api = window.AFPEnvironment, el = id => document.getElementById(id);
  const host = el('plannerWorkspace');
  if (!api || !host) return;
  const panel = document.createElement('details'); panel.id = 'environmentPanel'; panel.className = 'environment-panel';
  panel.innerHTML = `<summary>地形・周辺環境 <span id="envSummary"></span></summary>
    <fieldset id="envControls"><div class="environment-grid">
      <label>環境モデル<select id="envModel"></select></label>
      <label>地域環境プロファイル<select id="envAutoSource"></select></label><label id="envFixedDataset" hidden>固定リビジョン<select id="envDataset"></select></label>
    </div><p id="envAutoInfo" class="small"></p><details id="envRegionOptions"><summary>地域プロファイルのデータ構成</summary><p class="small">地面・地表面は選択した地域の対応ペア。建物・土地被覆はDSM推定と4モデルの到達範囲比較で自動準備します。</p><label><input id="envRegionBuilding" type="checkbox" checked> 建物：国土地理院 BldA（z16）</label><label><input id="envRegionLand" type="checkbox" checked> 土地被覆：ESA WorldCover 2021（10m）</label><p id="envRegionInfo" class="small"></p></details><details id="envQualitySettings"><summary>計算時の品質方針：<span id="envQualityLabel">Clamp（標準）</span></summary><label>自動取得データの品質方針<select id="envQualityMode"><option value="clamp-v1">Clamp（標準・標高逆転を補正）</option><option value="research-clamp-v1">上限付きClamp</option><option value="strict-v1">Strict（厳格）</option></select></label><div id="envQualityLimited" hidden><div class="environment-grid"><label>小差分の基準 (m)<input id="envQualitySmall" type="number" step="0.01" min="0.000001" max="100" value="0.1"></label><label>補正上限 (m)<input id="envQualityMax" type="number" step="0.01" min="0.000001" max="100" value="0.5"></label></div><label>採用理由<input id="envQualityReason" value="Limited correction for propagation estimate"></label></div><p class="small">ClampはDSMがDEMより低い場合にDEMまで補正します。元データ・欠測は変更しません。0.1mを超える補正は要注意として記録します。提供元の基準確認は省略しません。固定リビジョンの方針は変更されません。</p><p id="envQualityEvidence" class="small"></p></details><p id="envModelInfo" class="small"></p><details><summary>データの出典・詳細条件</summary><p id="envDataInfo" class="small"></p><label>回折計算方式（全モデル共通）<select id="envDiffraction"></select></label><p id="envDiffractionInfo" class="small"></p></details>
    <div id="envObstacleSection" hidden><details id="envFixedClassification"><summary>固定の障害物分類レイヤー（任意）</summary><p class="small">選択した固定リビジョンだけを利用します。未登録・未分類はDSMのみの仮説になります。取得・登録は環境データExplorerの「障害物分類」へ。</p><div id="envClassLayers"></div></details><label>分類不明の仮定<select id="envObstaclePolicy"><option value="generic">generic（既定・有限損失）</option><option value="unknown-as-hard">hard（感度分析）</option></select></label><p class="small">DSM上面は物体の材質を示しません。研究用仮説です。実アンテナ高は変更しません。</p></div>
    <div id="envClutterSection" hidden><div class="environment-grid">
      <label>周辺環境を設定する場所<select id="envSite"></select></label>
      <label>周辺の分類<select id="envClutterType"></select></label>
    </div><details id="envClutterValues"><summary>代表値・根拠（標準値から変更する場合）</summary><div class="environment-grid">
      <label>代表高さ R（地面から m）<input id="envReferenceHeight" type="number" min="0.01" step="0.1"></label>
      <label id="envStreetLabel">代表街路幅（m）<input id="envStreetWidth" type="number" min="0.01" step="0.1"></label>
      <label class="environment-wide">分類・代表値の根拠<input id="envClutterNote" maxlength="1000" placeholder="標準値、現地確認など"></label>
    </div></details><p id="envClutterBasis" class="small"></p>
    <p class="small">Rは計算用の代表高さです。実アンテナの高さは各機器の「設置高さ」で指定します。評価受信点の条件は到達範囲全体と移動実測で共用する仮定です。</p></div>
    <details id="envExtraSection" hidden><summary>既存の追加損失の扱い <span id="envExtraCount"></span></summary>
      <p class="small">既定は実効追加損失0 dB。機器・配線などの損失を維持する場合のみ根拠とともに指定します。元のプロファイル・保存済み結果は変更しません。</p><div id="envExtraRows"></div>
    </details></fieldset><p id="envAvailability" class="small" role="status"></p>
    <button type="button" id="envExplorer" class="primary">環境データを探す・取り込む</button>
    <button type="button" id="envReload">登録データ・利用可能な機能を更新</button>
    <details class="environment-compare" aria-labelledby="envCompareTitle"><summary id="envCompareTitle">研究用：同じ条件でモデルを比べる</summary>
      <p class="small">地面データ・配置・無線・実効追加損失を固定して、地形／DSM／P.2108／Obstacle-awareを別々に評価します。計算できないモデルも理由を残します。</p>
      <div class="environment-grid"><label>比較する対象<select id="envCompareTarget"><option value="coverage">選択方式の到達範囲</option><option value="network">現在案の接続性</option></select></label>
      <div><button type="button" id="envCompareConditions">到達範囲の基準局・方式・格子を設定</button></div></div>
      <div class="coverage-actions"><button type="button" id="envCompareRun" class="primary">同じ条件で4モデルを比較</button><button type="button" id="envCompareOpen">保存した比較を開く</button><input id="envCompareFile" type="file" accept=".json,application/json" hidden><button type="button" id="envCompareSave" disabled>モデル比較JSONを保存</button></div>
      <p id="envCompareStatus" class="small" role="status">範囲比較は到達範囲ツールで選んだ基準局・プロファイル・格子を使います。</p><p id="envCompareEngineInfo" class="small"></p><div id="envCompareResults" class="environment-compare-scroll"></div>
    </details>`;
  el('pwStatus').after(panel);
  let capabilities = null, datasets = [], classLayers = [], loadError = '', loading = false, siteChoice = '__receiver__', lastRows = '';
  let comparison=null,comparisonKey=null,comparisonGeneration=0,comparisonObservedKey=null,comparing=false;
  const modelDescriptions = {
    'fspl-dominant-knife-edge-v1': '地面DEMによる自由空間＋単一卓越回折の予測です。建物・樹木の高さは含みません。',
    'surface-dominant-knife-edge-v1': 'DEMを地面、DSMを遮蔽物上面として計算します。アンテナを屋根上へ自動で移動しません。樹冠下など上面だけでは判断できない場所は不明になります。',
    'terrain-p2108-height-v1': '地形の基礎計算とP.2108 §3.1の端点補正を組み合わせます。特定の建物の方角を表すモデルではありません。',
    'obstacle-aware-hybrid-v1':'DSMの高さと通過長を使い、選択した分類レイヤーで建物・植生を推定します。分類なしではgeneric等の仮説を使用します。欠測は不明のままです。',
  };
  function change(label, action) {
    try { editConfig(label, () => { api.ensure(cfg); action(cfg); }); render(); }
    catch(error) { el('envAvailability').textContent = error.message; }
  }
  function comparisonInputKey() {
    return api.stable([el('envCompareTarget').value,cfg?.geography,cfg?.nodes?.map(n=>[n.id,n.lat,n.lon,n.antenna_m]),cfg?.network,cfg?.network_profiles,cfg?.environment,cfg?.propagation,...['mrSource','mrRadius','mrSpacing','mrHeight','mrPickMode','mrSingleProfile','mrProfiles','step'].map(id=>el(id)?.value)]);
  }
  function observeComparisonInput(){const key=comparisonInputKey();if(key!==comparisonObservedKey){comparisonObservedKey=key;comparisonGeneration++;}}
  function downloadJSON(value,name){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)+'\n'],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),0);}
  function showModelComparison(report){
    if(report?.schema!=='afp-model-comparison-v1'||!['coverage','network'].includes(report.target)||!Array.isArray(report.results)||!report.results.length||report.results.length>4)throw Error('未対応のモデル比較形式です。');
    const seen=new Set();for(const result of report.results){if(!Object.hasOwn(api.MODELS,result.model_id)||seen.has(result.model_id)||!['complete','unavailable'].includes(result.state))throw Error('モデル比較の列が不正です。');seen.add(result.model_id);if(result.state==='complete'){if(report.target==='coverage'){window.AFPCoverage.validateReport(result.report);if(result.report.results.some(r=>r.plan.model!==result.model_id))throw Error('比較列と予測モデルが一致しません。');}else{window.AFPPlannerEvaluation.summarizeReport(result.report);if(result.report.plan.model!==result.model_id)throw Error('比較列と予測モデルが一致しません。');}}}
    if(report.results.some(r=>r.state==='unavailable'&&String(r.reason).includes('extra_loss_unconfirmed')))el('envExtraSection').open=true;
    comparison=report;el('envCompareEngineInfo').textContent='比較の保存条件：回折 '+api.diffractionLabel(report.request_snapshot?.field_document?.data);const container=el('envCompareResults');container.replaceChildren();const table=document.createElement('table'),head=document.createElement('thead'),body=document.createElement('tbody'),tr=document.createElement('tr');
    for(const label of ['方式・対象',...Object.values(api.MODELS)]){const th=document.createElement('th');th.textContent=label;tr.append(th);}head.append(tr);table.append(head,body);
    const ids=report.target==='coverage'?[...new Set(report.results.flatMap(r=>r.state==='complete'?r.report.results.map(v=>v.plan.radio_profile.id):[]))]:['current'];
    if(!ids.length)ids.push('unavailable');
    for(const id of ids){const row=document.createElement('tr'),title=document.createElement('th');title.textContent=report.target==='network'?'現在案の需要経路':id==='unavailable'?'評価状態':id;row.append(title);
      for(const model of Object.keys(api.MODELS)){const cell=document.createElement('td'),result=report.results.find(r=>r.model_id===model);if(!result)cell.textContent='未実行';else if(result.state==='unavailable'){const reason=typeof result.reason==='string'?result.reason:JSON.stringify(result.reason);cell.textContent='計算不可：'+(window.AFPCalculation?.describeError(reason,result.message)||api.reasonLabel(reason));}else if(report.target==='coverage'){const r=result.report.results.find(r=>r.plan.radio_profile.id===id);cell.textContent=r?`計算可能 ${r.summary.known} / 全 ${r.plan.cell_count}\n受信可能 ${r.summary.reachable} / 不明 ${r.diagnostics?.unknown??r.summary.unknown}${r.diagnostics ? '\n'+Object.entries(r.diagnostics.unknown_reasons).map(([k,v])=>api.reasonLabel(k)+': '+v).join(' / ')+' / 除外 '+r.diagnostics.excluded : ''}`:'この方式は未実行';}else{const v=result.report.summary;cell.textContent=`接続見込み ${v.predicted_feasible} / 需要 ${v.demand_count}\n不明 ${v.unknown} / 余裕不足 ${v.below_margin}\n互換経路なし ${v.no_compatible_route}`;}row.append(cell);}body.append(row);
    }
    const actions=document.createElement('tr');actions.append(document.createElement('th'));
    for(const model of Object.keys(api.MODELS)){const cell=document.createElement('td'),result=report.results.find(r=>r.model_id===model);if(result?.state==='complete'){const show=document.createElement('button');show.type='button';show.textContent='このモデルを地図で見る';show.onclick=()=>{try{if(report.target==='coverage')window.AFPCoverage.showComparisonReport(result.report);else window.AFPNetwork.openSavedReport(result.report);}catch(error){el('envCompareStatus').textContent=error.message;}};const save=document.createElement('button');save.type='button';save.textContent='個別結果を保存';save.onclick=()=>downloadJSON(result.report,model+'-'+report.target+'.json');cell.append(show,save);}actions.append(cell);}body.append(actions);container.append(table);el('envCompareSave').disabled=false;
  }
  el('envCompareTarget').onchange=()=>{observeComparisonInput();render();};
  el('envCompareConditions').onclick=()=>{if(el('envCompareTarget').value==='coverage')window.AFPCoverage.open(undefined,'profiles');else window.AFPNetwork.open();};
  el('envCompareRun').onclick=async()=>{
    if(busy||comparing)return;let generation,completionMessage='';
    try{const target=el('envCompareTarget').value,base=target==='coverage'?window.AFPCoverage.comparisonRequest():{config:window.AFPNetwork.configForNetwork(),profiles:api.copy(window.AFPNetwork.profiles())};base.config=api.preparePrediction(base.config,base.profiles,{force:true});if(target==='coverage')base.config=await prepareCoverage(base.config,base.coverage,base.profiles,{comparison:true});const request={...base,target,models:Object.keys(api.MODELS)};observeComparisonInput();generation=comparisonGeneration;const key=comparisonInputKey();comparing=true;setBusy(true);el('envCompareStatus').textContent='同じ入力から4モデルを順に計算しています…';const ready=await covPost('/api/environment/compare',{...request,preflight_only:true});const unavailable=ready.results.filter(r=>r.state!=='ready');if(unavailable.length){const notes=unavailable.map(r=>`${api.MODELS[r.model_id]}：${api.reasonLabel(r.reason)} / ${r.message||''}`).join('\n');completionMessage='計算前チェック：'+notes;if(!confirm(notes+'\n\n準備できたモデルだけを計算しますか？'))return;if(unavailable.length===ready.results.length){completionMessage='計算可能なモデルがありません。'+notes;return;}}observeComparisonInput();if(generation!==comparisonGeneration){completionMessage='事前確認中に入力が変更されました。再実行してください。';return;}el('envCompareStatus').textContent='事前確認完了。モデルを計算しています…';const response=await covPost('/api/environment/compare',request);observeComparisonInput();if(generation!==comparisonGeneration){completionMessage='計算中に条件が変わりました。保存した比較は現在案に適用していません。';return;}showModelComparison(response.report);comparisonKey=key;completionMessage='4モデルの結果を保存しました。計算不可の理由と不明点を含めて比較してください。';}
    catch(error){completionMessage='モデル比較を実行できません：'+error.message;}finally{comparing=false;setBusy(false);if(completionMessage)el('envCompareStatus').textContent=completionMessage;}
  };
  el('envCompareSave').onclick=()=>{if(comparison)downloadJSON(comparison,'environment-model-comparison.json');};
  el('envCompareOpen').onclick=()=>el('envCompareFile').click();el('envCompareFile').onchange=async()=>{const file=el('envCompareFile').files[0];if(!file)return;try{if(file.size>32*1024*1024)throw Error('モデル比較JSONは32 MB以下にしてください。');showModelComparison(JSON.parse((await file.text()).replace(/^\ufeff/,'')));comparisonKey=null;render();}catch(error){el('envCompareStatus').textContent=error.message;}finally{el('envCompareFile').value='';}};
  function getClutter() { return siteChoice === '__receiver__' ? cfg?.environment?.receiver_clutter : cfg?.environment?.sites?.[siteChoice]?.clutter; }
  function writeClutter(config, value) {
    if (siteChoice === '__receiver__') config.environment.receiver_clutter = value;
    else { config.environment.sites ||= {}; if (value) config.environment.sites[siteChoice] = {clutter: value}; else delete config.environment.sites[siteChoice]; }
  }
  function profiles() {
    const result = [], seen = new Set();
    function add(p) { if (!p?.settings || !p.id) return; const key = p.id + api.stable(p.settings); if (!seen.has(key)) { seen.add(key); result.push(p); } }
    for (const p of window.AFPNetwork?.profiles?.() || []) add(p);
    try { for (const p of JSON.parse(el('mrProfiles')?.value || '[]')) add(p); } catch(_) { /* Unapplied profile draft is validated in its editor. */ }
    const geo = cfg?.geography || {}, settings = {};
    for (const [id, key] of [['frequency','frequency_mhz'],['power','tx_dbm'],['sens','sensitivity_dbm'],['loss','extra_loss_db'],['gain','antenna_gain_db']]) settings[key] = Number.isFinite(el(id)?.valueAsNumber) ? el(id).valueAsNumber : geo[key];
    if (Object.values(settings).every(Number.isFinite)) add({id: '__default__', settings});
    return result;
  }
  function selectedDataset() { const g = cfg?.environment?.ground; return datasets.find(d => d.dataset_id === g?.dataset_id && d.revision_sha256 === g?.revision_sha256); }
  function modelCapability(model) { return (capabilities?.models || []).find(m => (m.id || m.model_id) === model); }
  function requireAvailable(config) {
    const model = api.modelId(config), capability = modelCapability(model);
    if (model !== 'fspl-dominant-knife-edge-v1' && (!capabilities || capability?.available === false)) throw Error(capability?.reason || 'この計算機能を利用できません。地形・周辺環境の状態を確認してください。');
  }
  function renderExtra() {
    const list = profiles().filter(p => p.settings.extra_loss_db !== 0), policies = cfg?.propagation?.extra_loss_policy || {};
    const key = api.stable([list, policies]);
    el('envExtraSection').hidden = !list.length;
    if (key === lastRows) return;
    lastRows = key; el('envExtraRows').replaceChildren(); el('envExtraCount').textContent = `${list.length}件`;
    for (const p of list) {
      const policy = policies[p.id], valid = api.policyMatches(policy, p.settings), row = document.createElement('div'); row.className = 'environment-loss-row';
      const title = document.createElement('p'); title.textContent = `${p.id === '__default__' ? '従来の単一LoRa条件' : p.id}：${p.settings.extra_loss_db} dB / ${p.settings.frequency_mhz} MHz / TX ${p.settings.tx_dbm} dBm`;
      const selectLabel = document.createElement('label'); selectLabel.textContent = '今回の評価での扱い'; const select = document.createElement('select');
      select.replaceChildren(new Option('0 dB（既定）', ''), new Option('機器・配線などの損失として維持', 'retain'), new Option('今回の計算では0 dBにする', 'omit')); select.value = valid ? policy.action : policy?.action==='retain'?'retain':'';
      const noteLabel = document.createElement('label'); noteLabel.textContent = '建物・樹木の補正ではない根拠'; const note = document.createElement('input'); note.maxLength = 1000; note.value = valid ? policy.note || '' : ''; note.placeholder = '例：ケーブルとコネクタの損失'; note.disabled = select.value !== 'retain';
      function save() { change('追加損失の扱いの変更', config => { config.propagation.extra_loss_policy ||= {}; if (!select.value) delete config.propagation.extra_loss_policy[p.id]; else config.propagation.extra_loss_policy[p.id] = {settings: api.settingsSnapshot(p.settings), action: select.value, basis: select.value === 'retain' ? 'non_clutter' : 'unspecified', note: note.value.trim()}; }); }
      select.onchange = save; note.onchange = save; selectLabel.append(select); noteLabel.append(note); row.append(title, selectLabel, noteLabel);
      if (policy?.action==='retain' && !valid) { const warning = document.createElement('p'); warning.className = 'small'; warning.textContent = 'プロファイルの数値が変わりました。扱いを選び直してください。'; row.append(warning); }
      el('envExtraRows').append(row);
    }
  }
  // The draft selects a provider, not a named AOI. The calculation receives
  // a concrete immutable revision, while the next calculation resolves anew.
  let managedSources=[], cacheNote=null, managedBusy=false;
  function inferredSource(config=cfg){
    const explicit=config?.planner?.environment_source_id;
    if(typeof explicit==='string'&&explicit)return explicit;
    const g=config?.environment?.ground;
    const d=datasets.find(x=>x.dataset_id===g?.dataset_id&&x.revision_sha256===g?.revision_sha256);
    const hashes=new Set((d?.source_assets||[]).map(a=>a.profile_sha256));
    const found=managedSources.find(s=>hashes.size===1&&hashes.has(s.profile_sha256));
    return found?.source_id||(g?.kind==='registered_dem'?'__manual__':'__default__');
  }
  function chosenQuality(config=cfg){
    const q=config?.planner?.environment_quality_policy;
    return q?api.copy(q):{id:'clamp-v1',small_m:.1,roundoff_epsilon_m:1e-6};
  }
  function renderQuality(){
    const q=chosenQuality(),mode=el('envQualityMode');mode.value=q.id;
    el('envQualityLabel').textContent=q.id==='clamp-v1'?'Clamp（標準）':q.id==='strict-v1'?'Strict':'上限付きClamp';
    el('envQualityLimited').hidden=q.id!=='research-clamp-v1';
    el('envQualitySmall').value=q.small_m??.1;el('envQualityMax').value=q.max_m??.5;el('envQualityReason').value=q.reason??'Limited correction for propagation estimate';
    const d=selectedDataset(),r=d?.quality_report,c=r?.counts;
    el('envQualityEvidence').textContent=c?`固定リビジョンの品質：${d.quality_policy?.id||'legacy strict'} / 有効 ${c.valid.toLocaleString()}セル / DSM<DEM ${(c.roundoff+c.small+c.warning+c.inconsistent).toLocaleString()}セル / 最大逆転 ${r.max_negative_difference_m.toFixed(3)}m${r.complete?'':'（品質検査は一部）'}`:'品質情報は登録後に確認できます。';
  }
  function saveQuality(){
    const id=el('envQualityMode').value;
    let q={id,roundoff_epsilon_m:1e-6};
    if(id==='clamp-v1')q.small_m=.1;
    if(id==='research-clamp-v1'){
      const small=el('envQualitySmall').valueAsNumber,max=el('envQualityMax').valueAsNumber,reason=el('envQualityReason').value.trim();
      if(!Number.isFinite(small)||!Number.isFinite(max)||small<1e-6||max<small||max>100||!reason){el('envAvailability').textContent='品質方針の基準・上限・理由を確認してください。';renderQuality();return;}
      q={...q,small_m:small,max_m:max,reason};
    }
    change('環境データ品質方針の変更',config=>{config.planner={...config.planner,environment_quality_policy:q};});
  }
  for(const id of ['envQualityMode','envQualitySmall','envQualityMax','envQualityReason'])el(id).onchange=saveQuality;
  function renderManaged(){
    renderQuality();
    const select=el('envAutoSource');if(!select)return;
    const id=inferredSource();const options=[new Option('自動選択（DSMでは提供元を確認）','__default__'),new Option('国土地理院 DEM（従来の随時取得）','__gsi__'),...managedSources.map(s=>new Option(s.label+'（4種類の地域プロファイル）',s.source_id)),new Option('詳細：登録済みリビジョンを固定','__manual__')];
    if(!options.some(o=>o.value===id))options.push(new Option(id+'（提供元を確認）',id));
    select.replaceChildren(...options);select.value=id;
    el('envFixedDataset').hidden=id!=='__manual__';
    const regional=!['__manual__','__gsi__'].includes(id),managed=window.AFPEnvironmentCache;
    el('envRegionOptions').hidden=!regional;el('envFixedClassification').hidden=regional;
    const chosen=managed.classificationSources(cfg,true);
    el('envRegionBuilding').checked=chosen.building===managed.CLASS_IDS.building;
    el('envRegionLand').checked=chosen.land_cover===managed.CLASS_IDS.land_cover;
    const frozen=cfg?.planner?.environment_regional_snapshot;
    const source=managedSources.find(s=>s.source_id===id);
    el('envRegionInfo').textContent=frozen&&source&&typeof frozen.snapshot_sha256==='string'&&Array.isArray(frozen.classification_layers)&&frozen.regional_profile_sha256===source.regional_profile_sha256?`直近の固定スナップショット：${frozen.snapshot_sha256.slice(0,10)} / 分類レイヤー ${frozen.classification_layers.length}件。範囲・設定変更後は到達範囲を再計算してください。`:'計算前に必要データを照合します。固定スナップショットの出典・版は計算結果に残ります。';
    el('envAutoInfo').textContent=id==='__manual__'?'固定リビジョンを使います。対象範囲が変わっても追加取得しません。':id==='__gsi__'?'地面標高を随時取得します（DSMは含みません）。': '到達範囲の計算前に地域の環境データを照合します。格子間隔には依存しません。接続性評価・実測地点評価は直近の固定リビジョン・分類参照を使用します。';
    const note=el('mrCacheStatus');if(note){let key=null;try{key=cacheKey(cfg,{source_id:Number(el('mrSource').value),radius_m:el('mrRadius').valueAsNumber});}catch(_){}note.textContent=cacheNote&&cacheNote.key===key?cacheNote.text:id==='__manual__'?'固定リビジョンを使用します。自動取得するには地形・周辺環境で提供元を選択してください。':id==='__gsi__'?'国土地理院 DEM を随時取得します。':'環境データの取得状況は計算前に確認します。';}
    const button=el('mrCacheCheck');if(button)button.disabled=busy||managedBusy||!cfg?.nodes.length;
  }
  function cacheKey(config,options,source=inferredSource(config),comparison=false){
    const managed=window.AFPEnvironmentCache;
    return api.stable([source,managed.bounds(config,options),managed.classificationSources(config,comparison)]);
  }
  function saveRegionalClassification(){
    const managed=window.AFPEnvironmentCache;
    change('地域プロファイルの分類データを変更',config=>{
      config.planner={...config.planner,environment_classification_sources:{building:el('envRegionBuilding').checked?managed.CLASS_IDS.building:null,land_cover:el('envRegionLand').checked?managed.CLASS_IDS.land_cover:null}};
    });
  }
  el('envRegionBuilding').onchange=saveRegionalClassification;el('envRegionLand').onchange=saveRegionalClassification;
  function livePreparationKey(){return api.stable([cfg?.geography,cfg?.nodes,cfg?.environment,cfg?.propagation,cfg?.planner?.environment_source_id??null,cfg?.planner?.environment_cache_consent??null,cfg?.planner?.environment_quality_policy??null,cfg?.planner?.environment_classification_sources??null,...['mrSource','mrRadius','mrSpacing','mrHeight','mrPickMode','mrSingleProfile','mrProfiles','coverageSource','coverageRadius','coverageSpacing','coverageHeight','step'].map(id=>el(id)?.value??null)]);}
  async function prepareCoverage(config,options,profiles,{comparison=false,checkOnly=false,applyToField=true}={}){
    if(managedBusy)throw Error('環境データの準備中です。');
    const managed=window.AFPEnvironmentCache;
    const isDsm=['surface-dominant-knife-edge-v1','obstacle-aware-hybrid-v1'].includes(api.modelId(config));
    if(options.target!==undefined)managed.bounds(config,options);
    let source=inferredSource(config);
    const unknownRegistered=!managedSources.length&&config?.environment?.ground?.kind==='registered_dem'&&!config?.planner?.environment_source_id;
    if(!unknownRegistered&&['__manual__','__gsi__'].includes(source)){if(checkOnly&&el('mrCacheStatus'))el('mrCacheStatus').textContent='固定リビジョンまたは国土地理院DEMの随時取得モードです。地域プロファイルを選ぶと4種類の取得状況を確認できます。';return config;}
    if(!checkOnly&&!unknownRegistered&&source==='__default__'&&!isDsm&&!comparison)return config;
    if(!checkOnly){
      if(options.target===undefined){
        const spacing=options.spacing_m,r=options.radius_m;
        if(!Number.isFinite(spacing)||spacing<50||spacing>500||spacing>r||Math.PI*(r/spacing)**2>10200)throw Error('半径・格子間隔を確認してください（最大10,000地点）。');
      }
      if(!comparison){const issues=api.preflight(config,profiles,{sourceIds:[options.source_id],receiver:true}).filter(i=>!['ground_missing','dataset_missing','surface_missing'].includes(i.code));if(issues.length)throw Error(issues.map(i=>i.message).join(' '));}
    }
    const before=livePreparationKey(),wasBusy=busy;managedBusy=true;if(!wasBusy)setBusy(true);
    try{
    if(!managedSources.length)managedSources=await managed.sources(token);
    // If sources were still loading, prefer a matching registered source.
    source=inferredSource(config);
    if(!checkOnly&&(source==='__manual__'||source==='__gsi__'))return config;
    if(source.startsWith('__'))source=null;
    const quality=chosenQuality(config);
      const result=await managed.prepare(token,managedSources,source,config,options,quality,{checkOnly,comparison,onStatus:(text,sid)=>{if(options.target===undefined){cacheNote={key:cacheKey(config,options,sid,comparison),text};renderManaged();}}});
      if(checkOnly)return config;
      if(before!==livePreparationKey())throw Error('環境データ準備中に計算条件が変わりました。再実行してください。');
      const d=result.dataset, ground={kind:'registered_dem',dataset_id:d.dataset_id,revision_sha256:d.revision_sha256};
      const surface={kind:'dataset_surface'},refs=result.classification.references,snapshot=result.regional_snapshot;
      const applyRegional=field=>{
        api.ensure(field);field.environment.ground=api.copy(ground);field.environment.surface=api.copy(surface);
        if(refs.length)field.environment.classification_layers=api.copy(refs);else delete field.environment.classification_layers;
        field.planner={...field.planner,environment_source_id:result.source_id,environment_cache_consent:api.copy(result.consent),environment_regional_snapshot:api.copy(snapshot)};
      };
      for(const layer of result.classification.layers){classLayers=[...classLayers.filter(x=>x.layer_id!==layer.layer_id||x.revision_sha256!==layer.revision_sha256),layer];}
      // Freeze the resolved input before the caller takes its calculation key.
      // Update the live draft once, without altering its model, RF, or geometry.
      if(applyToField&&(api.stable(cfg?.environment?.ground??null)!==api.stable(ground)||api.stable(cfg?.environment?.surface??null)!==api.stable(surface)||cfg?.planner?.environment_source_id!==result.source_id||api.stable(cfg?.planner?.environment_cache_consent??null)!==api.stable(result.consent)||api.stable(cfg?.environment?.classification_layers??[])!==api.stable(refs)||cfg?.planner?.environment_regional_snapshot?.snapshot_sha256!==snapshot.snapshot_sha256)){
        editConfig('計算範囲の地域環境データを準備',()=>applyRegional(cfg));
        if(cfg?.environment?.ground?.revision_sha256!==d.revision_sha256||cfg?.planner?.environment_source_id!==result.source_id||api.stable(cfg?.environment?.classification_layers??[])!==api.stable(refs)||cfg?.planner?.environment_regional_snapshot?.snapshot_sha256!==snapshot.snapshot_sha256)throw Error('環境データを現在の計画に適用できません。');
      }
      applyRegional(config);
      // No re-query of the full registry is needed to use this verified revision.
      datasets=[...datasets.filter(x=>x.dataset_id!==d.dataset_id||x.revision_sha256!==d.revision_sha256),d];
      if(options.target===undefined)cacheNote={key:cacheKey(config,options,result.source_id,comparison),text:`使用 ${result.pairs}/${result.status.pairs}組 / 新規取得 ${result.downloaded}件 / 再利用 ${result.reused}件${result.snapshot_reused?' / 固定リビジョン再利用':window.AFPEnvironmentCache.preparationSummary(result)}${result.timing?' / 準備 '+window.AFPEnvironmentCache.duration(result.timing.elapsed_s):''} / ${managed.classificationSummary(result.classification.roles,true)}`};
      return config;
    }finally{managedBusy=false;if(!wasBusy)setBusy(false);render();}
  }
  el('envAutoSource').onchange=()=>{const id=el('envAutoSource').value;change('環境データ提供元の変更',config=>{config.planner={...config.planner,environment_source_id:id};delete config.planner.environment_regional_snapshot;if(id==='__gsi__'||id==='__default__'){config.environment.ground={kind:'gsi_dem'};config.environment.surface=null;}});};
  el('mrCacheCheck')?.addEventListener('click',async()=>{if(busy||managedBusy)return;try{const input=window.AFPCoverage.comparisonRequest();await prepareCoverage(input.config,input.coverage,input.profiles,{checkOnly:true});}catch(e){if(el('mrCacheStatus'))el('mrCacheStatus').textContent=e.message;}});
  for(const id of ['mrSource','mrRadius'])el(id)?.addEventListener('change',()=>renderManaged());
  function render() {
    if (!cfg) return;
    observeComparisonInput();
    const model = api.modelId(cfg), env = cfg.environment || api.defaults().environment;
    el('envSummary').textContent = api.summary(cfg);
    el('envDiffraction').replaceChildren(...Object.entries(api.DIFFRACTION_ENGINES).map(([id,label])=>new Option(label,id)));
    el('envDiffraction').value=api.diffractionId(cfg);
    el('envDiffractionInfo').textContent=api.diffractionId(cfg)==='single-dominant-knife-edge-v1'?'従来方式。既存の保存結果は変更しません。':'P.526-16 §4.5（完全法）・陸地/垂直偏波仮定。建物hardも同じ回折方式で評価します。植生等の直線通過長は変更しません。';
    el('envModel').replaceChildren(...Object.entries(api.MODELS).map(([id, text]) => { const option = new Option(text, id), c = modelCapability(id); option.disabled = id !== 'fspl-dominant-knife-edge-v1' && (!capabilities || c?.available === false); return option; })); el('envModel').value = model;
    const options = [new Option('国土地理院 DEM', '__gsi__')];
    for (const dataset of datasets) { const option = new Option(`${dataset.label || dataset.dataset_id} / ${dataset.revision_sha256.slice(0, 10)}${dataset.state === 'ready' ? '' : '（利用不可）'}`, dataset.dataset_id + ':' + dataset.revision_sha256); option.disabled = dataset.state !== 'ready'; options.push(option); }
    const chosen = env.ground?.kind === 'registered_dem' ? env.ground.dataset_id + ':' + env.ground.revision_sha256 : '__gsi__';
    if (chosen !== '__gsi__' && !options.some(o => o.value === chosen)) options.push(new Option(`${env.ground.dataset_id || '未選択'}（登録データなし）`, chosen));
    el('envDataset').replaceChildren(...options); el('envDataset').value = chosen;
    const dataset = selectedDataset();
    el('envDataInfo').textContent = env.ground?.kind === 'registered_dem' ? `${dataset?.label || env.ground.dataset_id || 'データ未選択'} / revision ${env.ground.revision_sha256 || '未指定'}。${dataset ? '登録時に固定したDEM・DSMを使います。' : '保存された参照は保持しています。計算には同じ登録データが必要です。'}` : '地理院の地面標高を使用します。背景地図の建物表示は計算用DSMではありません。';
    if(dataset){const display=v=>typeof v==='string'?v:JSON.stringify(v);el('envDataInfo').textContent+=` 出典：${display(dataset.source||'未確認')} / 測量時期：${display(dataset.acquisition_period||'未確認')} / 垂直基準：${display(dataset.vertical_reference||'未確定')} / 整合：${dataset.alignment_status||'未確認'} / 利用条件：${display(dataset.license||'要確認')}。`; }
    el('envObstacleSection').hidden=model!=='obstacle-aware-hybrid-v1';
    el('envObstaclePolicy').value=cfg.propagation?.obstacle_profile?.unknown_policy||'generic';
    renderClassLayers(env);
    el('envModelInfo').textContent = modelDescriptions[model]; el('envClutterSection').hidden = model !== 'terrain-p2108-height-v1';
    const sites = [new Option('評価受信点（到達範囲・移動実測）', '__receiver__'), ...cfg.nodes.map(n => new Option(`N${n.id} ${n.label || ''}`, String(n.id)))];
    if (!sites.some(o => o.value === siteChoice)) siteChoice = '__receiver__'; el('envSite').replaceChildren(...sites); el('envSite').value = siteChoice;
    const clutter = getClutter(); el('envClutterType').replaceChildren(new Option('未設定', ''), ...Object.entries(api.CLUTTER).map(([type, [label]]) => new Option(label, type))); el('envClutterType').value = clutter?.type || '';
    el('envClutterValues').hidden = !clutter; el('envReferenceHeight').value = clutter?.reference_height_m ?? ''; el('envStreetWidth').value = clutter?.street_width_m ?? ''; el('envClutterNote').value = clutter?.note || '';
    el('envStreetLabel').hidden = ['WATER_SEA', 'OPEN_RURAL'].includes(clutter?.type);
    el('envClutterBasis').textContent = !clutter ? '分類を選ぶまで自動的な周辺環境の仮定は置きません。' : `${clutter.basis === 'standard_default' ? '勧告の標準値を使った仮定' : '利用者が指定した代表値'}。農村部・水面のR=10mは、その高さの障害物が存在するという意味ではありません。`;
    renderExtra(); el('envControls').disabled = editingBlocked(); el('envReload').disabled = loading || busy;
    const c = modelCapability(model), activeProfiles=window.AFPNetwork?.profiles?.() || [], issues = api.preflight(api.preparePrediction(cfg,activeProfiles), activeProfiles);
    renderManaged();
    el('envCompareRun').disabled=busy||comparing||!capabilities;el('envCompareSave').disabled=!comparison;el('envCompareOpen').disabled=busy||comparing;
    el('envCompareConditions').textContent=el('envCompareTarget').value==='coverage'?'到達範囲の基準局・方式・格子を設定':'現在案の用途・無線・需要を設定';
    if(comparison&&!comparing)el('envCompareStatus').textContent=comparisonKey===comparisonInputKey()?'同じ入力条件で計算した保存結果です。モデル差は信頼区間ではありません。':'保存時の条件でのモデル比較です。現在の入力とは別です。';
    el('envAvailability').textContent = loadError || (c?.available === false ? c.reason || '依存が利用できません。' : issues.filter(i=>!(inferredSource()!=='__manual__'&&inferredSource()!=='__gsi__'&&['ground_missing','dataset_missing','surface_missing'].includes(i.code))).length ? issues.filter(i=>!(inferredSource()!=='__manual__'&&inferredSource()!=='__gsi__'&&['ground_missing','dataset_missing','surface_missing'].includes(i.code))).map(i => i.message).join(' ') : capabilities ? '環境設定は作業ファイルと一緒に保存されます。変更後は評価を更新してください。' : '利用可能な計算機能を確認中…');
  }
  el('envDiffraction').onchange=()=>change('回折計算方式の変更',config=>{
    const id=el('envDiffraction').value;
    if(id==='single-dominant-knife-edge-v1')delete config.propagation.diffraction_engine;
    else config.propagation.diffraction_engine=id;
  });
  el('envModel').onchange = () => { const model = el('envModel').value; change('伝搬モデルの変更', config => {
    config.propagation.model_id = model;
    if (model !== 'obstacle-aware-hybrid-v1') delete config.propagation.obstacle_profile;
    if (['surface-dominant-knife-edge-v1','obstacle-aware-hybrid-v1'].includes(model)) {
      const current = selectedDataset();
      config.environment.surface = config.environment.ground.kind === 'registered_dem' && current?.surface_files?.length ? {kind: 'dataset_surface'} : null;
    }
  }); };
  el('envObstaclePolicy').onchange=()=>change('障害物の推定仮定を変更',config=>{
    config.propagation.obstacle_profile={...(config.propagation.obstacle_profile||{}),unknown_policy:el('envObstaclePolicy').value};
  });
  el('envDataset').onchange = () => { const key = el('envDataset').value; change('環境データの変更', config => {
    config.planner={...config.planner,environment_source_id:key==='__gsi__'?'__gsi__':'__manual__'};delete config.planner.environment_regional_snapshot;
    if (key === '__gsi__') { config.environment.ground = {kind: 'gsi_dem'}; config.environment.surface = null; }
    else { const d = datasets.find(v => v.dataset_id + ':' + v.revision_sha256 === key); if (!d) throw Error('登録データを選んでください。'); config.environment.ground = {kind: 'registered_dem', dataset_id: d.dataset_id, revision_sha256: d.revision_sha256}; config.environment.surface = d.surface_files?.length ? {kind: 'dataset_surface'} : null; }
  }); };
  el('envSite').onchange = () => { siteChoice = el('envSite').value; render(); };
  el('envClutterType').onchange = () => { const type = el('envClutterType').value; change('周辺環境の分類の変更', config => writeClutter(config, type ? api.defaultClutter(type) : null)); };
  for (const [id, key] of [['envReferenceHeight', 'reference_height_m'], ['envStreetWidth', 'street_width_m']]) el(id).onchange = () => {
    const value = el(id).valueAsNumber; if (!Number.isFinite(value) || value <= 0) { render(); return; }
    change('周辺環境の代表値の変更', config => { const c = api.copy(getClutter()); c[key] = value; c.basis = 'user_estimate'; writeClutter(config, c); });
  };
  el('envClutterNote').onchange = () => { const note = el('envClutterNote').value; change('周辺環境の根拠の変更', config => { const c = api.copy(getClutter()); c.note = note; writeClutter(config, c); }); };
  async function reload() {
    if (loading) return; loading = true; render();
    const results = await Promise.allSettled(['/api/environment/capabilities', '/api/environment/datasets'].map(async path => { const response = await fetch(path); if (!response.ok) throw Error('環境機能に対応したサーバーを起動してください。'); return response.json(); }));
    if (results[0].status === 'fulfilled') capabilities = results[0].value;
    if (results[1].status === 'fulfilled') {datasets = results[1].value.datasets || []; classLayers = results[1].value.classification_layers || [];}
    loadError = results.filter(r => r.status === 'rejected').map(r => r.reason.message).join(' ');
    try{managedSources=await window.AFPEnvironmentCache.sources(token);}catch(error){loadError+=(loadError?' / ':'')+'提供元一覧：'+error.message;}
    loading = false; render();
  }
  el('envReload').onclick = reload;
  let explorerWindow=null;
  function explorerBounds(){
    const points=cfg?.nodes||[];if(!points.length)return null;
    const lng=points.map(n=>n.lon),lat=points.map(n=>n.lat);
    if(el('envCompareTarget')?.value==='coverage'){
      const obs=window.AFPCoverage?.captureDisplay()?.mode==='observation',o=obs?coverageOptions():{source_id:Number(el('mrSource')?.value),radius_m:el('mrRadius')?.valueAsNumber};
      const n=points.find(n=>n.id===o.source_id),r=o.radius_m;
      if(n&&Number.isFinite(r)&&r>0){const dy=r/111195,dx=dy/Math.max(.01,Math.cos(cfg.geography.origin_lat*Math.PI/180));lng.splice(0,lng.length,n.lon-dx,n.lon+dx);lat.splice(0,lat.length,n.lat-dy,n.lat+dy);}
    }
    return [Math.max(-180,Math.min(...lng)-.0001),Math.max(-85,Math.min(...lat)-.0001),Math.min(180,Math.max(...lng)+.0001),Math.min(85,Math.max(...lat)+.0001)];
  }
  el('envExplorer').onclick=()=>{explorerWindow=window.open('/environment-explorer','afp-environment-explorer');if(!explorerWindow)el('envAvailability').textContent='Explorerを開けません。ポップアップを許可してください。';};
  window.addEventListener('message',async e=>{
    if(e.origin!==location.origin||e.source!==explorerWindow)return;
    if(e.data?.type==='afp-ede-ready'){explorerWindow.postMessage({type:'afp-ede-context',bounds:explorerBounds()},location.origin);return;}
    if(e.data?.type==='afp-ede-apply-classification'){
      let ok=false,message='';try{
        if(editingBlocked())throw Error('計算・編集を終えてから適用してください');await reload();if(editingBlocked())throw Error('計算・編集を終えてから適用してください');
        if(!['__manual__','__gsi__'].includes(inferredSource()))throw Error('地域プロファイルでは分類データを自動管理します。手動適用するには固定リビジョンを選択してください。');
        const d=classLayers.find(l=>l.layer_id===e.data.layer_id&&l.revision_sha256===e.data.revision_sha256);
        if(!d)throw Error('登録済み分類レイヤーが見つかりません');
        setClassLayer(d,true);ok=cfg.environment?.classification_layers?.some(r=>r.layer_id===d.layer_id&&r.revision_sha256===d.revision_sha256)===true;message=ok?'分類レイヤーを適用しました。DSM推定を再計算してください。':'分類レイヤーを適用できませんでした。';
      }catch(error){message=error.message;}explorerWindow?.postMessage({type:'afp-ede-applied',ok,message},location.origin);return;
    }
    if(e.data?.type!=='afp-ede-apply')return;
    let message='',ok=false;
    try{
      if(editingBlocked())throw Error('Plannerの計算・編集を終えてから適用してください。');
      await reload();
      if(editingBlocked())throw Error('Plannerの計算・編集を終えてから適用してください。');
      const d=datasets.find(d=>d.state==='ready'&&d.dataset_id===e.data.dataset_id&&d.revision_sha256===e.data.revision_sha256);
      if(!d)throw Error('登録済みリビジョンを確認できません。');
      if(!confirm(`環境データ「${d.label}」を現在の計画に適用しますか？`))throw Error('適用を取り消しました。');
      change('Explorerから環境データを適用',config=>{
        config.planner={...config.planner,environment_source_id:'__manual__'};delete config.planner.environment_regional_snapshot;
        config.environment.ground={kind:'registered_dem',dataset_id:d.dataset_id,revision_sha256:d.revision_sha256};
        config.environment.surface=d.surface_files?.length?{kind:'dataset_surface'}:null;
      });
      ok=cfg?.environment?.ground?.revision_sha256===d.revision_sha256;message=ok?'適用しました。Plannerで評価を再実行してください。':'適用できませんでした。Planner側を確認してください。';
    }catch(error){message=error.message;}
    explorerWindow?.postMessage({type:'afp-ede-applied',ok,message},location.origin);
  });
  const priorRefresh = refresh; refresh = function() { const result = priorRefresh(); render(); return result; };
  const priorBusy = setBusy; setBusy = function(value) { priorBusy(value); render(); };
  for (const id of ['mrProfiles', 'frequency', 'power', 'sens', 'loss', 'gain']) el(id)?.addEventListener('change', render);
  el('mrTerrainConditions').onclick = () => { panel.open = true; panel.scrollIntoView({block: 'nearest'}); };
  function open() { panel.open = true; render(); panel.scrollIntoView({block: 'nearest'}); }
  const classStyle=document.createElement('style');classStyle.textContent='svg[hidden] + .environment-loss-detail,svg[hidden] + .environment-loss-detail + .classification-details,svg[hidden] + .environment-loss-detail + .classification-details + .diffraction-details,svg[hidden] + .environment-loss-detail + .diffraction-details{display:none}';document.head.append(classStyle);
  const classColors={building:'#bc6658',vegetation:'#43845b',greenhouse:'#bc9b44',unknown_obstacle:'#6b7280'};
  const classNames={building:'建物',vegetation:'植生',greenhouse:'温室',unknown_obstacle:'分類不明',open:'地上高なし'};
  function setClassLayer(d,on){
    change('分類レイヤーの変更',config=>{
      const refs=(config.environment.classification_layers||[]).filter(r=>r.layer_id!==d.layer_id);
      if(on){if(refs.length>=8)throw Error('分類レイヤーは最大8件です');refs.push({layer_id:d.layer_id,revision_sha256:d.revision_sha256});}
      if(refs.length)config.environment.classification_layers=refs.sort((a,b)=>a.layer_id<b.layer_id?-1:a.layer_id>b.layer_id?1:0);else delete config.environment.classification_layers;
    });
  }
  function renderClassLayers(env){
    const host=el('envClassLayers'),refs=env.classification_layers||[];host.replaceChildren();
    const layers=[...classLayers,...refs.filter(r=>!classLayers.some(d=>d.layer_id===r.layer_id&&d.revision_sha256===r.revision_sha256)).map(r=>({...r,label:'登録データなし（参照保持）',missing:true}))];
    if(!layers.length){host.textContent='未登録：DSMだけで推定します。';return;}
    for(const d of layers){const label=document.createElement('label'),input=document.createElement('input');input.type='checkbox';input.checked=refs.some(r=>r.layer_id===d.layer_id&&r.revision_sha256===d.revision_sha256);input.disabled=!!d.missing&&!input.checked;input.onchange=()=>setClassLayer(d,input.checked);label.append(input,document.createTextNode(` ${d.label||d.layer_id} / ${d.revision_sha256.slice(0,10)}${d.acquisition_period?' / '+d.acquisition_period:''}`));host.append(label);}
  }
  function paintClassifiedSection(link,svg,add,X,Y){
    const rows=link.obstacle_segments||[];if(!rows.length)return;
    const paths={};const d=link.distance_m;const bulge=s=>s*(d-s)/(2*6371008.8*(4/3));
    for(const seg of rows){if(!classColors[seg.class])continue;const a=Math.max(0,Math.min(d,seg.s0_m)),b=Math.max(a,Math.min(d,seg.s1_m));const x=X(a),z=X(b),g=seg.ground_m,t=seg.surface_m;const polygon=`M${x.toFixed(2)},${Y(g+bulge(a)).toFixed(2)} L${x.toFixed(2)},${Y(t+bulge(a)).toFixed(2)} L${z.toFixed(2)},${Y(t+bulge(b)).toFixed(2)} L${z.toFixed(2)},${Y(g+bulge(b)).toFixed(2)} Z`;paths[seg.class]=(paths[seg.class]||'')+polygon+' ';}
    for(const [cls,path] of Object.entries(paths))add('path',{d:path,fill:classColors[cls],'fill-opacity':.69,stroke:'none'});
  }
  function renderClassificationDetail(link,svg,detail){
    let box=detail.nextElementSibling;if(!box?.classList.contains('classification-details')){box=document.createElement('details');box.className='classification-details small';detail.after(box);}
    box.replaceChildren();svg.onclick=null;const rows=link.obstacle_segments||[],summary=link.obstacle_summary;if(!summary||!rows.length){box.hidden=true;return;}box.hidden=false;
    const heading=document.createElement('summary');heading.textContent='障害物分類・詳細な根拠';box.append(heading);
    const h=document.createElement('p');h.textContent='色は計算に採用した分類（推定）です。断面をクリックすると、その区間の根拠を表示します。';box.append(h);
    const losses=summary.soft_groups_db||{unknown_obstacle:summary.soft_db};
    const table=document.createElement('table'),head=document.createElement('tr');for(const v of ['分類','電波経路の通過長','群全体の損失']){const th=document.createElement('th');th.textContent=v;head.append(th);}table.append(head);
    for(const cls of ['building','vegetation','greenhouse','unknown_obstacle']){const line=document.createElement('tr');const width=rows.filter(r=>r.class===cls).reduce((s,r)=>s+(r.occupied_ray_m||0),0);const hard=cls==='building'||cls==='unknown_obstacle'&&summary.unknown_policy==='unknown-as-hard';for(const v of [classNames[cls],`${width.toFixed(2)} m`,hard?'hard回折・端点仮定（全hard共通）':`${Number(losses[cls]||0).toFixed(2)} dB`]){const td=document.createElement('td');td.textContent=v;line.append(td);}table.append(line);}box.append(table);
    const note=document.createElement('p');note.textContent='建物等hardの回折増分 '+Number(summary.hard_increment_db||0).toFixed(2)+' dB / 端点仮定 '+Number(summary.terminal_building_db||0).toFixed(2)+' dB。群の損失は区間ごとの単純加算ではありません。';box.append(note);
    const selected=document.createElement('p');selected.style.whiteSpace='pre-wrap';selected.textContent='断面をクリックして区間を確認';box.append(selected);
    svg.onclick=event=>{box.open=true;const p=svg.createSVGPoint();p.x=event.clientX;p.y=event.clientY;const q=p.matrixTransform(svg.getScreenCTM().inverse());const s=(q.x-48)/(582-48)*link.distance_m;if(s<0||s>link.distance_m||q.y<13||q.y>181)return;let lo=0,hi=rows.length;while(lo<hi){const m=(lo+hi)>>1;if(rows[m].s1_m<=s)lo=m+1;else hi=m;}const r=rows[Math.min(lo,rows.length-1)];const evidence=(r.evidence||[]).map(e=>`${e.layer_id} / ${e.revision_sha256.slice(0,10)} / ${e.original_class} / ${e.acquisition_period}${e.feature_id?' / feature '+e.feature_id:''}\n${e.source}`).join('\n');selected.textContent=`${r.s0_m.toFixed(2)}–${r.s1_m.toFixed(2)} m：${classNames[r.class]||r.class}\n高さ ${r.height_m.toFixed(2)} m / 推定通過長 ${r.occupied_ray_m.toFixed(2)} m / ${r.treatment||summary.unknown_policy} / ${r.role}\n根拠：${r.evidence_level}${evidence?'\n'+evidence:'（DSMのみ）'}${r.conflict_flags?.length?'\n注意：'+r.conflict_flags.join(' / '):''}`;};
  }

  function deltaEvidence(link){
    const current=link.diffraction_evidence;
    if(current)return {evidence:current,selected:true};
    const alternative=link.diffraction_comparison?.find(v=>v.engine==='p526-16-delta-bullington-land-v1'&&v.state==='ok');
    return alternative?{evidence:alternative.evidence,selected:false}:null;
  }
  function diffractionPlotEvidence(link){
    const delta=deltaEvidence(link);if(!delta?.evidence)return [];
    const e=delta.evidence,values=[];
    if(e.base?.actual)values.push({label:'基礎',value:e.base.actual,color:'#9b681c',selected:delta.selected});
    if(e.hard?.actual&&e.hard_increment_db>0)values.push({label:'hard',value:e.hard.actual,color:'#9d3b79',selected:delta.selected});
    return values;
  }
  function paintDiffractionPoints(link,add,X,Y){
    for(const {label,value,color,selected} of diffractionPlotEvidence(link)){
      const p=value.point;if(!p)continue;
      if(value.mode==='trans_horizon'){
        // Endpoints of the ray used for this calculation (P.2108 may use a reference ray).
        const profile=label==='基礎'&&link.reference_profile?link.reference_profile:(link.ground_profile||link.profile);
        const start=profile[0],end=profile[profile.length-1];
        add('polyline',{points:[[X(0),Y(start[2])],[X(p.distance_m),Y(p.height_m)],[X(link.distance_m),Y(end[2])]].map(p=>p.join(',')).join(' '),fill:'none',stroke:color,'stroke-dasharray':'4 4','stroke-width':1.2,opacity:selected?.85:.55});
        for(const h of [value.tx_horizon,value.rx_horizon])if(h)add('circle',{cx:X(h.distance_m),cy:Y(h.height_m),r:3,fill:'white',stroke:color,'stroke-width':1.4});
      }
      const x=X(p.distance_m),y=Y(p.height_m);
      const mark=add('path',{d:`M${x} ${y-5} L${x+5} ${y} L${x} ${y+5} L${x-5} ${y} Z`,fill:selected?color:'white',stroke:color,'stroke-width':1.5});
      mark.setAttribute('aria-label',`${label} ${p.virtual?'等価':'支配'}回折点`);
      const t=document.createElementNS('http://www.w3.org/2000/svg','title');t.textContent=`${selected?'採用':'参考'} ${label}回折点 ${p.distance_m.toFixed(1)} m / ${p.height_m.toFixed(1)} m`;mark.append(t);
    }
  }
  function renderDiffractionDetail(link,svg,detail){
    const existing=detail.nextElementSibling?.classList.contains('classification-details')?detail.nextElementSibling:detail;
    let box=existing.nextElementSibling;
    if(!box?.classList.contains('diffraction-details')){box=document.createElement('details');box.className='diffraction-details small';existing.after(box);}
    box.replaceChildren();
    const values=link.diffraction_comparison||[];const delta=deltaEvidence(link);
    if(!values.length&&!delta){box.hidden=true;return;}box.hidden=false;
    const title=document.createElement('summary');title.textContent='詳細：回折エンジン比較・計算根拠';box.append(title);
    const table=document.createElement('table');const row=(cells,head=false)=>{const tr=document.createElement('tr');for(const value of cells){const td=document.createElement(head?'th':'td');td.textContent=value;tr.append(td);}table.append(tr);};
    row(['回折方式','基礎回折','hard増分','総損失','RSSI','マージン'],true);
    const num=v=>Number.isFinite(v)?v.toFixed(2):'—';
    for(const r of values){const name=api.DIFFRACTION_ENGINES[r.engine]||r.engine;
      if(r.state!=='ok'){row([name,'計算不可',r.reason||'','','','']);continue;}
      row([name+(r.selected?'（表示中）':'（参考）'),num(r.base_diffraction_db),num(r.hard_increment_db),num(r.total_loss_db),num(r.rssi_dbm),num(r.margin_db)]);
    }
    if(values.length)box.append(table);
    if(delta?.evidence){const e=delta.evidence;
      const subtitle=document.createElement('p');subtitle.textContent=`${delta.selected?'採用':'参考'} Delta-Bullington：◆ 等価回折点／○ 両端からの地平点。破線は等価幾何線であり実際の伝搬経路ではありません。`;box.append(subtitle);
      for(const [label,v] of [['基礎回折',e.base],['地形＋hard候補',e.hard]]){if(!v?.actual)continue;const a=v.actual;const p=document.createElement('p');p.textContent=`${label}：${a.mode==='trans_horizon'?'見通し外':'見通し内／接線'} / Bullington ${num(a.loss_db)} dB（ナイフエッジ ${num(a.knife_db)} + 遷移補正 ${num(a.transition_db)}） / 滑らかな地表 ${num(v.smooth_bullington_db)} dB / 球面地球 ${num(v.spherical_earth_db)} dB / 差分補正 ${num(v.smooth_correction_db)} dB / 直線遮蔽長 ${num(a.blocked_length_m)} m（断面標本の補間） / 最大突出高 ${num(a.maximum_obstruction_m)} m / 等価点距離 ${num(a.point.distance_m)} m`;box.append(p);}
    }
    const foot=document.createElement('p');foot.textContent='単位：損失・マージン dB、RSSI dBm。土壌条件は固定した陸地仮定（未校正）。植生等の透過長は従来のアンテナ間直線で評価し、回折後の伝搬経路は未モデル化。';box.append(foot);
  }

  function drawProfile(link, svg) {
    const pts = link.ground_profile || link.profile, surface = link.surface_profile, reference = link.reference_profile;
    if (!Array.isArray(pts) || pts.length < 2 || !Number.isFinite(link.distance_m) || link.distance_m <= 0) throw Error('表示できる断面がありません。');
    const ns = 'http://www.w3.org/2000/svg', L = 48, R = 582, T = 13, B = 181;
    let lo = Infinity, hi = -Infinity;
    for (const profile of [pts, surface, reference].filter(Boolean)) for (const p of profile) { lo = Math.min(lo, p[1], p[2] - .6 * p[3]); hi = Math.max(hi, p[1], p[2] + .6 * p[3]); }
    for(const {value} of diffractionPlotEvidence(link))if(value.point){hi=Math.max(hi,value.point.height_m);lo=Math.min(lo,value.point.height_m);}
    const pad = Math.max(2, (hi - lo) * .08), low = lo - pad, high = hi + pad;
    const X = d => L + (R - L) * d / link.distance_m, Y = z => B - (B - T) * (z - low) / (high - low);
    function add(tag, attrs, text) { const node = document.createElementNS(ns, tag); for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value); if (text !== undefined) node.textContent = text; svg.append(node); return node; }
    const points = (profile, fn) => profile.map(p => `${X(p[0]).toFixed(2)},${Y(fn(p)).toFixed(2)}`);
    svg.replaceChildren();
    for (let i = 0; i <= 4; i++) { const z = low + (high - low) * i / 4, y = Y(z); add('line', {x1: L, y1: y, x2: R, y2: y, stroke: '#d8e2d9'}); add('text', {x: L - 5, y: y + 3, 'text-anchor': 'end', 'font-size': 10}, `${Math.round(z)}m`); }
    add('polygon', {points: [`${L},${B}`, ...points(pts, p => p[1]), `${R},${B}`].join(' '), fill: '#b6c9af', stroke: '#708b70', 'stroke-width': 1});
    paintClassifiedSection(link,svg,add,X,Y);
    if (surface) add('polyline', {points: points(surface, p => p[1]).join(' '), stroke: '#976d40', fill: 'none', 'stroke-width': 2});
    add('polygon', {points: [...points(pts, p => p[2] + .6 * p[3]), ...points(pts, p => p[2] - .6 * p[3]).reverse()].join(' '), fill: '#82b4e6', 'fill-opacity': .25});
    add('polyline', {points: points(pts, p => p[2]).join(' '), stroke: '#3168a6', fill: 'none', 'stroke-width': 1.8});
    if (reference) add('polyline', {points: points(reference, p => p[2]).join(' '), stroke: '#9a49ad', fill: 'none', 'stroke-dasharray': '6 4', 'stroke-width': 1.5});
    paintDiffractionPoints(link,add,X,Y);
    add('text', {x: L, y: 205, 'font-size': 10}, '地面DEM / 茶：DSM / 青実線：実アンテナ / 紫破線：P.2108参照線');
    if(link.obstacle_segments?.length){let x=L;for(const cls of ['building','vegetation','greenhouse','unknown_obstacle']){add('rect',{x,y:213,width:9,height:9,fill:classColors[cls]});add('text',{x:x+13,y:221,'font-size':9},classNames[cls]);x+=110;}}
    add('text', {x: R, y: link.obstacle_segments?.length?237:219, 'font-size': 10, 'text-anchor': 'end'}, `${(link.distance_m / 1000).toFixed(3)} km`);
    svg.setAttribute('viewBox', link.obstacle_segments?.length?'0 0 600 243':'0 0 600 225'); svg.removeAttribute('hidden');
    let detail = svg.nextElementSibling;
    if (!detail?.classList.contains('environment-loss-detail')) { detail = document.createElement('p'); detail.className = 'small environment-loss-detail'; svg.after(detail); }
    renderClassificationDetail(link,svg,detail);
    renderDiffractionDetail(link,svg,detail);
    detail.textContent = api.lossText(link) + (link.obstacle_summary ? ` / generic通過長 ${link.obstacle_summary.generic_length_m.toFixed(2)}m / 仮定 ${link.obstacle_summary.unknown_policy} / 端点上面下 ${JSON.stringify(link.obstacle_summary.endpoint_below_surface)}` : '') + (link.los_basis ? ` / 見通し判定：${link.los_basis === 'surface' ? 'DSM上面' : '地形'}と実アンテナ` : '') + (link.quality_flags?.length ? ' / ' + link.quality_flags.join('、') : '');
  }
  drawCoverageProfile = function(link, svg = el('coverageChart')) { drawProfile(link, svg); };
  const priorPost = covPost; covPost = function(path, body) {
    if (body.config && ['/api/run','/api/observation/import'].includes(path)) {
      const config=api.unwrapField(body.config);
      if (api.diffractionId(config)!=='single-dominant-knife-edge-v1'||api.modelId(config)!=='fspl-dominant-knife-edge-v1'||config.environment?.ground?.kind==='registered_dem'||Object.keys(config.propagation?.extra_loss_policy||{}).length) throw Error('この従来の実験・単独LoRa報告は地形のみの条件を使用します。現在の環境モデルでは「実測を重ねる」から地点予測を計算してください。');
    }
    if (body.config && ['/api/coverage', '/api/radio-comparison', '/api/network-plan', '/api/observation-overlay/predict'].includes(path)) requireAvailable(api.unwrapField(body.config));
    return priorPost(path, body);
  };
  window.AFPEnvironmentUI = {open, render, reload, requireAvailable, prepareCoverage, capabilities: () => capabilities};
  reload();
})();
