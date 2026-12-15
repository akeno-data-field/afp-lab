/* Shared point request queue. Do not cancel a fetch and assume the server stopped. */
((root,factory)=>{
 if(typeof module==='object'&&module.exports)module.exports=factory;
 else root.AFPPointRequests=factory;
})(typeof globalThis==='object'?globalThis:this,function createPointQueue(post,isBusy,{sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms)),maxBusyRetries=120}={}){
 let tail=Promise.resolve(),pending=0;
 const serverBusy=e=>e?.reason==='experiment_busy'||e?.detail==='Another experiment is running'||e?.message==='Another experiment is running';
 return function pointPost(path,body,token,{isCurrent=()=>true,onWait=()=>{},onStart=()=>{}}={}){
  let waiting=false;const wait=()=>{if(!waiting&&isCurrent()){waiting=true;onWait();}};
  if(pending)wait();pending++;
  const execute=async()=>{
   let retries=0;
   while(isCurrent()){
    if(isBusy()){wait();await sleep(250);continue;}
    waiting=false;onStart();
    try{return await post(path,body,token);}
    catch(e){if(!isCurrent())return null;if(!serverBusy(e))throw e;if(retries++>=maxBusyRetries)throw Error('別の計算が続いています。完了後に再度選択してください。');wait();await sleep(1000);}
   }
   return null;
  };
  const job=tail.then(execute);tail=job.catch(()=>{});return job.finally(()=>{pending--;});
 };
});
