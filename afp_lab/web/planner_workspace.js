/* Map/equipment editing: one cfg, one selection, explicit network projections. */
(() => {
'use strict';
const api=window.AFPNetwork, el=id=>document.getElementById(id);
const root=document.createElement('section');
root.id='plannerWorkspace';
root.setAttribute('aria-label','機器の配置を設計');
root.innerHTML=`<div class="pw-header"><h2>何を、どこに設置しますか？</h2><p>機器を置いて設定し、配置を確認。問題のある機器を直して、同じ地図で試せます。</p></div>
<div class="pw-toolbar" aria-label="配置の操作">
<button type="button" id="pwNewField">新規フィールド</button>
<button type="button" id="pwAddSite">＋ 測定・設置地点</button>
<button type="button" id="pwAddSensor" class="primary">＋ 観測端末</button>
<button type="button" id="pwAddRelay">＋ 中継候補</button>
<button type="button" id="pwAddCollector">＋ 収集拠点</button>
<button type="button" id="pwCheck" class="primary pw-check">配置を確認</button>
<button type="button" id="pwCancelPlace" hidden>配置をキャンセル</button>
<button type="button" id="pwUndo" disabled>元に戻す</button>
<button type="button" id="pwOpenObservation">実測を重ねる</button>
<button type="button" id="pwDetailsOpen" aria-controls="pwToolPanel" aria-expanded="false">設定・ツール</button>
</div>
<p id="pwStatus" class="pw-note" role="status" aria-live="polite">地図の機器を選ぶか、上のボタンで追加してください。</p><div id="pwOriginWarning" class="pw-note" hidden><span id="pwOriginWarningText"></span> <button type="button" id="pwRecenterOrigin">地図中心を原点に変更</button></div>
<div class="pw-main"><div class="pw-map-region"></div><aside class="pw-inspector" aria-label="選択した機器の設定">
<label class="pw-field">編集する機器<select id="pwNodePicker" aria-label="編集する機器"></select></label>
<p id="pwEmpty" class="pw-note">機器を追加するか、地図で選んでください。</p>
</aside></div>
<div id="pwAdvanced" hidden></div>`;
const layout=document.querySelector('main > .layout');
const mapPanel=map.closest('section'), placementPanel=el('edit').closest('section');
layout.before(root);
root.querySelector('.pw-map-region').append(mapPanel);
const evaluationPanel=document.createElement('section');evaluationPanel.id='pwEvaluation';evaluationPanel.className='pw-evaluation';
evaluationPanel.setAttribute('aria-label','現在案の確認結果');
evaluationPanel.innerHTML=`<div class="pw-evaluation-head"><h3>現在の配置</h3><p id="pwEvaluationStatus" role="status" aria-live="polite"></p></div>
<div id="pwEvaluationMetrics" class="pw-evaluation-metrics"></div>
<p id="pwEvaluationNote" class="pw-evaluation-note"></p>
<ul id="pwProblems" class="pw-problems" aria-label="確認する機器・条件"></ul>
<p id="pwSecondaryStatus" class="pw-secondary-status"></p>
<div class="pw-evaluation-actions"><button type="button" id="pwOpenConnection" disabled>経路・接続を調べる</button><button type="button" id="pwOpenFlow" disabled>通信量・容量を確認</button><button type="button" id="pwOpenTemporal" disabled>時間の評価へ</button><button type="button" id="pwEvaluationDetails">接続評価の条件</button></div>
<details id="pwPreviousResult" hidden><summary>前の結果（確認時の配置）</summary><p class="pw-evaluation-note">保存時の配置と条件です。現在の地図には重ねていません。</p><div id="pwPreviousSummary"></div><div class="pw-table-wrap"><table><thead><tr><th>機器</th><th>用途</th><th>位置（緯度 / 経度）</th><th>高さ</th><th>プロファイル</th></tr></thead><tbody id="pwPreviousNodes"></tbody></table></div><button type="button" id="pwSavePrevious">前の結果JSONを保存</button></details>`;
root.querySelector('.pw-map-region').append(evaluationPanel);
root.querySelector('#pwAdvanced').append(layout);
document.body.classList.add('planner-workspace');

// Reuse the real map/editor DOM, so existing coordinate, zoom and overlay handlers survive.
const editor=el('editor'), fieldset=el('edit'), inspector=root.querySelector('.pw-inspector');
const issueDetail=document.createElement('section');issueDetail.id='pwIssueDetail';issueDetail.className='pw-issue';issueDetail.hidden=true;
inspector.querySelector('#pwEmpty').before(issueDetail);
const title=el('selectedTitle'), nameLabel=el('label').closest('label'), heightLabel=el('antenna').closest('label');
nameLabel.firstChild.textContent='名前';heightLabel.firstChild.textContent='設置高さ (m)';
const coordinates=[el('lat').closest('label'),el('lon').closest('label')];
const legacyFields=[el('channel').closest('label'),el('relay').closest('label')];
const actions=document.createElement('div');actions.className='pw-actions';
el('move').textContent='地図上で移動';actions.append(el('move'),el('remove'));
const returnMap=document.createElement('button');returnMap.type='button';returnMap.id='pwReturnMap';returnMap.textContent='この機器を地図で見る';actions.append(returnMap);
const coverageAction=document.createElement('button');coverageAction.type='button';coverageAction.id='pwViewCoverage';coverageAction.textContent='この機器から届く範囲を見る';actions.append(coverageAction);
const editHint=document.createElement('p');editHint.className='pw-note';editHint.textContent='設定の変更はその場で地図に反映します。接続の評価は「配置を確認」で更新します。';
const basics=document.createElement('div');basics.className='pw-basic pw-two-col';basics.append(nameLabel,heightLabel);
const chips=document.createElement('div');chips.id='pwChips';chips.className='pw-chips';
const network=document.createElement('div');network.id='pwNetworkControls';
const inclusion=document.createElement('div');inclusion.className='pw-layout';
inclusion.innerHTML=`<div class="pw-checks"><label><input type="checkbox" id="pwInstalled"> この配置案で使う</label><label><input type="checkbox" id="pwCandidate"> 設置する・しないを比較する</label></div><p id="pwLayoutHelp" class="small"></p>`;
const optionalNetwork=document.createElement('details');optionalNetwork.id='pwOptionalNetwork';optionalNetwork.className='pw-position';
optionalNetwork.innerHTML='<summary>通信網の設計にも使う</summary><p class="small">観測端末・中継局・収集拠点として使う場合に、用途と通信条件を指定します。</p>';
let networkInspectorNode=null;
const position=document.createElement('details');position.className='pw-position';
position.innerHTML='<summary>座標・従来の通信実験の設定</summary><div class="pw-two-col"></div>';
position.querySelector('div').append(...coordinates);
const legacy=document.createElement('details');legacy.className='pw-legacy';
legacy.innerHTML='<summary>従来のLoRa通信実験のみ</summary><p class="small">通信網での用途・対応プロファイルとは独立した設定です。</p>';
legacy.append(...legacyFields);
const observationPower=el('obsNodePower')?.closest('.obs-tx-field');if(observationPower)legacy.append(observationPower);
el('apply').textContent='入力値を反映';position.append(legacy,el('apply'));
const deleteNote=document.createElement('p');deleteNote.id='pwDeleteNote';deleteNote.className='small';
const allNodes=document.createElement('details');allNodes.id='pwAllNodes';
allNodes.innerHTML='<summary>登録した機器の一覧</summary>';allNodes.append(el('count'),el('nodes'));
const legacyPlacement=document.createElement('details');legacyPlacement.className='pw-legacy';
legacyPlacement.innerHTML='<summary>用途を決めずに配置する・自宅マーク</summary><p class="small">後から機器を選んで用途を設定できます。自宅マークは収集拠点の指定とは別です。</p>';
el('add').textContent='＋ 測定・設置地点';legacyPlacement.append(el('home'),el('add'));
el('fieldSettings').append(legacyPlacement);
editor.replaceChildren(title,chips,editHint,basics,network,inclusion,actions,deleteNote,optionalNetwork,position);
fieldset.replaceChildren(editor,allNodes);inspector.append(fieldset);placementPanel.remove();
const toolbar=root.querySelector('.pw-toolbar');toolbar.append(el('save'),el('load'));
el('save').textContent='作業を保存';el('load').textContent='作業を開く';
let renderedMode=el('mode').value;
let displayedIssues=[],chosenIssue=null,issueSelection=null,previousRecord=null,documentGeneration=0;

// Hide technical view switches until requested; calculation/result handlers keep their IDs.
const layers=document.createElement('details');layers.id='pwMapLayers';layers.className='body';
layers.innerHTML='<summary>地図の表示</summary>';
mapPanel.querySelector('.mapwrap').before(layers);
for(const item of [el('npToolbar'),el('mrGo')?.parentElement,el('obsMapTools'),mapPanel.querySelector('.obs-map-legend'),el('obsInspector')])if(item)layers.append(item);
const oldLegend=mapPanel.querySelector('.legend');if(oldLegend)layers.append(oldLegend);

const state=window.AFPPlannerState.create({
  getConfig:()=>cfg,setConfig:value=>{cfg=value;},
  getSelectedId:()=>selected,setSelectedId:id=>{selected=id;},
  getHostState:()=>({base,homeId,coverageSourceId,mode:el('mode').value}),
  setHostState:value=>{base=value.base;homeId=value.homeId;coverageSourceId=value.coverageSourceId;if(value.mode)el('mode').value=value.mode;},
  getMemento:()=>api.captureMemento(),
  restoreMemento:(value,context)=>api.restoreMemento(value,context),
  onChange:change=>{
    if(change.type==='reset')return;
    if(change.type==='undo'||change.label==='add'){el('originLat').value=cfg.geography.origin_lat;el('originLon').value=cfg.geography.origin_lon;}if(change.type==='undo')api.syncProfileEditor();
    cancelPlace();invalidate();refresh();
    const label={add:'機器の追加',edit:'機器の設定変更',remove:'機器の削除',installed:'現在案での使用設定',candidate:'比較候補の設定',network:'通信網の設定'}[change.label]||change.label;
    const current=api.evaluationState().status==='current';
    const hasNetwork=!!cfg.network?.nodes?.length;
    const siteNotice='到達範囲の予測は再計算できます。実測の記録は測定時の条件を保持します。';
    notice(change.type==='undo'?`「${label}」を元に戻しました。${!hasNetwork?siteNotice:current?'対応する評価も復元しました。':'配置を確認して評価を更新できます。'}`:`${label}を地図に反映しました。${!hasNetwork?siteNotice:current?'現在の評価を維持しています。':'「配置を確認」で接続の評価を更新してください。'}`);
  }
});

function notice(message,error=false){el('pwStatus').textContent=message;el('pwStatus').classList.toggle('error',error);}
function attempt(action){try{return action();}catch(error){notice(error.message==='Select at most 8 optional candidates'?'採否を比較する候補は最大8台です。候補を絞ってから追加してください。':error.message,true);render();return false;}}
function required(node){return !!node&&(node.role==='collector'||node.role==='sensor'||node.role==='mobile'||!!node.demand);}
function addChip(label,status){const chip=document.createElement('span');chip.className='pw-chip';chip.dataset.state=status;chip.textContent=label;chips.append(chip);}
function rememberFocus(){
  const input=document.activeElement,scope=input?.closest?.('#pwNetworkControls,#npRows');
  return scope&&input.dataset.npEditKey?{scope:scope.id,node:input.dataset.npEditNode,key:input.dataset.npEditKey}:null;
}
function restoreFocus(focus){
  if(!focus)return;
  const input=[...(el(focus.scope)?.querySelectorAll('[data-np-edit-node]')||[])].find(i=>i.dataset.npEditNode===focus.node&&i.dataset.npEditKey===focus.key);
  if(input?.closest('#pwOptionalNetwork'))optionalNetwork.open=true;
  input?.focus({preventScroll:true});
}
const issueNames={unknown:'環境情報不足',below_margin:'必要な余裕が不足',no_compatible_route:'対応方式のある経路なし',input:'設定を確認'};
const issueAdvice={
 unknown:'地形データが不足しているため、接続できるか判断できません。評価条件のDEM設定とキャッシュを確認し、再確認してください。',
 below_margin:'設定した最低マージンを満たす経路がありません。位置・設置高さ・対応方式を見直すか、中継局を置いて試せます。',
 no_compatible_route:'対応するプロファイルと転送可能な機器の組み合わせで、収集拠点までの経路がありません。端末と収集拠点の対応方式を確認してください。'
};
function equipmentName(id){const n=cfg?.nodes.find(n=>n.id===id);return `N${id}${n?.label?' '+n.label:''}`;}
function renderEvaluation(){
 if(!cfg||!api.evaluationState)return;
 evaluationPanel.hidden=api.isPreviewing();
 const view=api.evaluationState(),current=view.current;
 const hasInput=view.inputIssues.length>0;
 const status=hasInput&&view.status!=='running'?'input':view.status;
 const sitesOnly=cfg.nodes.length>0&&!(cfg.network?.nodes||[]).length;
 evaluationPanel.dataset.status=sitesOnly?'unevaluated':status;
 el('pwCheck').disabled=!view.ready||view.calculationPending||api.isPreviewing();
 el('pwCheck').setAttribute('aria-busy',String(view.serverPending));
 el('pwCheck').textContent=view.serverPending?'確認中…':'配置を確認';
 const summary=current?.summary;
 const titles={unevaluated:'現在の配置は未確認です。',running:'開始時の配置で、収集拠点までの接続を確認中です。',current:summary?`データ発生源 ${summary.total} 台中 ${summary.knownFeasible} 台に、条件を満たす経路があります。`:'配置を確認しました。',stale:'配置・条件を変更しました。再確認が必要です。',error:'配置の確認を完了できませんでした。',input:'確認するための設定が不足しています。'};
 el('pwEvaluationStatus').textContent=sitesOnly?'単局の到達範囲・実測を確認できます。':(titles[status]||titles.unevaluated)+(view.serverPending&&view.status!=='running'?' 変更前の計算が終わると、現在案を再確認できます。':'');
 const metrics=el('pwEvaluationMetrics');metrics.replaceChildren();
 if(status==='current'&&summary){
  for(const [label,key] of [['接続見込み','predicted_feasible'],['環境情報不足','unknown'],['余裕不足','below_margin'],['互換経路なし','no_compatible_route']]){
   const box=document.createElement('div'),value=document.createElement('strong'),caption=document.createElement('span');
   box.dataset.state=key;value.textContent=String(summary.counts[key]);caption.textContent=label;box.append(value,caption);metrics.append(box);
  }
 }
 const snap=state.snapshot(),active=snap.installedIds.size,inactive=(cfg.network?.nodes||[]).length-active,unconfigured=cfg.nodes.length-(cfg.network?.nodes||[]).length;
 let note=`現在案 ${active} 台${inactive?` / 今回未使用 ${inactive} 台`:''}${unconfigured?` / 測定・設置地点 ${unconfigured} 地点`:''}。`;
 if(status==='current')note+=` 最低マージン ${current.response.report.plan.margin_db} dB。${window.AFPEnvironment.sourceLabel(current.response.report.source_kind)+' / '+window.AFPEnvironment.summary(current.response.report.plan)}です。${view.downstream.adoptedTime?'選んだ案の設備・経路・条件を反映しています。':view.downstream.flow?'通信量・容量は現在の経路割当で集計しています。':'接続可能な候補経路の確認結果です。'}`;
 else if(status==='running')note+=' 計算中も編集できます。位置や条件を変えた場合、この計算結果は現在案へ反映しません。';
 else if(status==='error')note+=' '+(view.error?.message||'通信状態と評価条件を確認して、もう一度お試しください。');
 else if(status==='input')note+=' 下の項目から設定できます。未使用候補や単局の測定・設置地点は通信網の評価に含めません。';
 else note+=' 「配置を確認」で、データ発生源から収集拠点までの経路を調べます。';
 el('pwEvaluationNote').textContent=sitesOnly?`${cfg.nodes.length} 地点。地点を選んで「この機器から届く範囲を見る」か「実測を重ねる」を開いてください。通信網の用途・通信量は設定しなくても使えます。`:note;
 displayedIssues=sitesOnly?[]:hasInput?view.inputIssues.map((issue,index)=>({...issue,state:'input',key:`input:${issue.code}:${issue.nodeId}:${index}`})):
  status==='current'?(summary?.issues||[]).map(issue=>({nodeId:issue.source_id,state:issue.state,message:issueAdvice[issue.state],key:`result:${issue.source_id}`,diagnosticPath:issue.diagnostic_path})):[];
 if(issueSelection!==selected){chosenIssue=null;issueSelection=selected;}
 const problems=el('pwProblems');problems.replaceChildren();
 for(const issue of displayedIssues){
  const item=document.createElement('li'),button=document.createElement('button'),label=document.createElement('span'),reason=document.createElement('span');
  item.dataset.state=issue.state;button.type='button';button.dataset.issueKey=issue.key;
  label.className='pw-problem-label';label.textContent=issue.nodeId==null?'配置全体の設定':equipmentName(issue.nodeId);
  reason.className='pw-problem-reason';reason.textContent=issue.state==='input'?issue.message:issueNames[issue.state];
  button.setAttribute('aria-current',String(issue.key===chosenIssue||(chosenIssue===null&&issue.nodeId!=null&&issue.nodeId===selected)));
  button.append(label,reason);button.onclick=()=>selectIssue(issue);item.append(button);problems.append(item);
 }
 problems.hidden=!displayedIssues.length;
 const usable=status==='current';
 renderSecondary(view,usable);
 el('pwSecondaryStatus').hidden=sitesOnly;
 el('pwOpenConnection').disabled=!usable||view.calculationPending||api.isPreviewing();
 el('pwOpenFlow').disabled=!usable||view.calculationPending||api.isPreviewing();
 el('pwOpenTemporal').disabled=!usable||!view.downstream.capacity||view.calculationPending||view.downstream.capacityDirty||api.isPreviewing();
 renderIssueDetail();renderPrevious(view,status);decorateMap();window.AFPTools?.sync();
}
function renderSecondary(view,current){
 const d=view.downstream;
 let flow='通信量・容量：未評価',time='時間：未評価';
 if(current){
  if(d.capacityDirty)flow='通信量・容量：モデル編集中（未適用・表示値は前の条件）';
  else if(d.flowRunning)flow='通信量・容量：計算中';
  else if(d.flow){
   flow=`通信量：経路割当 ${d.flow.assigned_sources}/${d.flow.source_count} 発生源、未割当 ${d.flow.unassigned_payload_bps.toFixed(3)} bps`;
   if(d.capacity){const c=d.capacity,states={within_planning_limit:'計画目安内',above_planning_limit:'計画目安超過',over_budget:'100%超過',incomplete:'部分評価',no_assigned_links:'割当リンクなし'};flow+=` / 容量：${states[c.state]||'結果を確認'}${c.unknown_links?`（不明 ${c.unknown_links} リンク）`:''}`;}
   else flow+=' / 容量：未評価・結果を確認';
  }else if(/失敗/.test(d.flowMessage))flow='通信量・容量：計算を完了できませんでした。詳細を確認してください。';
  if(d.temporalRunning)time='時間：計算中';
  else if(d.temporal){const t=d.temporal;time=`時間：収集 ${t.delivered_samples}/${t.generated_samples}、終了時未完了 ${t.pending_samples}、未割当 ${t.unassigned_samples}`;}
  else if(d.adoptedTime){const t=d.adoptedTime;time=`時間：採用案の評価値（収集 ${t.delivered_samples}/${t.generated_samples}、最大遅延 ${t.max_delay_s==null?'不明':t.max_delay_s.toFixed(3)+'秒'}）。時系列の表示は時間評価から実行できます`;}
  else if(/失敗/.test(d.temporalMessage))time='時間：計算を完了できませんでした。';
 }
 el('pwSecondaryStatus').textContent=flow+' ／ '+time+(current?(d.adoptedTime?'。選んだ案の経路・条件を反映済みです。':d.flow?'。現在の経路割当と未割当の需要を集計しています。':'。通信量を初めて確認すると、各発生源の候補1を初期の仮割当として使います。'):'。接続確認だけでは通信量や時間の評価は行いません。');
}
function selectIssue(issue){
 if(editingBlocked())return;
 if(issue.nodeId!=null){
  choose(issue.nodeId);if(selected!==issue.nodeId)return;
  const node=cfg.nodes.find(n=>n.id===issue.nodeId);if(node)center=clampCenter({lat:node.lat,lon:node.lon});
  api.selectEvaluationSource(issue.nodeId);
 }
 chosenIssue=issue.key;issueSelection=selected;renderEvaluation();updateMap();
 el('pwIssueTitle')?.focus({preventScroll:true});issueDetail.scrollIntoView({block:'nearest'});
}
function actionButton(parent,label,handler){const button=document.createElement('button');button.type='button';button.textContent=label;button.disabled=editingBlocked();button.onclick=handler;parent.append(button);return button;}
function focusSetting(kind){
 let input=kind==='height'?el('antenna'):network.querySelector(kind==='demand'?'[data-np-edit-key="bytes_per_sample"]':'[data-np-edit-key^="profile:"]');
 if(!input)input=network.querySelector('select');if(input?.closest('#pwOptionalNetwork'))optionalNetwork.open=true;input?.focus({preventScroll:true});input?.scrollIntoView({block:'nearest'});
}
function renderIssueDetail(){
 const issue=displayedIssues.find(i=>i.key===chosenIssue)||displayedIssues.find(i=>i.nodeId!=null&&i.nodeId===selected);
 issueDetail.replaceChildren();issueDetail.hidden=!issue;if(!issue)return;
 issueDetail.dataset.state=issue.state;
 const title=document.createElement('h3'),reason=document.createElement('p'),actions=document.createElement('div');
 title.id='pwIssueTitle';title.tabIndex=-1;title.textContent=(issue.nodeId==null?'配置全体':equipmentName(issue.nodeId))+' — '+issueNames[issue.state];
 reason.textContent=issue.message;actions.className='pw-issue-actions';issueDetail.append(title,reason,actions);
 if(issue.nodeId!=null){
  if(issue.state!=='input')actionButton(actions,'この接続を調べる',()=>api.openConnection(issue.nodeId));
  actionButton(actions,'この機器から届く範囲を見る',()=>window.AFPCoverage?.open(issue.nodeId));
  actionButton(actions,'地図で位置を変える',()=>{if(applyEditor())startPlace('move',selected);});
  actionButton(actions,'設置高さを見直す',()=>focusSetting('height'));
  actionButton(actions,'対応する通信方式を見直す',()=>focusSetting('profiles'));
  if(['missing_demand','invalid_demand'].includes(issue.code))actionButton(actions,'データ量・送信周期を設定する',()=>focusSetting('demand'));
  if(issue.state!=='input'&&issue.state!=='unknown')actionButton(actions,'中継を置いて試す（現在案で使用）',()=>startEquipment('relay',{installed:true}));
 }
 if(issue.code==='missing_collector')actionButton(actions,'収集拠点を追加する',()=>startEquipment('collector'));
 else if(issue.code==='missing_source')actionButton(actions,'観測端末を追加する',()=>startEquipment('sensor'));
 if(issue.nodeId==null||issue.state==='unknown')actionButton(actions,'評価条件を開く',()=>api.open());
 if(issue.diagnosticPath){const p=document.createElement('p');p.className='pw-evaluation-note';p.textContent='地図の破線は原因を調べるための診断経路です。成立する経路・最良経路を示すものではありません。';issueDetail.append(p);}
}
function renderPrevious(view,status){
 const record=status!=='current'?view.lastSuccessful:null;
 el('pwPreviousResult').hidden=!record;
 if(record===previousRecord)return;previousRecord=record;
 el('pwPreviousNodes').replaceChildren();el('pwPreviousSummary').textContent='';
 if(!record)return;
 const r=record.response.report,s=record.summary;
 el('pwPreviousSummary').textContent=`確認時：発生源 ${s.total} 台 / 接続見込み ${s.knownFeasible} / 環境情報不足 ${s.counts.unknown} / 余裕不足 ${s.counts.below_margin} / 互換経路なし ${s.counts.no_compatible_route}。最低マージン ${r.plan.margin_db} dB。`;
 for(const n of r.plan.nodes){const row=document.createElement('tr');for(const value of [`N${n.id} ${n.label||''}`,api.roles[n.role]||n.role,`${n.lat} / ${n.lon}`,`${n.antenna_m} m`,n.profiles.join(', ')]){const cell=document.createElement('td');cell.textContent=value;row.append(cell);}el('pwPreviousNodes').append(row);}
}
function showInputIssues(){renderEvaluation();if(displayedIssues.length)selectIssue(displayedIssues[0]);else evaluationPanel.scrollIntoView({block:'nearest'});}
function render(){
  if(!cfg)return;
  renderedMode=el('mode').value;
  const focus=rememberFocus();
  const node=cfg.nodes.find(n=>n.id===selected),meta=node&&api.rowFor(node.id);
  el('pwNodePicker').replaceChildren(new Option('機器を選択',''),...cfg.nodes.map(n=>new Option(`N${n.id} ${n.label||''}`,n.id)));
  el('pwNodePicker').value=node?String(node.id):'';
  el('pwEmpty').hidden=!!node;editor.hidden=!node;allNodes.hidden=!cfg.nodes.length;
  chips.replaceChildren();network.replaceChildren();
  optionalNetwork.hidden=!node||!!meta;
  if(node&&!meta){
    if(networkInspectorNode!==node.id)optionalNetwork.open=false;
    if(focus?.scope==='pwNetworkControls'&&focus.node===String(node.id))optionalNetwork.open=true;
    if(network.parentElement!==optionalNetwork)optionalNetwork.append(network,inclusion);
  }else if(network.parentElement!==editor){
    editor.insertBefore(network,actions);editor.insertBefore(inclusion,actions);
  }
  networkInspectorNode=node?.id??null;
  if(node){
    title.textContent=`N${node.id} ${node.label||''}`;
    editHint.textContent=meta?'設定の変更はその場で地図に反映します。接続の評価は「配置を確認」で更新します。':'単局の到達範囲・実測には、通信網の用途や通信量の設定は不要です。名前と設置高さを確認し、ここから届く範囲を調べられます。';
    if(!meta)addChip('単局の到達範囲・実測','site');
    else{
      addChip(required(meta)?'必須':state.isInstalled(node.id)?'現在案で使用':'現在案では未使用',required(meta)?'required':'fixed');
      if(state.isOptionalCandidate(node.id))addChip('設置を比較する候補','candidate');
      if(!meta.profiles.length)addChip('通信方式未設定','unconfigured');
    }
    const parts=['用途','対応する通信方式','自身のデータ'];
    const slots=parts.map(label=>{const box=document.createElement('div');box.className='pw-field np-node-field';const h=document.createElement('strong');h.textContent=label;network.append(h,box);return box;});
    api.renderNodeControls(node,...slots);
    if(meta&&!meta.profiles.length){const hint=document.createElement('p');hint.className='pw-note';hint.textContent='評価で使う無線プロファイルを選んでください。方式名が同じでも設定が違えば別のプロファイルです。';slots[1].append(hint);}
    if(!api.profiles().length){const hint=document.createElement('p');hint.className='pw-note';hint.textContent='無線プロファイルを読み込み中、または未設定です。「接続評価の条件」で確認できます。';slots[1].append(hint);}
    const eligible=state.optionalEligibility(node.id);
    el('pwInstalled').checked=state.isInstalled(node.id);el('pwInstalled').disabled=editingBlocked()||!eligible;
    el('pwCandidate').checked=state.isOptionalCandidate(node.id);el('pwCandidate').disabled=editingBlocked()||!eligible;
    el('pwLayoutHelp').textContent=!meta?'用途を設定すると通信網の設計に含められます。':required(meta)?(meta.role==='collector'?'データの収集先として必須です。':'自身のデータを収集するため、現在案に含めます。'):'自身のデータを持たない観測局・中継局です。「この配置案で使う」と「採否を比較する」は別々に選べます。';
    deleteNote.textContent=meta?.demand?'削除すると、この機器の観測要求と関連する送信計画も削除します。「元に戻す」で設定ごと復元できます。':'削除すると、関連する送信計画も削除します。「元に戻す」で設定ごと復元できます。';
  }
  for(const button of el('nodes').querySelectorAll('.nodeitem')){
    const id=Number(button.querySelector('.nodeid').textContent.slice(1)),n=api.rowFor(id);
    button.querySelector('small').textContent=n?`${api.roles[n.role]} / ${state.isInstalled(id)?'現在案で使用':'現在案では未使用'}${state.isOptionalCandidate(id)?' / 比較候補':''}`:'測定・設置地点';
  }
  busyChanged();renderEvaluation();decorateMap();
  restoreFocus(focus);
}
function decorateMap(){
  if(!cfg)return;
  for(const marker of overlay.querySelectorAll('.node')){
    const id=Number(marker.dataset.id),node=api.rowFor(id),isCandidate=state.isOptionalCandidate(id),installed=state.isInstalled(id);
    marker.classList.toggle('pw-required',required(node));marker.classList.toggle('pw-candidate',isCandidate);
    marker.classList.toggle('pw-inactive',!!node&&!installed);marker.classList.remove('pw-unconfigured');marker.classList.toggle('pw-site',!node);
    const issue=displayedIssues.find(item=>item.nodeId===id);
    marker.classList.toggle('pw-issue-node',!!issue);marker.classList.toggle('pw-issue-selected',!!issue&&id===selected);
    if(issue)marker.dataset.pwIssueState=issue.state;else delete marker.dataset.pwIssueState;
    marker.setAttribute('aria-pressed',String(id===selected));
    marker.querySelector('.pw-marker-state')?.remove();
    const label=document.createElement('span');label.className='pw-marker-state';
    label.textContent=!node?'測定・設置地点':isCandidate?(installed?'比較候補・使用中':'比較候補・未使用'):installed?api.roles[node.role]:'今回未使用';
    if(!marker.querySelector('.np-flow-node'))marker.append(label);
    marker.setAttribute('aria-label',`N${id} ${cfg.nodes.find(n=>n.id===id)?.label||''}、${label.textContent}${issue?'、'+issueNames[issue.state]:''}`);
  }
}
function busyChanged(){
  for(const id of ['pwNewField','pwAddSite','pwAddSensor','pwAddRelay','pwAddCollector','pwNodePicker','save','load','home','add'])el(id).disabled=editingBlocked()||!cfg;
  el('pwUndo').disabled=editingBlocked()||!state.canUndo();
  el('pwCancelPlace').disabled=editingBlocked();
  el('pwViewCoverage').disabled=editingBlocked()||busy||selected==null;
  el('pwOpenObservation').disabled=api.isPreviewing();
  el('pwDetailsOpen').disabled=api.isPreviewing();
  if(cfg&&selected!=null){const eligible=state.optionalEligibility(selected);el('pwInstalled').disabled=editingBlocked()||!eligible;el('pwCandidate').disabled=editingBlocked()||!eligible;}
  renderEvaluation();
}
function placementChanged(){
  el('pwCancelPlace').hidden=!place;
  if(place&&['sensor','relay','collector','site'].includes(place.type))el('mapHint').textContent=`${{sensor:'観測端末',relay:'中継候補',collector:'収集拠点',site:'測定・設置地点'}[place.type]}の位置をクリック（Escで解除）`;
}
function startEquipment(role,{installed=false}={}){
  if(editingBlocked()||!cfg||!applyEditor())return;
  startPlace(role);if(place)place.installed=installed;placementChanged();
  if(place)notice('地図をクリックして設置してください。キャンセルはEscキーでもできます。');
}
function placeEquipment(role,point){
  attempt(()=>{
    if(role==='site'){
      const id=nextId();state.addNode({id,label:`測定地点 ${id}`,...point,antenna_m:2,relay:false,channel:0},null,{autoOrigin:true});
      cancelPlace();notice('地点を追加しました。「この機器から届く範囲を見る」から、役割や通信需要の設定なしで予測・実測を確認できます。');
      return;
    }
    const use=role!=='relay'||!!place?.installed;
    const id=nextId(),labels={sensor:'観測端末',relay:use?'中継局':'中継候補',collector:'収集拠点'};
    const node={id,label:`${labels[role]} ${id}`,...point,antenna_m:2,relay:false,channel:0};
    const networkNode={id,role,profiles:[]};
    if(role==='sensor')networkNode.demand={bytes_per_sample:32,interval_s:300};
    state.addNode(node,networkNode,{installed:use,optionalCandidate:role==='relay',autoOrigin:true});
    cancelPlace();notice(role==='sensor'?'観測端末を追加しました。32 B / 300秒は仮入力です。対応する通信方式を選んでください。':role==='relay'?(use?'中継局を現在案に追加しました。対応する通信方式を選び、配置を再確認してください。':'中継候補を追加しました。現在案では未使用です。通信方式を選び、使用または比較の対象にできます。'):'収集拠点を追加しました。対応する通信方式を選んでください。');
    el('editor').scrollIntoView({block:'nearest'});
  });
}
function removeSelected(){
  if(editingBlocked()||selected==null)return;
  const id=selected;
  attempt(()=>state.capture('機器の削除',()=>{
    state.removeNode(id);
    if(homeId===id)homeId=null;
    if(base===id)base=cfg.nodes[0]?.id??null;
    if(coverageSourceId===id)coverageSourceId=base;
  }));
}
function undo(){if(editingBlocked())return;attempt(()=>state.undo());}
function openDetails(target){
  return target?window.AFPTools?.openForTarget(target):window.AFPTools?.open('catalog');
}
function configLoaded(decoded){
  documentGeneration++;window.AFPSurveyOverlay?.clear();
  state.resetFromConfig(decoded?{installedIds:decoded.installedIds,optionalCandidateIds:decoded.optionalCandidateIds}:{});
  chosenIssue=null;issueSelection=null;displayedIssues=[];
  renderedMode=el('mode').value;
  window.AFPTools?.reset();
  notice('地図の機器を選ぶか、用途を選んで追加してください。');
}
function exportField(){
  const field=makeConfig(false);
  if(field.network&&!Object.hasOwn(field,'network_profiles')&&api.profiles().length)field.network_profiles=copy(api.profiles());
  return window.AFPEnvironment.encodeField(state.exportField(field));
}
function exportSession(){
 const field=exportField(),settings=api.sessionState();
 return window.AFPPlannerSession.encode({field,installed_ids:[...state.installedIds],optional_candidate_ids:[...state.optionalCandidateIds],selected_id:state.selectedId,...settings,
  observation_overlay:window.AFPSurveyOverlay?.captureDisplay()??null,observation_predictions:window.AFPSurveyOverlay?.capturePredictions()??null});
}
async function loadDocument(raw){
 if(window.AFPPlannerSession.isWorkspace(raw)){
  const saved=window.AFPPlannerSession.decode(raw),pending=api.loadSession(saved),generation=documentGeneration;
  const loaded=await pending;if(!loaded||generation!==documentGeneration)return false;
  if(saved.observation_overlay&&window.AFPSurveyOverlay)try{
    const restored=await window.AFPSurveyOverlay.restoreDisplay(saved.observation_overlay);
    if(generation===documentGeneration&&restored&&saved.observation_predictions)await window.AFPSurveyOverlay.restorePredictions(saved.observation_predictions);
    if(generation===documentGeneration&&!restored)notice('配置は開きました。実測の保存結果を復元できませんでした。「保存済みの実測」から確認できます。',true);
  }catch(error){if(generation===documentGeneration)notice('配置は開きました。実測の参照を確認できません：'+error.message,true);}
  return generation===documentGeneration;
 }
 if(raw?.schema==='afp-network-design-workflow-v1')return api.loadDesignDocument(raw);
 if(['afp-network-plan-v1','afp-network-plan-v2'].includes(raw?.schema))return api.openSavedReport(raw);
 if(raw?.schema&&String(raw.schema).startsWith('afp-planner-workspace'))throw Error('この作業JSONのバージョンには対応していません。');
 window.AFPEnvironment.unwrapField(raw,{allowInternal:false});readConfig(raw);notice('Field JSONを開きました。機器と候補の設定を復元しました。接続は「配置を確認」から評価できます。');
}
function saveSession(){
 try{const data=exportSession(),url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json'})),link=document.createElement('a');link.href=url;link.download='workspace-'+(data.field.data.planner?.field_name||'field').replace(/[\\/:*?"<>|\x00-\x1f]/g,'_').slice(0,60)+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);notice('作業中の配置、比較の選択、評価の参照を保存しました。');}catch(error){notice(error.message,true);}
}
function focusSelectedOnMap(){if(editingBlocked())return;const node=cfg?.nodes.find(n=>n.id===selected);if(node)center=clampCenter({lat:node.lat,lon:node.lon});updateMap();map.scrollIntoView({block:'center'});notice('変更後の機器を地図で表示しています。接続の評価を更新するには「配置を確認」を押してください。');}
function retainCandidates(field){
  const value=window.AFPEnvironment.unwrapField(field),ids=new Set(value.nodes.map(n=>n.id)),active=new Set(value.network?.nodes.map(n=>n.id)||[]);
  const inactive=(cfg.network?.nodes||[]).filter(n=>ids.has(n.id)&&!active.has(n.id)&&!required(n));
  const eligible=new Set([...value.network.nodes,...inactive].filter(n=>['relay','observation'].includes(n.role)&&!n.demand).map(n=>n.id));
  value.planner={...value.planner,equipment:{schema:'afp-planner-equipment-v1',inactive_nodes:copy(inactive),optional_ids:[...state.optionalCandidateIds].filter(id=>eligible.has(id))}};
  return value;
}
window.AFPWorkspace={state,render,notice,rememberFocus,restoreFocus,decorateMap,busyChanged,placementChanged,startEquipment,placeEquipment,removeSelected,openDetails,configLoaded,exportField,exportSession,loadDocument,retainCandidates,renderEvaluation,showInputIssues};
el('save').onclick=saveSession;returnMap.onclick=focusSelectedOnMap;
coverageAction.onclick=()=>{if(!editingBlocked()&&selected!=null)window.AFPCoverage?.open(selected);};
el('pwOpenObservation').onclick=()=>window.AFPSurveyOverlay?window.AFPSurveyOverlay.open({sourceId:selected}):window.AFPObservation?.open();
el('pwCheck').onclick=()=>api.checkPlacement();
el('pwOpenConnection').onclick=()=>api.openConnection();
el('pwOpenFlow').onclick=()=>api.openFlow();
el('pwOpenTemporal').onclick=()=>api.openTemporal();
el('pwEvaluationDetails').onclick=()=>api.open();
el('pwSavePrevious').onclick=()=>{if(!previousRecord)return;const url=URL.createObjectURL(new Blob([JSON.stringify(previousRecord.response.report,null,2)+'\n'],{type:'application/json'})),link=document.createElement('a');link.href=url;link.download='network-plan-previous.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
for(const [id,role] of [['pwAddSite','site'],['pwAddSensor','sensor'],['pwAddRelay','relay'],['pwAddCollector','collector']])el(id).onclick=()=>startEquipment(role);
el('pwCancelPlace').onclick=()=>{cancelPlace();notice('配置をキャンセルしました。');};
el('pwUndo').onclick=undo;
el('pwNewField').onclick=()=>el('newField').click();
el('pwNodePicker').onchange=()=>choose(el('pwNodePicker').value===''?null:Number(el('pwNodePicker').value));
el('pwInstalled').onchange=()=>attempt(()=>state.setInstalled(selected,el('pwInstalled').checked));
el('pwCandidate').onchange=()=>attempt(()=>state.setOptionalCandidate(selected,el('pwCandidate').checked));
el('pwDetailsOpen').onclick=()=>openDetails();
el('pwRecenterOrigin').onclick=()=>{if(editingBlocked())return;if(confirm('地形計算の原点を現在の地図中心に変更しますか？ 機器の位置は変更しません。'))setOrigin(center.lat,center.lon);};
for(const id of ['label','antenna','lat','lon','channel','relay','obsNodePower'])el(id)?.addEventListener('change',()=>{if(!editingBlocked())attempt(applyEditor);});
el('mode').onchange=()=>{const next=el('mode').value;el('mode').value=renderedMode;attempt(()=>editConfig('従来の送信計画の変更',()=>{el('mode').value=next;}));};
el('move').onclick=()=>{if(!editingBlocked()&&applyEditor())startPlace('move',selected);};
document.addEventListener('keydown',event=>{
  const editing=event.target.closest?.('input,textarea,select,[contenteditable="true"]');
  if(!editing&&!event.shiftKey&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'&&state.canUndo()){event.preventDefault();undo();}
});
busyChanged();
})();
