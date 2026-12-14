(() => {
'use strict';
const $=id=>document.getElementById(id), text=(id,v)=>$(id).textContent=v;
let importPreview=null, restoring=false, uploading=false;
let token,overview={sources:[],datasets:[],jobs:[]},inputs=[],plan=null,draft=null,currentJob=null,initial=null,map=null,layers={},timer=null;
const origin=location.origin;
function card(host,title,body,buttons=[]){const e=document.createElement('div');e.className='row-card';const strong=document.createElement('strong');strong.textContent=title;e.append(strong);const p=document.createElement('div');p.textContent=body;e.append(p);for(const [label,fn] of buttons){const b=document.createElement('button');b.textContent=label;b.onclick=()=>guard(fn);e.append(b);}host.append(e);return e;}
function status(message,error=false){text('status',message);$('status').className=error?'warning':'';}
async function request(action,more={}){const r=await fetch('/api/environment/explorer',{method:'POST',headers:{'Content-Type':'application/json','X-AFP-Token':token},body:JSON.stringify({action,...more})});const d=await r.json();if(!r.ok)throw Error(d.error||r.statusText);return d;}
async function guard(fn){try{await fn();}catch(e){status(e.message,true);}}
function selectTab(tab){document.querySelectorAll('.tab').forEach(el=>el.hidden=el.id!==tab);document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('selected',b.dataset.tab===tab));}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>selectTab(b.dataset.tab));
function bounds(){const b=['west','south','east','north'].map(k=>$(k).valueAsNumber);if(!b.every(Number.isFinite)||b[0]>=b[2]||b[1]>=b[3])throw Error('対象範囲を指定してください');return b;}
function setBounds(b,fit=false){if(!Array.isArray(b)||b.length!==4||!b.every(Number.isFinite))return;['west','south','east','north'].forEach((k,i)=>$(k).value=b[i].toFixed(8));drawRequired();if(fit&&map)map.fitBounds([[b[1],b[0]],[b[3],b[2]]],{padding:[18,18],maxZoom:16});}
function rectangle(layer,b,color,dash='',title=''){if(!map||!Array.isArray(b)||b.length!==4||!b.every(Number.isFinite))return;const r=L.rectangle([[b[1],b[0]],[b[3],b[2]]],{color,weight:1.5,fillOpacity:.12,dashArray:dash});if(title){const node=document.createElement('span');node.textContent=title;r.bindTooltip(node);}r.addTo(layers[layer]);}
function drawRequired(){if(!map)return;layers.required.clearLayers();try{rectangle('required',bounds(),'#df704d','5 5','対象範囲');}catch(_){} }
function initMap(){if(!window.L){text('mapNotice','地図ライブラリを取得できません。座標入力とデータ一覧は利用できます。');return;}map=L.map('map').setView([36.1,138.0],6);L.tileLayer('https://maps.gsi.go.jp/xyz/std/{z}/{x}/{y}.png',{attribution:'地理院タイル',maxZoom:18}).addTo(map);for(const k of ['ground','surface','downloaded','registered','quality','required'])layers[k]=L.layerGroup().addTo(map);L.control.layers({}, {'公開DEM':layers.ground,'公開DSM':layers.surface,'取得済み':layers.downloaded,'登録済み':layers.registered,'品質':layers.quality,'対象範囲':layers.required}).addTo(map);}
function currentSource(){return overview.sources.find(s=>s.data.source_id===$('source').value);}
function sourceInfo(){const p=currentSource();const h=$('sourceInfo');h.replaceChildren();if(!p)return;const q=document.createElement('p');q.textContent=p.data.source+' / '+p.data.license;const a=document.createElement('a');a.href=p.data.license_url;a.target='_blank';a.rel='noopener noreferrer';a.textContent='提供元の条件を確認';h.append(q,a);$('profile').value=JSON.stringify(p,null,2);if(!restoring)fillMetadata(p);$('terms').checked=false;$('download').disabled=true;plan=null;text('catalog','');if(map){layers.ground.clearLayers();layers.surface.clearLayers();}}
function renderRegistered(){const host=$('datasets');host.replaceChildren();if(map){layers.registered.clearLayers();layers.quality.clearLayers();}for(const d of overview.datasets){const files=[...(d.ground_files||[]),...(d.surface_files||[])];for(const f of files)rectangle('registered',f.bounds_wgs84,'#419963','',d.label);for(const p of d.quality_report?.pairs||[]){if(p.counts&&(p.counts.inconsistent||p.counts.warning||p.counts.nodata))rectangle('quality',p.bounds_wgs84,'#c78533','3 3',`不整合 ${p.counts.inconsistent}, 要注意 ${p.counts.warning}, 欠測 ${p.counts.nodata}`);}const buttons=[['範囲を見る',()=>setBounds(d.bounds_wgs84,true)]];if(d.state==='ready')buttons.push(['現在の計画で使う',()=>apply(d)]);card(host,d.label||d.dataset_id,`${d.state} / ${d.schema||''} / ${d.revision_sha256||''}\nDEM ${(d.ground_files||[]).length} / DSM ${(d.surface_files||[]).length} / ${d.quality_policy?.id||'従来の厳格方針'}`,buttons);}if(!overview.datasets.length)text('datasets','登録データはありません。');}
function apply(d){if(!window.opener||window.opener.closed)throw Error('PlannerからExplorerを開いてください。');if(!confirm('この登録リビジョンを現在のFieldに適用します。よろしいですか？'))return;window.opener.postMessage({type:'afp-ede-apply',dataset_id:d.dataset_id,revision_sha256:d.revision_sha256},origin);status('Plannerへ適用要求を送信しました。Planner側の表示を確認してください。');}
async function reload(){const selected=$('source').value;overview=await request('overview');$('source').replaceChildren(...overview.sources.map(s=>new Option(s.data.label,s.data.source_id)));if(overview.sources.some(s=>s.data.source_id===selected))$('source').value=selected;if(!selected||!currentSource())sourceInfo();else if(!$('profile').value)sourceInfo();renderRegistered();renderClassificationLayers();renderJobs();}
function renderJobs(){const h=$('jobList');h.replaceChildren();for(const j of overview.jobs.slice(0,12)){card(h,j.op+' / '+j.state,j.message||'', [['表示',()=>watch(j.job_id)]]);}}
function renderInputs(){text('inputCount',`入力ファイル ${inputs.length}件（詳細）`);const h=$('inputs');h.replaceChildren();for(let i=0;i<inputs.length;i++){const v=inputs[i];card(h,v.name||v.input_id,v.role||'auto',[['除外',()=>{inputs.splice(i,1);if($('alignment').value==='profile_relative')$('alignment').value='';invalidate();renderInputs();}]]);}if(!inputs.length)text('inputs','まだ入力がありません。');$('inspect').disabled=!inputs.length||uploading;persist();}
function updateMetadataSummary(){const m=metadata();text('qualitySummary',$('policy').value==='strict-v1'?'品質方針：Strict':$('policy').value==='clamp-v1'?'品質方針：Clamp（標準）':'品質方針：上限付きClamp');text('metadataSummary',m.alignment_mode==='profile_relative'?`提供元の資料に基づく対応ペア限定の相対整合（絶対基準は未確認）。${m.alignment_evidence}`:m.alignment_mode?`利用者設定：${m.vertical_reference}`:'鉛直基準が未確認です。詳細を開いて根拠を確認してください。');$('metadataDetails').open ||= !m.alignment_mode; }
function invalidate(){updateMetadataSummary();draft=null;$('register').disabled=true;$('acceptPolicy').checked=false;text('review','');persist();}
function metadata(){return {dataset_id:$('datasetId').value,label:$('label').value,unit:$('unit').value,vertical_reference:$('vertical').value,alignment_mode:$('alignment').value,alignment_evidence:$('evidence').value,source:$('provenance').value,license:$('license').value};}
function qualityPolicy(){return $('policy').value==='strict-v1'?{id:'strict-v1'}:$('policy').value==='clamp-v1'?{id:'clamp-v1'}:{id:'research-clamp-v1',small_m:$('small').valueAsNumber,max_m:$('maximum').valueAsNumber,reason:$('reason').value};}
async function start(op,args){const r=await request('start',{op,args});await watch(r.job_id);}
async function watch(key){currentJob=key;clearTimeout(timer);sessionStorage.setItem('afp-ede-job',key);await poll(key);}
async function poll(key){if(currentJob!==key)return;try{const j=await request('status',{job_id:key});if(currentJob!==key)return;status(`${j.op} / ${j.state}${j.phase?' / '+j.phase:''}：${j.message||''}`,j.state==='failed');$('progress').hidden=false;if(Number.isFinite(j.fraction))$('progress').value=j.fraction;else $('progress').removeAttribute('value');$('cancel').disabled=!['running','queued'].includes(j.state);$('resume').disabled=!['failed','cancelled','interrupted'].includes(j.state);if(['queued','running','cancelling'].includes(j.state)){timer=setTimeout(()=>poll(key),700);return;}if(j.state==='complete'){let autoInspect=false;if(j.op==='query'||!wasHandled(key)){if(j.op!=='inspect'||sameInspectArgs(j.args)){autoInspect=handleResult(j.op,j.result)===true;}else{status('検査開始時と入力が変わりました。再検査してください。',true);}if(j.op!=='query')markHandled(key);}await reload();if(autoInspect&&currentJob===key){status('取得完了。対応するDEM/DSMの品質検査を開始します。');await start('inspect',inspectArgs());}}else await reload();}catch(e){status(e.message,true);}}
function handleResult(op,r){if(op==='classification'){selectTab('classification');status('分類レイヤー登録完了。Plannerで選択できます。');}if(op==='query'){plan=r;renderCatalog();}if(op==='download'){const clean=!inputs.length;inputs=[...new Map([...inputs,...r.inputs].map(v=>[v.input_id+'|'+v.role,v])).values()];invalidate();renderInputs();if(clean&&r.review_metadata){setMetadata(r.review_metadata,qualityPolicy());$('metadataDetails').open=false;$('qualityDetails').open=false;updateMetadataSummary();persist();}else if(clean){fillMetadata(r.profile);$('metadataDetails').open=true;}else{$('alignment').value='';updateMetadataSummary();persist();}selectTab('import');if(map)for(const a of plan?.catalog?.assets||[])rectangle('downloaded',a.bounds,'#419963','2 3',a.asset_id);status(`取得 ${r.downloaded} / 再利用 ${r.reused}。${clean&&r.review_metadata?'選択中の方針で品質検査を行います。':'基準を確認して品質検査へ進んでください。'}`);return clean&&!!r.review_metadata;}if(op==='inspect'){draft=r;renderReview();persist();selectTab('import');}if(op==='register'){invalidate();selectTab('registered');status('登録完了。登録済みデータから範囲確認・適用できます。');}}
function renderCatalog(){const h=$('catalog');h.replaceChildren();if(map){layers.ground.clearLayers();layers.surface.clearLayers();}const a=plan.catalog.assets;const pairs=new Map();for(const x of a){const set=pairs.get(x.asset_id)||new Set();set.add(x.role);pairs.set(x.asset_id,set);rectangle(x.role,x.bounds,x.role==='ground'?'#4483af':'#9262be','3 3',`${x.role}: ${x.asset_id}`);}card(h,`取得候補 ${a.length}件`, `DEM ${a.filter(x=>x.role==='ground').length} / DSM ${a.filter(x=>x.role==='surface').length} / 両方のID ${[...pairs.values()].filter(s=>s.size===2).length}。サイズ未確認 ${plan.unknown_size_count} 件。配布索引の完全性は未保証です。`);for(const w of plan.catalog.warnings)card(h,'索引取得の注意',w);$('download').disabled=!$('terms').checked||!a.length;}
function renderReview(){const r=draft,h=$('review');h.replaceChildren();card(h,`${r.ground_count} DEM / ${r.surface_count} DSM`,r.ready?'品質結果と高さの根拠を確認してください。登録は明示的な同意が必要です。':r.issue||'情報不足');if(r.quality_report){const q=r.quality_report;const table=document.createElement('table');for(const [k,v] of Object.entries(q.counts)){const tr=document.createElement('tr'),td=document.createElement('td'),num=document.createElement('td');td.textContent=({valid:'有効',nodata:'欠測',normal:'通常',roundoff:'丸め',small:'小差分補正',warning:'要注意補正',inconsistent:'局所不整合'})[k]||k;num.textContent=v.toLocaleString('ja-JP');tr.append(td,num);table.append(tr);}h.append(table);card(h,'検査範囲',`最大逆転 ${q.max_negative_difference_m.toFixed(3)}m / 同一グリッド検査 ${q.complete?'完了':'一部のみ（異なるグリッド・上限）'}`);if(map)for(const p of q.pairs||[]){if(p.counts&&(p.counts.inconsistent||p.counts.warning||p.counts.nodata))rectangle('quality',p.bounds_wgs84,'#c78533','3 3','ドラフト品質（図郭単位）');}}for(const f of r.ground_files||[])rectangle('registered',f.bounds_wgs84,'#419963','3 3','ドラフトDEM');for(const f of r.surface_files||[])rectangle('registered',f.bounds_wgs84,'#419963','3 3','ドラフトDSM');$('register').disabled=!r.ready||!$('acceptPolicy').checked;}
function fillMetadata(p=currentSource()){if(!p)return;const d=p.data;$('datasetId').value=d.source_id;$('label').value=d.label;$('unit').value='m';$('vertical').value=d.vertical_reference;$('evidence').value=d.alignment_evidence;$('alignment').value='';$('provenance').value=d.source;$('license').value=d.license+' / '+d.license_url;invalidate();}
$('reload').onclick=()=>guard(reload);$('source').onchange=sourceInfo;$('terms').onchange=()=>{$('download').disabled=!plan?.catalog?.assets?.length||!$('terms').checked;};$('viewport').onclick=()=>guard(()=>{if(!map)throw Error('地図が利用できません');const b=map.getBounds();setBounds([b.getWest(),b.getSouth(),b.getEast(),b.getNorth()]);});$('fit').onclick=()=>guard(()=>setBounds(bounds(),true));$('initialArea').onclick=()=>guard(()=>{if(!initial)throw Error('Plannerの対象範囲はまだありません');setBounds(initial,true);});for(const k of ['west','south','east','north'])$(k).onchange=drawRequired;
$('query').onclick=()=>guard(()=>start('query',{source_id:$('source').value,bounds:bounds()}));$('download').onclick=()=>guard(()=>{if(!plan||!$('terms').checked)throw Error('取得条件を確認してください');if(inputs.length){if(!confirm('現在の入力一覧を今回の取得データに置き換えますか？ 保存済みのデータや取得ファイルは削除しません。'))return;inputs=[];invalidate();renderInputs();}return start('download',{plan_id:plan.plan_id,plan_sha256:plan.plan_sha256,accept_terms:true});});
$('upload').onclick=()=>guard(async()=>{if(uploading)return;const fs=[...$('file').files];if(!fs.length)throw Error('ファイルを選択してください');uploading=true;$('upload').disabled=true;$('file').disabled=true;$('inspect').disabled=true;if($('alignment').value==='profile_relative')$('alignment').value='';invalidate();try{for(const f of fs){status('アップロード中：'+f.name);const r=await fetch('/api/environment/uploads',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-AFP-Token':token,'X-AFP-Filename':encodeURIComponent(f.name)},body:f});const d=await r.json();if(!r.ok)throw Error(d.error);inputs.push({input_id:d.input_id,name:d.name,role:$('role').value});renderInputs();}status('ファイル取得完了');}finally{uploading=false;$('upload').disabled=false;$('file').disabled=false;$('file').value='';renderInputs();}});$('file').onchange=()=>{if($('file').files.length)$('upload').click();};$('clearInputs').onclick=()=>{inputs=[];if($('alignment').value==='profile_relative')$('alignment').value='';invalidate();renderInputs();};$('fillMetadata').onclick=()=>fillMetadata();$('policy').onchange=()=>{$('research').hidden=$('policy').value!=='research-clamp-v1';invalidate();};for(const k of ['datasetId','label','unit','vertical','alignment','evidence','provenance','license','small','maximum','reason'])$(k).oninput=invalidate;$('inspect').onclick=()=>guard(()=>{if(!inputs.length||uploading)throw Error('入力を追加してから検査してください');invalidate();return start('inspect',inspectArgs());});$('acceptPolicy').onchange=()=>{$('register').disabled=!draft?.ready||!$('acceptPolicy').checked;};$('register').onclick=()=>guard(()=>{if(!draft?.ready||!$('acceptPolicy').checked)throw Error('方針を確認してください');return start('register',{draft_id:draft.draft_id,accept_policy:true});});
$('validate').onclick=()=>guard(async()=>{await request('validate_profile',{profile:JSON.parse($('profile').value)});status('Profile形式確認完了（配信先への接続確認は索引検索で行います）');});$('saveProfile').onclick=()=>guard(async()=>{await request('save_profile',{profile:JSON.parse($('profile').value)});await reload();status('利用者Profileとして保存しました');});$('exportProfile').onclick=()=>guard(()=>{const p=JSON.parse($('profile').value);const u=URL.createObjectURL(new Blob([JSON.stringify(p,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download=(p.data?.source_id||'source')+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);});$('profileFile').onchange=()=>guard(async()=>{const f=$('profileFile').files[0];if(!f||f.size>256000)throw Error('Profile JSONのサイズを確認してください');$('profile').value=JSON.stringify(JSON.parse(await f.text()),null,2);});$('cancel').onclick=()=>guard(()=>request('cancel',{job_id:currentJob}));$('resume').onclick=()=>guard(async()=>{await request('resume',{job_id:currentJob});await watch(currentJob);});
// Import settings and tab-local draft recovery. No server write or network
// request occurs on paste. Preview uses the same local schema validation.
const draftKey='afp-ede-import-state-v1';
const handledKey='afp-ede-handled-jobs-v1';
let handled=new Set();
try{handled=new Set(JSON.parse(sessionStorage.getItem(handledKey)||'[]'));}catch(_){}
function wasHandled(key){return handled.has(key);}
function markHandled(key){handled.add(key);try{sessionStorage.setItem(handledKey,JSON.stringify([...handled].slice(-100)));}catch(_){}}
function inspectArgs(){return {inputs:inputs.map(({input_id,role})=>({input_id,role})),metadata:metadata(),quality_policy:qualityPolicy()};}
function sameInspectArgs(args){
  const stable=v=>v&&typeof v==='object'?(Array.isArray(v)?v.map(stable):Object.fromEntries(Object.keys(v).sort().filter(k=>v[k]!==undefined).map(k=>[k,stable(v[k])]))):v;
  return JSON.stringify(stable(args))===JSON.stringify(stable(inspectArgs()));
}
const metaFields={dataset_id:'datasetId',label:'label',unit:'unit',vertical_reference:'vertical',alignment_mode:'alignment',alignment_evidence:'evidence',source:'provenance',license:'license'};
function setMetadata(m,q){
  for(const [key,id] of Object.entries(metaFields))$(id).value=m[key]??'';
  $('policy').value=q.id;$('research').hidden=q.id!=='research-clamp-v1';
  $('small').value=q.small_m??.1;$('maximum').value=q.max_m??.5;$('reason').value=q.reason??'';updateMetadataSummary();
}
function persist(){
  if(restoring)return;
  try{sessionStorage.setItem(draftKey,JSON.stringify({version:1,source:$('source').value,inputs,metadata:metadata(),quality:qualityPolicy(),draft,importJSON:$('importDraftJSON').value}));}catch(_){/* Storage unavailable: live state remains intact. */}
}
function restoreDraft(){
  try{
    const v=JSON.parse(sessionStorage.getItem(draftKey)||'null');
    if(!v||v.version!==1||!Array.isArray(v.inputs)||!v.metadata||!v.quality){fillMetadata();return;}
    if(overview.sources.some(p=>p.data.source_id===v.source)){$('source').value=v.source;sourceInfo();}
    else {fillMetadata();return;}
    inputs=v.inputs.filter(x=>x&&/^[0-9a-f]{32}$/.test(x.input_id)&&['ground','surface','auto',undefined].includes(x.role));
    setMetadata(v.metadata,v.quality);draft=v.draft||null;$('importDraftJSON').value=typeof v.importJSON==='string'?v.importJSON:'';
    $('acceptPolicy').checked=false;$('terms').checked=false;$('register').disabled=true;
    if(draft?.draft_id&&/^[0-9a-f]{32}$/.test(draft.draft_id))renderReview();else draft=null;
  }catch(_){inputs=[];draft=null;fillMetadata();}
}
function currentDraftJSON(){
  const m=metadata(),q=qualityPolicy();
  // Evidence remains scoped to this data; do not export any acceptance.
  let evidence=m.alignment_evidence.replace(/^\[This pair set only; absolute reference unverified\] /,'');
  return {format:'afp-ede-import-draft',schema_version:1,source_profile_id:$('source').value,dataset:{id:m.dataset_id,label:m.label,roles:['ground','surface'],height_unit:m.unit,
    vertical_reference:{mode:['relative','profile_relative'].includes(m.alignment_mode)?'relative_same_product':m.alignment_mode==='documented'?'documented':'unverified',absolute_reference_verified:m.alignment_mode==='documented',scope:'this_pair_set_only',evidence,reference:m.vertical_reference},
    quality_policy:q.id==='strict-v1'?{mode:'strict'}:q.id==='clamp-v1'?{mode:'clamp'}:{mode:'research_clamp',small_difference_m:q.small_m,max_correction_m:q.max_m,reason:q.reason}},confirmations:{reviewed:false,license_accepted:false}};
}
function clearPreview(){importPreview=null;$('applyImport').disabled=true;text('importDiff','');persist();}
$('importDraftJSON').oninput=clearPreview;
$('importDraftFile').onchange=()=>guard(async()=>{
  const f=$('importDraftFile').files[0];if(!f||f.size>200000)throw Error('設定JSONは200 KB以下にしてください');
  $('importDraftJSON').value=(await f.text()).replace(/^\ufeff/,'');clearPreview();
});
$('previewImport').onclick=()=>guard(async()=>{
  clearPreview();const sourceText=$('importDraftJSON').value;
  const preview=await request('preview_import',{draft:JSON.parse(sourceText)});
  if(sourceText!==$('importDraftJSON').value)return;
  const changes=[];const before=metadata(),q=qualityPolicy();
  for(const [k,v] of Object.entries(preview.metadata))if(before[k]!==v)changes.push(`${k}: ${before[k]||'(未設定)'} → ${v||'(未設定)'}`);
  if(JSON.stringify(q)!==JSON.stringify(preview.quality_policy))changes.push('quality_policy: '+JSON.stringify(q)+' → '+JSON.stringify(preview.quality_policy));
  if($('source').value!==preview.source_profile_id)changes.push('source_profile_id: '+$('source').value+' → '+preview.source_profile_id);
  text('importDiff',(changes.length?changes.join('\n'):'入力欄との差分なし')+'\n\n確認が必要：'+preview.needs_review.join(' / ')+'\n規約同意・確認状態は復元しません。');
  importPreview={preview,sourceText};$('applyImport').disabled=false;
});
$('applyImport').onclick=()=>guard(()=>{
  if(!importPreview||importPreview.sourceText!==$('importDraftJSON').value)throw Error('設定をレビューしてください');
  const p=importPreview.preview;
  if(!overview.sources.some(s=>s.data.source_id===p.source_profile_id))throw Error('提供元Profileを更新してください');
  if(!confirm('差分を入力欄に反映しますか？ 取得・検査・登録は行いません。'))return;
  $('source').value=p.source_profile_id;sourceInfo();setMetadata(p.metadata,p.quality_policy);invalidate();clearPreview();status('設定反映完了。入力ファイルと基準・品質・利用条件を確認してください。');
});
$('copyImport').onclick=()=>guard(async()=>{const raw=JSON.stringify(currentDraftJSON(),null,2);$('importDraftJSON').value=raw;clearPreview();if(navigator.clipboard?.writeText){try{await navigator.clipboard.writeText(raw);status('設定をコピーしました');return;}catch(_){}}$('importDraftJSON').focus();$('importDraftJSON').select();status('設定を選択しました。Ctrl+Cでコピーしてください。');});
$('saveImport').onclick=()=>guard(()=>{const u=URL.createObjectURL(new Blob([JSON.stringify(currentDraftJSON(),null,2)+'\n'],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='afp-ede-import-draft.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);});

const classificationColors={building:'#bc6658',vegetation:'#43845b',greenhouse:'#bc9b44',unknown_obstacle:'#6b7280'};
let classPreview=null,classUploading=false;
function updateClassSource(){const source=$('classSource').value;$('classLocal').hidden=source!=='local';$('classMapping').hidden=$('classRole').value!=='land_cover';$('classCodeMap').hidden=$('classMapProfile').value!=='custom';$('classTerms').checked=false;const note=$('classSourceNote');note.replaceChildren();if(source==='local'){note.textContent='WGS84の面GeoJSON、または整数分類GeoTIFF。分類値と出典を指定します。';return;}const a=document.createElement('a');a.target='_blank';a.rel='noopener noreferrer';a.href=source==='gsi'?'https://github.com/gsi-cyberjapan/optimal_bvmap':'https://esa-worldcover.org/en/data-access';a.textContent='提供元の仕様と利用条件';note.append(a,document.createTextNode(source==='gsi'?' / z16のBldA面を対象範囲だけ取得。Range非対応なら停止します。':' / 2021 v200（10m級）。対象と交差する3°タイル全体を取得します。'))}
$('classSource').onchange=()=>{$('classId').value={gsi:'gsi-buildings',worldcover:'worldcover2021',local:'local-classification'}[$('classSource').value];updateClassSource();};$('classRole').onchange=updateClassSource;$('classMapProfile').onchange=updateClassSource;updateClassSource();
$('classAcquire').onclick=()=>guard(async()=>{
  if(classUploading)return;if(!$('classTerms').checked)throw Error('利用条件を確認してください');
  const source=$('classSource').value,args={source,layer_id:$('classId').value,accept_terms:true};
  if(source!=='local'){args.bounds=bounds();return start('classification',args);}
  const f=$('classFile').files[0];if(!f)throw Error('分類ファイルを選択してください');
  args.metadata={role:$('classRole').value,label:$('classLabel').value,source:$('classProvenance').value,acquisition_period:$('classDate').value,license:$('classLicense').value,mapping_profile:$('classMapProfile').value};
  if(args.metadata.role==='land_cover'&&args.metadata.mapping_profile==='custom')args.metadata.code_map=JSON.parse($('classCodeMap').value);
  classUploading=true;$('classAcquire').disabled=true;
  try{status('分類ファイルを取得中：'+f.name);const response=await fetch('/api/environment/uploads',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-AFP-Token':token,'X-AFP-Filename':encodeURIComponent(f.name)},body:f});const d=await response.json();if(!response.ok)throw Error(d.error);args.input_id=d.input_id;await start('classification',args);}finally{classUploading=false;$('classAcquire').disabled=false;}
});
$('classClearPreview').onclick=()=>{if(map&&classPreview)map.removeLayer(classPreview);classPreview=null;};
function renderClassificationLayers(){const host=$('classRegistered');host.replaceChildren();const list=overview.classification_layers||[];if(!list.length){host.textContent='未登録。DSMのみでも予測可能です。';return;}
  for(const d of list){const ref={layer_id:d.layer_id,revision_sha256:d.revision_sha256};card(host,d.label,`${d.role} / ${d.acquisition_period} / ${d.revision_sha256.slice(0,12)}\n${d.source}\n${d.license}`,[['対象範囲にプレビュー',async()=>{if(!map)throw Error('地図を表示できません');const r=await request('classification_preview',{ref,bounds:bounds()});if(classPreview)map.removeLayer(classPreview);classPreview=L.geoJSON(r.preview,{style:f=>({color:classificationColors[f.properties.class]||'#6b7280',weight:1,fillOpacity:.45})}).addTo(map);status('分類データのプレビュー（計算用の分類結果とは別）');}],['Plannerで使う',()=>{if(!window.opener||window.opener.closed)throw Error('PlannerからExplorerを開いてください');if(!confirm(d.label+' を現在のFieldに追加しますか？'))return;window.opener.postMessage({type:'afp-ede-apply-classification',...ref},origin);}] ]);}
}

window.addEventListener('message',e=>{if(e.origin!==origin||e.source!==window.opener)return;if(e.data?.type==='afp-ede-context'){initial=e.data.bounds;if(initial)setBounds(initial,true);}if(e.data?.type==='afp-ede-applied')status(e.data.message,e.data.ok!==true);});
(async()=>{try{initMap();const cfg=await (await fetch('/api/config')).json();token=cfg.token;const d=cfg.config?.data||cfg.config;const nodes=d?.nodes||[];if(nodes.length){const lng=nodes.map(n=>n.lon),lat=nodes.map(n=>n.lat);initial=[Math.min(...lng)-.006,Math.min(...lat)-.006,Math.max(...lng)+.006,Math.max(...lat)+.006];setBounds(initial,true);}restoring=true;await reload();restoreDraft();restoring=false;renderInputs();status('準備完了');if(window.opener)window.opener.postMessage({type:'afp-ede-ready'},origin);const job=sessionStorage.getItem('afp-ede-job');if(job)await watch(job);}catch(e){status(e.message,true);}})();
})();
