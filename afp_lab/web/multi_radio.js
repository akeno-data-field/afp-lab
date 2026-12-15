/* Multi-radio coverage: frozen predictions with an optional measured overlay. */
(() => {
'use strict';
const names={lora:'LoRa',esp_now:'ESP-NOW',esp_now_lr:'ESP-NOW LR'};
const label=p=>`${names[p.technology]||p.technology} / ${p.id}`;
const panel=document.createElement('section');panel.className='panel';panel.id='mrPanel';
panel.innerHTML=`<div class="panelhead"><h2>この機器から届く範囲 <span class="small">方式を選んで見る・比べる</span></h2><button id="mrBack" type="button">地図へ戻る</button></div>
<div class="body"><p class="small">一つの方式の範囲を見るか、同じ機器・地形・格子で方式を比較します。プロファイルに保存した条件による未校正の対称リンク予測です。実機への設定変更やパケット到達率の評価は行いません。</p>
<fieldset id="mrControls" disabled><div class="coverage-controls"><label>基準端末<select id="mrSource"></select></label><label>半径 (m)<input id="mrRadius" type="number" min="100" max="15000" value="1000"></label><label>格子間隔 (m)<input id="mrSpacing" type="number" min="50" max="500" value="100"></label><label>受信アンテナ高 (m)<input id="mrHeight" type="number" min="0.1" max="100" step="0.1" value="1.5"></label></div>
<div class="coverage-controls"><label>見たい範囲<select id="mrPickMode"><option value="single">一つの方式で見る</option><option value="compare">方式を選んで比べる</option></select></label><label id="mrSingleLabel">計算するプロファイル<select id="mrSingleProfile"></select></label></div>
<p id="mrSingleEvidence" class="small"></p><fieldset id="mrProfileChoices" class="mr-profile-choices" hidden><legend>比較するプロファイル</legend><div id="mrProfileChoiceRows"></div></fieldset><p id="mrProfileSelectionNote" class="small" role="status"></p>
<p class="small">地形断面間隔は共通の地形計算条件を使用。各方式10,000格子まで。環境モデルでは400万断面・1,200万伝搬評価を目安に継続を確認します（旧形式では上限）。<button id="mrTerrainConditions" type="button">地形の計算条件を見る</button></p>
<details><summary>プロファイルの条件・根拠を編集</summary><p class="small">JSON配列は選択肢の定義です。上で選んだプロファイルだけを計算します。編集した数値は予測の仮説であり、実機設定ではありません。</p><textarea id="mrProfiles" rows="12" spellcheck="false" style="width:100%;font-family:monospace"></textarea><button id="mrDefaults" type="button">初期プロファイルに戻す</button></details>
<p id="mrRequestContext" class="small" role="status"></p><p id="mrCacheStatus" class="small" role="status">環境データの取得状況は計算前に確認します。</p><button id="mrCacheCheck" type="button">環境データの取得状況を確認</button><div class="coverage-actions"><button class="primary" id="mrRun" type="button">この方式の範囲を計算</button><button id="mrImport" type="button">範囲・比較JSONを開く</button><input type="file" id="mrFile" accept=".json,application/json" hidden></div></fieldset>
<p id="mrStatus" class="status">初期プロファイルを読み込み中。</p><div id="mrOutput" hidden><div class="coverage-actions"><label id="mrMarginLabel">比較マージン (dB)<input id="mrMargin" type="number" min="1" max="40" value="10" style="width:80px"></label><button id="mrFit">範囲を表示</button><button id="mrSave">比較JSONを保存</button><button id="mrClear">比較を消去</button></div>
<p id="mrFrozen" class="small"></p><div id="mrLegend" class="coverage-legend"></div><div style="overflow:auto"><table><thead><tr><th>方式 / 仮説</th><th>計算可能</th><th>不明</th><th>受信可能</th><th>比較基準以上</th></tr></thead><tbody id="mrSummary"></tbody></table></div>
<details><summary>各プロファイルの根拠</summary><div id="mrEvidence"></div></details>
<div id="mrDetail" hidden><h3>選択格子の方式比較</h3><p id="mrPoint" class="small"></p><div style="overflow:auto"><table><thead><tr><th>方式</th><th>推定RSSI (dBm)</th><th>感度 (dBm)</th><th>マージン (dB)</th></tr></thead><tbody id="mrCells"></tbody></table></div><label>断面表示<select id="mrProfileMode"></select></label><p id="mrProfileNote" class="small"></p><svg id="mrProfile" viewBox="0 0 600 220" style="width:100%;background:#f8faf8" hidden></svg></div></div></div>`;
$('coverageRun').closest('section').before(panel);
const toolbar=document.createElement('div');toolbar.className='mapfooter';
toolbar.innerHTML='<button id="mrGo" type="button">この機器から届く範囲</button><label><input id="mrShow" type="checkbox" disabled> 計算済みの範囲・比較を表示</label><span class="small" id="mrMapStatus"></span>';
map.parentElement.before(toolbar);
const modeLabel=document.createElement('label');modeLabel.id='mrModeLabel';modeLabel.hidden=true;modeLabel.textContent='地図表示 ';const modeSelect=document.createElement('select');modeSelect.id='mrMode';modeLabel.append(modeSelect);toolbar.append(modeLabel);toolbar.append($('mrMarginLabel'));$('mrMarginLabel').hidden=true;toolbar.append($('mrLegend'));map.parentElement.after($('mrDetail'));$('mrDetail').classList.add('body');$('mrLegend').hidden=true;
const canvas=document.createElement('canvas');canvas.className='coverage-layer';canvas.style.zIndex='2';canvas.style.display='none';map.insertBefore(canvas,overlay);
const style=document.createElement('style');style.textContent='#map.mr-active #overlay > svg{visibility:hidden} .mr-active-panel #obsInspector,.mr-active-panel #obsMapTools,.mr-active-panel .obs-map-legend{display:none} #mrPanel td,#mrPanel th,#mrDetail td,#mrDetail th{white-space:normal} #mrPanel textarea{box-sizing:border-box}';document.head.append(style);
let defaults=null, report=null, selection=null, serial=0, directory='',rangeMode=null;
let coverageRevision=0,notifiedContext='';
let comparedProfiles=new Set(),profileCatalogReady=false;
const el=id=>$(id), finite=Number.isFinite, cap=32_000_000;
function info(msg,kind=''){el('mrStatus').textContent=msg;el('mrStatus').className='status'+(kind?' '+kind:'');}
function active(){return !!report&&el('mrShow').checked;}
function margin(){const v=el('mrMargin').valueAsNumber;return validNum(v,1,40)?v:report?.results[0].plan.stable_margin_db??10;}
function key(p){return JSON.stringify([window.AFPEnvironment.activeInput(p),p.model,p.origin_lat,p.origin_lon,p.profile_step_m,p.source.id,p.source.lat,p.source.lon,p.source.x,p.source.y,p.source.antenna_m,p.radius_m,p.spacing_m,p.receiver_antenna_m,p.size,p.center_index,p.cell_count,p.stable_margin_db]);}
function assert(ok,message){if(!ok)throw Error(message);}
function checkCoverageOptions(o){
 assert(Number.isInteger(o.source_id)&&cfg?.nodes.some(n=>n.id===o.source_id),'基準端末を選んでください。');
 assert(validNum(o.radius_m,100,15000),'半径は100〜15,000mで指定してください。');
 assert(validNum(o.spacing_m,50,500),'格子間隔は50〜500mで指定してください。');
 assert(o.spacing_m<=o.radius_m,'格子間隔は半径以下にしてください。');
 assert(validNum(o.receiver_antenna_m,.1,100),'受信アンテナ高は0.1〜100mで指定してください。');
 const n=Math.floor(o.radius_m/o.spacing_m);let count=0;
 if(Math.PI*(o.radius_m/o.spacing_m)**2>10200)throw Error('10,000地点を超えます。半径を小さくするか格子間隔を広げてください。');
 for(let y=-n;y<=n;y++)for(let x=-n;x<=n;x++)if(Math.hypot(x*o.spacing_m,y*o.spacing_m)<=o.radius_m)count++;
 assert(count<=10000,`${count.toLocaleString()}地点は上限10,000地点を超えます。半径を小さくするか格子間隔を広げてください。`);
 return count;
}
function draftProfiles(){
 const list=JSON.parse(el('mrProfiles').value),seen=new Set();
 assert(Array.isArray(list)&&list.length>=1&&list.length<=8,'プロファイルは1〜8件のJSON配列にしてください。');
 for(const p of list){
  assert(p&&typeof p.id==='string'&&/^[a-z0-9][a-z0-9_-]{0,63}$/.test(p.id)&&!seen.has(p.id)&&Object.hasOwn(names,p.technology)&&['hypothesis','vendor_reference','measured'].includes(p.status)&&typeof p.source==='string'&&p.source.trim()&&p.source.length<=2000&&p.settings&&Object.keys(p).length===5&&['id','technology','status','source','settings'].every(k=>Object.hasOwn(p,k))&&Object.keys(p.settings).length===5,'プロファイルのID・方式・根拠を確認してください。');seen.add(p.id);
  for(const [k,lo,hi] of [['frequency_mhz',100,6000],['tx_dbm',-50,40],['sensitivity_dbm',-180,-40],['extra_loss_db',0,100],['antenna_gain_db',-30,30]])assert(validNum(p.settings[k],lo,hi),`${p.id}: ${k} の数値を確認してください。`);
  if(p.technology!=='lora')assert(validNum(p.settings.frequency_mhz,2412,2484),`${p.id}: ESP-NOWの周波数を確認してください。`);
 }
 return list;
}
function selectedProfiles(){
 const list=draftProfiles(),chosen=el('mrPickMode').value==='compare'?list.filter(p=>comparedProfiles.has(p.id)):list.filter(p=>p.id===el('mrSingleProfile').value);
 assert(chosen.length>0,el('mrPickMode').value==='compare'?'比較するプロファイルを一つ以上選んでください。':'計算するプロファイルを選んでください。');return chosen;
}
function profileEvidence(p){const s=p.settings;return `${p.id} / ${s.frequency_mhz} MHz / TX ${s.tx_dbm} dBm / 感度 ${s.sensitivity_dbm} dBm / 利得 ${s.antenna_gain_db} dB / 追加損失 ${s.extra_loss_db} dB / ${p.status}：${p.source}`;}
function profileSignature(list){return JSON.stringify([...list].sort((a,b)=>a.id.localeCompare(b.id)).map(p=>[p.id,p.technology,p.status,p.source,...['frequency_mhz','tx_dbm','sensitivity_dbm','extra_loss_db','antenna_gain_db'].map(k=>p.settings[k])]));}
let calculationGeneration=0,lastCalculationKey=null;
function calculationKey(){try{const n=cfg?.nodes.find(n=>n.id===Number(el('mrSource').value));return window.AFPEnvironment.stable([n&&[n.id,n.lat,n.lon,n.antenna_m??2],cfg?.geography,window.AFPEnvironment.activeInput(cfg,selectedProfiles()),...['mrSource','mrRadius','mrSpacing','mrHeight','step'].map(id=>el(id).value),selectedProfiles()]);}catch(_){return el('mrProfiles').value;}}
function observeCalculationInput(){const key=calculationKey();if(key!==lastCalculationKey){lastCalculationKey=key;calculationGeneration++;}}
function requestMatchesReport(){
 if(!cfg||!report)return false;
 try{const p=report.results[0].plan,n=cfg.nodes.find(n=>n.id===Number(el('mrSource').value));return !!n&&n.id===p.source.id&&n.lat===p.source.lat&&n.lon===p.source.lon&&(n.antenna_m??2)===p.source.antenna_m&&el('originLat').valueAsNumber===p.origin_lat&&el('originLon').valueAsNumber===p.origin_lon&&el('step').valueAsNumber===p.profile_step_m&&el('mrRadius').valueAsNumber===p.radius_m&&el('mrSpacing').valueAsNumber===p.spacing_m&&el('mrHeight').valueAsNumber===p.receiver_antenna_m&&profileSignature(selectedProfiles())===profileSignature(report.results.map(r=>r.plan.radio_profile))&&window.AFPEnvironment.stable(window.AFPEnvironment.activeInput(cfg,selectedProfiles()))===window.AFPEnvironment.stable(window.AFPEnvironment.activeInput(p,selectedProfiles()));}catch(_){return false;}
}
function renderRequestContext(){
 observeCalculationInput();
 const id=Number(el('mrSource').value),node=cfg?.nodes.find(n=>n.id===id),frozen=report?.results[0].plan.source;
 const next=node?`次に計算する機器：N${node.id} ${node.label||''}。`:'次に計算する機器を選んでください。';
 el('mrRequestContext').textContent=next+` 次に使用する環境モデル：${window.AFPEnvironment.MODELS[window.AFPEnvironment.modelId(cfg)]||window.AFPEnvironment.modelId(cfg)}（通信方式とは別の設定）。`+(!report?' 範囲はまだ計算していません。':requestMatchesReport()?' 機器・格子・プロファイルの入力は保存結果と一致します。地形と予測値は保存時の結果です。':` 保存済み結果は N${frozen.id} ${frozen.label||''} の計算時の条件です。入力を変えただけでは地図は更新されません。`);
 el('mrMapStatus').textContent=active()?`保存済み予測：N${frozen.id} ${frozen.label||''} / ${modeResult()?label(modeResult().plan.radio_profile):report.results.length+'方式の比較'}${requestMatchesReport()?'':'（次に計算する入力とは別）'}`:'';
 notifyCoverage();
}
function notifyCoverage(){
 const n=cfg?.nodes.find(n=>n.id===Number(el('mrSource').value));
 const signature=JSON.stringify([coverageRevision,rangeMode,active(),el('mrMode').value,n?.id,n?.lat,n?.lon,n?.antenna_m,el('mrHeight').value,el('mrProfiles').value,el('mrSingleProfile').value,el('mrPickMode').value]);
 if(signature===notifiedContext)return;notifiedContext=signature;
 window.dispatchEvent(new Event('afp:coverage-change'));
}
function updateProfileSelection(){
 const comparing=el('mrPickMode').value==='compare';el('mrSingleLabel').hidden=comparing;el('mrSingleEvidence').hidden=comparing;el('mrProfileChoices').hidden=!comparing;el('mrRun').textContent=comparing?'選んだ方式の範囲を比較':'この方式の範囲を計算';
 try{const chosen=selectedProfiles();el('mrProfileSelectionNote').textContent=`計算対象：${chosen.map(label).join('、')}。登録機器の対応方式や通信網の設定は変更しません。`;el('mrProfileSelectionNote').classList.remove('error');el('mrSingleEvidence').textContent=!comparing?profileEvidence(chosen[0]):'';el('mrRun').disabled=busy||!defaults||!cfg?.nodes.length;}
 catch(error){el('mrProfileSelectionNote').textContent='選択条件を確認：'+error.message;el('mrProfileSelectionNote').classList.add('error');el('mrSingleEvidence').textContent='';el('mrRun').disabled=true;}
 renderRequestContext();
}
function renderProfileChoices({reset=false}={}){
 try{
  const list=draftProfiles(),ids=new Set(list.map(p=>p.id)),old=el('mrSingleProfile').value,initial=reset||!profileCatalogReady;
  comparedProfiles=initial?new Set(ids):new Set([...comparedProfiles].filter(id=>ids.has(id)));
  el('mrSingleProfile').replaceChildren(new Option('プロファイルを選ぶ',''),...list.map(p=>new Option(label(p),p.id)));el('mrSingleProfile').value=initial?list[0].id:ids.has(old)?old:'';
  const rows=el('mrProfileChoiceRows');rows.replaceChildren();
  for(const p of list){const row=document.createElement('div'),choice=document.createElement('label'),input=document.createElement('input'),name=document.createElement('span'),detail=document.createElement('p');row.className='mr-profile-choice';input.type='checkbox';input.dataset.profileId=p.id;input.checked=comparedProfiles.has(p.id);name.textContent=label(p);detail.className='small';detail.textContent=profileEvidence(p);choice.append(input,name);row.append(choice,detail);input.onchange=()=>{if(input.checked)comparedProfiles.add(p.id);else comparedProfiles.delete(p.id);updateProfileSelection();};rows.append(row);}
  profileCatalogReady=true;
 }catch(_){/* Preserve the prior selectors while a JSON edit is incomplete. */}
 updateProfileSelection();
}
function validateReport(data){
  assert(['afp-radio-comparison-v1','afp-radio-comparison-v2'].includes(data?.schema)&&Array.isArray(data.results)&&data.results.length>=1&&data.results.length<=8,'対応する比較JSONではありません。');
  const seen=new Set();let first=null,firstKind=null;
  for(const r of data.results){const p=r?.plan,a=p?.source,f=p?.radio_profile;
    assert(data.schema.endsWith('-v2')===r?.schema?.endsWith('-v2'),'比較と結果のバージョンが一致しません。');
    if(r?.schema==='afp-coverage-v2')assert(p?.environment?.schema==='afp-environment-v1'&&p?.propagation?.schema==='afp-propagation-v1','環境snapshotがありません。');
    assert(['afp-coverage-v1','afp-coverage-v2'].includes(r?.schema)&&['gsi_dem','registered_raster','synthetic_test'].includes(r.source_kind)&&Object.hasOwn(window.AFPEnvironment.MODELS,p?.model)&&a&&f&&p.settings&&r.tiles&&typeof r.tiles==='object'&&!Array.isArray(r.tiles),'予測条件が不正です。');
    assert(typeof f.id==='string'&&/^[a-z0-9][a-z0-9_-]{0,63}$/.test(f.id)&&!seen.has(f.id)&&Object.hasOwn(names,f.technology)&&['hypothesis','vendor_reference','measured'].includes(f.status)&&typeof f.source==='string'&&f.source.length<=2000,'Radio Profileが不正です。');seen.add(f.id);
    for(const [k,lo,hi] of [['frequency_mhz',100,6000],['tx_dbm',-50,40],['sensitivity_dbm',-180,-40],['extra_loss_db',0,100],['antenna_gain_db',-30,30]])assert(validNum(p.settings[k],lo,hi)&&p.settings[k]===f.settings?.[k],'Radio Profileの数値が不正です。');
    assert(Number.isInteger(a.id)&&a.id>=1&&a.id<=65534&&typeof a.label==='string'&&validNum(a.lat,-80,80)&&validNum(a.lon,-179,179)&&validNum(a.x,-15000,15000)&&validNum(a.y,-15000,15000)&&validNum(a.antenna_m,.1,100)&&validNum(p.origin_lat,-80,80)&&validNum(p.origin_lon,-179,179)&&validNum(p.profile_step_m,5,100)&&validNum(p.radius_m,100,15000)&&validNum(p.spacing_m,50,500)&&p.spacing_m<=p.radius_m&&validNum(p.receiver_antenna_m,.1,100)&&validNum(p.stable_margin_db,1,40),'格子条件が不正です。');
    if(f.technology!=='lora')assert(validNum(p.settings.frequency_mhz,2412,2484),'ESP-NOW周波数が不正です。');
    const n=Math.floor(p.radius_m/p.spacing_m);assert(p.center_index===n&&p.size===2*n+1&&p.size<=201&&Number.isInteger(p.cell_count)&&p.cell_count<=10000&&Array.isArray(r.cells)&&r.cells.length===p.size,'格子サイズが不正です。');
    const sx=EARTH*(a.lon-p.origin_lon)*Math.PI/180*Math.cos(p.origin_lat*Math.PI/180),sy=EARTH*(a.lat-p.origin_lat)*Math.PI/180;
    assert(Math.abs(sx-a.x)<=.001&&Math.abs(sy-a.y)<=.001,'基準端末の座標が一致しません。');
    if(first===null){first=key(p);firstKind=r.source_kind;}else assert(first===key(p)&&firstKind===r.source_kind,'方式間で地形・格子条件が異なります。');
    let count=0,known=0,unknown=0,reachable=0;
    for(let i=0;i<p.size;i++){const row=r.cells[i];assert(Array.isArray(row)&&row.length===p.size,'格子行が不正です。');for(let j=0;j<p.size;j++){const c=row[j],d=Math.hypot((j-n)*p.spacing_m,(n-i)*p.spacing_m);if(d>p.radius_m){assert(c===null,'範囲外格子が不正です。');continue;}
      count++;assert(c&&typeof c==='object','欠損格子が不正です。');if(c.unknown){assert(typeof c.unknown==='string'&&/^[a-z][a-z0-9_]*$/.test(c.unknown),'不明格子が不正です。');unknown++;continue;}
      assert(d>=1&&finite(c.rssi_dbm)&&finite(c.margin_db)&&finite(c.distance_m)&&finite(c.diffraction_db)&&typeof c.los==='boolean'&&typeof c.fresnel60==='boolean'&&typeof c.reachable==='boolean'&&Math.abs(c.rssi_dbm-p.settings.sensitivity_dbm-c.margin_db)<.002,'格子値が不正です。');known++;reachable+=Number(c.reachable);}}
    // Stable summary may use unrounded physics at the threshold. Display counts use frozen rounded margins.
    assert(count===p.cell_count&&r.summary?.known===known&&r.summary?.unknown===unknown&&Number.isInteger(r.summary.reachable)&&r.summary.reachable===reachable&&Number.isInteger(r.summary.stable)&&r.summary.stable>=0&&r.summary.stable<=r.summary.reachable,'集計値が不正です。');
  }
  return data;
}
function cellAt(r,i,j){return r.cells[i]?.[j];}
function modeResult(){return report?.results.find(r=>r.plan.radio_profile.id===el('mrMode').value);}
function tabRow(parent,items){const tr=document.createElement('tr');for(const item of items){const td=document.createElement('td');td.textContent=item;tr.append(td);}parent.append(tr);}
function countAt(r,m){let count=0;for(const row of r.cells)for(const c of row)if(c&&!c.unknown&&c.margin_db>=m)count++;return count;}
const pct=(n,k)=>k?`${n} / ${k} (${(100*n/k).toFixed(1)}%)`:`${n} / 0`;
function renderSummary(){if(!report)return;el('mrSummary').replaceChildren();for(const r of report.results){const k=r.summary.known,p=r.plan.radio_profile;tabRow(el('mrSummary'),[`${label(p)} (${p.status})`,r.diagnostics?`${k} / ${r.diagnostics.evaluable}（推定 ${r.diagnostics.assumed}）`:k,r.diagnostics?`${r.diagnostics.unknown}（除外 ${r.diagnostics.excluded}） ${Object.entries(r.diagnostics.unknown_reasons).map(([key,n])=>window.AFPEnvironment.reasonLabel(key)+': '+n).join(' / ')}`:r.summary.unknown,pct(r.summary.reachable,k),pct(countAt(r,margin()),k)]);}renderLegend();}
const colors=['#26845f','#9bc694','#e5bc55','#c96c58','#9ca3af'];
function comparisonColor(i,j){const cells=report.results.map(r=>cellAt(r,i,j));if(cells.some(c=>!c||c.unknown))return colors[4];const k=cells.filter(c=>c.margin_db>=margin()).length;return k===0?colors[3]:`hsl(210 65% ${82-48*k/report.results.length}%)`;}
function singleColor(c){return c.unknown?colors[4]:c.margin_db>=margin()?colors[0]:c.reachable?colors[2]:colors[3];}
function renderLegend(){const d=el('mrLegend');d.replaceChildren();const entries=modeResult()?[[`≥ ${margin()} dB`,colors[0]],['受信可能・基準未満',colors[2]],['閾値未満',colors[3]],['不明',colors[4]]]:[[`≥ ${margin()} dB：0方式`,colors[3]],...report.results.map((_,i)=>[`${i+1}方式`,`hsl(210 65% ${82-48*(i+1)/report.results.length}%)`]),['不明あり',colors[4]]];for(const [text,color] of entries){const span=document.createElement('span'),sw=document.createElement('i');sw.style.background=color;span.append(sw,document.createTextNode(text));d.append(span);}}
function draw(){const w=map.clientWidth,h=map.clientHeight,dpr=Math.min(2,window.devicePixelRatio||1),profilesView=active()||rangeMode==='profiles';canvas.style.display=active()?'':'none';el('coverageCanvas').style.visibility=profilesView?'hidden':'';if(typeof obsCanvas!=='undefined')obsCanvas.style.visibility=profilesView?'hidden':'';map.classList.toggle('mr-active',profilesView);map.closest('section').classList.toggle('mr-active-panel',profilesView);el('mrModeLabel').hidden=!active();el('mrMarginLabel').hidden=!active();el('mrLegend').hidden=!active();el('mrDetail').hidden=!active()||!selection;renderRequestContext();if(!active()||!center||!w||!h)return;
 if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);const p=report.results[0].plan,s=p.spacing_m,n=p.center_index,r=modeResult(),a=p.source,nw=covLatLon(a.x-(n+.5)*s,a.y+(n+.5)*s,p),se=covLatLon(a.x+(n+.5)*s,a.y-(n+.5)*s,p),[left,top]=screen(nw.lat,nw.lon),[right,bottom]=screen(se.lat,se.lon),cw=(right-left)/p.size;
 if(right<0||left>w||bottom<0||top>h)return;ctx.globalAlpha=.62;for(let i=0;i<p.size;i++){const y=a.y+(n-i)*s,north=covLatLon(a.x,y+s/2,p),south=covLatLon(a.x,y-s/2,p),[,y1]=screen(north.lat,north.lon),[,y2]=screen(south.lat,south.lon);if(y2<0||y1>h)continue;for(let j=0;j<p.size;j++){const c=cellAt(report.results[0],i,j),x1=left+j*cw;if(!c||x1+cw<0||x1>w)continue;ctx.fillStyle=r?singleColor(cellAt(r,i,j)):comparisonColor(i,j);ctx.fillRect(x1,y1,cw+.25,y2-y1+.25);}}
 ctx.globalAlpha=1;const [sx,sy]=screen(a.lat,a.lon);ctx.fillStyle='#243e48';ctx.strokeStyle='white';ctx.lineWidth=2;ctx.fillRect(sx-6,sy-6,12,12);ctx.strokeRect(sx-6,sy-6,12,12);if(selection){const b=covBounds(p,selection.row,selection.col),g=covLatLon(b.x,b.y,p),[x,y]=screen(g.lat,g.lon);ctx.strokeStyle='#203b33';ctx.beginPath();ctx.moveTo(sx,sy);ctx.lineTo(x,y);ctx.stroke();if(selection.classifiedLink){const l=selection.classifiedLink;const palette={building:'#bc6658',vegetation:'#43845b',greenhouse:'#bc9b44',unknown_obstacle:'#6b7280'};ctx.lineWidth=5;for(const seg of l.obstacle_segments||[]){if(!palette[seg.class])continue;const a=seg.s0_m/l.distance_m,b=seg.s1_m/l.distance_m;ctx.strokeStyle=palette[seg.class];ctx.beginPath();ctx.moveTo(sx+(x-sx)*a,sy+(y-sy)*a);ctx.lineTo(sx+(x-sx)*b,sy+(y-sy)*b);ctx.stroke();}ctx.lineWidth=2;ctx.strokeStyle='#203b33';}ctx.beginPath();ctx.arc(x,y,6,0,Math.PI*2);ctx.stroke();}}
function fitReport(){if(!report)return;const p=report.results[0].plan,a=p.source,s=p.radius_m+p.spacing_m/2,ne=covLatLon(a.x+s,a.y+s,p),sw=covLatLon(a.x-s,a.y-s,p);center={lat:a.lat,lon:a.lon};for(let z=18;z>=8;z--){const x=project(ne.lat,ne.lon,z),y=project(sw.lat,sw.lon,z);if((Math.abs(x[0]-y[0])<=map.clientWidth*.87&&Math.abs(x[1]-y[1])<=map.clientHeight*.87)||z===8){zoom=z;break;}}updateMap();}
function clearSelection(){selection=null;serial++;el('mrDetail').hidden=true;el('mrProfile').setAttribute('hidden','');}
function scrollToCoverageMap(){const tool=window.AFPTools?.current();if(tool==null||tool==='coverage')map.scrollIntoView({block:'start'});}
function setReport(data,where){report=validateReport(data);coverageRevision++;directory=where;clearSelection();const profiles=report.results.map(r=>r.plan.radio_profile);el('mrMode').replaceChildren(...(profiles.length>1?[new Option('比較：基準以上の方式数','__all__')]:[]),...profiles.map(p=>new Option(label(p),p.id)));el('mrProfileMode').replaceChildren(...profiles.map(p=>new Option(label(p),p.id)));el('mrMargin').value=report.results[0].plan.stable_margin_db;el('mrEvidence').replaceChildren();for(const p of profiles){const d=document.createElement('p');d.className='small';d.textContent=`${label(p)} | ${p.status} | ${Object.entries(p.settings).map(([k,v])=>k+'='+v).join(' / ')} | ${p.source}`;el('mrEvidence').append(d);}const p=report.results[0].plan;el('mrFrozen').textContent=`保存条件：N${p.source.id} ${p.source.label} / ${p.source.lat.toFixed(6)}, ${p.source.lon.toFixed(6)} / 高さ ${p.source.antenna_m} → ${p.receiver_antenna_m} m / 半径 ${p.radius_m} m / 格子 ${p.spacing_m} m / ${window.AFPEnvironment.sourceLabel(report.results[0].source_kind)+' / '+window.AFPEnvironment.summary(p)}。現在のFieldと一致するとは限りません。${directory?' 保存先：'+directory:''}`;el('mrOutput').hidden=false;el('mrShow').disabled=false;el('mrShow').checked=true;rangeMode='profiles';window.AFPNetwork?.activate(false);renderSummary();fitReport();}
async function profile(){if(!selection||!report)return;delete selection.classifiedLink;draw();const r=report.results.find(r=>r.plan.radio_profile.id===el('mrProfileMode').value),{row,col}=selection,c=cellAt(r,row,col),s=++serial;el('mrProfile').setAttribute('hidden','');if(!c||c.unknown){el('mrProfileNote').textContent='この地点の断面は未計算です。';return;}el('mrProfileNote').textContent='キャッシュから保存時の断面を検証中…';try{const v=await window.AFPCalculation.pointPost('/api/radio-comparison/profile',{plan:r.plan,row,col,cell:c,source_kind:r.source_kind,tiles:r.tiles,field_document:r.request_snapshot?.field_document,environment_snapshot:r.environment_snapshot,propagation_snapshot:r.propagation_snapshot,compare_engines:true},token,{isCurrent:()=>s===serial,onWait:()=>{if(s===serial)el('mrProfileNote').textContent='前の計算が終了するまで待機中です。';},onStart:()=>{if(s===serial)el('mrProfileNote').textContent='キャッシュから保存時の断面を検証中…';}});if(!v||s!==serial)return;selection.classifiedLink=v.link;draw();drawCoverageProfile(v.link,el('mrProfile'));el('mrProfileNote').textContent=`${label(r.plan.radio_profile)} / ${window.AFPEnvironment.summary(r.plan)} / 青実線：実アンテナの経路、紫破線：P.2108参照線（未校正の予測）`;}catch(e){if(s===serial)el('mrProfileNote').textContent='断面を復元できません：'+e.message;}}
function inspect(pos){const p=report.results[0].plan,x=EARTH*(pos.lon-p.origin_lon)*Math.PI/180*Math.cos(p.origin_lat*Math.PI/180),y=EARTH*(pos.lat-p.origin_lat)*Math.PI/180,row=p.center_index-Math.round((y-p.source.y)/p.spacing_m),col=p.center_index+Math.round((x-p.source.x)/p.spacing_m);if(!cellAt(report.results[0],row,col)){clearSelection();draw();return;}selection={row,col};const b=covBounds(p,row,col),g=covLatLon(b.x,b.y,p);el('mrPoint').textContent=`格子中心 ${g.lat.toFixed(6)}, ${g.lon.toFixed(6)} / ${Math.hypot(b.x-p.source.x,b.y-p.source.y).toFixed(1)} m`;el('mrCells').replaceChildren();for(const r of report.results){const c=cellAt(r,row,col);tabRow(el('mrCells'),[label(r.plan.radio_profile),c?.unknown?window.AFPEnvironment.reasonLabel(c.unknown):c.rssi_dbm.toFixed(1),r.plan.settings.sensitivity_dbm,c?.unknown?'不明':c.margin_db.toFixed(1)]);}if(modeResult())el('mrProfileMode').value=modeResult().plan.radio_profile.id;el('mrDetail').hidden=false;draw();profile();}
function sources(){if(!cfg)return;const old=Number(el('mrSource').value);el('mrSource').replaceChildren(...cfg.nodes.map(n=>new Option(`N${n.id} ${n.label||''}`,n.id)));el('mrSource').value=cfg.nodes.some(n=>n.id===old)?old:coverageSourceId??cfg.nodes[0]?.id??'';updateProfileSelection();}
const priorRefresh=refresh;refresh=function(){priorRefresh();sources();};
const priorDraw=drawCoverage;drawCoverage=function(){priorDraw();draw();};
const priorSelect=selectCoveragePoint;selectCoveragePoint=function(pos){if(active())inspect(pos);else priorSelect(pos);};
const priorBusy=setBusy;setBusy=function(b){priorBusy(b);el('mrControls').disabled=b||!defaults;updateProfileSelection();};
const priorRead=readConfig;readConfig=function(raw,initial=false){priorRead(raw,initial);rangeMode=null;if(report){el('mrShow').checked=false;draw();}};
// Enter legacy workflows explicitly without discarding either saved result.
for(const id of ['coverageRun','coverageFit','obsGoCoverage','obsGoImport','obsFitMap','obsOpen','run'])if(el(id))el(id).addEventListener('click',()=>{rangeMode='observation';if(active())el('mrShow').checked=false;draw();},true);
el('mrGo').onclick=()=>openCoverage();el('mrBack').onclick=()=>{window.AFPTools?.close();map.scrollIntoView({block:'start'});};el('mrShow').onchange=()=>{rangeMode=el('mrShow').checked?'profiles':null;draw();};el('mrFit').onclick=()=>{activateCoverage('profiles');fitReport();map.scrollIntoView({block:'start'});};el('mrMode').onchange=()=>{renderLegend();draw();if(selection&&modeResult()){el('mrProfileMode').value=modeResult().plan.radio_profile.id;profile();}};el('mrMargin').onchange=()=>{if(!validNum(el('mrMargin').valueAsNumber,1,40))el('mrMargin').value=margin();renderSummary();draw();};el('mrProfileMode').onchange=profile;
el('mrClear').onclick=()=>{report=null;clearSelection();el('mrOutput').hidden=true;el('mrShow').checked=false;el('mrShow').disabled=true;draw();info('比較結果を画面から消去しました。保存ファイルは変更していません。');};
el('mrSave').onclick=()=>{if(!report)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)+'\n'],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='multi-radio-comparison.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
el('mrDefaults').onclick=()=>{el('mrProfiles').value=JSON.stringify(defaults,null,2);renderProfileChoices({reset:true});};el('mrImport').onclick=()=>el('mrFile').click();el('mrFile').onchange=async()=>{const f=el('mrFile').files[0];if(!f||busy)return;setBusy(true);try{if(f.size>cap)throw Error('比較JSONは32MB以下にしてください。');setReport(JSON.parse((await f.text()).replace(/^\ufeff/,'')),'読み込んだJSON');info('保存済みの範囲・比較を表示しました。次に計算する入力とは別です。断面の復元には同じDEMキャッシュが必要です。','ok');scrollToCoverageMap();}catch(e){info(e.message,'error');}finally{el('mrFile').value='';setBusy(false);}};
el('mrRun').onclick=async()=>{if(busy)return;try{let config=makeConfig(false);const options={source_id:Number(el('mrSource').value),radius_m:el('mrRadius').valueAsNumber,spacing_m:el('mrSpacing').valueAsNumber,receiver_antenna_m:el('mrHeight').valueAsNumber,stable_margin_db:margin()},profiles=selectedProfiles();const gridCount=checkCoverageOptions(options);config=window.AFPEnvironment.preparePrediction(config,profiles);config=await window.AFPEnvironmentUI.prepareCoverage(config,options,profiles);window.AFPEnvironment.requireReady(config,profiles,{sourceIds:[options.source_id],receiver:true});observeCalculationInput();const generation=calculationGeneration;setBusy(true);info(`到達範囲を計算中：${window.AFPEnvironment.summary(config)} / 半径 ${options.radius_m}m・格子 ${options.spacing_m}m・${gridCount.toLocaleString()}地点。進捗パネルで確認できます。`);const r=await covPost('/api/radio-comparison',{config,coverage:options,profiles});observeCalculationInput();if(generation!==calculationGeneration){info('計算中に条件が変わりました。保存結果は現在案に適用していません。');return;}try{setReport(r.report,r.directory);}catch(error){throw Error('計算は完了しましたが地図に結果を表示できません。保存先：'+(r.directory||'不明')+'。詳細：'+error.message);}info((profiles.length===1?'到達範囲を計算しました。格子を選ぶと予測値と断面を確認できます。':'選んだ方式の範囲を計算しました。方式切替と格子クリックで比較できます。')+(r.calculation_timing?' 計算・保存 '+window.AFPEnvironmentCache.duration(r.calculation_timing.elapsed_s)+'。':''),'ok');scrollToCoverageMap();}catch(e){info(e.reason==='calculation_cancelled'?e.message:'到達範囲の更新が完了していません。'+e.message+(report?' 表示中の保存済み結果と今回の条件を混同しないでください。':''),'error');}finally{setBusy(false);}};
el('mrPickMode').onchange=updateProfileSelection;el('mrSingleProfile').onchange=updateProfileSelection;el('mrProfiles').oninput=updateProfileSelection;el('mrProfiles').onchange=()=>renderProfileChoices();for(const id of ['mrSource','mrRadius','mrSpacing','mrHeight'])el(id).addEventListener('change',renderRequestContext);
el('mrTerrainConditions').onclick=()=>window.AFPTools?window.AFPTools.open('research',{section:'conditions'}):el('settings').scrollIntoView({block:'start'});
function activateCoverage(mode='profiles',{nodeId}={}){
 assert(['profiles','observation'].includes(mode),'到達範囲の表示方式を確認してください。');
 if(nodeId!=null){const id=Number(nodeId);assert(cfg?.nodes.some(n=>n.id===id),'指定した機器が現在のFieldにありません。');if(mode==='profiles')el('mrSource').value=String(id);else{coverageSourceId=id;el('coverageSource').value=String(id);checkCoverageCurrent();coverageEstimate();}}
 if(window.AFPNetwork?.isPreviewing())window.AFPNetwork.exitPreview();rangeMode=mode;el('mrShow').checked=mode==='profiles'&&!!report;if(mode==='observation')el('coverageShow').checked=true;
 window.AFPNetwork?.activate(false);updateMap();renderRequestContext();return coverageState(mode);
}
function openCoverage(nodeId,mode='profiles'){
 if(window.AFPTools)return window.AFPTools.open('coverage',{mode,...(nodeId==null?{}:{nodeId})});
 activateCoverage(mode,{nodeId});(mode==='profiles'?panel:el('coverageRun').closest('section')).scrollIntoView({block:'start'});return true;
}
function coverageState(mode='profiles'){
 const frozen=mode==='profiles'?report?.results[0].plan.source:coverage?.result.plan.source;
 return {mode,sourceId:mode==='profiles'?Number(el('mrSource').value)||null:coverageSourceId,hasResult:mode==='profiles'?!!report:!!coverage,active:mode==='profiles'?active():rangeMode!=='profiles'&&!!coverage&&el('coverageShow').checked&&el('obsMetric')?.value!=='residual',frozenSource:frozen?{id:frozen.id,label:frozen.label,lat:frozen.lat,lon:frozen.lon,antenna_m:frozen.antenna_m}:null,inputsMatch:mode==='profiles'?requestMatchesReport():!!coverage&&coverageSignature===coverageKey()};
}
function captureDisplay(){return {mode:rangeMode,showProfiles:el('mrShow').checked,showObservation:el('coverageShow').checked};}
function restoreDisplay(value){
 if(!value||![null,'profiles','observation'].includes(value.mode)||typeof value.showProfiles!=='boolean'||typeof value.showObservation!=='boolean')return false;
 rangeMode=value.mode;el('mrShow').checked=value.showProfiles&&!!report;el('coverageShow').checked=value.showObservation&&!!coverage;draw();return true;
}
// Keep imported observations independent of the editable Field and expose only
// explicit operations. Changing display mode never starts a calculation.
function overlayContext(){
 let profiles=[],chosen=[];try{profiles=draftProfiles();chosen=selectedProfiles();}catch(_){/* An incomplete draft is not a prediction. */}
 const frozen=active()?report?.results[0].plan:null;
 const draftSource=cfg?.nodes.find(n=>n.id===Number(el('mrSource').value))??null;
 const source=frozen?.source??draftSource;
 return {active:active(),rangeMode,source:source?{id:source.id,label:source.label||'',lat:source.lat,lon:source.lon,antenna_m:source.antenna_m??2}:null,
  report,displayedProfile:active()?modeResult()?.plan.radio_profile??null:null,profiles,selectedProfiles:chosen,
  receiverAntennaM:frozen?.receiver_antenna_m??el('mrHeight').valueAsNumber,draftReceiverAntennaM:el('mrHeight').valueAsNumber,
  draftSource:draftSource?{id:draftSource.id,label:draftSource.label||'',lat:draftSource.lat,lon:draftSource.lon,antenna_m:draftSource.antenna_m??2}:null,inputsMatch:requestMatchesReport()};
}
function selectTechnology(mode){
 assert(Object.hasOwn(names,mode),'実測の通信方式を確認してください。');
 const saved=report?.results.find(r=>r.plan.radio_profile.technology===mode);
 rangeMode='profiles';clearSelection();
 if(saved){el('mrMode').value=saved.plan.radio_profile.id;el('mrProfileMode').value=saved.plan.radio_profile.id;el('mrShow').checked=true;renderLegend();}
 else{el('mrShow').checked=false;try{const p=draftProfiles().find(p=>p.technology===mode);if(p){el('mrPickMode').value='single';el('mrSingleProfile').value=p.id;updateProfileSelection();}}catch(_){}}
 window.AFPNetwork?.activate(false);updateMap();notifyCoverage();return !!saved;
}
function useObservationSettings(recorded,mode){
 const list=draftProfiles();let changed=false;const carry=[];
 for(const p of list){if(mode&&p.technology!==mode)continue;const value=recorded?.[p.technology]?.frequency_mhz;if(validNum(value,100,6000)&&p.settings.frequency_mhz!==value){const policy=cfg?.propagation?.extra_loss_policy?.[p.id];if(policy?.action==='omit'&&window.AFPEnvironment.policyMatches(policy,p.settings))carry.push([p.id,value]);p.settings.frequency_mhz=value;p.status='hypothesis';if(!p.source.includes('周波数は読み込んだ測定記録に合わせて設定'))p.source+=' / 周波数は読み込んだ測定記録に合わせて設定';changed=true;}}
 if(carry.length)editConfig('測定周波数への反映（追加損失を適用しない判断を維持）',()=>{for(const [id,f] of carry)cfg.propagation.extra_loss_policy[id].settings.frequency_mhz=f;});
 if(changed){el('mrProfiles').value=JSON.stringify(list,null,2);renderProfileChoices();info('記録された周波数を次回の予測条件に反映しました。固定局の送信出力・感度・利得は条件欄で確認し、計算を実行してください。');}
 return changed;
}
function showMeasuredOnly(){
 rangeMode='profiles';el('mrShow').checked=false;clearSelection();
 window.AFPNetwork?.activate(false);updateMap();notifyCoverage();
}
function comparisonRequest(){return {config:makeConfig(false),coverage:{source_id:Number(el('mrSource').value),radius_m:el('mrRadius').valueAsNumber,spacing_m:el('mrSpacing').valueAsNumber,receiver_antenna_m:el('mrHeight').valueAsNumber,stable_margin_db:margin()},profiles:copy(selectedProfiles())};}
function designPoint(){
 if(!selection||!report)return null;
 const r=report.results.find(r=>r.plan.radio_profile.id===el('mrProfileMode').value);
 if(!r)return null;
 const {row,col}=selection,c=cellAt(r,row,col),p=r.plan;
 if(!c||c.unknown==='source_location')return null;
 const b=covBounds(p,row,col),g=covLatLon(b.x,b.y,p);
 return {target:g,margin:margin(),frozen:copy({plan:p,row,col,cell:c,source_kind:r.source_kind,tiles:r.tiles,
  field_document:r.request_snapshot?.field_document,environment_snapshot:r.environment_snapshot,propagation_snapshot:r.propagation_snapshot})};
}
window.AFPCoverage={designPoint,comparisonRequest,validateReport,showComparisonReport(data){setReport(data,'モデル比較の保存条件');scrollToCoverageMap();},open:openCoverage,activate:activateCoverage,state:coverageState,captureDisplay,restoreDisplay,overlayContext,selectTechnology,useObservationSettings,showMeasuredOnly};
(async()=>{try{const response=await fetch('/api/radio-profiles');if(!response.ok)throw Error('初期プロファイル取得失敗');defaults=await response.json();el('mrProfiles').value=JSON.stringify(defaults,null,2);renderProfileChoices({reset:true});el('mrControls').disabled=busy;sources();info('基準端末とプロファイルを選び、範囲を計算します。開くだけでは計算しません。');}catch(e){info(e.message,'error');}})();
})();
