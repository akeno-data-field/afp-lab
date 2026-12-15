/* Link Design V0.1: frozen single-link predictions, explicit adoption only. */
(() => {
'use strict';
const el=id=>document.getElementById(id), env=window.AFPEnvironment;
const panel=document.createElement('section');panel.id='ldPanel';panel.className='panel';
panel.innerHTML=`<div class="body">
<p class="small">固定局アンテナ高（地面DEMからの高さ、AGL）を変え、指定地点との通信マージンを比較します。未校正の対称リンク予測です。通信成功率や実際の通信を保証するものではありません。</p>
<p id="ldBasis" class="small"></p><p id="ldSource"></p>
<div class="coverage-actions"><button type="button" id="ldPick">地図で通信したい地点を選ぶ</button><button type="button" id="ldCancelPick" hidden>地点選択を中止</button></div><p id="ldTarget" role="status" aria-live="polite"></p>
<fieldset id="ldInputs"><div class="coverage-controls"><label>通信プロファイル<select id="ldRadio"></select></label><label>受信アンテナ高 (m AGL)<input id="ldRx" type="number" min="0.1" max="100" step="0.1"></label><label>目標マージン (dB)<input id="ldMargin" type="number" min="0" max="40" step="0.1"></label></div>
<p id="ldModel" class="small"></p><h3>探索する固定局アンテナ高 (AGL)</h3><div class="coverage-controls"><label>下限 (m)<input id="ldMin" type="number" min="0.1" max="100" step="0.1"></label><label>上限 (m)<input id="ldMax" type="number" min="0.1" max="100" step="0.1"></label><label>刻み (m)<input id="ldStep" type="number" min="0.1" max="100" step="0.1" value="0.5"></label></div><p id="ldCount" class="small"></p><button type="button" class="primary" id="ldRun">通信条件を探索する</button></fieldset>
<p id="ldStatus" role="status" aria-live="polite" class="status"></p>
<div id="ldResult" hidden><h3>探索結果（保存条件）</h3><p id="ldResultBasis" class="small"></p><p id="ldSummary"></p><p id="ldBaseline" class="small"></p><p id="ldResultWarning" class="small"></p><svg id="ldChart" viewBox="0 0 600 250" role="img" aria-label="アンテナ高さと通信マージン" style="width:100%;background:#f8faf8"></svg><p class="small">点は評価した候補。破線は目標。未知の点では線をつなぎません。表の「断面」を選ぶと同じ保存条件で詳細を復元します。</p>
<div style="max-height:25rem;overflow:auto"><table><thead><tr><th>固定局高 (m)</th><th>RSSI (dBm)</th><th>余裕 (dB)</th><th>判定</th><th>断面</th></tr></thead><tbody id="ldRows"></tbody></table></div>
<p id="ldDetailStatus" role="status" aria-live="polite" class="small"></p><svg id="ldProfile" viewBox="0 0 600 225" style="width:100%;background:#f8faf8" hidden></svg><p id="ldGeometry" class="small"></p>
<div class="coverage-actions"><button type="button" id="ldAdopt" disabled>目標を満たす最小探索高をFieldに反映</button><button type="button" id="ldSave">探索結果JSONを保存</button></div><p id="ldAdoptNote" class="small"></p><p id="ldDirectory" class="small"></p></div></div>`;
window.AFPTools.registerLinkDesign(panel);
const direct=document.createElement('button');direct.id='pwLinkDesign';direct.type='button';direct.textContent='指定地点との通信条件を調べる';el('pwViewCoverage').after(direct);
const fromGrid=document.createElement('button');fromGrid.id='mrLinkDesign';fromGrid.type='button';fromGrid.textContent='この地点との通信条件を調べる';el('mrPoint').after(fromGrid);
const canvas=document.createElement('canvas');canvas.className='coverage-layer';canvas.style.zIndex='3';canvas.style.pointerEvents='none';map.insertBefore(canvas,overlay);
let source=null,target=null,frozen=null,profiles=[],result=null,directBasis=null,picking=false,running=false,detailSerial=0,generation=0;
const active=()=>window.AFPTools.current()==='link-design';
const num=id=>el(id).valueAsNumber;
const format=(value,d=1)=>Number.isFinite(value)?value.toFixed(d):'—';
const status=(text,error=false)=>{el('ldStatus').textContent=text;el('ldStatus').className='status'+(error?' error':'');};
const profileLabel=p=>`${p.technology} / ${p.id} / ${p.settings.frequency_mhz} MHz`;
function search(){return {min_m:num('ldMin'),max_m:num('ldMax'),step_m:num('ldStep'),target_margin_db:num('ldMargin')};}
function candidateCount(){const s=search();if(![s.min_m,s.max_m,s.step_m].every(Number.isFinite)||s.min_m<.1||s.max_m>100||s.max_m<s.min_m||s.step_m<.1||s.step_m>100)return 0;const t=(s.max_m-s.min_m)/s.step_m;return Math.ceil(t-1e-9)+1;}
function currentSource(){return cfg?.nodes.find(n=>n.id===source?.id);}
function sameSource(){const n=currentSource();return !!n&&n.lat===source.lat&&n.lon===source.lon&&(n.antenna_m??2)===source.antenna_m;}
function chosenProfile(){return profiles.find(p=>p.id===el('ldRadio').value);}
function liveDesignBasis(profile){
 const c=env.preparePrediction(cfg,[profile]),p=c.planner||{};
 return env.stable([c.geography.origin_lat,c.geography.origin_lon,num('step'),profile,
   env.activeInput(c,[profile]),p.environment_source_id??null,p.environment_quality_policy??null,
   p.environment_classification_sources??null,p.environment_cache_consent??null,p.environment_regional_snapshot?.snapshot_sha256??null]);
}
function currentPlanMatches(p){try{
 const n=currentSource(),profile=window.AFPCoverage.overlayContext().profiles.find(q=>q.id===p.radio_profile.id);
 if(!n||!sameSource()||!profile||env.stable(profile.settings)!==env.stable(p.settings)||cfg.geography.origin_lat!==p.origin_lat||cfg.geography.origin_lon!==p.origin_lon||num('step')!==p.profile_step_m)return false;
 // Direct searches resolve a request-local revision. Adoption changes only AGL,
 // and is allowed only while the original Field inputs remain unchanged.
 if(result.report.input_basis==='current_field'&&directBasis!==null)return liveDesignBasis(profile)===directBasis;
 return env.stable(env.activeInput(env.preparePrediction(cfg,[profile]),[profile]))===env.stable(env.activeInput(env.unwrapField(result.report.field_document),[p.radio_profile]));
 }catch(_){return false;}}
function update(){
 const n=candidateCount(),valid=n>0&&n<=201&&Number.isFinite(num('ldRx'))&&num('ldRx')>=.1&&num('ldRx')<=100&&Number.isFinite(num('ldMargin'))&&num('ldMargin')>=0&&num('ldMargin')<=40;
 el('ldCount').textContent=n?`${n}候補（最大201）。現在高が範囲・刻みの外なら比較用に1回追加。上限も評価します。`:'探索範囲と刻みを確認してください。';
 el('ldInputs').disabled=running;el('ldRadio').disabled=!!frozen||running;el('ldRun').disabled=running||busy||!source||!target||!chosenProfile()||!valid||(!frozen&&!sameSource());
 el('ldPick').disabled=running||busy||!!frozen||!source;el('ldCancelPick').hidden=!picking;
 const basis=frozen?'到達マップの保存条件を使用（格子中心）。現在のField設定とは独立。':'現在のFieldの環境・無線条件を使用し、必要なデータを経路周辺で準備します。地図の事前計算は不要。';
 el('ldBasis').textContent=basis;
 el('ldSource').textContent=source?`N${source.id} ${source.label||''} / 基準高さ ${format(source.antenna_m)} m AGL`: '固定局を選択してください。';
 el('ldTarget').textContent=target?`通信対象：${target.lat.toFixed(6)}, ${target.lon.toFixed(6)}${frozen?'（格子中心）':''}`:picking?'地図をクリックしてください。':'通信したい地点を地図で選択してください。';
 el('ldModel').textContent=source?env.summary(frozen?.plan??cfg):'';
 if(result){const p=result.report.plan, m=result.report.summary.minimum_height_m, match=currentPlanMatches(p);el('ldAdopt').disabled=running||busy||m==null||!match||m===p.source.antenna_m||result.report.summary.lower_unknown_count>0;el('ldAdoptNote').textContent=m==null?'目標を満たした候補がありません。':result.report.summary.lower_unknown_count>0?'より低い候補に不明があるため、最小高と断定せず自動反映を無効にしています。':!match?'現在のFieldまたは無線・環境条件が保存条件と異なります。反映するには現在条件で再探索してください。':m===p.source.antenna_m?'現在高と同じです。':`反映候補：${format(p.source.antenna_m)} → ${format(m)} m AGL。保存済みの計算・実測は変更しません。${result.report.input_basis==='current_field'?'探索用の環境リビジョンは結果に記録し、Fieldの環境設定は変更しません。次回の到達範囲では対象範囲のデータを準備します。':''}`;}
 direct.disabled=busy||editingBlocked()||selected==null;fromGrid.disabled=busy||running;
}
function clearResult(){result=null;directBasis=null;detailSerial++;el('ldResult').hidden=true;el('ldProfile').setAttribute('hidden','');el('ldGeometry').textContent='';el('ldDetailStatus').textContent='';}
function stopPick(){if(!picking)return;picking=false;map.classList.remove('placing');el('mapHint').classList.remove('active');el('mapHint').textContent='地図をドラッグして移動';update();}
function startPick(){if(!source||busy||running||frozen)return;cancelPlace();picking=true;map.classList.add('placing');el('mapHint').classList.add('active');el('mapHint').textContent='通信したい地点をクリック（Escで解除）';status('地図上の通信したい地点を選択してください。');map.scrollIntoView({block:'nearest'});update();}
function pick(pos){if(!picking||!active())return false;target={lat:pos.lat,lon:pos.lon};stopPick();clearResult();status('地点を選択しました。探索条件を設定してください。');draw();update();panel.scrollIntoView({block:'nearest'});return true;}
function open(id,point=null){
 if(busy||running||editingBlocked())return false;
 if(!point&&!applyEditor())return false;
 const node=point?point.frozen.plan.source:cfg?.nodes.find(n=>n.id===id);if(!node)return false;
 if(!window.AFPTools.open('link-design',{nodeId:node.id}))return false;
 generation++;stopPick();clearResult();frozen=point?copy(point.frozen):null;source=copy({...node,antenna_m:node.antenna_m??2});target=point?copy(point.target):null;
 const ctx=window.AFPCoverage.overlayContext();profiles=point?[copy(point.frozen.plan.radio_profile)]:copy(ctx.profiles||[]);
 const preferred=point?profiles[0]?.id:ctx.selectedProfiles?.[0]?.id;
 el('ldRadio').replaceChildren(...profiles.map(p=>new Option(profileLabel(p),p.id)));if(profiles.some(p=>p.id===preferred))el('ldRadio').value=preferred;
 el('ldRx').value=point?point.frozen.plan.receiver_antenna_m:ctx.draftReceiverAntennaM??1.5;
 el('ldMargin').value=point?point.margin:10;el('ldMin').value=source.antenna_m;el('ldMax').value=Math.min(100,source.antenna_m+10);el('ldStep').value=.5;
 status(point?'保存された到達マップの条件で高さを探索できます。':'通信したい地点を地図で選択してください。');update();draw();return true;
}
function draw(){const w=map.clientWidth,h=map.clientHeight,dpr=Math.min(2,window.devicePixelRatio||1);if(!w||!h)return;if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);if(!active()||!source||!target||!center)return;const [x1,y1]=screen(source.lat,source.lon),[x2,y2]=screen(target.lat,target.lon);ctx.strokeStyle='#355d86';ctx.lineWidth=2;ctx.setLineDash([5,4]);ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();ctx.setLineDash([]);ctx.fillStyle='#fff';ctx.beginPath();ctx.arc(x2,y2,6,0,Math.PI*2);ctx.fill();ctx.stroke();}
const beforeDraw=drawCoverage;drawCoverage=function(){beforeDraw();draw();};
const beforeRead=readConfig;readConfig=function(...args){generation++;stopPick();source=null;target=null;frozen=null;clearResult();const value=beforeRead(...args);update();draw();return value;};
const beforeBusy=setBusy;setBusy=function(value){beforeBusy(value);update();};
const beforeRefresh=refresh;refresh=function(){const value=beforeRefresh();update();return value;};
new MutationObserver(()=>{if(!active())stopPick();draw();update();}).observe(el('plannerWorkspace'),{attributes:true,attributeFilter:['data-tool']});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&picking){stopPick();event.preventDefault();}},true);
async function run(){
 if(running||busy||el('ldRun').disabled)return;
 let req,config=null,basis=null;const radio=copy(chosenProfile()),snapshot=generation;
 try{
  if(frozen)req={frozen:copy(frozen),receiver_antenna_m:num('ldRx'),search:search()};
  else{
   if(!sameSource())throw Error('固定局の条件が変更されました。機器から開き直してください。');
   config=env.preparePrediction(makeConfig(false),[radio]);basis=liveDesignBasis(radio);
   req={source_id:source.id,target:copy(target),radio_profile:radio,receiver_antenna_m:num('ldRx'),search:search()};
  }
 }
 catch(e){status(e.message,true);return;}
 running=true;clearResult();setBusy(true);status('個別通信経路を探索中です。進捗パネルから中止できます。');update();
 try{
  if(config){
   status('通信経路周辺の環境データを準備しています…');
   config=await window.AFPEnvironmentUI.prepareCoverage(config,{source_id:req.source_id,target:req.target},[radio],{applyToField:false});
   if(snapshot!==generation)return;
   if(!sameSource()||liveDesignBasis(radio)!==basis)throw Error('環境データ準備中に条件が変わりました。再実行してください。');
   env.requireReady(config,[radio],{sourceIds:[req.source_id],receiver:true});
   window.AFPEnvironmentUI.requireAvailable(config);
   req.config=env.encodeField(config);
  }
  const response=await window.AFPCalculation.pointPost('/api/link-design',req,token,{isCurrent:()=>snapshot===generation,onWait:()=>status('前の計算が終了するまで待機中です。'),onStart:()=>status('個別通信経路を探索中です。進捗パネルから中止できます。')});if(!response||snapshot!==generation)return;directBasis=basis;result=response;renderResult();status('探索結果を保存しました。');}
 catch(e){if(snapshot===generation)status(e.message,true);}
 finally{running=false;setBusy(false);update();}
}
function renderResult(){
 const r=result.report,s=r.summary,b=r.baseline,p=r.plan;
 el('ldResult').hidden=false;el('ldResultBasis').textContent=`${r.input_basis==='frozen_coverage'?'保存マップ':'実行時Field'} / N${p.source.id} ${p.source.label} / ${profileLabel(p.radio_profile)} / ${env.summary(p)} / 受信高 ${format(r.target.antenna_m)} m / 目標 ${format(r.search.target_margin_db)} dB${r.coverage_reference&&r.coverage_reference.receiver_height_m!==r.target.antenna_m?'（保存マップの受信高 '+format(r.coverage_reference.receiver_height_m)+' m から変更）':''}`;
 el('ldSummary').textContent=s.state==='met'?`目標を満たす最小評価高：${format(s.minimum_height_m)} m AGL（${format(s.minimum_margin_db)} dB、基準高から ${format(s.minimum_height_m-p.source.antenna_m)} m）`:s.state==='indeterminate'?'目標を満たした候補なし。一部または全部が不明のため、探索範囲での不成立を確定できません。':'指定した探索候補では目標未達。固定局移設・中継局・受信局の条件も検討してください。';
 el('ldBaseline').textContent=`基準高 ${format(b.height_m)} m：${b.state==='ok'?format(b.margin_db)+' dB / RSSI '+format(b.rssi_dbm)+' dBm':env.reasonLabel(b.reason)}。最大評価マージン ${format(s.best_margin_db)} dB（${format(s.best_height_m)} m）。`;
 el('ldResultWarning').textContent=`評価 ${s.known_count} / 不明 ${s.unknown_count} / 目標達成 ${s.met_count}。最小値は離散候補内の値です。${s.lower_unknown_count?' より低い候補に不明が '+s.lower_unknown_count+' 件あり、真の最小条件は確定できません。':''}`;
 el('ldRows').replaceChildren();
 const add=(row,index,baseline=false)=>{const tr=document.createElement('tr'),ok=row.state==='ok';for(const v of [`${format(row.height_m,3).replace(/\.?0+$/,'')}${baseline?'（基準）':''}`,format(row.rssi_dbm),format(row.margin_db),ok?(row.margin_db>=r.search.target_margin_db?'目標達成':row.margin_db>=0?'余裕不足':'感度未満'):env.reasonLabel(row.reason)]){const td=document.createElement('td');td.textContent=v;tr.append(td);}const td=document.createElement('td'),btn=document.createElement('button');btn.type='button';btn.textContent='断面';btn.disabled=!ok;btn.onclick=()=>detail(index,row);td.append(btn);tr.append(td);el('ldRows').append(tr);};
 if(!r.candidates.some(row=>row.height_m===b.height_m))add(b,'baseline',true);r.candidates.forEach((row,i)=>add(row,i,row.height_m===b.height_m));
 chart(r);el('ldDirectory').textContent='保存先：'+result.directory;update();
 const chosen=s.minimum_height_m??s.best_height_m,index=r.candidates.findIndex(row=>row.height_m===chosen);if(index>=0)el('ldDetailStatus').textContent='表またはグラフから断面を選択してください。';
}
function chart(r){const svg=el('ldChart'),ns='http://www.w3.org/2000/svg',L=52,R=580,T=24,B=204;svg.replaceChildren();const add=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;svg.append(n);return n;};
 const points=r.candidates, known=points.filter(row=>row.state==='ok'), goal=r.search.target_margin_db;let lo=Math.min(goal,0,...known.map(row=>row.margin_db)),hi=Math.max(goal,0,...known.map(row=>row.margin_db));lo=Math.floor((lo-2)/5)*5;hi=Math.ceil((hi+2)/5)*5;if(lo===hi)hi+=5;const x=h=>r.search.max_m===r.search.min_m?(L+R)/2:L+(h-r.search.min_m)/(r.search.max_m-r.search.min_m)*(R-L),y=m=>B-(m-lo)/(hi-lo)*(B-T);
 for(let i=0;i<=4;i++){const m=lo+(hi-lo)*i/4;add('line',{x1:L,x2:R,y1:y(m),y2:y(m),stroke:'#d8e2d9'});add('text',{x:L-5,y:y(m)+4,'text-anchor':'end','font-size':11,fill:'#46584d'},format(m));}
 add('line',{x1:L,x2:R,y1:y(goal),y2:y(goal),stroke:'#38855c','stroke-dasharray':'5 4'});add('text',{x:R,y:y(goal)-6,'text-anchor':'end','font-size':11,fill:'#38855c'},`目標 ${goal} dB`);
 add('line',{x1:L,x2:R,y1:B,y2:B,stroke:'#61746a'});add('line',{x1:L,x2:L,y1:T,y2:B,stroke:'#61746a'});
 for(let i=0;i<=4;i++){if(i>0&&r.search.max_m===r.search.min_m)break;const h=r.search.min_m+(r.search.max_m-r.search.min_m)*i/4;add('text',{x:x(h),y:B+17,'font-size':11,'text-anchor':'middle',fill:'#46584d'},format(h));}
 let previous=null;points.forEach((row,i)=>{if(row.state!=='ok'){previous=null;add('line',{x1:x(row.height_m),x2:x(row.height_m),y1:B-5,y2:B,stroke:'#a97535','stroke-width':2});return;}if(previous)add('line',{x1:x(previous.height_m),y1:y(previous.margin_db),x2:x(row.height_m),y2:y(row.margin_db),stroke:'#477eaf','stroke-width':1.8});const c=add('circle',{cx:x(row.height_m),cy:y(row.margin_db),r:3.5,fill:row.margin_db>=goal?'#36845b':'#477eaf',tabindex:0,role:'button','aria-label':`${row.height_m} m, ${row.margin_db} dB の断面`});c.style.cursor='pointer';c.onclick=()=>detail(i,row);c.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();detail(i,row);}};previous=row;});
 add('text',{x:12,y:14,'font-size':11,fill:'#46584d'},'dB');add('text',{x:(L+R)/2,y:246,'text-anchor':'middle','font-size':12,fill:'#46584d'},'固定局アンテナ高 (m AGL)');
}
async function detail(index,row){if(!result||row.state!=='ok')return;const snapshot=result,s=++detailSerial;el('ldProfile').setAttribute('hidden','');el('ldGeometry').textContent='';el('ldDetailStatus').textContent=`${format(row.height_m)} m AGL の断面を復元中…`;
 try{const response=await window.AFPCalculation.pointPost('/api/link-design/profile',{run_id:snapshot.run_id,index},token,{isCurrent:()=>s===detailSerial&&snapshot===result,onWait:()=>{if(s===detailSerial)el('ldDetailStatus').textContent='前の計算が終了するまで待機中です。';},onStart:()=>{if(s===detailSerial)el('ldDetailStatus').textContent=`${format(row.height_m)} m AGL の断面を復元中…`;}});if(!response||s!==detailSerial||snapshot!==result)return;drawCoverageProfile(response.link,el('ldProfile'));el('ldDetailStatus').textContent=`固定局 ${format(response.height_m)} m AGL / ${format(row.margin_db)} dB / 支配回折位置（モデル参照） ${format(row.obstacle_m)} m`;
 const g=response.link.physical_geometry;el('ldGeometry').textContent=g?['tx','rx'].map((k,i)=>{const v=g[k];return `${i?'受信点':'固定局'}：地面 ${format(v.ground_m)} m、DSM上面 ${format(v.surface_m)} m、アンテナ標高 ${format(v.absolute_m)} m${Number.isFinite(v.surface_m)?'（DSM上面との差 '+format(v.absolute_m-v.surface_m)+' m）':''}`;}).join(' / '):'地形モデル：地面基準のアンテナ高。';}
 catch(e){if(s===detailSerial&&snapshot===result)el('ldDetailStatus').textContent='断面を復元できません：'+e.message;}
}
function adopt(){if(!result||el('ldAdopt').disabled)return;const p=result.report.plan,m=result.report.summary.minimum_height_m;if(!currentPlanMatches(p)||m==null)return;editConfig('Link Designの固定局高さを反映',()=>{const n=currentSource();if(!n)throw Error('対象機器がありません');n.antenna_m=m;});status('高さをFieldに反映しました。到達範囲は別途再計算してください。');update();}
function save(){if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result.report,null,2)+'\n'],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='link-design-'+result.run_id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
for(const id of ['ldRadio','ldRx','ldMargin','ldMin','ldMax','ldStep'])el(id).addEventListener('input',()=>{clearResult();update();});
el('ldPick').onclick=startPick;el('ldCancelPick').onclick=stopPick;el('ldRun').onclick=run;el('ldAdopt').onclick=adopt;el('ldSave').onclick=save;
direct.onclick=()=>{if(open(selected))startPick();};fromGrid.onclick=()=>{try{const point=window.AFPCoverage.designPoint();if(!point)throw Error('格子点と通信方式を選んでください。');open(point.frozen.plan.source.id,point);}catch(e){window.AFPWorkspace.notice(e.message,true);}};
window.AFPLinkDesign={pick,open,cancelPick:stopPick};update();
})();
