/* Managed environment data: independent of RF grid spacing. */
(() => {
  'use strict';
  const esc = v => String(v ?? '');
  const EARTH=6371008.8, PAD_M=20;
  function bounds(config, options) {
    const n=config.nodes.find(n=>n.id===options.source_id),r=options.radius_m;
    let b;
    if(options.target!==undefined){
      const t=options.target,scale=EARTH*Math.PI/180,cos=Math.cos(config.geography.origin_lat*Math.PI/180);
      if(!n||!t||![n.lat,n.lon,t.lat,t.lon,cos].every(Number.isFinite)||cos<=0||Math.abs(t.lat)>80||Math.abs(t.lon)>179)throw Error('基準局・通信地点の座標を確認してください。');
      const d=Math.hypot((t.lon-n.lon)*scale*cos,(t.lat-n.lat)*scale);
      if(d<0.998||d>15000.002)throw Error('通信経路の距離は1m〜15kmで指定してください。');
      const dy=PAD_M/scale,dx=dy/cos;
      b=[Math.min(n.lon,t.lon)-dx,Math.min(n.lat,t.lat)-dy,Math.max(n.lon,t.lon)+dx,Math.max(n.lat,t.lat)+dy];
    }else{
      if(!n||!Number.isFinite(r)||r<100||r>15000)throw Error('基準局と計算半径（100〜15,000m）を確認してください。');
      const dy=(r+PAD_M)/EARTH*180/Math.PI,dx=dy/Math.cos(config.geography.origin_lat*Math.PI/180);
      b=[n.lon-dx,n.lat-dy,n.lon+dx,n.lat+dy];
    }
    if(!b.every(Number.isFinite)||b[0]<-180||b[2]>180||b[1]<-85.05112878||b[3]>85.05112878)throw Error('環境データの取得範囲が対応範囲外です。');
    return b;
  }
  async function request(token,action,more={}) {
    const res=await fetch('/api/environment/explorer',{method:'POST',headers:{'Content-Type':'application/json','X-AFP-Token':token},body:JSON.stringify({action,...more})});
    const data=await res.json();if(!res.ok)throw Error(data.error||'環境データの処理に失敗しました。');return data;
  }
  function element(tag,text,host){const e=document.createElement(tag);if(text!=null)e.textContent=text;if(host)host.append(e);return e;}
  function dialog(title) {
    const d=document.createElement('dialog');d.style.cssText='width:min(570px,92vw);max-height:85vh;overflow:auto;border:1px solid #b7c5bf;border-radius:12px;padding:20px;color:inherit;background:var(--panel,#fff);box-shadow:0 12px 50px #0003';
    element('h3',title,d);const body=element('div',null,d);const actions=element('div',null,d);actions.style.cssText='display:flex;flex-wrap:wrap;gap:8px;margin-top:16px';document.body.append(d);d.showModal();
    return {d,body,actions,close(){d.close();d.remove();}};
  }
  function choose(title,render) {
    const ui=dialog(title);return new Promise(resolve=>{let settled=false;const finish=v=>{if(settled)return;settled=true;ui.close();resolve(v);};ui.d.oncancel=e=>{e.preventDefault();finish(null);};const action=(label,value,primary=false,disabled=false)=>{const b=element('button',label,ui.actions);b.type='button';b.disabled=disabled;if(primary)b.className='primary';b.onclick=()=>finish(value);return b;};try{render(ui.body,action,finish);}catch(e){ui.close();throw e;}});
  }
  async function selectSource(list) {
    if(!list.length)throw Error('自動取得に対応する提供元がありません。Explorerでデータを登録してください。');
    return choose('地域環境プロファイルを選択',(body,action,finish)=>{
      element('p','対象地域の環境プロファイルを選択してください。DEM・DSMと、DSM推定に使う建物・土地被覆をまとめて管理します。',body);
      const s=element('select',null,body);for(const v of list)s.append(new Option(v.label,v.source_id));
      const b=action('取得状況を確認','',true);b.onclick=()=>finish(s.value);action('中止',null);
    });
  }
  const stages={catalog:'提供元の索引を確認', 'cache-check':'取得済みデータを検証', download:'不足データを取得', snapshot:'登録済みスナップショットを確認', inspect:'DEM・DSMの検査', quality:'品質を検査', register:'計算用データを準備',normalise:'加工済みDEM・DSMを準備',materialize:'計算用リビジョンを構成',publish:'リビジョンを確定','classification-status':'分類データの取得状況を確認','classification-building':'建物タイルを準備','classification-land-cover':'土地被覆タイルを準備','regional-publish':'地域環境スナップショットを確定',classification:'分類データを準備'};
  function duration(seconds){const s=Math.max(0,Math.round(seconds||0));return s<60?`${s}秒`:`${Math.floor(s/60)}分${s%60}秒`;}
  function preparationSummary(r){const v=r.preparation_stats||{};return Number.isFinite(v.prepared_pairs_new)?` / 加工ペア 新規${v.prepared_pairs_new}・再利用${v.prepared_pairs_reused} / 正規化ファイル 新規${v.normalized_files_new}・再利用${v.normalized_files_reused} / 品質 新規${v.quality_pairs_new}・再利用${v.quality_pairs_reused}`:'';}
  async function job(token,op,args,title) {
    const ui=dialog(title),stage=element('p','開始しています…',ui.body),bar=element('progress',null,ui.body);bar.max=1;bar.style.width='100%';const detail=element('p','',ui.body);detail.className='small';const timing=element('p','',ui.body);timing.className='small';const began=performance.now();
    let id=null,cancelled=false,cancelSent=false;const cancel=element('button','中止',ui.actions);cancel.type='button';const stop=()=>{cancelled=true;cancel.disabled=true;stage.textContent='中止を要求しています…';};cancel.onclick=stop;ui.d.oncancel=e=>{e.preventDefault();stop();};
    try {
      id=(await request(token,'start',{op,args})).job_id;
      for(;;){
        if(cancelled&&!cancelSent){cancelSent=true;try{await request(token,'cancel',{job_id:id});}catch(_){/* job may have just completed */}}
        const j=await request(token,'status',{job_id:id});
        stage.textContent=cancelled?'中止を要求しています…':stages[j.phase]||title;detail.textContent=esc(j.message);if(Number.isFinite(j.fraction))bar.value=j.fraction;else bar.removeAttribute('value');const phaseAge=j.phase_started_at?Math.max(0,(Date.now()-Date.parse(j.phase_started_at))/1000):0;timing.textContent=`経過 ${duration((performance.now()-began)/1000)} / 現在の段階 ${duration(phaseAge)}`+(Number.isFinite(j.fraction)?` / ${Math.round(j.fraction*100)}%`:'')+' / '+Object.entries(j.phase_timing_s||{}).map(([k,v])=>`${stages[k]||k}: ${duration(v)}`).join(' / ');
        if(j.state==='complete'){if(cancelled)throw Error('環境データの処理を中止しました。取得済みデータは保持されています。');return j.result;}
        if(!['queued','running','cancelling'].includes(j.state))throw Error(j.state==='cancelled'?'環境データの処理を中止しました。':(j.message||'環境データの処理に失敗しました。'));
        await new Promise(r=>setTimeout(r,450));
      }
    }finally{ui.close();}
  }
  const percent=v=>`${Math.round(v*100)}%`;
  function summary(s){return ['ground','surface'].map((r,i)=>{const v=s.roles[r];return `${i===0?'DEM':'DSM'} ${v.cached}/${v.available}件${v.available?' ('+percent(v.cached/v.available)+')':'（索引に候補なし）'}`;}).join(' / ')+` / 取得済みペア ${s.cached_pairs}/${s.pairs}`;}
  const CLASS_LABELS={building:'建物',land_cover:'土地被覆'};
  const CLASS_IDS={building:'gsi-optimal-bvmap-pmtiles-blda-v1',land_cover:'esa-worldcover-2021-v200'};
  function classificationSources(config,comparison=false){
    const use=comparison||window.AFPEnvironment.modelId(config)==='obstacle-aware-hybrid-v1';
    const selected=config?.planner?.environment_classification_sources??CLASS_IDS;
    return Object.fromEntries(Object.entries(CLASS_IDS).map(([role,id])=>[role,use?(Object.hasOwn(selected,role)?selected[role]:id):null]));
  }
  function classificationSummary(rows,actual=false){
    return Object.entries(rows||{}).map(([role,row])=>CLASS_LABELS[role]+': '+(!row.enabled?'利用しない':row.issue&&row.required===0?'取得不可':`${actual?row.used:row.cached}/${row.required}件`+(row.known_absent?`（配信なし ${row.known_absent}）`:''))).join(' / ');
  }
  function classificationComplete(rows){return !!rows&&Object.values(rows).every(r=>!r.enabled||!r.issue&&r.required>0&&r.cached===r.required);}
  function hasMissing(s){return s.cached_pairs<s.pairs||Object.values(s.classification||{}).some(r=>r.enabled&&r.missing>0&&!r.issue);}
  function describeStatus(body,s,source,quality){
    element('p',source.label,body);element('p',`取得範囲：西 ${s.bounds[0].toFixed(5)}° / 南 ${s.bounds[1].toFixed(5)}° / 東 ${s.bounds[2].toFixed(5)}° / 北 ${s.bounds[3].toFixed(5)}°（計算対象の外接範囲＋20m）`,body).className='small';
    for(const [role,label] of [['ground','地面標高 DEM'],['surface','地表面 DSM']]){const v=s.roles[role];element('strong',`${label}：${v.cached} / ${v.available}件  ${v.available?percent(v.cached/v.available):'候補なし'}`,body);const p=element('progress',null,body);p.max=Math.max(1,v.available);p.value=v.cached;p.style.cssText='width:100%;display:block;margin:4px 0';element('p',`公開索引の範囲（概算）：${percent(v.published_footprint_fraction)} / 取得済みの範囲：${percent(v.cached_footprint_fraction)}`,body).className='small';}
    element('p',`計算に使える取得済みDEM・DSMペア：${s.cached_pairs} / ${s.pairs}組。対応しない候補：${s.unpaired_assets}件。`,body);
    const providers=source.regional_profile.classification_providers;
    for(const [role,label] of Object.entries(CLASS_LABELS)){
      const row=s.classification[role],provider=providers[role];
      element('strong',`${label}：${!row.enabled?'利用しない':row.issue?'取得不可':`${row.cached} / ${row.required}件 ${row.required?percent(row.cached/row.required):''}`}`,body);
      element('p',provider.label,body).className='small';
      if(!row.enabled)continue;
      const bar=element('progress',null,body);bar.max=Math.max(1,row.required);bar.value=row.cached;bar.style.cssText='width:100%;display:block;margin:4px 0';
      const link=element('a',provider.license+' / 利用条件・出典',body);link.href=provider.terms_url;link.target='_blank';link.rel='noopener noreferrer';
      if(row.issue||row.known_absent||row.missing)element('p',row.issue||`未取得 ${row.missing}件 / 提供元から配信なし ${row.known_absent}件（分類なしは高さによる推定）`,body).className='small';
    }
    element('p','分類の取得数は建物数や植生の有効画素率ではありません。WorldCoverは樹木被覆・マングローブを植生として扱い、それ以外は障害物の種類を断定しません。',body).className='small';
    element('p','取得率は提供元のファイル数です。図郭の概算は欠測や境界・品質を保証しません。計算格子とは無関係です。',body).className='small';
    element('p',`索引：キャッシュ ${s.index.cached}件 / 新規 ${s.index.fetched}件${s.index.oldest_cached_at?' / 最古 '+s.index.oldest_cached_at.slice(0,10):''}${s.offline?'（オフライン）':''}`,body).className='small';
    if(s.warnings.length){const d=element('details',null,body);element('summary',`索引確認の注意 ${s.warnings.length}件（候補数は不完全な可能性）`,d);for(const w of s.warnings)element('p',w,d);}
    const d=element('details',null,body);element('summary','提供元・利用条件・品質方針',d);element('p',source.source+' / '+source.license,d);const link=element('a','利用条件を確認',d);link.href=source.license_url;link.target='_blank';link.rel='noopener noreferrer';element('p',source.review_metadata.evidence,d);element('p','鉛直基準：対応するDEM/DSMの相対整合に限定。絶対基準は未確認。',d);element('p',quality.id==='research-clamp-v1'?`上限付きClamp：${quality.small_m}m / ${quality.max_m}m（${quality.reason}）`:quality.id==='strict-v1'?'品質方針：Strict。不整合箇所は不明。':'品質方針：Clamp（標準）。DSM<DEMはDEMまで補正。欠測は不明のまま。',d);
  }
  function fullyCached(s){return s.pairs>0&&s.cached_pairs===s.pairs&&!s.unpaired_assets&&!s.warnings.length&&['ground','surface'].every(r=>s.roles[r].available>0&&s.roles[r].cached===s.roles[r].available&&s.roles[r].published_footprint_fraction>=.999)&&classificationComplete(s.classification);}
  function acceptedPolicy(config,source,quality,selection){const c=config?.planner?.environment_cache_consent,stable=window.AFPEnvironment.stable;return c?.profile_sha256===source.profile_sha256&&c.regional_profile_sha256===source.regional_profile_sha256&&stable(c.classification_sources)===stable(selection)&&stable(c.quality_policy)===stable(quality);}
  async function prepare(token,list,sourceId,config,options,quality,{checkOnly=false,comparison=false,onStatus=()=>{}}={}){
    let source=list.find(s=>s.source_id===sourceId);
    if(!source){const selected=await selectSource(list);if(!selected)throw Error('環境データの準備を中止しました。');source=list.find(s=>s.source_id===selected);}
    let refresh=false,s;
    const area=bounds(config,options),selection=classificationSources(config,comparison);
    for(;;){
      s=await job(token,'regional_status',{source_id:source.source_id,bounds:area,refresh,classification_sources:selection},'地域環境データの取得状況を確認');if(s.regional_profile_sha256!==source.regional_profile_sha256)throw Error('地域プロファイルが変更されました。環境データ一覧を更新して再実行してください。');onStatus(summary(s)+' / '+classificationSummary(s.classification),source.source_id);
      const skip=!checkOnly&&fullyCached(s)&&acceptedPolicy(config,source,quality,selection);
      const mode=skip?'cached':await choose('環境データの取得状況',(body,action)=>{
        describeStatus(body,s,source,quality);
        if(checkOnly){action('閉じる','close',true);}
        else{
          if(!s.pairs)element('p','対応するDEM・DSMペアがありません。提供元か計算範囲を変更してください。',body);
          if(hasMissing(s))element('p','「不足分を取得して計算」は、表示された4種類の利用条件（選択中のもの）と品質方針への同意を含みます。GSIの配信版が変わった場合は対象範囲のタイルを同じ版で取得し直します。',body);
          else if(s.pairs)element('p','計算用の固定リビジョンを自動で準備します。名称や登録操作は不要です。',body);
          if(hasMissing(s))action('不足分を取得して計算（同意）','download',true,s.offline||!s.pairs);
          action(!hasMissing(s)&&classificationComplete(s.classification)?'計算へ（品質方針に同意）':'取得済みだけで計算（分類不足を許容）','cached',!hasMissing(s),!s.cached_pairs);
          action('中止',null);
        }
        if(!s.offline)action('DEM・DSMの公開索引を更新','refresh');
      });
      if(mode==='refresh'){refresh=true;continue;}
      if(checkOnly)return {source_id:source.source_id,status:s};
      if(!mode)throw Error('環境データの準備を中止しました。');
      const result=await job(token,'regional_prepare',{plan_id:s.plan_id,plan_sha256:s.plan_sha256,mode,accept_terms:mode==='download',accept_policy:true,require_all_cached:mode==='cached'&&s.cached_pairs===s.pairs,quality_policy:quality},'計算用の環境データを準備');
      const c=result.classification;
      if(c.warnings.length||Object.values(c.roles).some(r=>r.enabled&&(r.issue||r.used<r.required))){
        const go=await choose('分類データの不足を確認',(body,action)=>{
          element('p',classificationSummary(c.roles,true),body);
          for(const warning of c.warnings)element('p',warning,body).className='small';
          element('p','取得できなかった分類区間では、DSMの高さと選択した分類不明の仮定（generic等）を用います。取得済みデータは保持されます。',body);
          action('この条件で計算','continue',true);action('中止',null);
        });
        if(!go)throw Error('分類データ不足のため計算を中止しました。');
      }
      onStatus(`${summary(s)} → 使用 ${result.pairs}組（新規取得 ${result.downloaded}件、再利用 ${result.reused}件）${result.snapshot_reused?'・既存リビジョンを再利用':''} / ${classificationSummary(c.roles,true)}`,source.source_id);
      return {...result,source_id:source.source_id,status:s,consent:{profile_sha256:source.profile_sha256,regional_profile_sha256:s.regional_profile_sha256,classification_sources:selection,quality_policy:result.dataset.quality_policy||quality}};
    }
  }
  window.AFPEnvironmentCache={bounds,prepare,summary,fullyCached,duration,preparationSummary,classificationSources,classificationSummary,CLASS_IDS,sources:async token=>{if(!token){const r=await fetch('/api/config');if(!r.ok)throw Error('Planner設定を取得できません。');token=(await r.json()).token;}return (await request(token,'managed_sources')).sources;}};
})();
