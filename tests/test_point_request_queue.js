'use strict';
const assert=require('node:assert/strict');
const create=require('../afp_lab/web/point_request_queue.js');
(async()=>{
 let selected='A',release,started,waited=0,calls=[];
 const ready=new Promise(r=>started=r);
 const post=async(path,body)=>{calls.push(body.id);if(body.id==='A'){started();await new Promise(r=>release=r);}return body.id;};
 const queue=create(post,()=>false);
 const req=id=>queue('/profile',{id},'token',{isCurrent:()=>selected===id,onWait:()=>waited++});
 const a=req('A');await ready;selected='B';const b=req('B');selected='C';const c=req('C');release();
 assert.equal(await a,'A');assert.equal(await b,null);assert.equal(await c,'C');assert.deepEqual(calls,['A','C']);assert.equal(waited,2);
 let n=0,wait=0;
 const retry=create(async()=>{if(n++===0)throw Object.assign(Error('Other calculation'),{detail:'Another experiment is running'});return 'ok';},()=>false,{sleep:async()=>{}});
 assert.equal(await retry('/profile',{},'t',{onWait:()=>wait++}),'ok');assert.equal(n,2);assert.equal(wait,1);
 const failure=create(async()=>{throw Error('broken');},()=>false);await assert.rejects(failure('/profile',{},'t'),/broken/);
 let busy=true,delays=0;const blocked=create(async()=>42,()=>busy,{sleep:async()=>{delays++;busy=false;}});
 assert.equal(await blocked('/profile',{},'t'),42);assert.equal(delays,1);
 console.log('Point request queue: PASS (serialization, latest selection, busy retry, failure, local wait)');
})().catch(e=>{console.error(e);process.exitCode=1;});
