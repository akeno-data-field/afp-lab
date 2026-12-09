/* One local calculation; control requests bypass the calculation lock, not auth. */
(() => {
  'use strict';
  const routes=new Set(['/api/coverage','/api/radio-comparison','/api/network-plan','/api/environment/compare']);
  const stages={preparing:'環境データ・計算条件の準備',coverage:'到達範囲を計算',links:'端末間のリンクを計算',routes:'経路を評価',saving:'結果を保存中',cancelling:'中止要求を受付済み。処理境界で停止します。',not_active:'計算の開始・応答を待っています'};
  const panel=document.createElement('section');panel.id='calculationProgress';panel.hidden=true;
  panel.setAttribute('aria-label','計算の進捗');
  panel.innerHTML='<strong>計算中</strong><p id="calcStage" role="status" aria-live="polite"></p><progress id="calcBar" aria-label="現在の処理の進捗"></progress><p id="calcElapsed" class="small"></p><button type="button" id="calcCancel">計算を中止</button>';
  document.body.append(panel);
  const el=id=>document.getElementById(id), bar=el('calcBar'),cancel=el('calcCancel');
  let current=null;
  function render(job,data){
    if(current!==job)return;
    const prefix=data.model?`${data.model_index}/${data.model_count} ${window.AFPEnvironment.MODELS[data.model]||data.model} — `:'';
    const known=Number.isFinite(data.total)&&data.total>0;
    el('calcStage').textContent=prefix+(stages[data.state]||'計算中')+(known&&['coverage','links'].includes(data.state)?` (${data.done}/${data.total} ${data.state==='links'?'組':'地点'})`:'');
    if(known&&['coverage','links'].includes(data.state)){bar.max=data.total;bar.value=data.done;}else bar.removeAttribute('value');
    el('calcElapsed').textContent=`経過 ${Math.floor((performance.now()-job.start)/1000)} 秒`;
    cancel.disabled=job.cancelRequested||data.state==='saving';
  }
  async function control(job,action){
    const response=await fetch('/api/calculation/control',{method:'POST',headers:job.headers,body:JSON.stringify({calculation_id:job.id,action})});
    if(!response.ok)throw Error('進捗を確認できません');
    return response.json();
  }
  async function poll(job){
    if(current!==job)return;
    try{
      const data=await control(job,job.cancelRequested?'cancel':'status');
      if(current!==job)return;
      render(job,data);
      if(data.state==='saving'&&job.cancelRequested)el('calcStage').textContent='保存処理が始まったため中止できません。';
    }catch(error){if(current===job)el('calcStage').textContent='進捗を取得できません。計算の応答を待っています。';}
    finally{if(current===job)job.timer=setTimeout(()=>poll(job),500);}
  }
  cancel.onclick=()=>{if(!current)return;current.cancelRequested=true;cancel.disabled=true;el('calcStage').textContent='中止を要求しています…';};
  async function post(path,body,token){
    const headers={'Content-Type':'application/json','X-AFP-Token':token};
    const track=routes.has(path)&&!(path==='/api/environment/compare'&&body.preflight_only===true);
    // Do not silently attach another operation to an active calculation.
    if(track&&current)throw Error('別の計算が実行中です。');
    const job=track?{id:Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join(''),headers,start:performance.now(),cancelRequested:false}:null;
    if(job){current=job;panel.hidden=false;render(job,{state:'preparing'});body={...body,calculation_id:job.id};}
    try{
      const pending=fetch(path,{method:'POST',headers,body:JSON.stringify(body)});
      if(job)poll(job);
      const response=await pending,r=await response.json();
      if(!response.ok)throw Error(r.error||'計算に失敗しました。');
      return r;
    }finally{if(job&&current===job){clearTimeout(job.timer);current=null;panel.hidden=true;}}
  }
  window.AFPCalculation={post};
})();
