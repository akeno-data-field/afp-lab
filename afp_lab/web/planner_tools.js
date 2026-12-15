/* Purpose-specific views over the existing controls and evaluators.
 * Moving the actual DOM preserves input drafts and handlers. Only this module
 * opens an outer view; a late calculation may update its contents, not reopen it.
 */
(() => {
'use strict';
const el=id=>document.getElementById(id),root=el('plannerWorkspace');
if(!root)return;
const api=window.AFPNetwork,views=new Map();
const shell=document.createElement('section');
shell.id='pwToolPanel';shell.className='pw-tool-panel';shell.hidden=true;
shell.setAttribute('aria-labelledby','pwToolTitle');
shell.innerHTML=`<div class="pw-tool-heading"><div><p class="pw-tool-eyebrow">目的に合わせて確認</p><h2 id="pwToolTitle" tabindex="-1"></h2><p id="pwToolContext" role="status" aria-live="polite"></p></div><button type="button" id="pwToolClose">地図へ戻る</button></div>
<div id="pwToolNotice" class="pw-tool-notice" hidden><p id="pwToolNoticeText"></p><button id="pwToolCheck" type="button">配置を確認</button></div>
<div id="pwToolViews"></div>`;
root.querySelector('.pw-map-region').append(shell);
let current=null,options={},opener=null,syncing=false;
const definitions={
 coverage:{title:'この機器から届く範囲を見る'},
 'link-design':{title:'指定地点との通信条件を調べる'},
 connection:{title:'経路・接続を調べる'},
 'network-settings':{title:'接続評価の条件'},
 flow:{title:'通信量・容量を確認'},
 temporal:{title:'待ち時間・送信タイミングを調べる'},
 design:{title:'段階ごとに比較条件を決める'},
 optimize:{title:'経路・送信条件だけを比較する'},
 observation:{title:'実測と予測を比べる'},
 field:{title:'フィールド・地図の設定'},
 research:{title:'従来のLoRa通信実験'},
 catalog:{title:'目的別の設定・ツール'}
};
function make(tag,text,className=''){
 const element=document.createElement(tag);if(text!==undefined)element.textContent=text;if(className)element.className=className;return element;
}
function view(id,...nodes){
 const element=make('div',undefined,'pw-tool-view');element.id='pwToolView-'+id;element.dataset.tool=id;element.hidden=true;
 for(const node of nodes)if(node)element.append(node);
 el('pwToolViews').append(element);views.set(id,element);return element;
}
function control(label,action,id){const button=make('button',label);button.type='button';if(id)button.id=id;button.onclick=action;return button;}
function message(parent,text){const p=make('p',text,'pw-tool-intro');parent.append(p);return p;}
function setText(element,text){if(element.textContent!==text)element.textContent=text;}
function nodeName(id){const node=cfg?.nodes.find(n=>n.id===Number(id));return node?`N${node.id}${node.label?' '+node.label:''}`:id!=null?`N${id}`:'機器未選択';}

// One range view, with explicit modes for profile comparison and the existing
// directional LoRa prediction/measurement workflow. Their settings stay separate.
const coverage=view('coverage');
const modes=make('div',undefined,'pw-tool-mode');modes.setAttribute('aria-label','到達範囲の見方');
modes.append(control('通信方式を選んで見る・比べる',()=>changeCoverageMode('profiles'),'pwCoverageProfiles'),
 control('LoRa実測と同じ条件で見る',()=>changeCoverageMode('observation'),'pwCoverageObservation'));
coverage.append(modes);
const profileRange=make('div');profileRange.id='pwCoverageProfilesView';
const observedRange=make('div');observedRange.id='pwCoverageObservationView';observedRange.hidden=true;
coverage.append(profileRange,observedRange);
const radioToolbar=el('mrGo').parentElement;
profileRange.append(el('mrPanel'),radioToolbar,el('mrDetail'));
observedRange.append(el('coveragePanel'));
message(observedRange,'測定時と同じLoRa条件で周囲を予測します。機器の選択や表示モードの変更だけでは再計算しません。');
observedRange.append(control('LoRa予測の条件を確認',()=>open('research',{section:'conditions'}),'pwCoverageConditions'));
el('coveragePanel').querySelector('h2').textContent='LoRa実測に対応する到達範囲';

view('connection',el('npSelectors'),el('npDetail'));
view('network-settings',el('npPanel'));
// Detach nested evaluations before mounting their parents.
const temporal=el('npTemporal'),optimization=el('npOptimization');
view('temporal',temporal);view('optimize',optimization);
view('flow',el('npFlowDetail'));
view('design',el('npDesign'));
const observation=view('observation',el('obsPanel'));
const sharedObservation=make('div',undefined,'pw-observation-display');sharedObservation.id='pwObservationDisplay';
const sharedLegend=root.querySelector('.obs-map-legend');
sharedObservation.append(el('obsMapTools'));
if(sharedLegend)sharedObservation.append(sharedLegend);
sharedObservation.append(el('obsInspector'));
observation.append(sharedObservation);

const fieldPanel=el('fieldSettings').closest('section');fieldPanel.id='pwFieldSettings';
fieldPanel.querySelector('h2').textContent='フィールド・地図の設定';view('field',fieldPanel);
const researchPanel=el('settings').closest('section');researchPanel.id='pwResearchSettings';
researchPanel.querySelector('h2').textContent='従来のLoRa通信実験';
const research=view('research');
message(research,'観測データの収集経路を確認する操作は、主画面の「配置を確認」です。ここでは従来の送信計画・ACK・衝突などの通信実験を扱います。').id='pwResearchIntro';
research.append(researchPanel,el('results'));
const modelDetails=el('frequency').closest('details');
const researchSections=new Map();let researchMode='experiment';
const legacyConditionNote=message(research,'LoRa到達範囲と従来の通信実験で使うモデル条件です。方向別の送信出力は機器・移動局の設定を確認してください。地形断面間隔は通信網の予測とも共通です。');
legacyConditionNote.id='pwLegacyConditionNote';legacyConditionNote.hidden=true;

const catalog=view('catalog');
message(catalog,'確認したい目的を選ぶと、その設定や結果だけを開きます。配置中の機器や接続の問題からも、直接開けます。');
const grid=make('div',undefined,'pw-tool-catalog');catalog.append(grid);
function card(title,description,button){const item=make('section',undefined,'pw-tool-card');item.append(make('h3',title),make('p',description),button);grid.append(item);}
function existingButton(id,label){const button=el(id);button.textContent=label;return button;}
card('機器と周囲','選んだ機器を基準に、方式や場所による届き方を調べます。',existingButton('mrGo','機器から届く範囲を見る'));
card('接続評価の条件','最低マージンと無線プロファイルの仮定を確認・変更します。',existingButton('npGo','接続評価の条件'));
card('機器の一覧','役割・対応方式・データ需要を、登録機器の一覧で編集します。',control('機器を一覧で編集',()=>api.openEquipment(),'pwToolEquipment'));
card('比較の判断','採用候補を残した段階や、比較の前提へ戻ります。',existingButton('npDesignGo','段階別の判断を開く'));
card('実測を重ねる','三方式のField Survey ZIPを読み込み、一局の予測地図に測定点を重ねます。役割・通信需要の登録は不要です。',control('実測を重ねる',()=>window.AFPSurveyOverlay?.open({sourceId:selected}),'pwToolOverlay'));
card('フィールドと地図','フィールド名、地形原点、地図表示などの共通設定です。',control('フィールド・地図の設定',()=>open('field'),'pwToolField'));
const researchTools=make('details',undefined,'pw-tool-research');researchTools.append(make('summary','研究用の評価・従来の通信実験'));
const researchActions=make('div',undefined,'pw-tool-actions');
researchActions.append(control('LoRa予測の条件',()=>open('research',{section:'conditions'}),'pwToolLegacyConditions'),
 existingButton('obsGoImport','LoRaの方向別損失・詳しい実測比較'),
 control('従来のLoRa通信実験',()=>open('research',{section:'experiment'}),'pwToolResearch'),
 existingButton('npOptimizeGo','経路・送信条件だけを比較'));
researchTools.append(message(make('div'),'経路・送信条件の比較は、現在案の接続評価後に利用できます。設備の採否を含む比較は「案を比べる」から進めます。'),researchActions);catalog.append(researchTools);

// All substantive panels have moved out. No old all-tools drawer remains.
const staging=el('pwAdvanced');
if(staging){
 const leftovers=[...staging.querySelectorAll('section.panel')];
 if(leftovers.length){for(const section of leftovers)views.get('field').append(section);}
 staging.remove();
}
// These were navigation buttons inside a display-only strip. The remaining
// controls continue to change the already computed map, without choosing a tool.
el('pwMapLayers').querySelector('summary').textContent='地図の表示';

function setResearchMode(mode){
 const condition=mode==='conditions';
 if(condition&&researchMode!=='conditions'){
  researchSections.clear();for(const node of el('settings').children)if(node!==modelDetails){researchSections.set(node,node.hidden);node.hidden=true;}
 }else if(!condition&&researchMode==='conditions'){
  for(const [node,hidden] of researchSections)node.hidden=hidden;researchSections.clear();
 }
 researchMode=condition?'conditions':'experiment';
 if(condition)for(const node of el('settings').children)if(node!==modelDetails)node.hidden=true;
 researchPanel.dataset.section=researchMode;
 researchPanel.querySelector('h2').textContent=condition?'LoRa予測の条件':'従来のLoRa通信実験';
 el('pwResearchIntro').hidden=condition;legacyConditionNote.hidden=!condition;
 el('status').hidden=condition;
 // The result's own hidden state still belongs to the original simulator.
 el('results').classList.toggle('pw-research-result-suppressed',condition);
 if(condition)modelDetails.open=true;
}
function changeCoverageMode(mode){
 const state=window.AFPCoverage?.state(options.mode||'profiles'),source=state?.sourceId??options.nodeId??selected;
 return window.AFPCoverage?.open(source,mode);
}
function open(id,next={}){
 if(!views.has(id))return false;
 if(api.isPreviewing()){window.AFPWorkspace.notice('比較案のプレビューを終了してから、設定や分析を開いてください。');return false;}
 if((id==='coverage'||id==='observation')&&api.evaluationState().calculationPending){window.AFPWorkspace.notice('実行中の計算が終わってから、到達範囲・実測の表示へ切り替えられます。');return false;}
 try{
  if(id==='coverage'&&window.AFPCoverage?.activate(next.mode||'profiles',{nodeId:next.nodeId})===false)return false;
  if(id==='observation'&&window.AFPObservation?.activate()===false)return false;
  if(id==='network-settings')api.prepareSettingsView?.(next.section||'settings');
 }catch(error){window.AFPWorkspace.notice(error.message,true);return false;}
 return showView(id,next);
}
function showView(id,next={}){
 if(current===null)opener=document.activeElement;
 current=id;options={...next};
 if(id==='coverage'){
  options.mode=next.mode==='observation'?'observation':'profiles';
  const observed=options.mode==='observation';profileRange.hidden=observed;observedRange.hidden=!observed;
  el('pwCoverageProfiles').setAttribute('aria-pressed',String(!observed));el('pwCoverageObservation').setAttribute('aria-pressed',String(observed));
  if(observed)observedRange.append(sharedObservation);
 }
 if(id==='observation')observation.append(sharedObservation);
 if(id==='research')setResearchMode(next.section);
 sync();
 if(next.scroll!==false)shell.scrollIntoView({block:'start'});
 if(next.focus!==false)el('pwToolTitle').focus({preventScroll:true});
 return true;
}
function close({focus=true,scroll=true}={}){
 const returnTo=opener;current=null;options={};opener=null;sync();
 if(scroll)map.scrollIntoView({block:'center'});
 if(focus){
  const target=returnTo?.isConnected&&!returnTo.closest('[hidden]')&&!returnTo.disabled?returnTo:!el('pwCheck').disabled?el('pwCheck'):map;
  if(target===map&&!map.hasAttribute('tabindex'))map.tabIndex=-1;
  target.focus({preventScroll:true});
 }
 return true;
}
function context(){
 if(current==='coverage'){
  const state=window.AFPCoverage?.state(options.mode||'profiles');
  return `対象：${nodeName(state?.sourceId??options.nodeId)}。${options.mode==='observation'?'LoRa実測に対応する予測条件。':'選択した無線プロファイルで予測。'}表示中の結果の条件は、各結果欄に記録しています。`;
 }
 if(current==='link-design')return '対象：固定局と指定地点。固定局の設置高を探索し、目標マージンを満たす候補を調べます。';
 if(current==='connection')return `対象：${nodeName(el('npSource').value||options.sourceId)}から収集拠点への経路。区間ごとの余裕・対応方式・地形を確認します。`;
 if(current==='network-settings')return el('npPanel').dataset.section==='equipment'?'対象：作業中の配置に登録した機器。位置・高さ・削除は地図の機器パネルから操作できます。':'対象：作業中の配置の接続評価。変更後は「配置を確認」で結果を更新します。';
 if(current==='flow')return '対象：現在案の経路割当と全データ発生源の需要。中継で合流する通信量と負荷を確認します。';
 if(current==='temporal')return '対象：現在案の経路・容量モデル・時間条件。待ち時間とデータの滞留を確認します。';
 if(current==='design')return '対象：設置候補を含む比較の条件と、各段階で残した案。途中の段階へ戻って見直せます。';
 if(current==='optimize')return '対象：現在案の設備を固定した、経路と送信条件の比較。';
 if(current==='observation')return '対象：測定記録と、その測定条件に対応する予測。実測の取り込みだけでモデルを自動補正しません。';
 if(current==='field')return '対象：作業中のフィールド。地図の表示中心と、地形計算の原点は別の設定です。';
 if(current==='research')return researchMode==='conditions'?'対象：LoRa予測のモデル条件と共通の地形断面間隔。':'対象：従来の送信計画を使う通信プロトコル実験。';
 return '必要な設定や結果を一つ開き、同じ地図へ戻れます。';
}
function sync(){
 if(syncing)return;syncing=true;
 try{
  const preview=api.isPreviewing();shell.hidden=current===null||preview;
  for(const [id,element] of views)element.hidden=id!==current;
  root.dataset.tool=current||'';
  el('pwDetailsOpen').setAttribute('aria-expanded',String(current==='catalog'&&!preview));
  if(!current)return;
  if(current==='research'&&researchMode==='conditions')setResearchMode('conditions');
  let title=definitions[current].title;
  if(current==='network-settings'&&el('npPanel').dataset.section==='equipment')title='機器を一覧で編集';
  if(current==='research'&&researchMode==='conditions')title='LoRa予測の条件';
  setText(el('pwToolTitle'),title);setText(el('pwToolContext'),context());
  const evaluated=['connection','flow','temporal','optimize'].includes(current),state=api.evaluationState();
  const needsCheck=evaluated&&state.status!=='current';el('pwToolNotice').hidden=!needsCheck;
  if(needsCheck)setText(el('pwToolNoticeText'),'配置・条件に対応する評価が必要です。現在の配置を確認すると、この内容を更新できます。');
  el('pwToolCheck').disabled=!state.ready||state.calculationPending;
 }finally{syncing=false;}
}
function openForTarget(id){
 if(id==='npPanel'||id==='npControls')return api.open();
 if(id==='npRows'||id==='npEquipmentFields')return api.openEquipment();
 if(id==='npDetail'||id==='npSelectors')return api.openConnection();
 if(id==='npFlowDetail'||id==='npCapacity')return api.openFlow();
 if(id==='npTemporal')return api.openTemporal();
 if(id==='npDesign')return api.openDesign();
 if(id==='npOptimization')return api.openOptimize();
 if(id==='mrPanel')return window.AFPCoverage?.open(selected,'profiles');
 if(id==='coveragePanel')return window.AFPCoverage?.open(selected,'observation');
 if(id==='obsPanel')return window.AFPObservation?.open();
 if(id==='fieldSettings'||id==='pwFieldSettings')return open('field');
 if(id==='settings')return open('research',{section:'experiment'});
 return open('catalog');
}
function snapshot(){const previewSuspended=api.isPreviewing();return {tool:current,options:{...options},open:current!==null&&!previewSuspended,previewSuspended,tools:[...views].map(([id,element])=>({id,visible:!shell.hidden&&!element.hidden}))};}
function captureView(){return {tool:current,options:{...options}};}
function restoreView(value){
 if(!value||!views.has(value.tool))return close({focus:false,scroll:false});
 if(value.tool==='network-settings')api.prepareSettingsView?.(value.options?.section||'settings');
 return showView(value.tool,{...value.options,focus:false,scroll:false});
}
window.AFPTools={registerLinkDesign:panel=>view('link-design',panel),open,close,sync,openForTarget,current:()=>current,snapshot,captureView,restoreView,reset:()=>{setResearchMode('experiment');return close({focus:false,scroll:false});}};
el('pwToolClose').onclick=()=>close();el('pwToolCheck').onclick=()=>api.checkPlacement();
shell.addEventListener('change',sync);
shell.addEventListener('keydown',event=>{if(event.key==='Escape'&&!event.defaultPrevented&&!place){event.preventDefault();close();}});
sync();
})();
