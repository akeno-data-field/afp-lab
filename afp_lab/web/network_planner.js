/* Network planning is a separate view of the existing Field geometry. */
(() => {
'use strict';
const roles={sensor:'センサー',observation:'観測局',relay:'中継局',collector:'収集拠点',mobile:'移動局'};
const radioNames={lora:'LoRa',esp_now:'ESP-NOW',esp_now_lr:'ESP-NOW LR'};
const radioColors={lora:'#8b62af',esp_now:'#438e6c',esp_now_lr:'#307db7'};
const states={predicted_feasible:'基準を満たす予測',unknown:'地形データ不足',below_margin:'マージン不足',no_compatible_route:'互換経路なし'};
const el=id=>$(id), name=p=>`${radioNames[p.technology]||p.technology} / ${p.id}`;
const panel=document.createElement('section');panel.className='panel';panel.id='npPanel';panel.dataset.section='settings';
panel.innerHTML=`<div class="panelhead"><h2 id="npPanelTitle">通信条件を設定</h2><button id="npBack" type="button">地図へ戻る</button></div>
<div class="body"><div class="coverage-actions" aria-label="通信網の設定項目"><button type="button" id="npShowSettings" aria-controls="npConditionFields" aria-pressed="true">通信条件</button><button type="button" id="npShowEquipment" aria-controls="npEquipmentFields" aria-pressed="false">機器の用途・通信方式</button></div>
<fieldset id="npControls" disabled><div id="npConditionFields"><p class="small">接続を評価する最低マージンと、使用する無線の仮説・出典を設定します。変更後は「配置を確認」で結果を更新できます。</p><div class="coverage-actions"><label>経路の最低マージン (dB)<input id="npMargin" type="number" min="0" max="40" step="0.1" value="10"></label></div>
<details><summary>Radio Profiles — 使用する仮説・出典・設定</summary><p class="small">下のプロファイルを適用してから端末ごとに選択します。仮説であり実機設定ではありません。</p><textarea id="npProfiles" rows="10" spellcheck="false" style="width:100%;font-family:monospace"></textarea><div class="coverage-actions"><button type="button" id="npApplyProfiles">プロファイルを適用</button><button type="button" id="npDefaults">初期プロファイルに戻す</button></div></details>
</div><div id="npEquipmentFields" hidden><p class="small">機器ごとの用途、通信方式、発生データをまとめて設定します。追加・移動は地図で行います。対象外の端末は計算に含めず、観測局・中継局のみ転送を仮定します。</p>
<div class="np-table"><table><thead><tr><th>端末 / 高さ</th><th>役割</th><th>対応プロファイル</th><th>発生データ</th></tr></thead><tbody id="npRows"></tbody></table></div>
<p class="small">センサー・移動局はデータ需要必須（初期入力32 B / 300 s）。観測局・中継局は任意。すべて変更可能。対応プロファイルは明示的に選択してください。</p></div><div class="coverage-actions"><button type="button" class="primary" id="npRun">配置を確認</button><button type="button" id="npSaveField">通信網Field JSONを保存</button><button type="button" id="npSaveReport" disabled>結果JSONを保存</button></div></fieldset>
<p id="npStatus" class="status" role="status">初期プロファイルを読み込み中。</p><div id="npSummary" class="small"></div></div>`;
el('coverageRun').closest('section').before(panel);
const toolbar=document.createElement('div');toolbar.className='mapfooter';toolbar.id='npToolbar';
toolbar.innerHTML=`<button type="button" id="npGo">通信条件を設定</button><button type="button" id="npOptimizeGo" disabled>経路・運用候補を探索</button><label><input type="checkbox" id="npShow"> 通信網を表示</label><label><input type="checkbox" id="npFlowMode" disabled> 全体の流量</label><span id="npMapStatus" class="small"></span><div id="npLegend" class="small" hidden style="width:100%">端末：● センサー / ■ 観測局・中継局・収集拠点 / ● 移動局（役割は各端末のツールチップ）<br>経路：<span style="color:#8b62af">━ LoRa</span> / <span style="color:#438e6c">━ ESP-NOW</span> / <span style="color:#307db7">━ ESP-NOW LR</span> / 破線は診断経路</div><div id="npSelectors" hidden><label>データ発生源 <select id="npSource"></select></label><label>経路候補 <select id="npRoute"></select></label><button id="npFit" type="button">全端末を表示</button></div>`;
map.parentElement.before(toolbar);
const detail=document.createElement('div');detail.id='npDetail';detail.className='body';detail.hidden=true;
detail.innerHTML=`<h3>経路の詳細</h3><p id="npRouteStatus" class="small"></p><div class="np-table"><table><thead><tr><th>区間</th><th>無線 / 仮説</th><th>距離 (m)</th><th>RSSI (dBm)</th><th>マージン (dB)</th><th>断面</th></tr></thead><tbody id="npHops"></tbody></table></div><p id="npProfileNote" class="small" role="status"></p><svg id="npProfile" viewBox="0 0 600 220" hidden style="width:100%;background:#f8faf8"></svg>`;
map.parentElement.after(detail);
const ns='http://www.w3.org/2000/svg';
const svg=document.createElementNS(ns,'svg');svg.classList.add('np-route-layer');svg.setAttribute('aria-hidden','true');map.insertBefore(svg,overlay);
const style=document.createElement('style');style.textContent=`
.np-table{overflow-x:auto;margin:10px 0}.np-table table{width:100%;border-collapse:collapse;font-size:12px}.np-table th,.np-table td{padding:7px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line,#dce5df);white-space:normal}.np-table td label{display:block;font-size:12px}.np-table input[type=number]{width:92px}.np-table select{min-width:100px}.np-table label input[type=checkbox]{margin-right:4px}.np-table td small{display:block}.np-table td .np-demand-row{display:flex;gap:5px;flex-wrap:wrap}.np-table td .np-demand-row label{font-size:11px}#npSelectors{display:flex;gap:8px;flex-wrap:wrap;align-items:center;width:100%}#npSelectors[hidden],#npDetail[hidden],#npProfile[hidden]{display:none}#npSelectors select{max-width:100%;width:auto}#npToolbar label{display:flex;align-items:center;gap:5px}#npDetail h3{margin:0 0 5px}.np-route-layer{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:2;display:none}#map.np-active .np-route-layer{display:block}#map.np-active .coverage-layer,#map.np-active #overlay>svg{visibility:hidden!important}.np-active-panel #obsInspector,.np-active-panel #obsMapTools,.np-active-panel .obs-map-legend,.np-active-panel #mrDetail{display:none!important}#map.np-active .node[data-np-role=sensor]{background:#438e6c}#map.np-active .node[data-np-role=observation]{background:#217b9c;border-radius:5px}#map.np-active .node[data-np-role=relay]{background:#8067aa;border-radius:5px}#map.np-active .node[data-np-role=collector]{background:#32465b;border-radius:5px}#map.np-active .node[data-np-role=mobile]{background:#b87939}#map.np-active .node:not([data-np-role]){opacity:.55}#npProfiles{box-sizing:border-box}#npStatus{overflow-wrap:anywhere}#npSummary{overflow-wrap:anywhere;white-space:pre-wrap}`;document.head.append(style);
const editorStyle=document.createElement('style');editorStyle.textContent=`#npNodeDetails .np-node-field{display:flex;flex-direction:column;gap:5px;margin:4px 0 12px}#npNodeDetails .np-node-field label{display:block;font-size:12px}#npNodeDetails .np-node-field input[type=checkbox]{margin-right:5px}#npNodeDetails .np-demand-row{display:grid;grid-template-columns:1fr 1fr;gap:8px}#npNodeDetails .np-demand-row input{width:100%;box-sizing:border-box}#ndBody .nd-recovery{padding:10px;border:1px solid #d4b69b;border-radius:5px;margin:10px 0}#ndBody .nd-recovery p{margin:5px 0}`;document.head.append(editorStyle);
let defaults=null,report=null,runId=null,signature=null,serial=0,directory='',profileDirty=false;
// The request owns the server slot independently of the editable Field. A load
// or edit invalidates its result, but does not claim to cancel server work.
let networkRequest=null,inputError='',labelSignature='';
let comparisonPreview=null,previewReturn=null,workspaceRequest=null,workspaceSequence=0,workspaceEpoch=0;
let comparisonNotice='',comparisonFailure=false,adoptedEvidence=null,temporalOffsets={};
let pendingOperation=null,unresolvedEvaluation=null,missingDesignReference=null;
const idleWaiters=[];
const evaluation=window.AFPPlannerEvaluation.create({onChange:notifyEvaluation});
function notifyEvaluation(){window.AFPWorkspace?.renderEvaluation();window.AFPComparison?.render(comparisonState());window.AFPTools?.sync();if(!calculationsPending()&&!ndBusy)for(const resolve of idleWaiters.splice(0))resolve();}
function evaluationInput(scope='current'){
 if(!cfg)return null;
 const state=window.AFPWorkspace?.state;
 const config=state?(scope==='comparison'?state.comparisonNetworkConfig():state.currentNetworkConfig()):copy(cfg);
 config.geography={...config.geography,profile_step_m:el('step').valueAsNumber};
 const p=copy(profiles());return {config:window.AFPEnvironment.preparePrediction(config,p),profiles:p};
}
function calculationsPending(){return busy||!!networkRequest||flowInFlight||temporalRunning||optimizationRunning;}
function info(message,kind=''){el('npStatus').textContent=message;el('npStatus').className='status'+(kind?' '+kind:'');}
function active(){return el('npShow').checked;}
function draft(){return Array.isArray(cfg?.network?.nodes)?cfg.network:null;}
function ensureDraft(){if(!cfg.network||!Array.isArray(cfg.network.nodes))cfg.network={margin_db:10,nodes:[]};return cfg.network;}
function profiles(){if(cfg&&Object.hasOwn(cfg,'network_profiles')){try{return validateProfileList(cfg.network_profiles);}catch(e){return [];}}return defaults||[];}
function rowFor(id){return draft()?.nodes.find(n=>n&&n.id===id&&Object.hasOwn(roles,n.role)&&Array.isArray(n.profiles));}
function nodeLabel(id){const n=cfg?.nodes.find(n=>n.id===id);return `N${id}${n?.label?' '+n.label:''}`;}
function resetSection(){serial++;el('npProfile').setAttribute('hidden','');el('npProfileNote').textContent='';}
function clearResult(reason=''){adoptedEvidence=null;resetFlow();report=null;runId=null;signature=null;directory='';resetSection();el('npSaveReport').disabled=true;el('npSummary').textContent='';el('npSelectors').hidden=true;el('npDetail').hidden=true;svg.replaceChildren();if(reason)info(reason);}
function currentSignature(scope='current'){const input=evaluationInput(scope);return input?window.AFPPlannerEvaluation.inputKey(input):null;}
function designSignature(){return currentSignature('comparison')+JSON.stringify(window.AFPWorkspace?[...window.AFPWorkspace.state.optionalCandidateIds].sort((a,b)=>a-b):[]);}
function checkResult(){const key=currentSignature();if(pendingOperation&&pendingOperation.inputKey!==key){pendingOperation=null;unresolvedEvaluation=null;clearResult('保存した運用条件の前提が変更されました。配置を再確認してから、容量・時間条件を確認してください。');}if(evaluation.syncKey(key))inputError='';if(report&&signature!==key)clearResult('配置・役割・無線または需要条件が変更されました。配置を再確認してください。');}
function setRole(id,role){editConfig('用途の変更',()=>{const d=ensureDraft(),old=rowFor(id);d.nodes=d.nodes.filter(n=>n.id!==id);if(role){const n={id,role,profiles:[...(old?.profiles||[])]};if(role!=='collector'&&(old?.demand||role==='sensor'||role==='mobile'))n.demand=old?.demand&&typeof old.demand==='object'?old.demand:{bytes_per_sample:32,interval_s:300};d.nodes.push(n);}d.nodes.sort((a,b)=>a.id-b.id);});}
function addInput(parent,text,value,min,max,step,onchange){const l=document.createElement('label'),i=document.createElement('input');l.textContent=text;i.type='number';i.min=min;i.max=max;i.step=step;i.value=value??'';i.onchange=()=>onchange(Number.isFinite(i.valueAsNumber)?i.valueAsNumber:null);l.append(i);parent.append(l);return i;}
function checkbox(parent,text,checked,handler){const l=document.createElement('label'),i=document.createElement('input');i.type='checkbox';i.checked=checked;i.onchange=()=>handler(i.checked);l.append(i,document.createTextNode(text));parent.append(l);return l;}
function reconcile(){if(!cfg||!draft()||!Array.isArray(draft().nodes))return;const ids=new Set(cfg.nodes.map(n=>n.id));draft().nodes=draft().nodes.filter(n=>n&&ids.has(n.id));}
// A single editor renders both the full network table and the selected map node.
// Keep cfg.network.nodes as the only source of role/profile/demand metadata.
function editControl(input,id,key){input.dataset.npEditNode=id;input.dataset.npEditKey=key;return input;}
function changeNetworkNode(id,label,update){editConfig(label,()=>{const node=rowFor(id);if(node)update(node);});}
function renderNodeControls(field,b,c,d){const n=rowFor(field.id),id=field.id,select=document.createElement('select');select.setAttribute('aria-label',`N${id} の役割`);select.replaceChildren(new Option('通信網の対象外',''),...Object.entries(roles).map(([k,v])=>new Option(v,k)));editControl(select,id,'role');select.value=n?.role??'';select.onchange=()=>setRole(id,select.value);b.append(select);
 if(!n){c.textContent='—';d.textContent='—';return;}
 const picked=new Set(n.profiles.filter(x=>typeof x==='string')),known=new Set(profiles().map(p=>p.id));
 for(const p of profiles()){const key='profile:'+p.id,l=checkbox(c,name(p),picked.has(p.id),checked=>{changeNetworkNode(id,'対応通信方式の変更',node=>{const ids=new Set(node.profiles);if(checked)ids.add(p.id);else ids.delete(p.id);node.profiles=[...ids].sort();});});l.title=`${p.status}: ${p.source}`;editControl(l.querySelector('input'),id,key);}
 for(const pid of picked)if(!known.has(pid))editControl(checkbox(c,`未定義: ${pid}`,true,checked=>{if(!checked)changeNetworkNode(id,'未定義プロファイルの解除',node=>{node.profiles=node.profiles.filter(x=>x!==pid);});}).querySelector('input'),id,'unknown-profile:'+pid);
 if(n.role==='collector'){d.textContent='収集のみ';return;}
 const required=n.role==='sensor'||n.role==='mobile';if(!required)editControl(checkbox(d,'自身も観測・送信',!!n.demand,checked=>{changeNetworkNode(id,'自身の観測データの変更',node=>{if(checked)node.demand={bytes_per_sample:32,interval_s:300};else delete node.demand;});}).querySelector('input'),id,'own-demand');
 if(required&&(!n.demand||typeof n.demand!=='object')){const fix=document.createElement('button');fix.type='button';fix.textContent='需要を設定';fix.onclick=()=>{changeNetworkNode(id,'データ需要の設定',node=>{node.demand={bytes_per_sample:32,interval_s:300};});};d.append(fix);}
 if(n.demand&&typeof n.demand==='object'){const f=document.createElement('div');f.className='np-demand-row';for(const [key,label,min,max,step] of [['bytes_per_sample','byte/回',1,1000000,1],['interval_s','秒/回',.1,31536000,.1]])editControl(addInput(f,label,n.demand[key],min,max,step,v=>{if(!validNum(v,min,max)||(key==='bytes_per_sample'&&!Number.isInteger(v))){window.AFPWorkspace?.notice('データ量・送信周期の範囲を確認してください。',true);renderRows();return;}changeNetworkNode(id,'データ需要の変更',node=>{node.demand[key]=v;});}),id,key);d.append(f);}
}
let placementId=null;
function renderPlacementEditor(){if(window.AFPWorkspace){window.AFPWorkspace.render();return;}const host=el('editor');if(!host||typeof selected==='undefined')return;let details=el('npNodeDetails');if(!details){details=document.createElement('details');details.id='npNodeDetails';details.style.marginTop='12px';const summary=document.createElement('summary');summary.textContent='通信網での役割・無線・データ需要';const content=document.createElement('div');content.id='npNodeControls';content.style.padding='8px 0';details.append(summary,content);host.append(details);}
 const field=cfg?.nodes.find(n=>n.id===selected),content=el('npNodeControls');content.replaceChildren();if(!field){details.hidden=true;placementId=null;return;}details.hidden=false;if(placementId!==field.id){details.open=!rowFor(field.id);placementId=field.id;}
 const n=rowFor(field.id);details.firstElementChild.textContent=`通信網の設定 — ${n?roles[n.role]:'対象外（役割未設定を含む）'}`;
 const help=document.createElement('p');help.className='small';help.textContent='通信網設計と共通の設定です。従来のLoRa通信実験のチャネル・中継許可とは独立しています。変更は即時反映されます。';content.append(help);
 if(!defaults){content.append(document.createTextNode('無線プロファイルを読み込み中。'));return;}
 const b=document.createElement('div'),c=document.createElement('div'),d=document.createElement('div');b.className=c.className=d.className='np-node-field';for(const [part,title] of [[b,'役割'],[c,'対応無線'],[d,'自身のデータ需要']]){const h=document.createElement('strong');h.className='small';h.textContent=title;content.append(h,part);}renderNodeControls(field,b,c,d);
 const back=document.createElement('button');back.type='button';back.textContent='段階設計へ戻る';back.onclick=()=>{if(el('npDesignGo'))el('npDesignGo').click();};content.append(back);
}
function renderRows(){if(!cfg)return;const focus=window.AFPWorkspace?.rememberFocus();reconcile();const body=el('npRows');body.replaceChildren();el('npMargin').value=draft()?(draft().margin_db??''):10;for(const field of cfg.nodes){const tr=document.createElement('tr'),a=document.createElement('td'),b=document.createElement('td'),c=document.createElement('td'),d=document.createElement('td');a.textContent=nodeLabel(field.id);const sub=document.createElement('small');sub.textContent=`${field.antenna_m??2} m`;a.append(sub);renderNodeControls(field,b,c,d);tr.append(a,b,c,d);body.append(tr);}renderPlacementEditor();el('npRun').disabled=!defaults||busy||cfg.nodes.length<2;window.AFPWorkspace?.restoreFocus(focus);}
function setProfileText(){el('npProfiles').value=JSON.stringify(cfg&&Object.hasOwn(cfg,'network_profiles')?cfg.network_profiles:profiles(),null,2);profileDirty=false;notifyEvaluation();}
function validateProfileList(list){if(!Array.isArray(list)||list.length<1||list.length>8)throw Error('Radio Profileは1〜8件のJSON配列にしてください。');const ids=new Set();for(const p of list){if(!p||typeof p.id!=='string'||!/^[a-z0-9][a-z0-9_-]{0,63}$/.test(p.id)||ids.has(p.id)||!Object.hasOwn(radioNames,p.technology)||!['hypothesis','vendor_reference','measured'].includes(p.status)||typeof p.source!=='string'||!p.source.trim()||p.source.length>2000||!p.settings||Object.keys(p.settings).length!==5||!['id','technology','status','source','settings'].every(k=>Object.hasOwn(p,k))||Object.keys(p).length!==5)throw Error('Radio ProfileのID・方式・出典・状態を確認してください。');ids.add(p.id);for(const [k,lo,hi] of [['frequency_mhz',100,6000],['tx_dbm',-50,40],['sensitivity_dbm',-180,-40],['extra_loss_db',0,100],['antenna_gain_db',-30,30]])if(!validNum(p.settings[k],lo,hi))throw Error(`${p.id}: ${k} が不正です。`);if(p.technology!=='lora'&&!validNum(p.settings.frequency_mhz,2412,2484))throw Error(`${p.id}: ESP-NOW周波数が不正です。`);}return list;}
function applyProfiles(list){const value=copy(validateProfileList(list));editConfig('無線プロファイルの変更',()=>{cfg.network_profiles=value;});setProfileText();info('プロファイルを適用しました。各端末の対応方式を確認してください。','ok');}
function configForNetwork(scope='current'){if(profileDirty)throw Error('編集したRadio Profileを先に適用してください。');const d=ensureDraft();const p=validateProfileList(Object.hasOwn(cfg,'network_profiles')?cfg.network_profiles:profiles());cfg.network_profiles=copy(p);reconcile();if(!validNum(d.margin_db,0,40))throw Error('最低マージンは0〜40 dBです。');const config=makeConfig(false),state=window.AFPWorkspace?.state;if(state)config.network=scope==='comparison'?state.comparisonNetworkConfig().network:state.currentNetworkConfig().network;return window.AFPEnvironment.preparePrediction(config,p);}
function download(data,filename){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function selectedDemand(){return report?.demands.find(d=>d.source_id===Number(el('npSource').value));}
function selectedRoute(){const d=selectedDemand();if(!d)return null;return d.alternatives[Number(el('npRoute').value)]??d.diagnostic_path??null;}
function routeLabel(r){return r.links.map(l=>`N${l.src} —${radioNames[l.technology]}→ `).join('')+`N${r.collector_id} / ${r.bottleneck_margin_db==null?'不明':r.bottleneck_margin_db.toFixed(1)+' dB'}`;}
function selectSource(){const d=selectedDemand();el('npRoute').replaceChildren();if(d){if(d.alternatives.length)el('npRoute').replaceChildren(...d.alternatives.map((r,i)=>new Option(routeLabel(r),i)));else if(d.diagnostic_path)el('npRoute').append(new Option('診断のみ：'+routeLabel(d.diagnostic_path),'0'));else el('npRoute').append(new Option('候補なし',''));}el('npRoute').disabled=!d||!d.alternatives.length;renderDetail();updateMap();}
const fmt=n=>n==null?'不明':Number(n).toFixed(1);
function getLink(h){return report.links.find(l=>l.a===Math.min(h.src,h.dst)&&l.b===Math.max(h.src,h.dst)&&l.profile_id===h.profile_id);}
function routeStatusText(d,r){return `${nodeLabel(d.source_id)} / ${states[d.state]} / ${d.demand.offered_payload_bps.toFixed(3)} bps（ペイロード） / ${d.alternatives.length}候補${r?' / '+r.hops+'ホップ / 最小マージン '+fmt(r.bottleneck_margin_db)+' dB':''}。診断経路は実現可能候補ではありません。`;}
function renderDetail(){resetSection();const d=selectedDemand(),r=selectedRoute(),body=el('npHops');body.replaceChildren();el('npDetail').hidden=!active()||!d;if(!d)return;el('npRouteStatus').textContent=routeStatusText(d,r);if(!r)return;for(const h of r.links){const l=getLink(h),p=report.plan.profiles.find(p=>p.id===h.profile_id),tr=document.createElement('tr');for(const v of [`N${h.src} → N${h.dst}`,`${name(p)} (${p.status})`,fmt(l.distance_m),fmt(l.rssi_dbm),fmt(l.margin_db)]){const td=document.createElement('td');td.textContent=v;tr.append(td);}const td=document.createElement('td'),b=document.createElement('button');b.type='button';b.textContent='経路断面';b.disabled=l.state==='unknown';if(l.state==='unknown'){const reason=document.createElement('span');reason.textContent=window.AFPEnvironment.reasonLabel(l.reason||l.unknown);td.append(reason);}b.onclick=()=>showSection(h);td.append(b);tr.append(td);body.append(tr);}}
async function showSection(h){const s=++serial,id=runId;el('npProfile').setAttribute('hidden','');el('npProfileNote').textContent='保存条件とDEMキャッシュを照合中…';try{const v=await covPost('/api/network-plan/profile',{run_id:id,src:h.src,dst:h.dst,profile_id:h.profile_id});if(s!==serial||id!==runId||!active())return;drawCoverageProfile(v.link,el('npProfile'));el('npProfileNote').textContent=`N${h.src} → N${h.dst} / ${name(v.radio_profile)} / ${window.AFPEnvironment.summary(report.plan)} / 未校正の予測。`;}catch(e){if(s===serial)el('npProfileNote').textContent='断面を表示できません：'+e.message;}}
function showResult(response,{inputKey=currentSignature(),preserveView=false,registered=false}={}){
 if(!registered){const ticket=evaluation.begin(evaluationInput(),inputKey);try{evaluation.accept(ticket,response);}catch(error){evaluation.fail(ticket,error);throw error;}finally{evaluation.finish(ticket);}}
 const saved=evaluation.snapshot().current;if(!saved||saved.inputKey!==inputKey)throw Error('現在案と評価結果の条件が一致しません。配置を再確認してください。');
 response=saved.response;adoptedEvidence=null;resetFlow();report=response.report;runId=response.run_id;directory=response.directory;signature=inputKey;el('npSaveReport').disabled=false;el('npSource').replaceChildren(...report.demands.map(d=>new Option(`${nodeLabel(d.source_id)} / ${states[d.state]} / ${d.alternatives.length}候補`,d.source_id)));const s=report.summary;el('npSummary').textContent=`${s.demand_count}データ発生源 / ${s.link_count}リンク予測\n基準を満たす ${s.predicted_feasible} / 不明 ${s.unknown} / マージン不足 ${s.below_margin} / 互換経路なし ${s.no_compatible_route}\n${window.AFPEnvironment.sourceLabel(report.source_kind)+' / '+window.AFPEnvironment.summary(report.plan)} / 最低マージン ${report.plan.margin_db} dB / 保存先：${directory}\n通信容量・電力・配送確率は未評価。単一の経路を自動採用しません。`;activate(true);selectSource();if(!preserveView){fit();map.scrollIntoView({block:'start'});}notifyEvaluation();}
function draw(){checkResult();notifyEvaluation();if(comparisonPreview){drawPreview();return;}map.classList.remove('pw-preview-map');const on=active();map.classList.toggle('np-active',on);map.closest('section').classList.toggle('np-active-panel',on);el('npLegend').hidden=!on;setFlowVisibility();el('npSelectors').hidden=!on||!report||flowOn();el('npDetail').hidden=!on||!report||!selectedDemand()||flowOn();el('npMapStatus').textContent=on?(report?'選択した経路を表示（LoRa実測・比較予測は一時非表示）':'端末の役割を表示（未評価）'):'';svg.replaceChildren();if(!on||!report||!center)return;if(flowOn()){el('npMapStatus').textContent='全体流量 / 線幅は固定対数尺度（上限あり）、数値は平均bps。';drawFlow();return;}const r=selectedRoute();if(!r)return;svg.setAttribute('viewBox',`0 0 ${map.clientWidth} ${map.clientHeight}`);const nodes=new Map(report.plan.nodes.map(n=>[n.id,n]));const defs=document.createElementNS(ns,'defs');svg.append(defs);for(const [i,h] of r.links.entries()){const a=nodes.get(h.src),b=nodes.get(h.dst),[x1,y1]=screen(a.lat,a.lon),[x2,y2]=screen(b.lat,b.lon),l=Math.hypot(x2-x1,y2-y1);if(l<1)continue;const ux=(x2-x1)/l,uy=(y2-y1)/l,pad=Math.min(18,l/4),color=h.state==='eligible'?radioColors[h.technology]:h.state==='unknown'?'#777':'#ba5549';const line=document.createElementNS(ns,'line');const marker=document.createElementNS(ns,'marker');marker.setAttribute('id','np-arrow-'+i);marker.setAttribute('markerWidth','7');marker.setAttribute('markerHeight','7');marker.setAttribute('refX','6');marker.setAttribute('refY','3.5');marker.setAttribute('orient','auto');const arrow=document.createElementNS(ns,'path');arrow.setAttribute('d','M0 0 L7 3.5 L0 7 Z');arrow.setAttribute('fill',color);marker.append(arrow);defs.append(marker);for(const [k,v] of Object.entries({x1:x1+ux*pad,y1:y1+uy*pad,x2:x2-ux*pad,y2:y2-uy*pad,stroke:color,'stroke-width':3,'stroke-dasharray':h.state==='eligible'?'none':'6 5','marker-end':`url(#np-arrow-${i})`}))line.setAttribute(k,v);svg.append(line);if(l>80){const text=document.createElementNS(ns,'text');for(const [k,v] of Object.entries({x:(x1+x2)/2,y:(y1+y2)/2-8,'text-anchor':'middle','font-size':11,'font-weight':700,fill:color,stroke:'white','stroke-width':3,'paint-order':'stroke'}))text.setAttribute(k,v);text.textContent=`${radioNames[h.technology]} ${fmt(h.margin_db)} dB`;svg.append(text);}}}
function activate(on){el('npShow').checked=on;if(on&&el('mrShow')?.checked){el('mrShow').checked=false;el('mrShow').dispatchEvent(new Event('change'));}if(!on)resetSection();updateMap();}
const priorDraw=drawCoverage;drawCoverage=function(){priorDraw();draw();};
const priorOverlay=drawOverlay;drawOverlay=function(){priorOverlay();for(const b of overlay.querySelectorAll('.node')){const n=rowFor(Number(b.dataset.id));if(n?.role){b.dataset.npRole=n.role;if(active())b.title=`${b.title} / ${roles[n.role]}`;if(flowOn()&&flow){const f=flow.nodes.find(x=>x.id===Number(b.dataset.id));if(f){const tag=document.createElement('span');tag.className='np-flow-node';tag.textContent=`IN ${bps(f.incoming_bps)} / OUT ${bps(f.outgoing_bps)}`;b.append(tag);if(capacity){const rs=capacity.radios.filter(r=>r.node_id===f.id);if(rs.length){const max=Math.max(...rs.map(r=>r.occupancy_pct)),spacing=Math.max(...rs.map(r=>r.tx_spacing_load_pct));tag.textContent+=` / RF ${capPct(max)}`;b.title+=` / 最大無線機占有率 ${capPct(max)} / 最大送信間隔負荷 ${capPct(spacing)}${capacity.summary.unknown_links?'（既知分）':''}`;if(rs.some(r=>r.state==='over_budget'))b.classList.add('np-cap-over');else if(rs.some(r=>r.state==='above_planning_limit'))b.classList.add('np-cap-warn');}}b.title+=` / 発生 ${bps(f.generated_bps)} / 未割当 ${bps(f.unassigned_local_bps)} / 収集 ${bps(f.collector_ingress_bps)} bps`;}}}else delete b.dataset.npRole;}window.AFPWorkspace?.decorateMap();};
const priorRefresh=refresh;refresh=function(){priorRefresh();if(cfg){reconcile();checkResult();renderRows();refreshResultLabels();draw();}};
const priorRead=readConfig;readConfig=function(raw,initial=false){placementId=null;priorRead(raw,initial);workspaceEpoch++;comparisonPreview=null;previewReturn=null;pendingOperation=null;unresolvedEvaluation=null;missingDesignReference=null;temporalOffsets={};comparisonNotice='';comparisonFailure=false;evaluation.reset(currentSignature());inputError='';clearResult();if(cfg){setProfileText();renderRows();}activate(false);};
const priorBusy=setBusy;setBusy=function(b){priorBusy(b);el('npControls').disabled=b||!!comparisonPreview||!defaults||!cfg;el('npRun').disabled=b||!!comparisonPreview||!defaults||(cfg?.nodes.length??0)<2;setOptimizationVisibility();notifyEvaluation();};
const priorSelect=selectCoveragePoint;selectCoveragePoint=function(pos){if(!active())priorSelect(pos);};
el('npBack').onclick=()=>{window.AFPTools?.close({focus:false});activate(true);map.scrollIntoView({block:'start'});};el('npShow').onchange=()=>activate(active());el('npFit').onclick=()=>comparisonPreview?fitPreview(comparisonPreview.response):fit();el('npSource').onchange=selectSource;el('npRoute').onchange=()=>{renderDetail();updateMap();};
for(const id of ['mrGo','mrRun','mrImport','mrFit','coverageRun','coverageFit','obsGoCoverage','obsGoImport','obsFitMap','obsOpen','run'])el(id)?.addEventListener('click',()=>{if(active())activate(false);},true);el('mrShow')?.addEventListener('change',()=>{if(el('mrShow').checked&&active())activate(false);});
el('step').addEventListener('change',()=>{checkResult();draw();});
el('npMargin').onchange=()=>{const value=el('npMargin').valueAsNumber;if(!validNum(value,0,40)){el('npMargin').value=draft()?.margin_db??10;info('最低マージンは0〜40 dBです。入力を元の値に戻しました。','error');return;}editConfig('最低マージンの変更',()=>{ensureDraft().margin_db=value;});};
el('npProfiles').oninput=()=>{profileDirty=true;info('Radio Profile編集内容は未適用です。適用してから評価してください。');notifyEvaluation();};el('npApplyProfiles').onclick=()=>{try{applyProfiles(JSON.parse(el('npProfiles').value));}catch(e){info(e.message,'error');}};el('npDefaults').onclick=()=>{try{applyProfiles(defaults);}catch(e){info(e.message,'error');}};
el('npSaveField').onclick=()=>{try{configForNetwork();download(window.AFPEnvironment.encodeField(window.AFPWorkspace?window.AFPWorkspace.state.exportField(makeConfig(false)):makeConfig(false)),'network-field.json');info('通信網の設計条件と無線プロファイルを保存しました。既存のField読み込みで開けます。','ok');}catch(e){info(e.message,'error');}};
el('npSaveReport').onclick=()=>{if(report)download(report,'network-plan.json');};
el('npRun').onclick=checkPlacement;
// Flow assignment is a what-if on the frozen report; no terrain recalculation.
const flowPanel=document.createElement('div');flowPanel.id='npFlowDetail';flowPanel.className='body';flowPanel.hidden=true;
flowPanel.innerHTML=`<h3>Network Flow — 通信網全体の流量</h3><p class="small">平均ペイロードのみ・損失なし・集約なし。初期は各発生源の候補1の仮案です（推奨・最適解ではありません）。未割当も選べます。収集量は予定値であり実測配送量ではありません。</p>
<div class="coverage-actions"><button type="button" id="npFlowFirst">候補1で仮設定</button><button type="button" id="npFlowClear">全経路を未割当に</button><button type="button" id="npFlowSave" disabled>流量JSONを保存</button></div>
<p id="npFlowStatus" class="status" role="status"></p><div class="np-table"><table><thead><tr><th>データ発生源</th><th>発生 bps</th><th>採用する経路候補</th></tr></thead><tbody id="npFlowChoices"></tbody></table></div>
<div id="npFlowTotals" class="np-flow-totals"></div><div id="npFlowTables" hidden><h4>端末別収支（bps）</h4><div class="np-table"><table><thead><tr><th>端末 / 役割</th><th>発生</th><th>未割当</th><th>流入</th><th>流出</th><th>収集終端</th></tr></thead><tbody id="npFlowNodes"></tbody></table></div>
<h4>方向別リンク流量（bps）</h4><div class="np-table"><table><thead><tr><th>区間</th><th>無線プロファイル</th><th>流量</th><th>発生源</th><th>リンクマージン (dB)</th></tr></thead><tbody id="npFlowLinks"></tbody></table></div>
<details><summary>端末・プロファイル別 TX / RX ペイロード</summary><p class="small">別のプロファイルが別の物理無線機を意味するとは限りません。容量・占有率は未評価です。</p><div class="np-table"><table><thead><tr><th>端末</th><th>プロファイル</th><th>RX bps</th><th>TX bps</th></tr></thead><tbody id="npFlowRadios"></tbody></table></div></details></div>`;
detail.after(flowPanel);
const flowStyle=document.createElement('style');flowStyle.textContent=`#npFlowDetail[hidden],#npFlowTables[hidden]{display:none}#npFlowDetail h3{margin:0 0 5px}#npFlowDetail h4{margin:14px 0 4px}#npFlowChoices select{width:100%;max-width:100%;min-width:0}#npFlowChoices td:last-child{width:65%}.np-flow-totals{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin:12px 0}.np-flow-totals>div{background:#f5f8f5;border:1px solid #dce5df;border-radius:6px;padding:8px}.np-flow-totals strong,.np-flow-totals small{display:block}.np-flow-totals strong{font-size:18px;font-variant-numeric:tabular-nums}.np-flow-node{position:absolute;top:55px;left:50%;transform:translateX(-50%);font-size:10px;white-space:nowrap;background:#fffef5;color:#243a30;padding:2px 4px;border-radius:4px;pointer-events:none}#npFlowStatus{overflow-wrap:anywhere}`;document.head.append(flowStyle);
let flow=null,flowChoices=null,flowRevision=0,flowInFlight=false;
const flowOn=()=>active()&&el('npFlowMode').checked;
const bps=v=>v===0?'0':v>=.001?v.toFixed(3):v.toPrecision(3);
function resetFlow(){resetCapacity();resetOptimization();flow=null;flowChoices=null;flowRevision++;el('npFlowMode').checked=false;el('npFlowMode').disabled=true;el('npFlowSave').disabled=true;el('npFlowChoices').replaceChildren();el('npFlowTotals').replaceChildren();el('npFlowTables').hidden=true;flowPanel.hidden=true;}
// These are result children. AFPTools owns the outer view; a response may
// update its child without reopening a tool the user has already closed.
function setFlowVisibility(){setOptimizationVisibility();flowPanel.hidden=!flowOn()||!report;el('npFlowMode').disabled=!report;el('npFlowSave').disabled=!flow;}
function defaultFlowChoices(first){flowChoices=Object.fromEntries(report.demands.map(d=>[String(d.source_id),first&&d.alternatives.length?0:null]));renderFlowChoices();queueFlow();}
function appendCells(body,values){const tr=document.createElement('tr');for(const value of values){const td=document.createElement('td');if(value instanceof Node)td.append(value);else td.textContent=String(value);tr.append(td);}body.append(tr);}
function renderFlowChoices(){const body=el('npFlowChoices');body.replaceChildren();for(const d of report.demands){const id=String(d.source_id),select=document.createElement('select');select.setAttribute('aria-label',`N${id} の流量経路`);select.append(new Option(d.alternatives.length?'未割当':`候補なし / ${states[d.state]}`,''),...d.alternatives.map((r,i)=>new Option(`${i+1}. ${routeLabel(r)}`,String(i))));select.value=flowChoices[id]===null?'':String(flowChoices[id]);select.disabled=!d.alternatives.length;select.onchange=()=>{flowChoices[id]=select.value===''?null:Number(select.value);queueFlow();};appendCells(body,[nodeLabel(d.source_id),bps(d.demand.offered_payload_bps),select]);}}
function renderFlow(){const t=el('npFlowTotals');t.replaceChildren();el('npFlowTables').hidden=!flow;el('npFlowSave').disabled=!flow;if(!flow)return;const s=flow.summary;for(const [label,value] of [['発生合計',s.offered_payload_bps],['収集予定',s.collector_ingress_bps],['未割当合計',s.unassigned_payload_bps],['うち経路候補なし',s.no_candidate_payload_bps],['全ホップ延べ転送量',s.hop_payload_bps]]){const box=document.createElement('div'),a=document.createElement('small'),b=document.createElement('strong');a.textContent=label;b.textContent=bps(value)+' bps';box.append(a,b);t.append(box);}const n=el('npFlowNodes'),l=el('npFlowLinks'),r=el('npFlowRadios');n.replaceChildren();l.replaceChildren();r.replaceChildren();for(const row of flow.nodes){appendCells(n,[`${nodeLabel(row.id)} / ${roles[row.role]}`, ...['generated_bps','unassigned_local_bps','incoming_bps','outgoing_bps','collector_ingress_bps'].map(k=>bps(row[k]))]);for(const radio of row.radios)appendCells(r,[`N${row.id}`,radio.profile_id,bps(radio.rx_payload_bps),bps(radio.tx_payload_bps)]);}for(const row of flow.links){appendCells(l,[`N${row.src} → N${row.dst}`,row.profile_id,bps(row.payload_bps),row.source_ids.map(id=>`N${id}`).join(', '),fmt(row.margin_db)]);}el('npFlowStatus').textContent=`${s.assigned_sources}/${s.source_count} 発生源に経路割当 / ${s.active_directed_links} 方向別リンク。平均容量は下記、時間的競合は未評価。`;}
function queueFlow(){flowRevision++;flow=null;renderFlow();renderCapacity(null);el('npFlowStatus').textContent='選択済み経路の流量を集計中（地形計算なし）…';updateMap();if(!flowInFlight)computeFlow();}
async function computeFlow(){if(!report||!flowChoices)return;const rev=flowRevision,id=runId;flowInFlight=true;try{const response=await covPost('/api/network-plan/flow',{run_id:id,selections:{...flowChoices}});if(rev===flowRevision&&id===runId){flow=response;renderFlow();renderCapacity(null);updateMap();try{const payload={run_id:id,selections:{...flowChoices}};if(capacityModel!==null)payload.model=capacityModel;const cap=await covPost('/api/network-plan/capacity',payload);if(rev===flowRevision&&id===runId){renderCapacity(cap);updateMap();}}catch(e){if(rev===flowRevision&&id===runId){el('npCapacityStatus').textContent='容量評価に失敗：'+e.message;}}}}catch(e){if(rev===flowRevision&&id===runId){el('npFlowStatus').textContent='流量集計に失敗：'+e.message;}}finally{flowInFlight=false;if(rev!==flowRevision&&report&&flowChoices&&!flow&&!busy)computeFlow();notifyEvaluation();}}
function drawFlow(){if(!flow)return;svg.setAttribute('viewBox',`0 0 ${map.clientWidth} ${map.clientHeight}`);const nodes=new Map(report.plan.nodes.map(n=>[n.id,n]));const defs=document.createElementNS(ns,'defs');svg.append(defs);const groups=new Map();for(const h of flow.links){const k=[Math.min(h.src,h.dst),Math.max(h.src,h.dst)].join(':');if(!groups.has(k))groups.set(k,[]);groups.get(k).push(h);}let i=0;for(const edges of groups.values()){for(const [j,h] of edges.entries()){const a=nodes.get(h.src),b=nodes.get(h.dst),[x1,y1]=screen(a.lat,a.lon),[x2,y2]=screen(b.lat,b.lon),d=Math.hypot(x2-x1,y2-y1);if(d<1)continue;const ux=(x2-x1)/d,uy=(y2-y1)/d,pad=Math.min(18,d/4),offset=(j-(edges.length-1)/2)*Math.min(14,d/5)*(h.src<h.dst?1:-1),ox=-uy*offset,oy=ux*offset,color=radioColors[h.technology],width=2+Math.min(9,2*Math.log2(1+h.payload_bps));const marker=document.createElementNS(ns,'marker');marker.setAttribute('id','np-flow-arrow-'+i);marker.setAttribute('markerUnits','userSpaceOnUse');marker.setAttribute('markerWidth','10');marker.setAttribute('markerHeight','10');marker.setAttribute('refX','9');marker.setAttribute('refY','5');marker.setAttribute('orient','auto');const arrow=document.createElementNS(ns,'path');arrow.setAttribute('d','M0 0 L10 5 L0 10 Z');arrow.setAttribute('fill',color);marker.append(arrow);defs.append(marker);const line=document.createElementNS(ns,'line');for(const [k,v] of Object.entries({x1:x1+ux*pad+ox,y1:y1+uy*pad+oy,x2:x2-ux*pad+ox,y2:y2-uy*pad+oy,stroke:color,'stroke-width':width,'stroke-opacity':.85,'marker-end':`url(#np-flow-arrow-${i++})`}))line.setAttribute(k,v);svg.append(line);if(d>105){const t=document.createElementNS(ns,'text');for(const [k,v] of Object.entries({x:x1+(x2-x1)*(.38+.24*((i-1)%2))+ox,y:y1+(y2-y1)*(.38+.24*((i-1)%2))+oy-8,'text-anchor':'middle','font-size':11,'font-weight':700,fill:color,stroke:'white','stroke-width':3,'paint-order':'stroke'}))t.setAttribute(k,v);t.textContent=`${radioNames[h.technology]} ${bps(h.payload_bps)} bps`;svg.append(t);}}}}
el('npFlowMode').onchange=()=>{if(flowOn()&&report&&!flowChoices)defaultFlowChoices(true);resetSection();updateMap();};
el('npFlowFirst').onclick=()=>{if(report)defaultFlowChoices(true);};el('npFlowClear').onclick=()=>{if(report)defaultFlowChoices(false);};el('npFlowSave').onclick=()=>{if(flow)download(flow,'network-flow.json');};

// Capacity uses the same frozen assignment. The model is distinct from radio propagation.
const capacityPanel=document.createElement('div');capacityPanel.id='npCapacity';capacityPanel.hidden=true;
capacityPanel.innerHTML=`<h3>Network Capacity — 無線機の使用時間と通信負荷</h3>
<p class="small">選択した全経路の平均負荷。未校正の仮説・各データフレーム1回送信と代表ACK・再送なし。ESP-NOW/LRは初期モデルで同じWi-Fi無線機を共用します。占有率と送信間隔負荷を区別し、共有チャネルは空間再利用なしの仮定です。基準内でも配送や規制適合を保証しません。</p>
<div class="coverage-actions"><label>パケット化 <select id="npCapacityPacking" disabled><option value="separate_samples">個別サンプル（分割あり）</option><option value="ideal_full_payload">理想集約（長期平均の下限）</option></select></label><button type="button" id="npCapacitySave" disabled>容量JSONを保存</button></div>
<details><summary>容量モデル — 仮説・出典・共有資源・パケット条件</summary><p class="small">伝搬条件とは別のモデルです。radio_groupは端末内、channel_groupはネットワーク全体の仮定。未設定のプロファイルは不明。編集後に適用してください。新しい通信網評価時は初期モデルに戻ります。</p><textarea id="npCapacityModel" rows="12" spellcheck="false" style="width:100%;font-family:monospace;box-sizing:border-box"></textarea><div class="coverage-actions"><button id="npCapacityApply" type="button">容量モデルを適用</button><button id="npCapacityDefaults" type="button">初期モデルに戻す</button></div></details>
<p id="npCapacityStatus" class="status" role="status"></p><div id="npCapacityTotals" class="np-flow-totals"></div><div id="npCapacityTables" hidden>
<h4>端末・物理無線機別（半二重、秒/時）</h4><div class="np-table"><table><thead><tr><th>端末 / 無線機</th><th>使用プロファイル</th><th>TX / RXフレーム数/時</th><th>TX秒</th><th>RX秒</th><th>占有率</th><th>送信間隔負荷</th><th>判定</th></tr></thead><tbody id="npCapacityRadios"></tbody></table></div>
<h4>共有チャネル（空間再利用なしの仮定）</h4><div class="np-table"><table><thead><tr><th>競合ドメイン</th><th>フレーム数/時</th><th>電波使用秒/時</th><th>需要率</th><th>判定</th></tr></thead><tbody id="npCapacityChannels"></tbody></table></div>
<details><summary>リンク別フレーム数と電波使用時間</summary><div class="np-table"><table><thead><tr><th>区間 / プロファイル</th><th>データ/時</th><th>ACK/時</th><th>データ送信秒/時</th><th>ACK送信秒/時</th></tr></thead><tbody id="npCapacityLinks"></tbody></table></div></details></div>`;
flowPanel.append(capacityPanel);
const capacityStyle=document.createElement('style');capacityStyle.textContent=`#npCapacity{margin-top:18px;border-top:1px solid #dce5df;padding-top:16px}#npCapacity[hidden],#npCapacityTables[hidden]{display:none}#npCapacityStatus{overflow-wrap:anywhere}.np-cap-over{outline:3px solid #b44c3e!important}.np-cap-warn{outline:3px solid #bd841e!important}`;document.head.append(capacityStyle);
let capacity=null,capacityModel=null,capacityDirty=false;
const capLabels={no_assigned_links:'割当リンクなし',incomplete:'部分評価（未設定プロファイルあり）',over_budget:'仮定上100%超過',above_planning_limit:'計画目安超過',within_planning_limit:'計画目安内（保証なし）'};
const capPct=n=>n==null?'不明':(n===0?'0':n<.01?n.toPrecision(3):n.toFixed(2))+'%';
function resetCapacity(){capacity=null;capacityModel=null;capacityDirty=false;resetTemporal(true);temporalPanel.hidden=true;capacityPanel.hidden=true;el('npCapacityModel').value='';el('npCapacityPacking').disabled=true;el('npCapacitySave').disabled=true;el('npCapacityTotals').replaceChildren();el('npCapacityTables').hidden=true;el('npCapacityStatus').textContent='';}
function renderCapacity(result){capacity=result;temporalPanel.hidden=!result;resetTemporal();capacityPanel.hidden=!flow;el('npCapacitySave').disabled=!result;el('npCapacityPacking').disabled=!result||capacityDirty;el('npCapacityTotals').replaceChildren();el('npCapacityTables').hidden=!result;if(!result){el('npCapacityStatus').textContent='選択経路の容量評価中…';return;}
 capacityModel=copy(result.model);if(!capacityDirty)el('npCapacityModel').value=JSON.stringify(capacityModel,null,2);el('npCapacityPacking').value=capacityModel.packing;const s=result.summary;
 el('npCapacityStatus').textContent=`${capLabels[s.state]} / ${s.modeled_links}リンク計算・${s.unknown_links}リンク不明 / 割当 ${s.assigned_sources}/${s.source_count}発生源 / 計画目安 ${capacityModel.planning_limit_pct}%`+(capacityModel.packing==='ideal_full_payload'?' / 理想集約の負荷下限（待ち時間・実現性は未評価）':'')+(s.unknown_links?' / 表示値は既知分のみ。全体評価は未完了。':'')+` / 100%超過 ${s.over_budget_resources}資源・計画目安のみ超過 ${s.above_planning_limit_resources}資源`+(capacityDirty?' / 編集中（未適用）':'');
 for(const [label,value] of [['最大無線機占有率',s.max_radio_occupancy_pct],['最大送信間隔負荷',s.max_tx_spacing_load_pct],['最大共有チャネル需要率',s.max_channel_airtime_load_pct]]){const box=document.createElement('div'),a=document.createElement('small'),b=document.createElement('strong');a.textContent=label+(s.unknown_links?'（既知分）':'');b.textContent=capPct(value);box.append(a,b);el('npCapacityTotals').append(box);}
 const r=el('npCapacityRadios'),c=el('npCapacityChannels'),l=el('npCapacityLinks');r.replaceChildren();c.replaceChildren();l.replaceChildren();
 for(const n of result.radios)appendCells(r,[`${nodeLabel(n.node_id)} / ${n.radio_group}`,n.profile_ids.join(', '),`${bps(n.tx_frames_per_hour)} / ${bps(n.rx_frames_per_hour)}`,bps(n.tx_seconds_per_hour),bps(n.rx_seconds_per_hour),capPct(n.occupancy_pct),capPct(n.tx_spacing_load_pct),capLabels[n.state]]);
 for(const n of result.channels)appendCells(c,[n.channel_group,bps(n.frames_per_hour),bps(n.airtime_seconds_per_hour),capPct(n.airtime_load_pct),capLabels[n.state]]);
 for(const n of result.links)appendCells(l,[`N${n.src} → N${n.dst} / ${n.profile_id}`,...(n.model_state==='unknown'?['不明','不明','不明','不明']:[n.data_frames_per_hour,n.ack_frames_per_hour,n.data_airtime_s_per_hour,n.ack_airtime_s_per_hour].map(bps))]);
}
function modelChanged(model){capacityModel=model;capacityDirty=false;resetOptimization();queueFlow();}
el('npCapacityModel').oninput=()=>{capacityDirty=true;resetOptimization();resetTemporal();el('npCapacityPacking').disabled=true;el('npCapacityStatus').textContent='容量モデル編集中（未適用）。表示中の計算結果は以前の条件です。';notifyEvaluation();};
el('npCapacityApply').onclick=()=>{if(!flowChoices||!report)return;try{modelChanged(JSON.parse(el('npCapacityModel').value));}catch(e){el('npCapacityStatus').textContent='容量モデルJSONを確認：'+e.message;}};
el('npCapacityDefaults').onclick=()=>{if(flowChoices&&report)modelChanged(null);};
el('npCapacityPacking').onchange=()=>{if(capacityModel){const m=copy(capacityModel);m.packing=el('npCapacityPacking').value;modelChanged(m);}};
el('npCapacitySave').onclick=()=>{if(capacity)download(capacity,'network-capacity.json');};

// Temporal service is a separate, finite-horizon what-if on the selected routes.
const temporalPanel=document.createElement('div');temporalPanel.id='npTemporal';temporalPanel.hidden=true;
temporalPanel.innerHTML=`<h3>Temporal Simulation — 時間・待ち行列・集約</h3>
<p class="small">理想的な調停で共有無線機・チャネルの競合を回避する試算。実際の衝突・再送・損失は未モデル化。平均容量の理想集約設定とは独立して、ここで実際の集約待ち時間を指定します。</p>
<div class="coverage-actions" style="flex-wrap:wrap"><label>観測期間 (秒)<input id="npTemporalDuration" type="number" min="1" max="86400" value="600"></label><label>発生 / 送信時刻<select id="npTemporalPhase"><option value="synchronous">同時発生・即時送信要求</option><option value="staggered">観測時刻を分散</option><option value="staggered_send">観測は同時・送信要求を分散</option></select></label><label>送信要求の分散幅 (秒)<input id="npTemporalSpread" type="number" min="0" max="3600" value="10" disabled></label><label>中継での集約待ち (秒)<input id="npTemporalWindow" type="number" min="0" max="3600" value="0"></label></div>
<div class="coverage-actions" style="flex-wrap:wrap"><button id="npTemporalRun" type="button" class="primary" disabled>時間シミュレーションを実行</button><button id="npTemporalSave" type="button" disabled>時間JSONを保存</button><button id="npTemporalPin" type="button" disabled>この結果を比較基準にする</button><button id="npTemporalUnpin" type="button" disabled>比較基準を解除</button></div>
<p id="npTemporalStatus" class="status" role="status"></p><p id="npTemporalBaseline" class="small"></p><div id="npTemporalTotals" class="np-flow-totals"></div><div id="npTemporalResult" hidden>
<div id="npTemporalCompare" class="np-table" hidden><h4>比較基準と現在の結果</h4><table><thead><tr><th>指標</th><th>比較基準</th><th>現在</th></tr></thead><tbody id="npTemporalComparison"></tbody></table></div>
<h4>滞留量・無線機の時系列</h4><div class="coverage-actions" style="flex-wrap:wrap"><label>端末 <select id="npTemporalNode"></select></label><label>無線機 <select id="npTemporalRadio"></select></label><label>表示開始 (秒)<input id="npTemporalFrom" type="number" min="0" value="0"></label><label>表示幅 (秒)<input id="npTemporalSpan" type="number" min="0.01" value="60" step="any"></label></div><svg id="npTemporalChart" viewBox="0 0 760 252" role="img" aria-label="端末の滞留量と無線機の送受信時間" style="display:block;width:100%;background:#f8faf8;border:1px solid #dce5df;border-radius:6px"></svg><p id="npTemporalChartNote" class="small"></p>
<h4>発生源別（配送済みサンプルの遅延）</h4><div class="np-table"><table><thead><tr><th>発生源</th><th>発生</th><th>収集</th><th>終了時未完了</th><th>未割当</th><th>平均遅延 (秒)</th><th>最大遅延 (秒)</th><th>観測位相 / 送信待ち (秒)</th></tr></thead><tbody id="npTemporalSources"></tbody></table></div>
<h4>端末の未転送ペイロード（論理保有量、B）</h4><div class="np-table"><table><thead><tr><th>端末</th><th>発生</th><th>収集</th><th>最大滞留</th><th>終了時滞留</th><th>未割当</th></tr></thead><tbody id="npTemporalNodes"></tbody></table></div>
<h4>無線機とチャネル（観測期間内の実行時間）</h4><div class="np-table"><table><thead><tr><th>資源</th><th>TX秒</th><th>RX秒</th><th>占有率 / 電波使用率</th><th>予約率 (ACK待ち含む)</th></tr></thead><tbody id="npTemporalResources"></tbody></table></div>
<details><summary>フレームの時系列（先頭200件、全件はJSON）</summary><div class="np-table"><table><thead><tr><th>区間 / 無線</th><th>最古のキュー投入 (秒)</th><th>データ開始 (秒)</th><th>ACK開始 (秒)</th><th>交換終了 (秒)</th><th>データ量 (B)</th><th>状態</th></tr></thead><tbody id="npTemporalFrames"></tbody></table></div></details></div>`;
capacityPanel.after(temporalPanel);
const temporalStyle=document.createElement('style');temporalStyle.textContent=`#npTemporal{margin-top:18px;border-top:1px solid #dce5df;padding-top:16px}#npTemporal[hidden],#npTemporalResult[hidden],#npTemporalCompare[hidden]{display:none}#npTemporal input[type=number]{width:90px}#npTemporalStatus{overflow-wrap:anywhere}#npTemporalChart text{font-size:11px;fill:#344b40}#npTemporalChartNote{white-space:pre-wrap}`;document.head.append(temporalStyle);
let temporal=null,temporalBaseline=null,temporalRevision=0,temporalRunning=false;
const temporalPhaseLabels={synchronous:'同時発生',staggered:'観測時刻分散',staggered_send:'送信要求分散',explicit:'明示位相'};
const seconds=v=>v==null?'—':v===0?'0':v<.01?v.toPrecision(3):v.toFixed(3);
function temporalAvailable(){return !!capacity&&capacity.summary.complete_for_assigned_links&&!capacityDirty&&!temporalRunning;}
function temporalLabel(r){const s=r.settings;return `${s.duration_s}秒 / ${temporalPhaseLabels[s.phase_policy]}${s.phase_policy==='staggered_send'?` (${s.send_spread_s}秒幅)`:''} / 集約 ${s.aggregation_window_s}秒`;}
function resetTemporal(clearBaseline=false){temporalRevision++;temporal=null;if(clearBaseline)temporalBaseline=null;el('npTemporalSave').disabled=true;el('npTemporalPin').disabled=true;el('npTemporalUnpin').disabled=!temporalBaseline;el('npTemporalResult').hidden=true;el('npTemporalTotals').replaceChildren();el('npTemporalBaseline').textContent=temporalBaseline?'比較基準：'+temporalLabel(temporalBaseline):'';el('npTemporalRun').disabled=!temporalAvailable();el('npTemporalStatus').textContent=capacityDirty?'容量モデルを適用してください。':capacity&&!capacity.summary.complete_for_assigned_links?'未設定の容量モデルがあるため実行不可。':'条件を指定して実行してください。';notifyEvaluation();}
function temporalSettings(){const phase=el('npTemporalPhase').value;return {schema:'afp-network-temporal-settings-v1',duration_s:el('npTemporalDuration').valueAsNumber,phase_policy:phase,aggregation_window_s:el('npTemporalWindow').valueAsNumber,send_spread_s:el('npTemporalSpread').valueAsNumber,phase_offsets_s:phase==='explicit'?copy(temporalOffsets):{}};}
function renderTemporalComparison(){const b=el('npTemporalComparison');b.replaceChildren();el('npTemporalCompare').hidden=!temporal||!temporalBaseline;el('npTemporalBaseline').textContent=temporalBaseline?'比較基準：'+temporalLabel(temporalBaseline)+'（保存時の経路・容量モデル）':'';el('npTemporalUnpin').disabled=!temporalBaseline;if(!temporal||!temporalBaseline)return;const a=temporalBaseline.summary,c=temporal.summary;for(const [label,k] of [['発生サンプル','generated_samples'],['収集サンプル','delivered_samples'],['終了時未完了','pending_samples'],['未割当','unassigned_samples'],['データフレーム開始','data_frames_started'],['最大端末滞留 (B)','max_node_backlog_bytes']])appendCells(b,[label,a[k],c[k]]);for(const [label,k] of [['平均遅延 (秒)','mean_s'],['95%点遅延 (秒)','p95_s'],['最大遅延 (秒)','max_s']])appendCells(b,[label,seconds(a.delay[k]),seconds(c.delay[k])]);}
function temporalRadios(){const id=Number(el('npTemporalNode').value),r=el('npTemporalRadio'),old=r.value;r.replaceChildren(...temporal.radios.filter(v=>v.node_id===id).map(v=>new Option(v.radio_group,v.radio_group)));if([...r.options].some(o=>o.value===old))r.value=old;r.disabled=!r.options.length;drawTemporal();}
function drawTemporal(){if(!temporal)return;const chart=el('npTemporalChart');chart.replaceChildren();const n=temporal.nodes.find(n=>n.node_id===Number(el('npTemporalNode').value));if(!n)return;const duration=temporal.settings.duration_s,from=Math.max(0,Math.min(duration-.001,el('npTemporalFrom').valueAsNumber||0)),to=Math.min(duration,from+Math.max(.01,el('npTemporalSpan').valueAsNumber||60)),L=72,R=742,X=t=>L+(R-L)*(t-from)/(to-from),peak=Math.max(1,n.peak_backlog_bytes),Y=v=>123-87*v/peak;function add(tag,attrs,text){const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;chart.append(e);return e;}
 for(let i=0;i<=4;i++){const v=peak*i/4,y=Y(v);add('line',{x1:L,x2:R,y1:y,y2:y,stroke:'#d6e0d8'});add('text',{x:L-6,y:y+4,'text-anchor':'end'},String(Math.round(v*100)/100));}add('text',{x:8,y:18},'滞留 (B)');for(let i=0;i<=5;i++){const t=from+(to-from)*i/5,x=X(t);add('line',{x1:x,x2:x,y1:31,y2:215,stroke:'#d6e0d8','stroke-dasharray':'3 3'});add('text',{x,y:238,'text-anchor':i===0?'start':i===5?'end':'middle'},`${Number(t.toFixed(3))}s`);}
 let previous=0,path='';for(const [t,v] of n.backlog){if(t<=from)previous=v;}path=`M${L} ${Y(previous)}`;for(const [t,v] of n.backlog){if(t<=from||t>to)continue;path+=` H${X(t)} V${Y(v)}`;previous=v;}path+=` H${R}`;add('path',{d:path,fill:'none',stroke:'#317658','stroke-width':2});const radio=el('npTemporalRadio').value;for(const [label,y] of [['TX',145],['RX',172],['予約',199]]){add('text',{x:L-6,y:y+10,'text-anchor':'end'},label);add('rect',{x:L,y,width:R-L,height:14,fill:'#edf1ed'});}
 function bar(start,end,y,color){if(end<=from||start>=to||end<=start)return;const x=X(Math.max(from,start)),w=X(Math.min(to,end))-x;add('rect',{x,y,width:Math.max(.5,w),height:14,fill:color});}
 for(const f of temporal.frames){if(f.radio_group!==radio||(f.src!==n.node_id&&f.dst!==n.node_id))continue;const tx=f.src===n.node_id;bar(f.data_start_s,f.data_end_s,tx?145:172,tx?'#4789b3':'#76b297');if(f.ack_start_s!==null)bar(f.ack_start_s,f.exchange_end_s,tx?172:145,tx?'#76b297':'#4789b3');bar(f.data_start_s,f.exchange_end_s,199,'#8b72b4');}el('npTemporalChartNote').textContent=`${nodeLabel(n.node_id)} / ${radio||'無線機の稼働なし'} / ${seconds(from)}〜${seconds(to)} 秒。未転送量は送信中・再組立中・初回送信待ちを含む論理保有量。予約はACK待ちも含みます。短いフレームは視認用に最小幅0.5pxで表示。`;}
function renderTemporal(result){temporal=result;el('npTemporalResult').hidden=false;el('npTemporalSave').disabled=false;el('npTemporalPin').disabled=false;const s=result.summary;el('npTemporalStatus').textContent=`${temporalLabel(result)} / 収集 ${s.delivered_samples}/${s.generated_samples} / 終了時未完了 ${s.pending_samples} / 未割当 ${s.unassigned_samples}。実測・配送保証ではありません。`;
 const totals=el('npTemporalTotals');totals.replaceChildren();for(const [label,value] of [['収集サンプル',`${s.delivered_samples}/${s.generated_samples}`],['未完了 / 未割当',`${s.pending_samples} / ${s.unassigned_samples}`],['データフレーム開始',s.data_frames_started],['平均遅延',seconds(s.delay.mean_s)+' s'],['最大遅延',seconds(s.delay.max_s)+' s'],['最大端末滞留',s.max_node_backlog_bytes+' B']]){const box=document.createElement('div'),a=document.createElement('small'),b=document.createElement('strong');a.textContent=label;b.textContent=value;box.append(a,b);totals.append(box);}
 for(const id of ['npTemporalSources','npTemporalNodes','npTemporalResources','npTemporalFrames'])el(id).replaceChildren();for(const r of result.sources)appendCells(el('npTemporalSources'),[nodeLabel(r.source_id),r.generated_samples,r.delivered_samples,r.pending_samples,r.unassigned_samples,seconds(r.delay.mean_s),seconds(r.delay.max_s),`${seconds(result.resolved_phase_offsets_s[r.source_id])} / ${seconds(result.resolved_send_offsets_s[r.source_id])}`]);for(const n of result.nodes)appendCells(el('npTemporalNodes'),[nodeLabel(n.node_id),n.generated_bytes,n.collected_bytes,n.peak_backlog_bytes,n.backlog_bytes,n.unassigned_bytes]);for(const r of result.radios)appendCells(el('npTemporalResources'),[`${nodeLabel(r.node_id)} / ${r.radio_group}`,seconds(r.tx_seconds),seconds(r.rx_seconds),capPct(r.occupancy_pct),capPct(r.reserved_pct)]);for(const c of result.channels)appendCells(el('npTemporalResources'),[c.channel_group,'—','—',capPct(c.airtime_pct),capPct(c.reserved_pct)]);for(const f of result.frames.slice(0,200))appendCells(el('npTemporalFrames'),[`N${f.src} → N${f.dst} / ${f.profile_id}`,seconds(f.oldest_queued_s),seconds(f.data_start_s),seconds(f.ack_start_s),seconds(f.exchange_end_s),f.payload_bytes,f.complete?'完了':'期間終了時未完了']);
 const select=el('npTemporalNode'),old=select.value;select.replaceChildren(...result.nodes.map(n=>new Option(nodeLabel(n.node_id),String(n.node_id))));if([...select.options].some(o=>o.value===old))select.value=old;else if(result.nodes.length)select.value=String([...result.nodes].sort((a,b)=>b.peak_backlog_bytes-a.peak_backlog_bytes)[0].node_id);el('npTemporalFrom').max=Math.max(0,result.settings.duration_s-.001);el('npTemporalFrom').value=0;el('npTemporalSpan').value=Math.min(60,result.settings.duration_s);temporalRadios();renderTemporalComparison();notifyEvaluation();}
for(const id of ['npTemporalDuration','npTemporalWindow','npTemporalPhase','npTemporalSpread'])el(id).onchange=()=>{el('npTemporalSpread').disabled=el('npTemporalPhase').value!=='staggered_send';resetTemporal();};
el('npTemporalRun').onclick=async()=>{if(!temporalAvailable()||!report||busy)return;resetTemporal();const rev=temporalRevision,id=runId;temporalRunning=true;el('npTemporalRun').disabled=true;el('npTemporalStatus').textContent='保存済み経路で時間シミュレーション中（地形計算なし）…';notifyEvaluation();try{const result=await covPost('/api/network-plan/temporal',{run_id:id,selections:{...flowChoices},model:capacity.model,settings:temporalSettings()});if(rev===temporalRevision&&id===runId)renderTemporal(result);}catch(e){if(rev===temporalRevision&&id===runId)el('npTemporalStatus').textContent='時間評価に失敗：'+e.message;}finally{temporalRunning=false;el('npTemporalRun').disabled=!temporalAvailable();notifyEvaluation();}};
el('npTemporalNode').onchange=temporalRadios;for(const id of ['npTemporalRadio','npTemporalFrom','npTemporalSpan'])el(id).onchange=drawTemporal;el('npTemporalPin').onclick=()=>{if(temporal){temporalBaseline=temporal;renderTemporalComparison();}};el('npTemporalUnpin').onclick=()=>{temporalBaseline=null;renderTemporalComparison();};el('npTemporalSave').onclick=()=>{if(temporal)download(temporal,'network-temporal.json');};

// The optimization summary is deliberately before the manual detail views.
const optimizationPanel=document.createElement('section');optimizationPanel.id='npOptimization';optimizationPanel.className='body';optimizationPanel.hidden=true;
optimizationPanel.innerHTML=`<h3>Network Design Optimization — 設計候補を比較</h3><p class="small">現在の設置済み・配置済み端末と保存済み経路候補の範囲で、通信方式・経路・送信要求時刻・集約を探索します。観測時刻は固定し、全候補で同じデータを生成します。仮説モデルの結果であり、実測配送・最適解・設備費や消費電力の保証ではありません。</p>
<div class="coverage-actions np-opt-inputs"><label>評価期間 (秒) <input type="number" id="npOptDuration" min="1" max="86400" value="600"></label><label>許容最大遅延 (秒、任意) <input type="number" id="npOptDelay" min="0" max="86400" step="any" placeholder="制限なし"></label><button type="button" class="primary" id="npOptRun" disabled>設計候補を探索</button><button type="button" id="npOptSave" disabled>探索JSONを保存</button></div>
<details><summary>探索条件・予算の詳細</summary><div class="coverage-actions np-opt-inputs"><label>集約待ち候補 (秒、カンマ区切り) <input id="npOptWindows" value="0,10,60"></label><label>送信要求の分散幅候補 (秒) <input id="npOptSpreads" value="0,10"></label><label>最大滞留 (B、任意) <input type="number" id="npOptBacklog" min="0" placeholder="制限なし"></label><label>最大予約率 (%、任意) <input type="number" id="npOptReserved" min="0" max="100" step="any" placeholder="制限なし"></label><label>最大評価組数 <input type="number" id="npOptBudget" min="1" max="1200" value="720"></label></div><p class="small">予約率は評価期間中の無線機または共有チャネルの排他予約（ACK待ちを含む）。平均占有率とは異なります。分散幅0は同時要求。1〜4個ずつ指定できます。探索予算に達すると一部のみ評価します。</p></details>
<p id="npOptStatus" class="status" role="status">通信網を評価してください。</p><div id="npOptResult" hidden><div id="npOptTotals" class="np-flow-totals"></div><div class="np-table"><table><thead><tr><th>代表候補</th><th>収集</th><th>最大遅延 (秒)</th><th>総電波使用 (秒)</th><th>最大予約率</th><th>最小マージン (dB)</th><th>運用</th><th></th></tr></thead><tbody id="npOptRows"></tbody></table></div><p id="npOptNote" class="small"></p><div class="coverage-actions"><label>候補の詳細 <select id="npOptCandidate"></select></label><button type="button" id="npOptApply" disabled>地図・時間設定に反映</button></div><p id="npOptCandidateNote" class="small"></p><p id="npOptApplyNote" class="small"></p><div class="np-table"><table><thead><tr><th>発生源</th><th>候補経路</th></tr></thead><tbody id="npOptRoutes"></tbody></table></div></div>`;
detail.before(optimizationPanel);
const optStyle=document.createElement('style');optStyle.textContent=`#npOptimization{border-top:1px solid #dce5df;background:#fbfcfa}#npOptimization[hidden],#npOptResult[hidden]{display:none}#npOptimization h3{margin:0 0 8px}.np-opt-inputs{flex-wrap:wrap}.np-opt-inputs input[type=number]{width:105px}.np-opt-inputs input:not([type]){width:135px}#npOptCandidate{max-width:100%}#npOptNote,#npOptStatus,#npOptCandidateNote{overflow-wrap:anywhere;white-space:pre-wrap}#npOptRows tr[data-selected=true]{background:#e7f0e9}#npOptRows button{white-space:nowrap}`;document.head.append(optStyle);
let optimization=null,optimizationRevision=0,optimizationRunning=false;
const optLabels={lowest_max_delay:'遅延最小',lowest_airtime:'電波使用時間最小',lowest_peak_reservation:'予約負荷最小',highest_min_margin:'リンク余裕最大',diagnostic:'診断候補（条件未達）'};
const optViolations={unassigned:'経路未割当',pending_at_horizon:'期間終了時未完了',max_delay:'許容遅延超過',max_backlog:'最大滞留超過',max_reserved:'最大予約率超過'};
function optAvailable(){return !!report&&!capacityDirty&&!optimizationRunning&&!busy;}
function setOptimizationVisibility(){optimizationPanel.hidden=!active()||!report;el('npOptimizeGo').disabled=!report;el('npOptRun').disabled=!optAvailable();}
function resetOptimization(){optimizationRevision++;optimization=null;el('npOptResult').hidden=true;el('npOptSave').disabled=true;el('npOptApply').disabled=true;el('npOptTotals').replaceChildren();el('npOptRows').replaceChildren();el('npOptCandidate').replaceChildren();el('npOptRoutes').replaceChildren();el('npOptApplyNote').textContent='';el('npOptStatus').textContent=capacityDirty?'容量モデルを適用してください。':'現在の通信網・探索条件で候補を探索できます。';el('npOptRun').disabled=!optAvailable();}
function optSettings(){for(const id of ['npOptDuration','npOptDelay','npOptBacklog','npOptReserved','npOptBudget'])if(!el(id).checkValidity())throw Error('探索条件の数値・範囲を確認してください。');const optional=id=>el(id).value.trim()===''?null:el(id).valueAsNumber;const list=id=>{const parts=el(id).value.split(',').map(s=>s.trim());if(parts.some(s=>!s||!Number.isFinite(Number(s))))throw Error('候補はカンマ区切りの数値で指定してください。');return parts.map(Number);};return {schema:'afp-network-optimization-settings-v1',duration_s:el('npOptDuration').valueAsNumber,aggregation_windows_s:list('npOptWindows'),send_spreads_s:list('npOptSpreads'),max_delay_s:optional('npOptDelay'),max_backlog_bytes:optional('npOptBacklog'),max_reserved_pct:optional('npOptReserved'),max_evaluations:el('npOptBudget').valueAsNumber};}
function optPolicy(c){const s=c.temporal_settings;return `${s.phase_policy==='synchronous'?'同時要求':`要求分散 ${s.send_spread_s}秒`} / 集約 ${s.aggregation_window_s}秒`;}
function optSelected(){return optimization?.candidates.find(c=>c.id===el('npOptCandidate').value);}
function selectOptimization(){const c=optSelected();el('npOptApply').disabled=!c||capacityDirty;el('npOptRoutes').replaceChildren();for(const tr of el('npOptRows').children)tr.dataset.selected=String(!!c&&tr.dataset.candidate===c.id);if(!c){el('npOptCandidateNote').textContent='';return;}const m=c.metrics;el('npOptCandidateNote').textContent=`${c.id} / ${optPolicy(c)} / データ ${m.data_frames}・ACK ${m.ack_frames} フレーム / 最大滞留 ${m.max_backlog_bytes} B / 中継使用 ${m.active_intermediate_nodes.map(n=>`N${n}`).join(', ')||'なし'} / 個別転送時の平均最大負荷（参考） ${capPct(m.mean_separate_peak_load_pct)}${c.violations.length?' / 条件未達：'+c.violations.map(v=>optViolations[v]||v).join('、'):''}`;for(const d of report.demands){const i=c.assignment.selections[String(d.source_id)];appendCells(el('npOptRoutes'),[nodeLabel(d.source_id),i===null?'未割当':routeLabel(d.alternatives[i])]);}}
function renderOptimization(result){optimization=result;el('npOptResult').hidden=false;el('npOptSave').disabled=false;const s=result.search,q=result.summary;el('npOptStatus').textContent=`${s.evaluated_candidates} / ${s.candidate_combinations} 組を評価（${s.complete_modeled_grid?'モデル付き保存候補の全組合せ':'探索範囲・予算による部分探索'}） / 条件を満たす ${q.meets_model_conditions} 組 / パレート候補 ${q.pareto_candidates} 組。`;
 const totals=el('npOptTotals');totals.replaceChildren();for(const [label,value] of [['評価した設計案',s.evaluated_candidates],['条件を満たす予測',q.meets_model_conditions],['パレート候補',q.pareto_candidates],['共通の発生サンプル数',q.generated_samples_per_candidate]]){const box=document.createElement('div'),a=document.createElement('small'),b=document.createElement('strong');a.textContent=label;b.textContent=value;box.append(a,b);totals.append(box);}
 const b=el('npOptRows');b.replaceChildren();const choices=new Map(result.candidates.map(c=>[c.id,c]));const labels=new Map(result.representatives.map(r=>[r.candidate_id,r.labels.map(x=>optLabels[x]).join('・')]));for(const r of result.representatives){const c=choices.get(r.candidate_id),m=c.metrics,button=document.createElement('button');button.type='button';button.textContent='詳細';button.onclick=()=>{el('npOptCandidate').value=c.id;selectOptimization();};appendCells(b,[`${labels.get(c.id)} / ${c.id}`,`${m.delivered_samples}/${m.generated_samples}`,seconds(m.max_delay_s),seconds(m.airtime_s),capPct(m.peak_reserved_pct),fmt(m.min_margin_db),optPolicy(c),button]);b.lastElementChild.dataset.candidate=c.id;}
 const ids=result.pareto_ids.length?result.pareto_ids:result.representatives.map(r=>r.candidate_id);const sel=el('npOptCandidate');sel.replaceChildren(...ids.map(id=>new Option(`${id}${labels.has(id)?' / '+labels.get(id):''} / ${optPolicy(choices.get(id))}`,id)));if(result.representatives.length)sel.value=result.representatives[0].candidate_id;
 const extra=[];if(s.excluded_routes_missing_capacity_model)extra.push(`容量モデル未設定で除外した経路候補：${s.excluded_routes_missing_capacity_model}`);if(s.sources_without_modeled_route.length)extra.push('評価可能な経路なし：'+s.sources_without_modeled_route.map(r=>`N${r.source_id} (${r.reason})`).join(', '));if(s.skipped_frame_budget_assignments||s.skipped_search_work_assignments)extra.push(`予算で除外した経路組：フレーム上限 ${s.skipped_frame_budget_assignments} / 総作業量 ${s.skipped_search_work_assignments}`);if(!q.meets_model_conditions)extra.push('探索した範囲では全条件を満たす案なし。診断候補は実現可能案ではありません。');if(!s.evaluated_candidates)extra.push('評価できた案がありません。評価期間または候補数を減らしてください。');el('npOptNote').textContent='代表案は評価済みの条件達成候補から、遅延・総電波使用時間・最大予約率・最小マージンの各極値を選択。同値は保存JSONに保持。既存の経路候補自体は全物理経路を列挙していません。未評価の組合せにより良い案がある可能性があります。'+(extra.length?'\n'+extra.join('\n'):'');selectOptimization();}
for(const id of ['npOptDuration','npOptDelay','npOptWindows','npOptSpreads','npOptBacklog','npOptReserved','npOptBudget'])el(id).addEventListener('input',resetOptimization);
el('npOptimizeGo').onclick=openOptimize;
el('npOptRun').onclick=async()=>{if(!optAvailable())return;resetOptimization();const rev=optimizationRevision,id=runId;optimizationRunning=true;el('npOptRun').disabled=true;el('npOptStatus').textContent='保存済み経路と運用条件を探索中（地形計算なし）…';try{const payload={run_id:id,settings:optSettings()};if(capacityModel!==null)payload.model=capacityModel;const result=await covPost('/api/network-plan/optimize',payload);if(rev===optimizationRevision&&id===runId)renderOptimization(result);}catch(e){if(rev===optimizationRevision&&id===runId)el('npOptStatus').textContent='探索に失敗：'+e.message;}finally{optimizationRunning=false;setOptimizationVisibility();notifyEvaluation();}};
el('npOptCandidate').onchange=selectOptimization;
el('npOptSave').onclick=()=>{if(optimization)download(optimization,'network-optimization.json');};
el('npOptApply').onclick=()=>{const c=optSelected();if(!c||!report||capacityDirty)return;const s=c.temporal_settings;capacityModel=copy(optimization.capacity_model);flowChoices=copy(c.assignment.selections);el('npFlowMode').checked=true;el('npTemporalDuration').value=s.duration_s;el('npTemporalWindow').value=s.aggregation_window_s;el('npTemporalPhase').value=s.phase_policy;el('npTemporalSpread').value=s.send_spread_s;el('npTemporalSpread').disabled=s.phase_policy!=='staggered_send';renderFlowChoices();activate(true);queueFlow();el('npOptApplyNote').textContent=`${c.id} の経路・時間条件を反映しました。以後は手動変更できます。詳細な時間評価は Temporal Simulation の実行で再現できます。`;map.scrollIntoView({block:'start'});};

// Human-guided infrastructure workflow. Each evaluated step is an immutable
// server checkpoint, and the original map/plan is retained until explicit adoption.
const designPanel=document.createElement('section');designPanel.className='panel';designPanel.id='npDesign';designPanel.hidden=true;
designPanel.innerHTML=`<div class="panelhead"><h2>Interactive Network Design <span class="small">段階設計</span></h2><button type="button" id="ndClose">閉じる</button></div><div class="body"><div id="ndSteps" class="coverage-actions"></div><p id="ndStatus" class="status" role="status"></p><div id="ndFunnel" class="np-flow-totals"></div><div id="ndBody"></div><div class="coverage-actions nd-footer"><button type="button" id="ndBack">前の段階</button><button type="button" id="ndNext" class="primary">次へ</button><button type="button" id="ndSave" disabled>設計ワークフローJSONを保存</button><button type="button" id="ndBase" disabled>元の計算結果JSONを保存</button></div><details><summary>チェックポイント・再開</summary><p class="small">評価した各段階をローカルのrunフォルダに保存します。元のField・計算結果を使い、地形の再計算なしで戻れます。設計JSONを他のPCへ移す場合は元の計算結果JSONと合わせてCLIで再現できます。</p><div class="coverage-actions"><label>保存した設計JSONを再開 <input id="ndImport" type="file" accept=".json,application/json"></label><button type="button" id="ndNew">現在のFieldから新規設計</button></div><div id="ndHistory"></div></details></div>`;
panel.before(designPanel);const designGo=document.createElement('button');designGo.type='button';designGo.id='npDesignGo';designGo.textContent='段階設計';toolbar.prepend(designGo);
const designStyle=document.createElement('style');designStyle.textContent=`#npDesign[hidden]{display:none}#npDesign{border-top:3px solid #438e6c}#ndSteps{flex-wrap:wrap;gap:5px;margin-bottom:8px}#ndSteps button{font-size:12px}#ndSteps button[aria-current=step]{background:#dcece1;border-color:#438e6c;font-weight:bold}#ndBody .coverage-actions,.nd-footer{flex-wrap:wrap}#ndBody textarea{width:100%;box-sizing:border-box;font-family:monospace}#ndBody h3{margin:12px 0 6px}#ndBody .np-table{max-height:470px;overflow:auto}#ndStatus{overflow-wrap:anywhere}#ndHistory button{margin:4px}#ndBody tr[data-chosen=true]{background:#e7f0e9}#ndBody td details{max-width:440px}#ndBody td details p{margin:3px 0;font-size:11px}#ndBody .nd-explain{white-space:pre-wrap;overflow-wrap:anywhere}#ndFunnel{margin-top:6px}`;document.head.append(designStyle);
const ndTitles=['要求','設備候補','接続性','流量・容量','時間評価','設計案'];
const ndLabels={connected:'全需要の経路あり',unknown:'地形不明',disconnected:'経路条件未達',site_limit:'設置数制約',modeled:'モデルあり',unknown_model:'容量モデル不明',within_planning_limit:'計画目安内',separate_above_limit:'個別転送で目安超過',ideal_above_limit:'理想集約でも目安超過',fewest_optional_sites:'追加局最少',...optLabels};
const ndSettings=()=>({schema:'afp-network-optimization-settings-v1',duration_s:600,aggregation_windows_s:[0,10,60],send_spreads_s:[0,10],max_delay_s:null,max_backlog_bytes:null,max_reserved_pct:null,max_evaluations:720});
let ds=null,ndBusy=false,ndHistory=[];
const ndCandidates=()=> (draft()?.nodes||[]).filter(n=>['observation','relay'].includes(n.role)&&!n.demand).map(n=>n.id).sort((a,b)=>a-b);
function ndNew(){const optional=window.AFPWorkspace?[...window.AFPWorkspace.state.optionalCandidateIds]:ndCandidates();ds={step:1,confirmed:false,sig:designSignature(),base:null,field:null,optional:optional.length<=8?optional:[],maxSites:optional.length<=8?optional.length:0,conn:null,cap:null,time:null,layouts:[],routes:[],routeBudget:12,modelText:'',settings:ndSettings(),chosen:'',detached:false,stale:false,note:''};renderDesign();}
function ndInvalidate(from){if(from<=3){ds.conn=null;ds.layouts=[];}if(from<=4){ds.cap=null;ds.routes=[];}if(from<=5){ds.time=null;ds.chosen='';}ndSummary();el('ndSave').disabled=!ndLast();for(const [i,b] of [...el('ndSteps').children].entries())b.disabled=ndBusy||ds.stale&&i!==0||ds.detached&&i!==5||i+1>ndMaxStep()&&i+1!==ds.step;}
function ndLast(){return ds?.time||ds?.cap||ds?.conn;}
function ndCheckpoint(x){if(!ndHistory.some(h=>h.run_id===ds.base.run_id&&h.stage_id===x.stage_id))ndHistory.push({run_id:ds.base.run_id,stage_id:x.stage_id,label:`${ndTitles[{connectivity:2,capacity:3,temporal:4}[x.artifact.stage]]} / ${x.stage_id.slice(0,8)}`});}
function ndSync(){if(!ds||ndBusy||ds.detached||!cfg)return;if(window.AFPWorkspace){const optional=[...window.AFPWorkspace.state.optionalCandidateIds].sort((a,b)=>a-b);if(JSON.stringify(optional)!==JSON.stringify(ds.optional)){ds.maxSites=ds.maxSites===ds.optional.length?optional.length:Math.min(ds.maxSites,optional.length);ds.optional=optional;}}const sig=designSignature();if(sig===ds.sig){if(ds.stale){ds.stale=false;ds.note='元のField条件に戻りました。保存済み評価を再利用できます。';if(!designPanel.hidden)renderDesign();}return;}if(sig===ds.observedSig&&ds.stale)return;ds.observedSig=sig;ds.stale=true;ds.step=1;ds.note='現在のField条件が変更されました。要求を確認して次へ進むと新しい計算になります。保存済みチェックポイントは保持します。';if(!designPanel.hidden)renderDesign();}
const ndPriorDraw=drawCoverage;drawCoverage=function(){ndPriorDraw();ndSync();};
function ndText(parent,tag,text,cls=''){const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;parent.append(e);return e;}
function ndButton(parent,text,handler,disabled=false){const b=ndText(parent,'button',text);b.type='button';b.disabled=disabled;b.onclick=handler;return b;}
function ndTable(parent,headers){const wrap=document.createElement('div');wrap.className='np-table';const table=document.createElement('table'),head=document.createElement('thead'),tr=document.createElement('tr');for(const h of headers)ndText(tr,'th',h);head.append(tr);const body=document.createElement('tbody');table.append(head,body);wrap.append(table);parent.append(wrap);return body;}
function ndCheck(checked,handler,label,disabled=false){const l=document.createElement('label'),i=document.createElement('input');i.type='checkbox';i.checked=checked;i.disabled=disabled;i.setAttribute('aria-label',label);i.onchange=()=>handler(i.checked);l.append(i);return l;}
function ndToggle(key,id,on,from,limit){const a=new Set(ds[key]);if(on){if(a.size>=limit){ds.note=`選択上限は${limit}件です。`;renderDesign();return;}a.add(id);}else a.delete(id);ds[key]=[...a];ndInvalidate(from);ds.note='';renderDesign();}
function ndNumber(parent,label,value,min,max,step,change){return addInput(parent,label,value,min,max,step,change);}
function ndActionbar(p){const e=document.createElement('div');e.className='coverage-actions';p.append(e);return e;}
function ndDetails(parent,text){const d=document.createElement('details');ndText(d,'summary',text);parent.append(d);return d;}
function ndRoutes(row){const d=document.createElement('details');ndText(d,'summary','各発生源の経路');for(const r of row.routes||[])ndText(d,'p',routeLabel(r.route));return d;}
function ndOptionalLabel(ids){return ids.length?ids.map(i=>`N${i}`).join(', '):'なし';}
function ndEditNode(id){if(ndBusy||busy)return;return openEquipment(id);}
function ndAddNode(){if(ndBusy||busy)return;window.AFPTools?.close({focus:false});if(window.AFPWorkspace)window.AFPWorkspace.startEquipment('relay');else startPlace('add');map.scrollIntoView({block:'start'});}
function ndNodeButton(id){const b=document.createElement('button');b.type='button';b.textContent='機器設定';b.setAttribute('aria-label',`N${id} の機器設定`);b.onclick=()=>ndEditNode(id);return b;}
function ndRemoveDemand(id){if(ndBusy||busy||!rowFor(id)?.demand)return;if(!confirm(`${nodeLabel(id)} を通信網の要求から外しますか？ 地図上の端末は残り、この端末の役割・無線・データ需要を解除します。保存済みチェックポイントは残ります。`))return;setRole(id,'');}
function ndValidateRequirements(){const nodes=(window.AFPWorkspace?window.AFPWorkspace.state.comparisonNetworkConfig().network:draft())?.nodes||[],ids=new Set(profiles().map(p=>p.id));if(!nodes.some(n=>n.role==='collector'))throw Error('収集拠点を1局以上指定してください。');if(!nodes.some(n=>n.demand))throw Error('データ発生源を1局以上指定してください。');for(const n of nodes){if(!rowFor(n.id)||!n.profiles.length||n.profiles.some(id=>!ids.has(id)))throw Error(`${nodeLabel(n.id)} の役割と対応無線を設定してください。`);if(['sensor','mobile'].includes(n.role)&&!n.demand||n.demand&&(!Number.isInteger(n.demand.bytes_per_sample)||!validNum(n.demand.bytes_per_sample,1,1000000)||!validNum(n.demand.interval_s,.1,31536000)))throw Error(`${nodeLabel(n.id)} のデータ需要を確認してください。`);}}
function ndDemandDetail(d){if(d.route_count)return `N${d.source_id}: ${d.route_count}候補`;const path=d.diagnostic_path;return `N${d.source_id}: ${states[d.state]||d.state}${path&&path.bottleneck_margin_db!=null?`（診断経路 ${path.bottleneck_margin_db.toFixed(1)} dB）`:''}`;}
function ndRecovery(p,artifact){const failed=new Map();for(const r of artifact.rows)for(const d of r.demands)if(!d.route_count){if(!failed.has(d.source_id))failed.set(d.source_id,[]);failed.get(d.source_id).push({layout:r.id,d});}if(!failed.size)return;const box=document.createElement('div');box.className='nd-recovery';p.append(box);ndText(box,'h4',artifact.summary.connected?'一部の構成で経路が成立しない発生源':'接続性で条件を満たす構成がありません');ndText(box,'p','経路がないことは設計終了を意味しません。端末を編集・削除する、観測要求から外す、または中継候補を追加して要求から再評価できます。変更前のチェックポイントは残ります。','small');const t=ndTable(box,['発生源','未達の構成数・理由','操作']);for(const [id,items] of failed){const actions=document.createElement('div');actions.className='coverage-actions';actions.append(ndNodeButton(id));ndButton(actions,'要求から外す',()=>ndRemoveDemand(id));const diagnosis=document.createElement('div');const counts=new Map();for(const {d} of items)counts.set(d.state,(counts.get(d.state)||0)+1);ndText(diagnosis,'p',[...counts].map(([state,n])=>`${states[state]||state}: ${n}`).join(' / '),'small');const sample=items.find(x=>x.d.diagnostic_path);if(sample){const path=sample.d.diagnostic_path;const details=ndDetails(diagnosis,`診断例 ${sample.layout}（実現可能経路ではない）`);for(const h of path.links)ndText(details,'p',`N${h.src} → N${h.dst} / ${radioNames[h.technology]||h.technology} / ${fmt(h.margin_db)} dB${h.state==='eligible'?'':h.state==='unknown'?' / 地形不明':' / マージン不足'}`);}appendCells(t,[nodeLabel(id),diagnosis,actions]);}const bar=ndActionbar(box);ndButton(bar,'要求・最低マージンを見直す',()=>{ds.step=1;ds.note='';renderDesign();});ndButton(bar,'観測局・中継局の候補地点を追加',ndAddNode);}

function ndSummary(){const f=el('ndFunnel');f.replaceChildren();if(ds.stale)return;const entries=[];if(ds.conn){const s=ds.conn.artifact.summary;entries.push(['設備構成',s.total],['全需要の経路あり',s.connected]);}if(ds.cap){const s=ds.cap.artifact.summary;entries.push(['容量評価した経路組',s.modeled],['容量不明の構成',s.unknown_model]);}if(ds.time){const s=ds.time.artifact.summary;entries.push(['時間評価した案',s.evaluated],['条件達成案',s.meets_model_conditions],['パレート候補',s.pareto_candidates]);}for(const [a,b] of entries){const e=document.createElement('div');ndText(e,'small',a);ndText(e,'strong',String(b));f.append(e);}}
function ndMaxStep(){return ds.time?6:ds.cap?5:ds.conn?3:ds.confirmed?2:1;}
function ndRenderHistory(){const h=el('ndHistory');h.replaceChildren();for(const x of ndHistory.slice().reverse())ndButton(h,x.label||x.stage_id.slice(0,8),()=>ndResume(x.run_id,x.stage_id),ndBusy);}
function renderDesign(){notifyEvaluation();if(!ds)return;const p=el('ndBody'),nav=el('ndSteps');p.replaceChildren();nav.replaceChildren();for(const [i,t] of ndTitles.entries()){const step=i+1,b=ndButton(nav,`${step}. ${t}`,()=>{if(step<=ndMaxStep()&&(!ds.stale||step===1)){ds.step=step;ds.note='';}renderDesign();},ndBusy||ds.stale&&step!==1||ds.detached&&step!==6||step>ndMaxStep()&&step!==ds.step);if(step===ds.step)b.setAttribute('aria-current','step');}el('ndStatus').textContent=ds.note|| (ds.detached?'選択した設計を地図に反映済み。前の条件に戻るにはチェックポイントを再開してください。':'各段階で選択を確認してから次へ。戻っても保存済み評価は消えません。');ndSummary();ndRenderHistory();el('ndBack').disabled=ndBusy||ds.step===1||ds.detached;el('ndNext').disabled=ndBusy||ds.detached||ds.step===6||(ds.step===3&&!ds.layouts.length)||(ds.step===4&&!ds.routes.length);el('ndNext').textContent=['要求を確認して次へ','接続性を評価','選択した構成の容量を評価','選択した経路組で次へ','時間評価を実行','完了'][ds.step-1];el('ndSave').disabled=ndBusy||!ndLast();el('ndBase').disabled=ndBusy||!ds.base;el('ndImport').disabled=ndBusy;el('ndNew').disabled=ndBusy;el('ndClose').disabled=ndBusy;
 if(ds.step===1){ndText(p,'h3','1. 何を実現したいか');ndText(p,'p','すべての発生源と収集拠点を要求として固定します。観測時刻を変えずに運用を比較します。端末配置で位置・アンテナ高・役割・無線・データ需要を編集できます。','small');const body=ndTable(p,['発生源','役割','1回のデータ量','発生間隔','操作']);for(const n of draft()?.nodes||[]){if(n.demand)appendCells(body,[nodeLabel(n.id),roles[n.role],n.demand.bytes_per_sample+' B',n.demand.interval_s+' s',ndNodeButton(n.id)]);}const collectors=(draft()?.nodes||[]).filter(n=>n.role==='collector');const cl=ndActionbar(p);ndText(cl,'span','収集拠点：','small');for(const n of collectors){ndText(cl,'span',nodeLabel(n.id),'small');cl.append(ndNodeButton(n.id));}if(!collectors.length)ndText(cl,'span','未設定','small');const excluded=cfg.nodes.filter(n=>!rowFor(n.id));if(excluded.length){const ex=ndDetails(p,`通信網の対象外・未設定 ${excluded.length}台`);for(const n of excluded){const bar=ndActionbar(ex);ndText(bar,'span',nodeLabel(n.id));bar.append(ndNodeButton(n.id));}}const edit=ndActionbar(p);ndButton(edit,'機器の用途・通信方式を編集',()=>openEquipment());ndButton(edit,'端末を地図に追加',ndAddNode);const bar=ndActionbar(p);ndNumber(bar,'経路の最低マージン (dB)',draft()?.margin_db??10,0,40,.1,v=>{if(!validNum(v,0,40)){ds.note='最低マージンは0〜40 dBです。';renderDesign();return;}editConfig('最低マージンの変更',()=>{ensureDraft().margin_db=v;});el('npMargin').value=v;});ndNumber(bar,'評価期間 (秒)',ds.settings.duration_s,1,86400,1,v=>{ds.settings.duration_s=v;ndInvalidate(5);});ndNumber(bar,'最大許容遅延 (秒・任意)',ds.settings.max_delay_s,0,86400,'any',v=>{ds.settings.max_delay_s=v;ndInvalidate(5);});ndText(p,'p','評価期間内に全発生データの収集を要求します。遅延条件だけを変更した場合は時間評価から再実行します。最低マージンを緩めても通信の実測保証にはなりません。','small');}
 else if(ds.step===2){ndText(p,'h3','2. 設置候補を選ぶ');ndText(p,'p','全端末を表示します。自身の観測需要がない観測局・中継局だけを任意設置にできます。自身の観測要求を持つ局・収集拠点は固定です。比較候補のチェックと現在案の使用は別です。チェックしない局は現在案の使用設定を引き継ぎます。最大8候補。機材構成は各地点で固定します。','small');const candidateIds=new Set(ndCandidates()),t=ndTable(p,['任意設置','設置場所','役割・固定理由','無線構成','操作']);for(const field of cfg.nodes){const id=field.id,n=rowFor(id),eligible=candidateIds.has(id);const why=!n?'通信網の対象外（役割未設定を含む）':eligible?(ds.optional.includes(id)?'任意設置候補':(window.AFPWorkspace&&!window.AFPWorkspace.state.isInstalled(id)?'今回使わない（任意化可能）':'固定（任意化可能）')):n.demand?'固定（自身の観測・送信要求）':n.role==='collector'?'固定（収集拠点）':'固定（設計上の役割）';const pick=eligible?ndCheck(ds.optional.includes(id),on=>{const a=new Set(ds.optional);if(on&&a.size>=8){ds.note='任意設置候補は最大8局です。';renderDesign();return;}const priorCount=ds.optional.length;if(on)a.add(id);else a.delete(id);ds.optional=[...a].sort((a,b)=>a-b);if(window.AFPWorkspace){window.AFPWorkspace.state.setOptionalCandidate(id,on);ds.sig=designSignature();ds.stale=false;ds.step=2;ds.base=null;ds.field=null;}if(on&&ds.maxSites===priorCount)ds.maxSites=ds.optional.length;else ds.maxSites=Math.min(ds.maxSites,ds.optional.length);ndInvalidate(3);renderDesign();},`N${id} 任意設置`):'—';appendCells(t,[pick,nodeLabel(id),`${n?roles[n.role]+' / ':''}${why}`,n?n.profiles.join(', '):'—',ndNodeButton(id)]);}if(!candidateIds.size)ndText(p,'p','任意設置可能な局がありません。固定構成として進めるか、観測・中継候補を地図に追加してください。','small');const bar=ndActionbar(p);ndButton(bar,'観測局・中継局の候補地点を追加',ndAddNode);ndNumber(bar,'追加候補の最大設置数',ds.maxSites,0,ds.optional.length,1,v=>{ds.maxSites=v;ndInvalidate(3);});ndText(p,'p',`理論上の設備構成：${2**ds.optional.length} 通り。設置数超過も除外理由とともに保存します。`,'small');}
 else if(ds.step===3&&ds.conn){const a=ds.conn.artifact,s=a.summary;ndText(p,'h3','3. 接続性で構成を比較する');ndText(p,'p',`全${s.total}構成 / 経路あり ${s.connected} / 地形不明 ${s.unknown} / 経路条件未達 ${s.disconnected} / 設置数制約 ${s.site_limit}。次に容量を評価する構成を最大16件選択。初期は16件以下なら全ての経路成立構成を仮選択。`,'small');const b=ndActionbar(p);ndButton(b,'選択解除',()=>{ds.layouts=[];ndInvalidate(4);renderDesign();});ndButton(b,'経路あり全選択',()=>{const ids=a.rows.filter(r=>r.state==='connected').map(r=>r.id);if(ids.length>16)ds.note='16件を超えます。個別に絞ってください。';else{ds.layouts=ids;ndInvalidate(4);ds.note='';}renderDesign();});ndText(b,'span',`${ds.layouts.length}/16 選択`,'small');const table=ndTable(p,['次へ','構成','追加局','判定','発生源ごとの候補／理由']);for(const r of a.rows){const summary=r.demands.map(ndDemandDetail).join(' / ');appendCells(table,[ndCheck(ds.layouts.includes(r.id),on=>ndToggle('layouts',r.id,on,4,16),r.id,r.state!=='connected'),r.id,ndOptionalLabel(r.optional_installed),ndLabels[r.state],summary||'設置数制約']);}ndRecovery(p,a);ndNumber(ndActionbar(p),'構成ごとの経路組評価上限',ds.routeBudget,1,12,1,v=>{ds.routeBudget=v;ndInvalidate(4);});const d=ndDetails(p,'容量モデル（空欄は初期仮説）');const ta=document.createElement('textarea');ta.rows=10;ta.value=ds.modelText;ta.placeholder='初期仮説を使用';ta.onchange=()=>{ds.modelText=ta.value;ndInvalidate(4);};d.append(ta);ndText(p,'p','未評価の経路組や地形不明は実現不能という意味ではありません。','small');}
 else if(ds.step===4&&ds.cap){const a=ds.cap.artifact;ndText(p,'h3','4. 流量・容量を比較する');ndText(p,'p',`${a.summary.modeled}経路組を評価 / 容量不明の構成 ${a.summary.unknown_model}。最大24経路組を時間評価へ進めます。目安超過は自動で除外しません。理想集約値は長期平均の楽観的下限です。`,'small');const b=ndActionbar(p);ndButton(b,'全選択（24件以下）',()=>{const ids=a.rows.filter(r=>r.state==='modeled').map(r=>r.id);if(ids.length>24)ds.note='24件を超えます。個別に選ぶか構成別の仮選択を使用してください。';else{ds.routes=ids;ndInvalidate(5);ds.note='';}renderDesign();});ndButton(b,'構成別に低負荷1案を仮選択',()=>{ds.routes=ndLowLoad(a);ndInvalidate(5);renderDesign();});ndButton(b,'選択解除',()=>{ds.routes=[];ndInvalidate(5);renderDesign();});ndText(b,'span',`${ds.routes.length}/24 選択`,'small');const t=ndTable(p,['次へ','経路組','個別転送最大負荷','理想集約最大負荷','最小余裕','判定','詳細']);for(const r of a.rows){const modeled=r.state==='modeled';appendCells(t,[ndCheck(ds.routes.includes(r.id),on=>ndToggle('routes',r.id,on,5,24),r.id,!modeled),r.id,capPct(r.separate_peak_pct),capPct(r.ideal_peak_pct),fmt(r.min_margin_db),ndLabels[r.planning_state||r.state],modeled?ndRoutes(r):'容量不明: '+ndOptionalLabel(r.reasons)]);}const d=ndDetails(p,'探索範囲・未評価の理由');const q=ndTable(d,['構成','評価した経路組','モデル付き組数','モデル不明経路','モデル不明発生源']);for(const r of a.coverage)appendCells(q,[r.layout_id,r.evaluated,r.modeled_route_combinations,r.excluded_routes,ndOptionalLabel(r.sources_without_modeled_route)]);}
 else if(ds.step===5&&ds.cap){ndText(p,'h3','5. 時間評価の条件を決める');ndText(p,'p',`${ds.routes.length}経路組で観測時刻を固定し、送信要求の分散と集約時間を比較します。時間評価は理想調停モデルです。`,'small');const b=ndActionbar(p);for(const [k,label,lo,hi,step] of [['duration_s','評価期間 (秒)',1,86400,1],['max_delay_s','最大許容遅延 (秒・任意)',0,86400,'any'],['max_backlog_bytes','最大滞留 (B・任意)',0,1e10,'any'],['max_reserved_pct','最大予約率 (%・任意)',0,100,'any'],['max_evaluations','最大評価数',1,1200,1]])ndNumber(b,label,ds.settings[k],lo,hi,step,v=>{ds.settings[k]=v;ndInvalidate(5);});for(const [k,label] of [['aggregation_windows_s','集約待ち時間候補 (秒)'],['send_spreads_s','送信分散幅候補 (秒)']]){const l=ndText(b,'label',label),i=document.createElement('input');i.value=ds.settings[k].join(',');i.onchange=()=>{ds.settings[k]=i.value.split(',').map(x=>x.trim()===''?null:Number(x));ndInvalidate(5);};l.append(i);}ndText(p,'p','評価数・フレーム処理予算による未評価と、モデル上の条件未達を区別します。','small');}
 else if(ds.step===6&&ds.time){const a=ds.time.artifact,s=a.summary;ndText(p,'h3','6. 設計案を比較して採用する');ndText(p,'p',`評価 ${s.evaluated}/${s.planned}案 / 未評価 ${s.unevaluated} / 条件達成 ${s.meets_model_conditions} / パレート候補 ${s.pareto_candidates}。追加局数は費用ではありません。実際の通信保証もありません。`,'small');const choices=new Map(a.rows.map(r=>[r.id,r])),t=ndTable(p,['代表案','追加局','収集','最大遅延','電波使用','最大予約率','最小余裕','']);for(const rep of a.representatives){const c=choices.get(rep.id),m=c.metrics,b=document.createElement('button');b.type='button';b.textContent='詳細';b.onclick=()=>{ds.chosen=c.id;renderDesign();};appendCells(t,[rep.labels.map(x=>ndLabels[x]||x).join('・')+' / '+c.id,c.site_count,`${m.delivered_samples}/${m.generated_samples}`,seconds(m.max_delay_s)+' s',seconds(m.airtime_s)+' s',capPct(m.peak_reserved_pct),fmt(m.min_margin_db)+' dB',b]);}const ids=a.pareto_ids.length?a.pareto_ids:a.representatives.map(r=>r.id);if(!ids.includes(ds.chosen))ds.chosen=a.representatives[0]?.id||ids[0]||'';const bar=ndActionbar(p),l=ndText(bar,'label','候補 '),sel=document.createElement('select');sel.replaceChildren(...ids.map(id=>new Option(id,id)));sel.value=ds.chosen;sel.onchange=()=>{ds.chosen=sel.value;renderDesign();};l.append(sel);const c=choices.get(ds.chosen);ndButton(bar,'選択案を地図・時間設定に反映',()=>ndAdopt(),ndBusy||!c||c.state!=='meets_model_conditions');if(c){const cap=ds.cap.artifact.rows.find(r=>r.id===c.capacity_id);ndText(p,'p',`設置する局：${ndOptionalLabel(c.installed)} / ${optPolicy(c)} / 最大滞留 ${c.metrics.max_backlog_bytes} B${c.violations.length?' / 条件未達：'+c.violations.map(x=>optViolations[x]||x).join('、'):''}`,'small');if(cap)p.append(ndRoutes(cap));}if(!s.meets_model_conditions)ndText(p,'p','評価した範囲で条件達成案がありません。前の段階へ戻り、条件または選択を見直してください。診断案は採用できません。','small');const d=ndDetails(p,'時間評価の探索範囲');const q=ndTable(d,['構成','選択経路組','評価案','フレーム上限で未評価の組','全体予算で未評価の組']);for(const r of a.coverage)appendCells(q,[r.layout_id,r.selected_route_assignments,r.evaluated_candidates,r.skipped_frame_budget_assignments,r.skipped_search_work_assignments]);}
 if(ndBusy){for(const e of p.querySelectorAll('button,input,select,textarea'))e.disabled=true;}
}
function ndLowLoad(a){const best=new Map();for(const r of a.rows){if(r.state!=='modeled')continue;const old=best.get(r.layout_id);if(!old||r.separate_peak_pct<old.separate_peak_pct||r.separate_peak_pct===old.separate_peak_pct&&r.min_margin_db>old.min_margin_db)best.set(r.layout_id,r);}return [...best.values()].map(r=>r.id);}
async function ndWork(message,fn){if(ndBusy||busy)return;ndBusy=true;ds.note=message;renderDesign();setBusy(true);try{await fn();ds.note='';}catch(e){ds.note='処理できません：'+e.message;}finally{setBusy(false);ndBusy=false;ndSync();renderDesign();if(ds?.step===6)window.AFPComparison?.open({scroll:true});}}
async function ndPost(action,payload){return covPost('/api/network-plan/design',{run_id:ds.base.run_id,action,...payload});}
async function ndNext(){if(ndBusy||calculationsPending()||comparisonPreview||!ds||ds.detached)return;
 if(ds.step===1){try{configForNetwork();ndValidateRequirements();if(ds.stale||ds.sig!==designSignature()){const eligible=new Set(ndCandidates());ds.base=null;ds.field=null;ds.sig=designSignature();ds.stale=false;ds.optional=ds.optional.filter(id=>eligible.has(id));ds.maxSites=Math.min(ds.maxSites,ds.optional.length);ndInvalidate(3);}ds.confirmed=true;ds.step=2;ds.note='';renderDesign();}catch(e){ds.note=e.message;renderDesign();}return;}
 if(ds.step===2){await ndWork('設備構成を比較中（最初の伝搬計算のみDEMを使用）…',async()=>{if(!Number.isInteger(ds.maxSites)||ds.maxSites<0||ds.maxSites>ds.optional.length)throw Error('設置数を確認してください。');if(!ds.base){const config=configForNetwork('comparison');ds.field=copy(config);ds.base=report&&signature===currentSignature('comparison')?{run_id:runId,report,directory,plan_sha256:evaluation.snapshot().current?.response.plan_sha256}:await covPost('/api/network-plan',{config,profiles:profiles()});ds.sig=designSignature();}if(!ds.conn){ds.conn=await ndPost('connectivity',{optional:ds.optional,max_sites:ds.maxSites});ndCheckpoint(ds.conn);const ok=ds.conn.artifact.rows.filter(r=>r.state==='connected').map(r=>r.id);ds.layouts=ok.length<=16?ok:[];}ds.step=3;});return;}
 if(ds.step===3){await ndWork('選択した構成の経路組と容量を評価中…',async()=>{if(!ds.layouts.length)throw Error('次へ進める構成を選択してください。');if(!ds.cap){const payload={parent:ds.conn.stage_id,selected:ds.layouts,route_budget:ds.routeBudget};if(ds.modelText.trim())payload.model=JSON.parse(ds.modelText);ds.cap=await ndPost('capacity',payload);ndCheckpoint(ds.cap);ds.routes=ndLowLoad(ds.cap.artifact);}ds.step=4;});return;}
 if(ds.step===4){if(!ds.routes.length){ds.note='時間評価へ進める経路組を選択してください。';renderDesign();return;}ds.step=5;renderDesign();return;}
 if(ds.step===5){await ndWork('選択した経路組の時間評価を実行中…',async()=>{if(!ds.routes.length)throw Error('経路組を選択してください。');if(!ds.time){ds.time=await ndPost('temporal',{parent:ds.cap.stage_id,selected:ds.routes,settings:ds.settings});ndCheckpoint(ds.time);}ds.settings=copy(ds.time.artifact.inputs.settings);ds.step=6;});}
}
async function ndResume(run,stage,history=[],draftSettings=null){if(!ds)ndNew();await ndWork('保存したチェックポイントを再開中…',async()=>{const r=await covPost('/api/network-plan/design',{run_id:run,action:'resume',stage_id:stage});readConfig(r.field);ds.base={run_id:r.run_id,report:r.report};ds.field=copy(r.field);ds.sig=designSignature();ds.stale=false;ds.detached=false;ds.confirmed=true;[ds.conn,ds.cap,ds.time]=[r.stages[0],r.stages[1]||null,r.stages[2]||null];ds.optional=copy(ds.conn.artifact.inputs.optional);if(window.AFPWorkspace)window.AFPWorkspace.state.resetFromConfig({optionalCandidateIds:ds.optional});ds.sig=designSignature();ds.maxSites=ds.conn.artifact.inputs.max_sites;ds.layouts=ds.cap?copy(ds.cap.artifact.inputs.selected):ds.conn.artifact.rows.filter(r=>r.state==='connected').map(r=>r.id);if(ds.layouts.length>16)ds.layouts=[];ds.routeBudget=ds.cap?.artifact.inputs.route_budget??12;ds.modelText=ds.cap?JSON.stringify(ds.cap.artifact.inputs.model,null,2):'';ds.routes=ds.time?copy(ds.time.artifact.inputs.selected):ds.cap?ndLowLoad(ds.cap.artifact):[];ds.settings=ds.time?copy(ds.time.artifact.inputs.settings):ndSettings();if(!ds.time&&draftSettings&&draftSettings.schema===ds.settings.schema){for(const k of ['duration_s','max_delay_s','max_backlog_bytes','max_reserved_pct','max_evaluations'])if(draftSettings[k]===null||typeof draftSettings[k]==='number')ds.settings[k]=draftSettings[k];for(const k of ['aggregation_windows_s','send_spreads_s'])if(Array.isArray(draftSettings[k])&&draftSettings[k].length>=1&&draftSettings[k].length<=4&&draftSettings[k].every(x=>typeof x==='number'))ds.settings[k]=copy(draftSettings[k]);}ds.chosen='';ds.step=ds.time?6:ds.cap?4:3;for(const h of (Array.isArray(history)?history.slice(0,200):[])){if(h&&typeof h.run_id==='string'&&/^[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}$/.test(h.run_id)&&typeof h.stage_id==='string'&&/^[a-f0-9]{64}$/.test(h.stage_id)&&!ndHistory.some(x=>x.run_id===h.run_id&&x.stage_id===h.stage_id))ndHistory.push({run_id:h.run_id,stage_id:h.stage_id,label:typeof h.label==='string'?h.label.slice(0,100):h.stage_id.slice(0,8)});}for(const a of r.stages)ndCheckpoint(a);});}
async function ndAdopt(){if(ds?.chosen)await adoptCandidate(ds.chosen);}
el('ndClose').onclick=()=>window.AFPTools?.close({focus:true});el('ndNew').onclick=()=>{ndNew();};el('ndBack').onclick=()=>{if(ds&&ds.step>1){ds.step--;ds.note='';renderDesign();}};el('ndNext').onclick=ndNext;
el('ndSave').onclick=()=>{const last=ndLast();if(!last)return;const w={schema:'afp-network-design-workflow-v1',run_id:ds.base.run_id,stage_id:last.stage_id,plan_sha256:last.artifact.plan_sha256,connectivity:ds.conn.artifact.inputs,capacity:ds.cap?.artifact.inputs??null,temporal:ds.time?.artifact.inputs??null,draft_time_settings:ds.settings,checkpoints:ndHistory,stages:[ds.conn,ds.cap,ds.time].filter(Boolean)};download(w,'network-design-workflow.json');};el('ndBase').onclick=()=>{if(ds.base)download(ds.base.report,'network-design-base-plan.json');};el('ndImport').onchange=async()=>{const file=el('ndImport').files[0];if(!file)return;try{if(file.size>32*1024*1024)throw Error('JSONが大きすぎます。');const w=JSON.parse(await file.text());if(w.schema!=='afp-network-design-workflow-v1'||typeof w.run_id!=='string'||typeof w.stage_id!=='string')throw Error('設計ワークフローJSONを選択してください。');await ndResume(w.run_id,w.stage_id,w.checkpoints,w.draft_time_settings);}catch(e){ds.note=e.message;renderDesign();}finally{el('ndImport').value='';}};

async function checkPlacement(){
 if(!cfg||!defaults||comparisonPreview)return;
 if(calculationsPending()){window.AFPWorkspace?.notice('ほかの計算が終わってから配置を確認できます。機器の編集は続けられます。');return;}
 let ticket=null,owner=null;
 try{
  inputError='';
  const input={config:configForNetwork(),profiles:copy(profiles())};
  const key=window.AFPPlannerEvaluation.inputKey(input);
  evaluation.syncKey(key);
  const ready=window.AFPPlannerEvaluation.preflight(input);
  if(!ready.ok){notifyEvaluation();window.AFPWorkspace?.showInputIssues();return;}
  clearResult();
  ticket=evaluation.begin(input,key);owner={ticket};networkRequest=owner;
  setBusy(true);notifyEvaluation();info('開始時の配置で接続を確認中… 機器の編集は続けられます。');
  const response=await covPost('/api/network-plan',input);
  checkResult();
  if(!evaluation.accept(ticket,response))return;
  showResult(response,{inputKey:key,preserveView:true,registered:true});applyPendingOperation();
  info('配置を確認しました。結果の問題項目から機器を修正できます。','ok');
 }catch(error){
  const message=error.message==='Another experiment is running'?'別の計算が実行中です。完了後にもう一度確認してください。':error.message;
  if(ticket){if(evaluation.fail(ticket,new Error(message)))info(message,'error');}
  else{inputError=message;info(message,'error');window.AFPWorkspace?.showInputIssues();}
 }finally{
  if(ticket)evaluation.finish(ticket);
  if(owner&&networkRequest===owner){networkRequest=null;setBusy(false);}
  notifyEvaluation();
 }
}
function evaluationState(){
 const value=evaluation.snapshot(),input=evaluationInput();
 const issues=input?window.AFPPlannerEvaluation.preflight(input).issues:[];
 if(profileDirty)issues.unshift({code:'unapplied_profiles',nodeId:null,message:'編集した無線プロファイルを先に適用してください。'});
 if(inputError)issues.unshift({code:'input_error',nodeId:null,message:inputError});
 const current=value.current&&signature===currentSignature()&&!issues.length;
 return {...value,inputIssues:issues,ready:!!cfg&&!!defaults,serverPending:!!networkRequest,calculationPending:calculationsPending(),
  downstream:{flow:current?flow?.summary??null:null,capacity:current&&!capacityDirty?capacity?.summary??null:null,
   temporal:current&&!capacityDirty?temporal?.summary??null:null,adoptedTime:current&&!capacityDirty?adoptedTimeMetrics():null,capacityDirty,flowRunning:flowInFlight,temporalRunning,
   flowMessage:el('npFlowStatus').textContent,capacityMessage:el('npCapacityStatus').textContent,temporalMessage:el('npTemporalStatus').textContent}};
}
function selectEvaluationSource(id){
 if(!report||signature!==currentSignature())return;
 if(report.demands.some(d=>d.source_id===id)){
  el('npFlowMode').checked=false;el('npSource').value=String(id);activate(true);selectSource();
 }
}
function currentReportAvailable(){
 const current=evaluation.snapshot().current;
 return !!report&&!!current&&signature===current.inputKey&&current.inputKey===currentSignature()&&!profileDirty;
}
function openConnection(sourceId){
 if(comparisonPreview)return false;checkResult();
 if(calculationsPending()){window.AFPWorkspace?.notice('実行中の計算が終わってから、接続の詳細を開けます。');return false;}
 if(!currentReportAvailable()){window.AFPWorkspace?.notice('現在の配置と適用済みプロファイルで、先に配置を確認してください。',true);return false;}
 const id=sourceId??selectedDemand()?.source_id??report.demands[0]?.source_id;
 if(!report.demands.some(d=>d.source_id===id)){window.AFPWorkspace?.notice('経路を確認するデータ発生源を選択してください。',true);return false;}
 selectEvaluationSource(id);
 return window.AFPTools?.open('connection',{sourceId:id,focus:true,scroll:true})??false;
}
function setNetworkSection(section){
 const equipment=section==='equipment';panel.dataset.section=equipment?'equipment':'settings';
 el('npConditionFields').hidden=equipment;el('npEquipmentFields').hidden=!equipment;
 el('npPanelTitle').textContent=equipment?'機器の用途・通信方式を設定':'通信条件を設定';
 el('npShowSettings').setAttribute('aria-pressed',String(!equipment));el('npShowEquipment').setAttribute('aria-pressed',String(equipment));
}
function openSettings(){
 if(!cfg)return false;if(comparisonPreview)exitPreview();setNetworkSection('settings');activate(true);
 return window.AFPTools?.open('network-settings',{section:'settings',focus:true,scroll:true})??false;
}
function openEquipment(nodeId){
 if(!cfg)return false;if(comparisonPreview)exitPreview();
 if(nodeId!=null){if(!cfg.nodes.some(n=>n.id===nodeId))return false;choose(nodeId);if(selected!==nodeId)return false;}
 setNetworkSection('equipment');activate(true);
 return window.AFPTools?.open('network-settings',{section:'equipment',nodeId,focus:true,scroll:true})??false;
}
function openFlow(){
 if(comparisonPreview)return false;checkResult();
 if(!currentReportAvailable()){window.AFPWorkspace?.notice('現在の配置と適用済みプロファイルで、先に配置を確認してください。',true);return false;}
 if(busy)return false;
 el('npFlowMode').checked=true;activate(true);
 if(!flowChoices)defaultFlowChoices(true);
 else if(!flow&&!flowInFlight)queueFlow();
 resetSection();updateMap();
 return window.AFPTools?.open('flow',{focus:true,scroll:true})??false;
}
function openTemporal(){
 if(comparisonPreview)return false;checkResult();
 if(!currentReportAvailable()||!capacity||capacityDirty){window.AFPWorkspace?.notice('現在の配置で流量・容量を確認してから、時間評価を開いてください。',true);return false;}
 el('npFlowMode').checked=true;activate(true);temporalPanel.hidden=false;
 return window.AFPTools?.open('temporal',{focus:true,scroll:true})??false;
}
function openDesign(){
 if(comparisonPreview)exitPreview();if(!cfg||!defaults)return false;if(!ds)ndNew();
 designPanel.hidden=false;ndSync();renderDesign();
 return window.AFPTools?.open('design',{focus:true,scroll:true})??false;
}
function openOptimize(){
 if(comparisonPreview)return false;checkResult();
 if(!currentReportAvailable()){window.AFPWorkspace?.notice('現在の配置と適用済みプロファイルで、先に配置を確認してください。',true);return false;}
 activate(true);setOptimizationVisibility();
 return window.AFPTools?.open('optimize',{focus:true,scroll:true})??false;
}
// Labels are a view over immutable reports. Never re-run renderCapacity here:
// its normal result-commit path intentionally invalidates temporal results.
function refreshResultLabels(){
 const key=JSON.stringify(cfg?.nodes.map(n=>[n.id,n.label]));
 if(key===labelSignature)return;labelSignature=key;
 if(!report)return;
 for(const option of el('npSource').options){const d=report.demands.find(d=>d.source_id===Number(option.value));if(d)option.textContent=`${nodeLabel(d.source_id)} / ${states[d.state]} / ${d.alternatives.length}候補`;}
 const names=(id,rows,identify,format=nodeLabel)=>{
  const children=el(id).children;
  (rows||[]).forEach((row,index)=>{if(children[index]?.firstElementChild)children[index].firstElementChild.textContent=format(identify(row),row);});
 };
 names('npFlowChoices',report.demands,r=>r.source_id);
 names('npFlowNodes',flow?.nodes,r=>r.id,(id,r)=>`${nodeLabel(id)} / ${roles[r.role]}`);
 names('npCapacityRadios',capacity?.radios,r=>r.node_id,(id,r)=>`${nodeLabel(id)} / ${r.radio_group}`);
 names('npTemporalSources',temporal?.sources,r=>r.source_id);
 names('npTemporalNodes',temporal?.nodes,r=>r.node_id);
 names('npTemporalResources',temporal?.radios,r=>r.node_id,(id,r)=>`${nodeLabel(id)} / ${r.radio_group}`);
 for(const option of el('npTemporalNode').options)option.textContent=nodeLabel(Number(option.value));
 if(temporal)drawTemporal();
 if(selectedDemand())el('npRouteStatus').textContent=routeStatusText(selectedDemand(),selectedRoute());
}
// Comparison is a view over server-owned stages. It never edits cfg until adopt.
function comparisonMatches(){return !!ds?.base&&!!ds.field&&ds.sig===designSignature();}
function comparisonState(){
 const artifact=ds?.time?.artifact,matching=comparisonMatches(),labels={};
 for(const n of ds?.field?.nodes||[])labels[n.id]=`N${n.id}${n.label?' '+n.label:''}`;
 if(matching||!ds?.field)for(const n of cfg?.nodes||[])labels[n.id]=nodeLabel(n.id);
 const representatives=artifact?.representatives||[],cards=representatives.map(ref=>{
  const row=artifact.rows.find(r=>r.id===ref.id);if(!row)return null;
  const capacityRow=ds.cap?.artifact.rows.find(r=>r.id===row.capacity_id);
  return {id:row.id,labels:ref.labels,state:row.state,installed:row.installed,siteCount:row.site_count,
   metrics:row.metrics,policyLabel:optPolicy(row),violations:row.violations.map(v=>optViolations[v]||v),routes:(capacityRow?.routes||[]).map(r=>`N${r.source_id}: ${routeLabel(r.route)}`)};
 }).filter(Boolean);
 const preview=comparisonPreview?{candidateId:comparisonPreview.id,kind:comparisonPreview.kind,loading:comparisonPreview.loading,failed:!!comparisonPreview.error,conditionsMatch:comparisonPreview.kind==='report'?false:matching,
  canAdopt:!comparisonPreview.loading&&comparisonPreview.kind==='candidate'&&matching&&comparisonPreview.response?.adoptable===true,
  reason:comparisonPreview.kind==='report'?'保存した結果だけを読み取り専用で表示しています。経路線は候補であり、作業中の配置や経路割当は変えていません。':comparisonPreview.error||(!matching?'現在案とは評価の前提が異なります。保存時の条件で設計を開くか、現在案で比較し直してください。':comparisonPreview.response?.adoptable===false?'診断用の案です。モデル上の条件を満たしていないため採用できません。':'')}:null;
 return {ready:!!cfg&&!!defaults,busy:calculationsPending()||ndBusy,adopting:workspaceRequest?.kind==='adopt',message:comparisonNotice,error:comparisonFailure,
  step:ds?.step??null,stale:!!ds?.base&&!matching,detached:!!ds?.detached,summary:artifact?.summary||{},cards,nodeLabels:labels,
  currentInstalledIds:window.AFPWorkspace?[...window.AFPWorkspace.state.installedIds]:[],preview,canResume:!!ds?.base&&!!ndLast()&&!matching,
  conditions:artifact?[`最低マージン ${ds.base.report.plan.margin_db} dB / ${window.AFPEnvironment.sourceLabel(ds.base.report.source_kind)+' / '+window.AFPEnvironment.summary(ds.base.report.plan)}`,
   `比較候補 ${ds.conn.artifact.inputs.optional.length} 台・追加上限 ${ds.conn.artifact.inputs.max_sites} 台 / 容量へ残した構成 ${ds.cap.artifact.inputs.selected.length} 件 / 時間評価へ残した経路組 ${artifact.inputs.selected.length} 件`,
   `評価期間 ${artifact.inputs.settings.duration_s} 秒 / 評価済み ${artifact.summary.evaluated??artifact.rows.length} 案。探索上限や未評価の組は段階設計の詳細で確認できます。`,
   '数値は指定した伝搬・容量・時間モデルによる試算です。設備費用・実測配送率は推定していません。']:[]};
}
function openComparison(){window.AFPComparison?.open({focus:true});if(!ds)ndNew();notifyEvaluation();}
function viewSnapshot(){return {center:center?copy(center):null,zoom,network:active(),flow:el('npFlowMode').checked,source:el('npSource').value,route:el('npRoute').value,designHidden:designPanel.hidden,coverageDisplay:window.AFPCoverage?.captureDisplay(),toolView:window.AFPTools?.captureView()};}
function restoreViewSnapshot(value){if(!value)return;if(value.center)center=copy(value.center);zoom=value.zoom;el('npShow').checked=value.network;el('npFlowMode').checked=value.flow;
 if(value.coverageDisplay)window.AFPCoverage?.restoreDisplay(value.coverageDisplay);
 if(report){if([...el('npSource').options].some(o=>o.value===value.source))el('npSource').value=value.source;selectSource();if([...el('npRoute').options].some(o=>o.value===value.route))el('npRoute').value=value.route;renderDetail();}
 designPanel.hidden=value.designHidden;if(value.toolView)window.AFPTools?.restoreView(value.toolView);updateMap();}
function workspaceOwnerCurrent(owner){return workspaceRequest===owner&&owner.epoch===workspaceEpoch;}
async function workspaceWork(kind,fn){
 if(calculationsPending()||ndBusy){window.AFPWorkspace?.notice('現在の計算が終わってから操作できます。');return false;}
 const owner={id:++workspaceSequence,kind,epoch:workspaceEpoch};workspaceRequest=owner;setBusy(true);notifyEvaluation();
 try{return await fn(owner);}catch(error){if(workspaceOwnerCurrent(owner)){comparisonNotice='処理できません：'+error.message;comparisonFailure=true;window.AFPWorkspace?.notice(comparisonNotice,true);}return false;}
 finally{if(workspaceRequest===owner){workspaceRequest=null;setBusy(false);}notifyEvaluation();}
}
function fitPreview(response){
 const nodes=response?.report?.plan.nodes||[];if(!nodes.length)return;
 for(let level=18;level>=8;level--){const points=nodes.map(n=>project(n.lat,n.lon,level)),xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);const a=Math.min(...xs),b=Math.max(...xs),c=Math.min(...ys),d=Math.max(...ys);
  if((b-a<=map.clientWidth*.76&&d-c<=map.clientHeight*.72)||level===8){zoom=level;center=unproject((a+b)/2,(c+d)/2,level);break;}}
 updateMap();
}
async function previewCandidate(id){
 if(!ds?.time||!ds.time.artifact.rows.some(r=>r.id===id))return false;
 return workspaceWork('preview',async owner=>{
  const run=ds.base.run_id,stage=ds.time.stage_id;
  if(!previewReturn)previewReturn=viewSnapshot();
  const preview={id,kind:'candidate',loading:true,response:null};comparisonPreview=preview;comparisonNotice='';comparisonFailure=false;setBusy(true);updateMap();
  try{const response=await covPost('/api/network-plan/design',{run_id:run,action:'preview',stage_id:stage,candidate_id:id});
   if(!workspaceOwnerCurrent(owner)||comparisonPreview!==preview||ds?.time?.stage_id!==stage||ds.base.run_id!==run)return false;
   if(response.source_plan_sha256!==ds.time.artifact.plan_sha256||response.stage_id!==stage||response.candidate_id!==id)throw Error('比較結果の参照が一致しません。');
   window.AFPPlannerEvaluation.summarizeReport(response.report);preview.loading=false;preview.response=response;designPanel.hidden=true;fitPreview(response);
   el('pwPreviewBanner')?.scrollIntoView({block:'start'});el('pwPreviewTitle')?.focus({preventScroll:true});return true;
  }catch(error){if(comparisonPreview!==preview||!workspaceOwnerCurrent(owner))return false;preview.loading=false;preview.error=error.message;throw error;}
 });
}
function exitPreview({restore=true}={}){
 if(!comparisonPreview)return;comparisonPreview=null;const saved=previewReturn;previewReturn=null;comparisonNotice='';comparisonFailure=false;
 if(restore)restoreViewSnapshot(saved);else updateMap();setBusy(busy);window.AFPWorkspace?.render();notifyEvaluation();
}
function drawPreview(){
 map.classList.add('pw-preview-map','np-active');map.closest('section').classList.add('np-active-panel');svg.replaceChildren();
 el('npDetail').hidden=true;el('npSelectors').hidden=true;flowPanel.hidden=true;optimizationPanel.hidden=true;el('npFlowMode').disabled=true;
 el('npMapStatus').textContent='比較表示：作業中の配置は保持しています。';
 const value=comparisonPreview?.response;if(!value||!center)return;
 const frozen=value.report,nodes=new Map((value.field?.nodes||frozen.plan.nodes).map(n=>[n.id,n])),activeIds=new Set(frozen.plan.nodes.map(n=>n.id));
 const evaluated=new Map(frozen.plan.nodes.map(n=>[n.id,n]));svg.setAttribute('viewBox',`0 0 ${map.clientWidth} ${map.clientHeight}`);
 const add=(tag,attrs,text)=>{const e=document.createElementNS(ns,tag);for(const [key,item] of Object.entries(attrs))e.setAttribute(key,item);if(text!==undefined)e.textContent=text;svg.append(e);return e;};
 const routes=value.routes||(frozen.demands.map(d=>({route:d.alternatives[0]||d.diagnostic_path})).filter(r=>r.route));
 const seen=new Set();let index=0;
 for(const selected of routes)for(const hop of selected.route.links){const key=[hop.src,hop.dst,hop.profile_id].join(':');if(seen.has(key))continue;seen.add(key);const a=nodes.get(hop.src),b=nodes.get(hop.dst);if(!a||!b)continue;
  const [x1,y1]=screen(a.lat,a.lon),[x2,y2]=screen(b.lat,b.lon),length=Math.hypot(x2-x1,y2-y1);if(length<1)continue;
  const color=hop.state==='eligible'?radioColors[hop.technology]:hop.state==='unknown'?'#777':'#b45a45',pad=Math.min(20,length/4),dx=(x2-x1)/length,dy=(y2-y1)/length;
  const defs=add('defs',{}),marker=document.createElementNS(ns,'marker');for(const [key,item] of Object.entries({id:'pw-preview-arrow-'+index,markerWidth:7,markerHeight:7,refX:6,refY:3.5,orient:'auto'}))marker.setAttribute(key,item);
  const arrow=document.createElementNS(ns,'path');arrow.setAttribute('d','M0 0L7 3.5L0 7Z');arrow.setAttribute('fill',color);marker.append(arrow);defs.append(marker);
  add('line',{x1:x1+dx*pad,y1:y1+dy*pad,x2:x2-dx*pad,y2:y2-dy*pad,stroke:color,'stroke-width':3,'stroke-dasharray':hop.state==='eligible'?'none':'6 5','marker-end':`url(#pw-preview-arrow-${index++})`});
  if(length>100)add('text',{x:(x1+x2)/2,y:(y1+y2)/2-8,'text-anchor':'middle','font-size':11,fill:color,stroke:'white','stroke-width':3,'paint-order':'stroke'},radioNames[hop.technology]||hop.technology);
 }
 for(const n of nodes.values()){
  const [x,y]=screen(n.lat,n.lon),included=activeIds.has(n.id),meta=evaluated.get(n.id),label=comparisonPreview.kind==='candidate'&&comparisonMatches()?nodeLabel(n.id):`N${n.id}${n.label?' '+n.label:''}`;
  const color=meta?.role==='collector'?'#32465b':['relay','observation'].includes(meta?.role)?'#8067aa':'#438e6c';
  add('rect',{x:x-18,y:y-16,width:36,height:32,rx:meta?.role==='sensor'?16:6,fill:included?color:'#f1f2ef',stroke:included?'white':'#829087','stroke-width':2,'stroke-dasharray':included?'none':'4 3'});
  add('text',{x,y:y+4,'text-anchor':'middle','font-size':12,fill:included?'white':'#52655a','font-weight':700},'N'+n.id);
  add('text',{x,y:y+31,'text-anchor':'middle','font-size':11,fill:'#243b31',stroke:'white','stroke-width':3,'paint-order':'stroke'},label+(included?'':'（この案では未使用）'));
 }
}
function applyTemporalSettings(settings){
 if(!settings)return;const phase=el('npTemporalPhase');if(![...phase.options].some(o=>o.value===settings.phase_policy))phase.append(new Option('保存した明示位相',settings.phase_policy));
 for(const [id,key] of [['npTemporalDuration','duration_s'],['npTemporalPhase','phase_policy'],['npTemporalWindow','aggregation_window_s'],['npTemporalSpread','send_spread_s']])el(id).value=settings[key];
 temporalOffsets=copy(settings.phase_offsets_s||{});el('npTemporalSpread').disabled=settings.phase_policy!=='staggered_send';
}
function sameData(a,b){if(a===b)return true;if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;const keys=Object.keys(a);return keys.length===Object.keys(b).length&&keys.every(key=>Object.hasOwn(b,key)&&sameData(a[key],b[key]));}
function canonicalDesignSettings(value){
 const result=copy(value),seconds=value=>{const scaled=value*1000000,lower=Math.floor(scaled);return (scaled-lower===.5?lower+(lower%2):Math.round(scaled))/1000000;};
 // Match the server's microsecond precision and order-independent policy grid.
 result.duration_s=seconds(result.duration_s);
 for(const key of ['aggregation_windows_s','send_spreads_s'])result[key]=result[key].map(seconds).sort((a,b)=>a-b);
 return result;
}
function adoptedTimeMetrics(){
 if(!adoptedEvidence||!report||capacityDirty)return null;const value=adoptedEvidence;
 if(value.plan_sha256!==evaluation.snapshot().current?.response.plan_sha256||!sameData(flowChoices,value.assignment.selections)||!sameData(capacityModel,value.model)||!sameData(temporalSettings(),value.settings))return null;
 return value.candidate.metrics;
}
async function adoptCandidate(id){
 if(!ds?.time||!comparisonMatches()){window.AFPWorkspace?.notice('現在の条件と比較時の条件が異なります。現在案で比較し直してください。',true);return false;}
 const row=ds.time.artifact.rows.find(r=>r.id===id);if(row?.state!=='meets_model_conditions')return false;
 return workspaceWork('adopt',async owner=>{
  const run=ds.base.run_id,stage=ds.time.stage_id,key=designSignature();
  const response=await covPost('/api/network-plan/design',{run_id:run,action:'adopt',stage_id:stage,candidate_id:id});
  if(!workspaceOwnerCurrent(owner)||key!==designSignature()||ds?.time?.stage_id!==stage)return false;
  if(response.source_plan_sha256!==ds.time.artifact.plan_sha256||response.assignment.plan_sha256!==response.plan_sha256||response.candidate_id!==id)throw Error('採用する評価結果の参照が一致しません。');
  const state=window.AFPWorkspace.state,ids=response.report.plan.nodes.map(n=>n.id),input=evaluationInput();input.config.network.nodes=input.config.network.nodes.filter(n=>ids.includes(n.id));
  // Include selected optional sites from the working catalogue, then validate
  // before a single mutation. Saved labels remain frozen; current names survive.
  input.config.network.nodes=copy(cfg.network.nodes.filter(n=>ids.includes(n.id)));
  const validator=window.AFPPlannerEvaluation.create(),ticket=validator.begin(input);validator.accept(ticket,response);validator.finish(ticket);
  const oldPreview=comparisonPreview,oldReturn=previewReturn;
  try{state.capture('比較案の採用',()=>{
   state.transact('比較案の採用',draft=>{draft.installedIds=new Set(ids);});
   comparisonPreview=null;previewReturn=null;showResult(response,{preserveView:true});window.AFPTools?.close({focus:false,scroll:false});
   flowChoices=copy(response.assignment.selections);capacityModel=copy(response.model);capacityDirty=false;applyTemporalSettings(response.settings);
   adoptedEvidence=evaluation.snapshot().current.response;el('npFlowMode').checked=true;renderFlowChoices();
   ds.chosen=id;ds.detached=false;ds.stale=false;comparisonNotice='この案を作業中の配置へ採用しました。「元に戻す」で採用前の配置と評価へ戻れます。';comparisonFailure=false;
  },{forceHistory:true});}catch(error){comparisonPreview=oldPreview;previewReturn=oldReturn;updateMap();throw error;}
  queueFlow();window.AFPWorkspace.notice(comparisonNotice);notifyEvaluation();return true;
 });
}
function adoptPreview(){return comparisonPreview?.kind==='candidate'?adoptCandidate(comparisonPreview.id):Promise.resolve(false);}
function captureMemento(){
 const fields={};for(const id of ['step','originLat','originLon','npProfiles','npMargin','npCapacityModel'])fields[id]=el(id).value;
 return {evaluation:evaluation.snapshot().current,flow,capacity,temporal,temporalBaseline,optimization,flowChoices:flowChoices?copy(flowChoices):null,
  capacityModel:capacityModel?copy(capacityModel):null,capacityDirty,profileDirty,settings:temporalSettings(),fields,adoptedEvidence,pendingOperation:pendingOperation?copy(pendingOperation):null,unresolvedEvaluation:unresolvedEvaluation?copy(unresolvedEvaluation):null,missingDesignReference:missingDesignReference?copy(missingDesignReference):null,
  view:previewReturn?copy(previewReturn):viewSnapshot(),design:ds?{...ds,optional:[...ds.optional],layouts:[...ds.layouts],routes:[...ds.routes],settings:copy(ds.settings)}:null,history:[...ndHistory]};
}
function restoreMemento(value,context={}){
 if(!value)return;pendingOperation=value.pendingOperation?copy(value.pendingOperation):null;unresolvedEvaluation=value.unresolvedEvaluation?copy(value.unresolvedEvaluation):null;missingDesignReference=value.missingDesignReference?copy(value.missingDesignReference):null;
 for(const [id,text] of Object.entries(value.fields))el(id).value=text;profileDirty=value.profileDirty;
 // The Field is already restored by AFPPlannerState. Invalidate pending work
 // before publishing any of the matching immutable result references.
 const input=evaluationInput();const restored=evaluation.restore(value.evaluation,input);
 if(!restored)throw Error('元の配置と評価の条件が一致しないため、復元を中止しました。');
 if(value.evaluation){
  showResult(value.evaluation.response,{inputKey:value.evaluation.inputKey,preserveView:true,registered:true});
  flowChoices=value.flowChoices?copy(value.flowChoices):null;capacityModel=value.capacityModel?copy(value.capacityModel):null;capacityDirty=value.capacityDirty;flow=value.flow;
  if(flowChoices)renderFlowChoices();renderFlow();renderCapacity(value.capacity);
  capacityModel=value.capacityModel?copy(value.capacityModel):null;capacityDirty=value.capacityDirty;el('npCapacityModel').value=value.fields.npCapacityModel;
  temporalBaseline=value.temporalBaseline;applyTemporalSettings(value.settings);if(value.temporal)renderTemporal(value.temporal);else resetTemporal();
  optimization=value.optimization;if(optimization)renderOptimization(optimization);adoptedEvidence=value.adoptedEvidence;
 }else clearResult();
 capacityModel=value.capacityModel?copy(value.capacityModel):null;capacityDirty=value.capacityDirty;el('npCapacityModel').value=value.fields.npCapacityModel;applyTemporalSettings(value.settings);
 ds=value.design?{...value.design,optional:[...value.design.optional],layouts:[...value.design.layouts],routes:[...value.design.routes],settings:copy(value.design.settings)}:null;ndHistory=[...value.history];
 if(context.label==='比較案の採用'){comparisonPreview=null;previewReturn=null;restoreViewSnapshot(value.view);}else updateMap();
 renderDesign();notifyEvaluation();
}
function designSessionState(){
 if(!ds)return null;const last=ndLast();
 return {reference:last&&ds.base?{run_id:ds.base.run_id,stage_id:last.stage_id,plan_sha256:last.artifact.plan_sha256}:missingDesignReference,
  draft:Object.fromEntries(['sig','step','confirmed','optional','maxSites','layouts','routes','routeBudget','modelText','settings','chosen','detached','stale'].map(key=>[key,copy(ds[key])])),checkpoints:copy(ndHistory)};
}
function sessionState(){
 if(profileDirty)throw Error('編集した無線プロファイルを適用してから作業を保存してください。');
 const current=evaluation.snapshot().current,key=currentSignature();
 const reference=current?.inputKey===key&&current.response.plan_sha256?{run_id:current.response.run_id,plan_sha256:current.response.plan_sha256,input_key:key}:unresolvedEvaluation?.input_key===key?unresolvedEvaluation:null;
 return {evaluation:reference,operation:{selections:reference?(flowChoices?copy(flowChoices):pendingOperation?.selections??null):null,capacity_model:capacityModel?copy(capacityModel):null,
  capacity_draft:capacityDirty?el('npCapacityModel').value:null,temporal_settings:temporalSettings()},design:designSessionState()};
}
function applyOperation(operation,{useSelections=false}={}){
 if(!operation)return;
 if(useSelections&&operation.selections&&(!report||Object.keys(operation.selections).length!==report.demands.length||report.demands.some(d=>{const index=operation.selections[String(d.source_id)];return index!==null&&(!Number.isInteger(index)||index<0||index>=d.alternatives.length);})))throw Error('保存した経路割当が評価結果に見つかりません。通信量・容量から経路を選び直してください。');
 capacityModel=operation.capacity_model?copy(operation.capacity_model):null;capacityDirty=operation.capacity_draft!==null;
 el('npCapacityModel').value=capacityDirty?operation.capacity_draft:capacityModel?JSON.stringify(capacityModel,null,2):'';
 applyTemporalSettings(operation.temporal_settings);
 if(useSelections&&operation.selections){flowChoices=copy(operation.selections);renderFlowChoices();el('npFlowMode').checked=true;}
}
function applyPendingOperation(){
 if(!pendingOperation)return;
 const record=evaluation.snapshot().current;
 if(!record||record.inputKey!==pendingOperation.inputKey){pendingOperation=null;unresolvedEvaluation=null;return;}
 const useSelections=!!unresolvedEvaluation&&record.response.plan_sha256===unresolvedEvaluation.plan_sha256;
 const operation=pendingOperation;pendingOperation=null;unresolvedEvaluation=null;
 try{applyOperation(operation,{useSelections});}catch(error){window.AFPWorkspace?.notice(error.message,true);}
}
function draftFromSession(saved){
 const d=copy(saved.draft);return {...d,base:null,field:null,conn:null,cap:null,time:null,note:'',observedSig:null};
}
function checkedDesignResponse(response,reference){
 if(response.run_id!==reference.run_id||response.plan_sha256!==reference.plan_sha256||!Array.isArray(response.stages)||response.stages.at(-1)?.stage_id!==reference.stage_id||response.stages.some(s=>s.artifact.plan_sha256!==reference.plan_sha256))throw Error('保存した比較結果の参照が一致しません。');
 window.AFPPlannerEvaluation.summarizeReport(response.report);return response;
}
function connectDesign(response,saved){
 const current=draftFromSession(saved),stages=response.stages;
 current.base={run_id:response.run_id,report:response.report,plan_sha256:response.plan_sha256,directory:response.directory||''};current.field=copy(response.field);
 [current.conn,current.cap,current.time]=[stages[0],stages[1]||null,stages[2]||null];
 current.sig=window.AFPPlannerEvaluation.inputKey({config:response.field,profiles:response.report.plan.profiles})+JSON.stringify([...current.conn.artifact.inputs.optional].sort((a,b)=>a-b));
 // Reconnect only the stages which still represent the user's saved choices.
 if(!sameData([...current.optional].sort((a,b)=>a-b),[...current.conn.artifact.inputs.optional].sort((a,b)=>a-b))||current.maxSites!==current.conn.artifact.inputs.max_sites){current.conn=null;current.cap=null;current.time=null;}
 if(current.cap&&(!sameData([...current.layouts].sort(),[...current.cap.artifact.inputs.selected].sort())||current.routeBudget!==current.cap.artifact.inputs.route_budget)){current.cap=null;current.time=null;}
 if(current.cap&&current.modelText.trim()){try{if(!sameData(JSON.parse(current.modelText),current.cap.artifact.inputs.model)){current.cap=null;current.time=null;}}catch(_){current.cap=null;current.time=null;}}
 if(current.time){if(!sameData([...current.routes].sort(),[...current.time.artifact.inputs.selected].sort())||!sameData(canonicalDesignSettings(current.settings),current.time.artifact.inputs.settings))current.time=null;else current.settings=copy(current.time.artifact.inputs.settings);}
 current.stale=current.sig!==designSignature();current.detached=false;
 current.step=current.stale?1:Math.min(current.step,current.time?6:current.cap?5:current.conn?4:current.confirmed?2:1);
 if(!current.time?.artifact.rows.some(row=>row.id===current.chosen))current.chosen='';
 ds=current;ndHistory=copy(saved.checkpoints);for(const stage of stages)ndCheckpoint(stage);missingDesignReference=null;
}
function connectAdoptedEvidence(){
 const row=ds?.time?.artifact.rows.find(r=>r.id===ds.chosen),current=evaluation.snapshot().current;
 if(!row||!current||row.assignment.plan_sha256!==current.response.plan_sha256)return;
 adoptedEvidence={plan_sha256:current.response.plan_sha256,candidate:row,assignment:row.assignment,model:ds.cap.artifact.inputs.model,settings:row.temporal_settings};
}
async function loadSession(saved){
 // decode() has already validated the complete envelope. readConfig validates
 // geography/providers before replacing anything in the live editor.
 if(comparisonPreview)exitPreview();readConfig(saved.field);window.AFPWorkspace.state.selectNode(saved.selected_id);refresh();
 ds=saved.design?draftFromSession(saved.design):null;ndHistory=saved.design?copy(saved.design.checkpoints):[];
 if(ds){ds.step=1;ds.confirmed=false;ds.stale=true;ds.note='保存した比較結果を確認中です。';}
 unresolvedEvaluation=saved.evaluation?copy(saved.evaluation):null;missingDesignReference=saved.design?.reference?copy(saved.design.reference):null;
 pendingOperation={...copy(saved.operation),inputKey:currentSignature()};applyOperation(saved.operation);const notes=[];
 const epoch=workspaceEpoch,generation=evaluation.snapshot().generation,comparisonKey=designSignature();
 if(calculationsPending()||ndBusy){window.AFPWorkspace.notice('配置と条件を開きました。開始済みの計算が終わってから、保存結果を照合します。');await new Promise(resolve=>idleWaiters.push(resolve));}
 if(epoch!==workspaceEpoch||generation!==evaluation.snapshot().generation||comparisonKey!==designSignature())return false;
 const loaded=await workspaceWork('restore',async owner=>{
  if(saved.evaluation){
   if(saved.evaluation.input_key!==currentSignature())notes.push('現在の配置と保存した評価条件が違うため、接続は再確認が必要です。');
   else try{
    const response=await covPost('/api/network-plan/restore',{run_id:saved.evaluation.run_id,plan_sha256:saved.evaluation.plan_sha256});
    if(!workspaceOwnerCurrent(owner))return false;
    if(response.plan_sha256!==saved.evaluation.plan_sha256)throw Error('評価の署名が一致しません。');
    showResult(response,{preserveView:true});
   }catch(error){if(!workspaceOwnerCurrent(owner))return false;notes.push('接続の結果ファイルを復元できませんでした。配置を確認すると再評価できます。');}
  }
  if(saved.design?.reference)try{
   const reference=saved.design.reference,response=await covPost('/api/network-plan/design',{run_id:reference.run_id,action:'resume',stage_id:reference.stage_id});
   if(!workspaceOwnerCurrent(owner))return false;connectDesign(checkedDesignResponse(response,reference),saved.design);
  }catch(error){if(!workspaceOwnerCurrent(owner))return false;notes.push('比較の結果ファイルを復元できませんでした。候補・条件・選択の記録を残して、要求から再評価できます。');}
  if(!workspaceOwnerCurrent(owner))return false;
  const current=evaluation.snapshot().current;applyOperation(saved.operation,{useSelections:!!current});
  if(current){pendingOperation=null;unresolvedEvaluation=null;connectAdoptedEvidence();}
  if(ds&&!ds.base){ds.sig=designSignature();ds.step=1;ds.stale=false;ds.confirmed=false;ds.note=notes.join(' ');}
  comparisonNotice=notes.join(' ');comparisonFailure=false;renderDesign();
  window.AFPWorkspace.notice('作業中の配置と条件を開きました。'+(notes.length?notes.join(' '):current?'保存した接続結果も照合できました。':'接続は「配置を確認」から評価できます。'));
  return true;
 });
 if(loaded&&report&&flowChoices)queueFlow();notifyEvaluation();return loaded;
}
async function resumeComparison(){
 if(!ds?.base||!ndLast())return false;const reference={run_id:ds.base.run_id,stage_id:ndLast().stage_id,plan_sha256:ndLast().artifact.plan_sha256};
 return loadDesignDocument({schema:'afp-network-design-workflow-v1',...reference,checkpoints:ndHistory,draft_time_settings:ds.settings});
}
async function loadDesignDocument(document){
 if(document?.schema!=='afp-network-design-workflow-v1'||typeof document.run_id!=='string'||typeof document.stage_id!=='string'||typeof document.plan_sha256!=='string')throw Error('段階設計JSONの参照を確認してください。');
 if(comparisonPreview)exitPreview();
 return workspaceWork('design-restore',async owner=>{
  const response=checkedDesignResponse(await covPost('/api/network-plan/design',{run_id:document.run_id,action:'resume',stage_id:document.stage_id}),document);
  if(!workspaceOwnerCurrent(owner))return false;
  const [conn,cap,time]=response.stages;const optional=conn.artifact.inputs.optional;
  const field=window.AFPEnvironment.unwrapField(response.field);field.planner={...field.planner,equipment:{schema:'afp-planner-equipment-v1',inactive_nodes:copy(field.planner?.equipment?.inactive_nodes||[]),optional_ids:copy(optional)}};
  const draft={sig:window.AFPPlannerEvaluation.inputKey({config:field,profiles:response.report.plan.profiles})+JSON.stringify([...optional].sort((a,b)=>a-b)),step:time?6:cap?4:3,confirmed:true,optional:copy(optional),maxSites:conn.artifact.inputs.max_sites,
   layouts:cap?copy(cap.artifact.inputs.selected):conn.artifact.rows.filter(r=>r.state==='connected').map(r=>r.id).slice(0,16),
   routes:time?copy(time.artifact.inputs.selected):cap?ndLowLoad(cap.artifact):[],routeBudget:cap?.artifact.inputs.route_budget??12,
   modelText:cap?JSON.stringify(cap.artifact.inputs.model,null,2):'',settings:time?copy(time.artifact.inputs.settings):document.draft_time_settings||ndSettings(),chosen:'',detached:false,stale:false};
  const parsed=window.AFPPlannerSession.encode({field,installed_ids:field.network.nodes.map(n=>n.id),optional_candidate_ids:optional,selected_id:field.nodes.some(n=>n.id===selected)?selected:field.nodes[0]?.id??null,evaluation:null,
   operation:{selections:null,capacity_model:null,capacity_draft:null,temporal_settings:null},design:{reference:{run_id:document.run_id,stage_id:document.stage_id,plan_sha256:document.plan_sha256},
    draft:Object.fromEntries(['sig','step','confirmed','optional','maxSites','layouts','routes','routeBudget','modelText','settings','chosen','detached','stale'].map(key=>[key,draft[key]])),checkpoints:Array.isArray(document.checkpoints)?document.checkpoints.slice(0,200):[]}});
  readConfig(parsed.field);owner.epoch=workspaceEpoch;window.AFPWorkspace.state.selectNode(parsed.selected_id);refresh();
  connectDesign(response,parsed.design);comparisonNotice='保存時の配置・条件で段階設計を開きました。';comparisonFailure=false;renderDesign();window.AFPComparison?.open({focus:true});window.AFPWorkspace.notice(comparisonNotice);return true;
 });
}
function openSavedReport(raw){
 const reportCopy=copy(raw);window.AFPPlannerEvaluation.summarizeReport(reportCopy);
 if(reportCopy.plan.nodes.some(n=>!validNum(n.lat,-80,80)||!validNum(n.lon,-179,179)||!validNum(n.antenna_m,.1,100)))throw Error('保存した結果の位置を確認してください。');
 if(calculationsPending())throw Error('現在の計算が終わってから結果を開いてください。');
 if(!previewReturn)previewReturn=viewSnapshot();comparisonPreview={id:'保存した結果',kind:'report',loading:false,response:{report:reportCopy}};
 comparisonNotice='結果JSONを読み取り専用で開きました。作業中の配置は保持しています。';comparisonFailure=false;setBusy(false);fitPreview(comparisonPreview.response);
 el('pwPreviewBanner')?.scrollIntoView({block:'start'});notifyEvaluation();return true;
}
window.AFPNetwork={roles,profiles,rowFor,renderNodeControls,renderRows,setRole,configForNetwork,activate,
 sessionState,loadSession,loadDesignDocument,openSavedReport,resumeComparison,
 comparisonState,openComparison,previewCandidate,exitPreview,adoptPreview,captureMemento,restoreMemento,isPreviewing:()=>!!comparisonPreview,
 checkPlacement,evaluationState,selectEvaluationSource,openConnection,openFlow,openTemporal,openDesign,openOptimize,openEquipment,prepareSettingsView:setNetworkSection,
 allowsEditing:()=>!!networkRequest,
  syncProfileEditor(){if(!profileDirty)setProfileText();},
  open:openSettings
};
el('npGo').onclick=openSettings;el('npShowSettings').onclick=openSettings;el('npShowEquipment').onclick=()=>openEquipment();designGo.onclick=openDesign;
(async()=>{try{const r=await fetch('/api/radio-profiles');if(!r.ok)throw Error('初期プロファイル取得失敗');defaults=validateProfileList(await r.json());if(!profileDirty)setProfileText();el('npControls').disabled=busy||!cfg;renderRows();info('端末を配置し、役割・対応無線・データ需要を指定してください。');}catch(e){info(e.message,'error');}})();
})();
