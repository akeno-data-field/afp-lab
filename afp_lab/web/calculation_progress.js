/* One local calculation; control requests bypass the calculation lock, not auth. */
(() => {
  'use strict';
  const routes=new Set(['/api/coverage','/api/radio-comparison','/api/network-plan','/api/environment/compare','/api/link-design']);
  const stages={preparing:'環境データ・計算条件の準備',coverage:'到達範囲を計算',links:'端末間のリンクを計算',routes:'経路を評価',saving:'結果を保存中',paused_budget:'計算量の目安に達したため一時停止中',cancelling:'中止要求を受付済み。処理境界で停止します。',not_active:'計算の開始・応答を待っています'};
  const panel=document.createElement('section');panel.id='calculationProgress';panel.hidden=true;
  panel.setAttribute('aria-label','計算の進捗');
  panel.innerHTML='<strong>計算の進捗</strong><p id="calcStage" role="status" aria-live="polite"></p><progress id="calcBar" aria-label="現在の処理の進捗"></progress><p id="calcElapsed" class="small"></p><p id="calcSamples" class="small" hidden></p><div id="calcPause" hidden><p>精度・計算条件を変更せず、現在の地点から続けられます。ページを開いたまま選択してください。</p><div class="actions"><button type="button" id="calcResume" class="primary">計算を続ける</button><button type="button" id="calcResumeAll">最後まで続ける（再確認しない）</button></div></div><button type="button" id="calcCancel">計算を中止</button>';
  document.body.append(panel);
  const el=id=>document.getElementById(id),bar=el('calcBar'),cancel=el('calcCancel');
  const resume=el('calcResume'),resumeAll=el('calcResumeAll');
  let current=null;
  function duration(seconds){
    const s=Math.max(0,Math.round(seconds));
    if(s<60)return `${s}秒`;
    const h=Math.floor(s/3600),m=Math.floor(s%3600/60);
    return h?`${h}時間${m}分`:`${m}分${s%60}秒`;
  }
  function render(job,data){
    if(current!==job)return;
    const prefix=data.model?`${data.model_index}/${data.model_count} ${window.AFPEnvironment?.MODELS?.[data.model]||data.model} — `:job.modelLabel?`${job.modelLabel} — `:'';
    const known=Number.isFinite(data.total)&&data.total>0;
    const paused=data.state==='paused_budget';
    const showProgress=known&&['coverage','links','paused_budget','cancelling'].includes(data.state);
    const noun=job.path==='/api/link-design'?'候補':data.state==='links'?'組':'地点';
    el('calcStage').textContent=prefix+(stages[data.state]||'計算中')+(showProgress?` (${data.done.toLocaleString()}/${data.total.toLocaleString()} ${noun}・${(100*data.done/data.total).toFixed(1)}%)`:'');
    if(showProgress){bar.max=data.total;bar.value=data.done;}else bar.removeAttribute('value');
    const elapsed=Number.isFinite(data.elapsed_s)?data.elapsed_s:(performance.now()-job.start)/1000;
    let timing=`全体経過 ${duration(elapsed)}`;
    if(showProgress&&Number.isFinite(data.stage_active_s))timing+=` / この処理の実計算時間 ${duration(data.stage_active_s)}`;
    if(showProgress&&data.state!=='cancelling')timing+=Number.isFinite(data.remaining_s)?` / この処理の推定残り 約${duration(data.remaining_s)}`:' / 推定残り時間を計測中';
    el('calcElapsed').textContent=timing;
    const names={geometry:'断面',evaluation:'伝搬評価',classification:'分類処理'};
    const counts=data.sample_counts||{}, thresholds=data.sample_thresholds||{};
    const keys=Object.keys(names).filter(k=>Number.isFinite(counts[k])&&(k!=='classification'||counts[k]>0));
    el('calcSamples').hidden=!keys.length;
    el('calcSamples').textContent=keys.map(k=>`${names[k]} ${counts[k].toLocaleString()}（確認目安 ${thresholds[k].toLocaleString()}）`).join(' / ');
    if(paused&&Array.isArray(data.pause_reason))el('calcStage').textContent+=` — ${data.pause_reason.map(k=>names[k]||k).join('・')}`;
    job.pauseId=paused?data.pause_id:null;
    el('calcPause').hidden=!paused;
    resume.disabled=resumeAll.disabled=job.resumeInFlight||job.cancelRequested||!job.pauseId;
    cancel.disabled=job.cancelRequested||data.state==='saving'||data.cancellable===false;
  }
  async function control(job,action,pauseId){
    const body={calculation_id:job.id,action};
    if(pauseId!=null)body.pause_id=pauseId;
    const response=await fetch('/api/calculation/control',{method:'POST',headers:job.headers,body:JSON.stringify(body)});
    if(!response.ok)throw Error('進捗・操作を確認できません');
    return response.json();
  }
  async function poll(job){
    if(current!==job)return;
    try{
      // Don't issue a status request while a resume is in flight. Its response
      // might otherwise overwrite the newer state with the old pause.
      if(job.resumeInFlight&&!job.cancelRequested)return;
      const seq=++job.sequence;
      const data=await control(job,job.cancelRequested?'cancel':'status');
      if(current!==job||seq<job.sequence)return;
      render(job,data);
      if(data.state==='saving'&&job.cancelRequested)el('calcStage').textContent='保存処理が始まったため中止できません。';
    }catch(error){if(current===job)el('calcStage').textContent='進捗を取得できません。計算の応答を待っています。';}
    finally{if(current===job)job.timer=setTimeout(()=>poll(job),500);}
  }
  async function resumeAction(action){
    const job=current;
    if(!job||!job.pauseId||job.resumeInFlight||job.cancelRequested)return;
    const pauseId=job.pauseId,seq=++job.sequence;
    job.resumeInFlight=true;resume.disabled=resumeAll.disabled=true;
    try{
      const data=await control(job,action,pauseId);
      if(current!==job||seq<job.sequence)return;
      job.resumeInFlight=false;render(job,data);
    }catch(error){if(current===job)el('calcStage').textContent='継続要求の応答を確認できません。進捗を再取得します。';}
    finally{job.resumeInFlight=false;}
  }
  resume.onclick=()=>resumeAction('resume');
  resumeAll.onclick=()=>resumeAction('resume_all');
  cancel.onclick=()=>{if(!current)return;current.cancelRequested=true;cancel.disabled=resume.disabled=resumeAll.disabled=true;el('calcStage').textContent='中止を要求しています…';};
  function describeError(reason,detail){
    const raw=typeof detail==='string'?detail.trim():'';
    const code=typeof reason==='string'?reason:'';
    let message;
    if(code==='calculation_cancelled')return '計算を中止しました。今回の計算結果は保存されていません。';
    if(code==='computation_limit'||/computation.limit|sample budget|exceeds 12 million|classification segment work limit/i.test(raw)){
      message='処理できる計算量を超えました。通常の累積計算量は継続確認で続行できますが、個別経路・旧形式などの安全制限は解除できません。半径を小さくする、格子間隔を広げる、または環境モデルとデータの条件を確認してください。';
    }else if(/grid too large|grid spacing|grid size/i.test(raw)){
      message='格子条件が計算可能範囲を超えています。格子間隔は50〜500m、半径以下とし、10,000地点以内になるよう調整してください。';
    }else if(['ground_nodata','ground_outside_coverage','surface_nodata','surface_outside_coverage'].includes(code)){
      message='必要な標高データがありません。環境データの登録範囲と欠損を確認するか、計算範囲を縮小してください。';
    }else if(code==='surface_context_missing'||code==='surface_missing'){
      message='DSMモデルには登録済みのDEMとDSMのペアが必要です。環境データ設定を確認してください。';
    }else if(['dataset_unavailable','dataset_hash_mismatch','dependency_unavailable','classification_unavailable'].includes(code)){
      message='登録データまたは依存ライブラリを利用できません。環境データの選択・登録版・実行環境を確認してください。';
    }else if(code==='environment_inconsistent'||code==='endpoint_surface_ambiguous'||code==='geometry_resolution_failed'){
      message=window.AFPEnvironment?.reasonLabel?.(code)||'地形・地表面データまたは経路条件を確認してください。';
    }else if(/another experiment is running|another calculation/i.test(raw)){
      message='別の計算が実行中です。進捗パネルでその計算を終了または中止してから再実行してください。';
    }else if(code&&window.AFPEnvironment?.reasonLabel?.(code)!==code&&window.AFPEnvironment?.reasonLabel){
      message=window.AFPEnvironment.reasonLabel(code);
    }else if(!raw){
      message='計算結果を取得できませんでした。Plannerの起動状態と端末のログを確認してください。';
    }else{return raw;}
    return raw&&raw!==message?`${message}（詳細：${raw}）`:message;
  }
  async function post(path,body,token){
    const headers={'Content-Type':'application/json','X-AFP-Token':token};
    const track=routes.has(path)&&!(path==='/api/environment/compare'&&body.preflight_only===true);
    // Do not silently attach another operation to an active calculation.
    if(track&&current)throw Error('別の計算が実行中です。');
    const job=track?{path,id:Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join(''),headers,start:performance.now(),cancelRequested:false,resumeInFlight:false,pauseId:null,sequence:0}:null;
    if(job){
      if(path!=='/api/environment/compare'&&body.config){
        const model=window.AFPEnvironment?.modelId?.(body.config.data||body.config);
        job.modelLabel=window.AFPEnvironment?.MODELS?.[model]||model||'';
      }
      current=job;panel.hidden=false;render(job,{state:'preparing'});body={...body,calculation_id:job.id};
    }
    try{
      const pending=fetch(path,{method:'POST',headers,body:JSON.stringify(body)});
      if(job)poll(job);
      let response;
      try{response=await pending;}catch(error){if(!track)throw error;throw Error('Plannerとの通信が途切れました。サーバーの起動状態・端末のログを確認してください。計算が継続中の場合があります。詳細：'+error.message);}
      let r;
      try{r=await response.json();}catch(error){if(!track)throw error;throw Error(`Plannerから結果JSONを受け取れませんでした（HTTP ${response.status}）。端末のログを確認してください。`);}
      if(!response.ok){const error=Error(track?describeError(r.reason,r.error):r.error||'計算に失敗しました。');error.reason=r.reason;error.detail=r.error;throw error;}
      return r;
    }finally{if(job&&current===job){clearTimeout(job.timer);current=null;panel.hidden=true;}}
  }
  const pointPost=window.AFPPointRequests(post,()=>current!==null);
  window.AFPCalculation={post,describeError,pointPost};
})();
