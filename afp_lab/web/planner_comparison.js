/* Real staged-design representatives, presented without changing the working Field.
 * AFPNetwork owns requests, preview data, adoption and undo. This module only
 * renders their state and sends explicit user actions through that bridge.
 */
(() => {
'use strict';
const api=window.AFPNetwork,el=id=>document.getElementById(id),root=el('plannerWorkspace');
if(!root||!api)return;
const stageNames=['要求','設備候補','接続性','流量・容量','時間評価','案の比較'];
const labels={fewest_optional_sites:'追加局最少',lowest_max_delay:'遅延最小',lowest_airtime:'電波使用時間最小',lowest_peak_reservation:'予約負荷最小',highest_min_margin:'リンク余裕最大',diagnostic:'診断候補（条件未達）'};
const entry=document.createElement('button');entry.type='button';entry.id='pwCompare';entry.textContent='案を比べる';entry.setAttribute('aria-controls','pwComparison');entry.setAttribute('aria-expanded','false');
el('pwCheck').after(entry);
const panel=document.createElement('section');panel.id='pwComparison';panel.className='pw-comparison';panel.hidden=true;panel.setAttribute('aria-labelledby','pwComparisonTitle');
panel.innerHTML=`<div class="pw-comparison-head"><div><h3 id="pwComparisonTitle" tabindex="-1">案を比べる</h3><p class="pw-comparison-intro">設備・経路・送信条件を段階ごとに絞り、評価した案を地図で確認します。</p></div><button id="pwComparisonClose" type="button">比較を閉じる</button></div>
<p id="pwComparisonStatus" class="pw-comparison-status" role="status" aria-live="polite"></p>
<div class="pw-comparison-actions"><button id="pwComparisonDesign" type="button">比較条件を決める</button><button id="pwComparisonResume" type="button" hidden>保存時の条件で設計を開く</button></div>
<p id="pwComparisonScope" class="pw-comparison-note"></p>
<div id="pwComparisonCards" class="pw-comparison-cards"></div>
<p id="pwComparisonEmpty" class="pw-comparison-empty"></p>
<details id="pwComparisonConditions" hidden><summary>評価の前提と探索範囲</summary><ul id="pwComparisonConditionsList"></ul></details>`;
root.querySelector('.pw-map-region').append(panel);
const banner=document.createElement('section');banner.id='pwPreviewBanner';banner.className='pw-preview-banner';banner.hidden=true;banner.setAttribute('aria-labelledby','pwPreviewTitle');
banner.innerHTML=`<div><h3 id="pwPreviewTitle" tabindex="-1">比較案をプレビュー中</h3><p id="pwPreviewDescription"></p><p id="pwPreviewReason" class="pw-preview-reason"></p></div><div class="pw-preview-actions"><button id="pwPreviewExit" type="button">作業中の案に戻る</button><button id="pwPreviewAdopt" type="button" class="primary">この案を採用</button></div>`;
el('map').closest('.mapwrap').before(banner);
const inspector=root.querySelector('.pw-inspector'),inspectorLabel=inspector.getAttribute('aria-label');
const previewInspector=document.createElement('section');previewInspector.id='pwPreviewInspector';previewInspector.hidden=true;previewInspector.setAttribute('aria-labelledby','pwPreviewInspectorTitle');
previewInspector.innerHTML=`<h3 id="pwPreviewInspectorTitle">比較案の情報</h3><p id="pwPreviewInspectorName" class="pw-preview-inspector-name"></p><p id="pwPreviewInspectorState" class="pw-comparison-note"></p><h4>この案で使う機器</h4><p id="pwPreviewInspectorEquipment"></p><dl id="pwPreviewInspectorMetrics" class="pw-card-metrics"></dl><p id="pwPreviewInspectorNote" class="pw-comparison-note"></p>`;
inspector.prepend(previewInspector);
let opened=false,lastView={},cardsSignature='',actionError='';
function text(node,value){const next=String(value??'');if(node.textContent!==next)node.textContent=next;}
function make(tag,value,className=''){const node=document.createElement(tag);if(value!==undefined)node.textContent=String(value);if(className)node.className=className;return node;}
function number(value,decimals=1,unit=''){if(typeof value!=='number'||!Number.isFinite(value))return '—';return (Number.isInteger(value)?String(value):value.toFixed(decimals))+unit;}
function labelFor(view,id){return view.nodeLabels?.[id]||`N${id}`;}
function currentCard(view){return (view.cards||[]).find(card=>card.id===view.preview?.candidateId);}
function description(card){return (card.labels||[]).map(label=>labels[label]||label).join('・')||'評価した案';}
function formatNames(view,ids){return ids.map(id=>labelFor(view,id)).join('、')||'なし';}
function open({focus=false,scroll=true}={}){opened=true;panel.hidden=false;entry.setAttribute('aria-expanded','true');if(focus)el('pwComparisonTitle').focus({preventScroll:true});if(scroll)panel.scrollIntoView({block:'nearest'});}
function close(){opened=false;panel.hidden=true;entry.setAttribute('aria-expanded','false');entry.focus({preventScroll:true});}
function invoke(name,...args){
 actionError='';
 try{
  if(typeof api[name]!=='function')throw Error('比較操作を準備できていません。画面を読み込み直してください。');
  return Promise.resolve(api[name](...args)).catch(error=>{actionError=error.message||'比較操作を完了できませんでした。';render(lastView);});
 }catch(error){actionError=error.message;render(lastView);return Promise.resolve(false);}
}
entry.onclick=()=>{open({focus:true});return invoke('openComparison');};
el('pwComparisonClose').onclick=close;
el('pwComparisonDesign').onclick=()=>invoke('openDesign');
el('pwComparisonResume').onclick=()=>invoke('resumeComparison');
el('pwPreviewExit').onclick=()=>invoke('exitPreview');
el('pwPreviewAdopt').onclick=()=>invoke('adoptPreview');

function metric(parent,label,value){const row=make('div');row.append(make('dt',label),make('dd',value));parent.append(row);}
function createCard(card,view,openDetails){
 const article=make('article',undefined,'pw-comparison-card');article.dataset.candidateId=card.id;article.dataset.state=card.state||'unknown';
 const title=make('h4',description(card)),ident=make('span',card.id,'pw-candidate-id');
 const header=make('div',undefined,'pw-card-heading');header.append(title,ident);article.append(header);
 const valid=card.state==='meets_model_conditions',historical=!!view.stale;
 article.append(make('p',valid?(historical?'保存時のモデル条件を満たす案':'モデル上の条件を満たす案'):historical?'保存時の診断用の案・条件を確認':'診断用の案・条件を確認','pw-card-state'));
 const installed=Array.isArray(card.installed)?card.installed:[],current=new Set(view.currentInstalledIds||[]),chosen=new Set(installed);
 const added=installed.filter(id=>!current.has(id)),removed=[...current].filter(id=>!chosen.has(id));
 const changes=make('div',undefined,'pw-card-changes');
 if(!added.length&&!removed.length)changes.append(make('p',historical?'設備IDの組合せは現在案と同じです。':'現在案と同じ設備を使用します。'));
 else{
  if(added.length)changes.append(make('p',(historical?'現在案にはない設備ID：':'現在案に加える：')+formatNames(view,added)));
  if(removed.length)changes.append(make('p',(historical?'この保存案では使わない設備ID：':'現在案から外す：')+formatNames(view,removed)));
 }
 if(historical)changes.append(make('p','位置・条件・指標は保存時のものです。現在の配置に対する評価ではありません。','pw-comparison-note'));
 article.append(changes);
 const metrics=card.metrics||{},values=make('dl',undefined,'pw-card-metrics');
 metric(values,'追加候補の採用',number(card.siteCount??card.site_count,0,' 台'));
 metric(values,'収集サンプル',number(metrics.delivered_samples,0)+' / '+number(metrics.generated_samples,0));
 metric(values,'最大遅延',number(metrics.max_delay_s,3,' 秒'));
 metric(values,'電波使用時間',number(metrics.airtime_s,3,' 秒'));
 article.append(values);
 if(card.policyLabel)article.append(make('p',card.policyLabel,'pw-card-policy'));
 const details=make('details',undefined,'pw-card-details');details.dataset.candidateDetails=card.id;details.open=openDetails;
 details.append(make('summary','経路・条件・詳しい指標'));
 const more=make('dl',undefined,'pw-card-more');
 metric(more,'最大予約率',number(metrics.peak_reserved_pct,2,' %'));
 metric(more,'最小リンク余裕',number(metrics.min_margin_db,1,' dB'));
 metric(more,'最大滞留',number(metrics.max_backlog_bytes,0,' B'));
 if(metrics.pending_samples!=null)metric(more,'期間終了時未完了',number(metrics.pending_samples,0));
 if(metrics.unassigned_samples!=null)metric(more,'経路未割当',number(metrics.unassigned_samples,0));
 details.append(more);
 if(Array.isArray(card.routes)&&card.routes.length){const list=make('ul',undefined,'pw-card-routes');for(const route of card.routes)list.append(make('li',route));details.append(list);}
 if(Array.isArray(card.violations)&&card.violations.length)details.append(make('p','条件未達：'+card.violations.join('、'),'pw-card-violations'));
 details.append(make('p','追加局数は費用そのものではありません。数値は指定した期間・モデルでの試算です。','pw-comparison-note'));
 article.append(details);
 const button=make('button',view.preview?.candidateId===card.id?(view.preview.loading?'プレビューを準備中…':'地図でプレビュー中'):'地図で比較','pw-card-preview');
 button.type='button';button.dataset.candidatePreview=card.id;button.disabled=!!view.busy||!!view.preview?.loading;
 button.setAttribute('aria-label',`${description(card)} ${card.id} を地図で比較`);
 button.setAttribute('aria-pressed',String(view.preview?.candidateId===card.id));
 button.onclick=()=>invoke('previewCandidate',card.id);article.append(button);
 article.classList.toggle('is-previewed',view.preview?.candidateId===card.id);
 return article;
}
function renderCards(view){
 const cards=Array.isArray(view.cards)?view.cards:[];
 const key=JSON.stringify([cards,view.nodeLabels,view.currentInstalledIds,view.busy,view.stale,view.preview?.candidateId,view.preview?.loading]);
 if(key===cardsSignature)return;cardsSignature=key;
 const focused=document.activeElement?.dataset?.candidatePreview;
 const expanded=new Set([...el('pwComparisonCards').querySelectorAll('details[open]')].map(node=>node.dataset.candidateDetails));
 el('pwComparisonCards').replaceChildren(...cards.map(card=>createCard(card,view,expanded.has(card.id))));
 if(focused){const button=[...el('pwComparisonCards').querySelectorAll('[data-candidate-preview]')].find(node=>node.dataset.candidatePreview===focused);if(button&&!button.disabled)button.focus({preventScroll:true});}
}
function renderPreview(view){
 const preview=view.preview;banner.hidden=!preview;
 previewInspector.hidden=!preview;
 inspector.setAttribute('aria-label',preview?'比較案の情報（プレビュー）':inspectorLabel||'選択した機器の設定');
 document.body.classList.toggle('pw-previewing',!!preview);
 if(!preview)return;
 const card=currentCard(view),isReport=preview.kind==='report',historical=!isReport&&preview.conditionsMatch===false,failed=!!preview.failed;
 const previewName=card?description(card)+' / '+card.id:preview.candidateId||'保存した結果';
 banner.dataset.historical=String(historical||isReport);banner.setAttribute('aria-busy',String(!!preview.loading));
 text(el('pwPreviewTitle'),failed?'プレビューを開けませんでした':preview.loading?'比較案をプレビューする準備中':isReport?'保存した結果をプレビュー中':'比較案をプレビュー中');
 text(el('pwPreviewDescription'),`${previewName}。${failed?'保存した地図を表示できませんでした。作業中の配置は保持しています。':preview.loading?'保存した評価を読み込んでいます。作業中の配置は保持しています。':isReport?'結果JSONに保存された配置・経路を表示しています。現在案との条件の一致は確認していません。':historical?'現在案とは前提が異なるため、保存時の配置・条件で表示しています。':'作業中の配置を保持したまま、評価した設備と経路を表示しています。'}`);
 text(el('pwPreviewReason'),preview.reason||(preview.loading?'評価結果を読み込んでいます。':isReport?'保存した結果の参照表示です。この結果を作業中の案へ採用することはできません。':historical?'この条件では現在案へ採用できません。保存時の条件で設計を開くか、作業中の案へ戻って比較し直してください。':'ここでは機器を編集できません。採用すると作業中の案になり、「元に戻す」で採用前へ戻せます。'));
 text(el('pwPreviewInspectorTitle'),isReport?'保存した結果の情報':'比較案の情報');
 text(el('pwPreviewInspectorName'),previewName);
 text(el('pwPreviewInspectorState'),failed?'地図を表示できませんでした。作業中の案へ戻るか、もう一度「地図で比較」を選んでください。':preview.loading?'評価結果を読み込んでいます。':isReport?'現在の条件との一致は未確認です。保存した結果を読み取り専用で表示しています。':historical?'保存時の配置・条件です。作業中の案とは前提が異なります。':card?.state==='meets_model_conditions'?'指定したモデル上の条件を満たした案です。':card?'条件未達の診断候補です。この案は採用できません。':'保存された評価を読み取り専用で表示しています。');
 text(el('pwPreviewInspectorEquipment'),card?formatNames(view,card.installed||[]):'保存した地図で配置を確認してください。');
 text(el('pwPreviewInspectorNote'),`${isReport?'保存した結果の参照表示です。':'採用前の比較表示です。'}作業中の機器設定は保持しています。地図の上の「作業中の案に戻る」で編集に戻れます。`);
 const metrics=el('pwPreviewInspectorMetrics');metrics.replaceChildren();metrics.hidden=!card;
 if(card){metric(metrics,'追加候補の採用',number(card.siteCount??card.site_count,0,' 台'));metric(metrics,'収集サンプル',number(card.metrics?.delivered_samples,0)+' / '+number(card.metrics?.generated_samples,0));metric(metrics,'最大遅延',number(card.metrics?.max_delay_s,3,' 秒'));metric(metrics,'電波使用時間',number(card.metrics?.airtime_s,3,' 秒'));}
 el('pwPreviewExit').disabled=!!view.busy&&!preview.loading;
 el('pwPreviewAdopt').disabled=!!view.busy||!!preview.loading||failed||isReport||!preview.canAdopt;
 el('pwPreviewAdopt').textContent=view.adopting?'採用中…':'この案を採用';
}
function render(view={}){
 lastView=view;
 if(typeof view.open==='boolean')opened=view.open;
 panel.hidden=!opened;entry.setAttribute('aria-expanded',String(opened));entry.disabled=!view.ready||!!view.busy;
 const cards=Array.isArray(view.cards)?view.cards:[],summary=view.summary||{};
 let message=view.message||'';
 if(!message){
  if(view.stale)message='作業中の条件が変わっています。保存時の案として確認するか、現在の条件で比較を進めてください。';
  else if(cards.length)message='地図で案を確認し、使う案を決めてから採用します。プレビューだけでは作業中の配置は変わりません。';
  else if(view.step)message=`段階 ${view.step}：${stageNames[view.step-1]||'設計'}。条件と選択を確認しながら次へ進めます。`;
  else message='まず比較する設備候補と評価条件を選びます。計算が済むと、ここに代表案を表示します。';
 }
 text(el('pwComparisonStatus'),(typeof view.error==='string'?view.error:'')||actionError||message);
 el('pwComparisonStatus').classList.toggle('error',!!view.error||!!actionError);
 panel.dataset.stale=String(!!view.stale);
 el('pwComparisonDesign').disabled=!view.ready||!!view.busy||!!view.preview;
 text(el('pwComparisonDesign'),cards.length?'全案・段階別の判断を開く':view.step?'段階設計を続ける':'比較条件を決める');
 el('pwComparisonResume').hidden=!view.canResume;
 el('pwComparisonResume').disabled=!!view.busy;
 const scope=typeof summary.evaluated==='number'?`評価 ${summary.evaluated} / ${summary.planned??summary.evaluated} 案、未評価 ${summary.unevaluated??0} 案、条件達成 ${summary.meets_model_conditions??0} 案。代表 ${cards.length} 案を表示しています。`:'候補の生成・評価は、各段階の操作で実行します。';
 text(el('pwComparisonScope'),scope);
 el('pwComparisonEmpty').hidden=cards.length>0;
 text(el('pwComparisonEmpty'),view.busy?'比較の処理中です。':view.stale?'現在の条件での代表案はまだありません。':view.step===6?'評価した範囲に表示できる代表案がありません。前の段階へ戻り、条件や候補を確認してください。':'設備候補 → 接続性 → 流量・容量 → 時間評価の順に、人間が残す案を選びます。');
 const conditions=Array.isArray(view.conditions)?view.conditions:[];
 el('pwComparisonConditions').hidden=!conditions.length;
 const list=el('pwComparisonConditionsList'),conditionKey=JSON.stringify(conditions);
 if(list.dataset.content!==conditionKey){list.replaceChildren(...conditions.map(value=>make('li',value)));list.dataset.content=conditionKey;}
 renderCards(view);renderPreview(view);
}
window.AFPComparison={render,open,close};
render(typeof api.comparisonState==='function'?api.comparisonState():{ready:false});
})();
