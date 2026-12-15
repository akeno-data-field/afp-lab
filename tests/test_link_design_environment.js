/* Direct Link Design environment preparation contract. No browser or downloads. */
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const web=path.join(__dirname,'..','afp_lab','web');
const read=name=>fs.readFileSync(path.join(web,name),'utf8');
const clone=v=>JSON.parse(JSON.stringify(v));
const plain=v=>clone(v);
const raw={geography:{origin_lat:35,origin_lon:138},nodes:[{id:1,lat:35,lon:138,antenna_m:5}],messages:[],environment:{ground:{kind:'gsi_dem'},surface:null},propagation:{model_id:'surface-dominant-knife-edge-v1'},planner:{environment_source_id:'region'}};
const target={lat:35.001,lon:138.002};
const cacheVM={window:{}};vm.runInNewContext(read('environment_cache.js'),cacheVM);
const cache=cacheVM.window.AFPEnvironmentCache;
const region=plain(cache.bounds(raw,{source_id:1,target}));
const circle=plain(cache.bounds(raw,{source_id:1,radius_m:500}));
assert(region[0]<138&&region[1]<35&&region[2]>target.lon&&region[3]>target.lat);
assert(region[2]-region[0]<circle[2]-circle[0]);
assert(region[3]-region[1]<circle[3]-circle[1]);
const east=plain(cache.bounds(raw,{source_id:1,target:{lat:35,lon:138.001}}));
assert(east[3]>east[1]);
assert.throws(()=>cache.bounds(raw,{source_id:1,target:{lat:35,lon:138}}),/1m/);
assert.throws(()=>cache.bounds(raw,{source_id:1,target:{lat:36,lon:138}}),/15km/);
assert.throws(()=>cache.bounds(raw,{source_id:1,radius_m:50}),/100/);
assert.throws(()=>cache.bounds(raw,{source_id:1,target:{lat:NaN,lon:138}}),/座標/);
console.log('OK: target bounding box, padding, distance limits and legacy coverage bounds');

function slice(source,start,end){const a=source.indexOf(start),b=source.indexOf(end,a+start.length);assert(a>=0&&b>a);return source.slice(a,b);}
const prepareCode=slice(read('environment_ui.js'),'  async function prepareCoverage(',"  el('envAutoSource').onchange=");
const designCode=slice(read('link_design.js'),'async function run(){','function renderResult(){');
const dataset={dataset_id:'fixture',revision_sha256:'a'.repeat(64)};
async function prepareTest(direct,manual=false){
 const cfg=clone(raw);if(manual)cfg.planner.environment_source_id='__manual__';
 const config=clone(cfg),original=clone(cfg);let requests=0,edits=0,done=0;
 const envApi={modelId:c=>c.propagation.model_id,preflight:()=>[{code:'surface_missing',message:'unresolved'}],stable:JSON.stringify,copy:clone,ensure:c=>{c.environment??={};}};
 const managed={...cache,prepare:async(_token,_list,_source,_config,options,_quality,settings)=>{
  requests++;assert.equal(!!options.target,direct);settings.onStatus('status','region');
  return {dataset,classification:{references:[],layers:[],roles:{}},regional_snapshot:{snapshot_sha256:'b'.repeat(64)},source_id:'region',consent:{quality_policy:{}},pairs:1,status:{pairs:1},downloaded:0,reused:1};
 },classificationSummary:()=>'',preparationSummary:()=>'',duration:()=>''};
 const sandbox={cfg,api:envApi,window:{AFPEnvironmentCache:managed},managedSources:[{source_id:'region'}],managedBusy:false,busy:false,token:'test',classLayers:[],datasets:[],cacheNote:null,
  inferredSource:c=>c.planner.environment_source_id,chosenQuality:()=>({id:'clamp-v1'}),livePreparationKey:()=>JSON.stringify(cfg),setBusy:v=>{sandbox.busy=v;},render:()=>{done++;},renderManaged:()=>{},cacheKey:()=>'',editConfig:(_label,fn)=>{edits++;fn();}};
 vm.createContext(sandbox);vm.runInContext(prepareCode+'\nthis.prepare=prepareCoverage;',sandbox);
 const options=direct?{source_id:1,target}:{source_id:1,radius_m:500,spacing_m:50};
 const resolved=await sandbox.prepare(config,options,[],direct?{applyToField:false}:{});
 if(manual){assert.equal(requests,0);assert.equal(edits,0);assert.deepEqual(plain(resolved),original);return;}
 assert.equal(requests,1);assert.equal(done,1);assert.equal(sandbox.busy,false);assert.equal(resolved.environment.ground.dataset_id,'fixture');
 if(direct){assert.equal(edits,0);assert.deepEqual(cfg,original);assert.equal(sandbox.cacheNote,null);}else{assert.equal(edits,1);assert.equal(cfg.environment.ground.dataset_id,'fixture');}
}
function adoptionTest(){
 const source={id:1,lat:35,lon:138,antenna_m:5},radio={id:'p',settings:{frequency_mhz:923}},cfg=clone(raw);
 const plan={radio_profile:radio,settings:radio.settings,origin_lat:35,origin_lon:138,profile_step_m:10,source};
 const ctx={cfg,source,directBasis:null,result:{report:{input_basis:'current_field',field_document:{environment:{ground:{kind:'registered_dem'}}}}},
  env:{preparePrediction:c=>clone(c),stable:JSON.stringify,activeInput:c=>c.environment,unwrapField:c=>c},
  window:{AFPCoverage:{overlayContext:()=>({profiles:[radio]})}},currentSource:()=>cfg.nodes[0],sameSource:()=>cfg.nodes[0].antenna_m===source.antenna_m&&cfg.nodes[0].lat===source.lat&&cfg.nodes[0].lon===source.lon,num:()=>10};
 vm.createContext(ctx);vm.runInContext(slice(read('link_design.js'),'function liveDesignBasis(','function update(){')+'\nthis.basis=liveDesignBasis;this.matches=currentPlanMatches;',ctx);
 ctx.directBasis=ctx.basis(radio);assert.equal(ctx.matches(plan),true);
 cfg.planner.environment_source_id='other';assert.equal(ctx.matches(plan),false);cfg.planner.environment_source_id='region';
 cfg.nodes[0].antenna_m=6;assert.equal(ctx.matches(plan),false);cfg.nodes[0].antenna_m=5;
 ctx.result.report.input_basis='frozen_coverage';assert.equal(ctx.matches(plan),false);
 console.log('OK: explicit height adoption checks original direct inputs; frozen conditions remain strict');
}
async function designTest(frozen,fail=false){
 const order=[],radio={id:'p',settings:{frequency_mhz:923}};
 const ctx={running:false,busy:false,generation:0,source:{id:1},target,token:'test',directBasis:null,result:null,frozen:frozen?{plan:'saved'}:null,
  chosenProfile:()=>radio,copy:clone,num:()=>1,search:()=>({min_m:5,max_m:10,step_m:1,target_margin_db:10}),sameSource:()=>true,makeConfig:()=>clone(raw),liveDesignBasis:()=> 'unchanged',
  env:{preparePrediction:c=>c,requireReady:c=>{order.push('ready');assert.equal(c.environment.ground.kind,'registered_dem');},encodeField:c=>({data:c})},
  window:{AFPEnvironmentUI:{prepareCoverage:async(c,o,p,flags)=>{order.push('prepare');assert.equal(flags.applyToField,false);assert.equal(o.target.lat,target.lat);assert.equal(p[0].id,'p');if(fail)throw Error('cancelled');c.environment.ground={kind:'registered_dem'};return c;},requireAvailable:()=>{order.push('available');}},AFPCalculation:{pointPost:async(_route,req)=>{order.push('post');if(frozen){assert.equal(req.frozen.plan,'saved');assert(!('config'in req));}else assert.equal(req.config.data.environment.ground.kind,'registered_dem');return {report:{}};}}},
  el:()=>({disabled:false}),clearResult:()=>{},setBusy:v=>{ctx.busy=v;},status:(_t,error)=>{if(error)order.push('error');},update:()=>{},renderResult:()=>{order.push('render');}};
 vm.createContext(ctx);vm.runInContext(designCode+'\nthis.run=run;',ctx);await ctx.run();
 assert.deepEqual(order,fail?['prepare','error']:frozen?['post','render']:['prepare','ready','available','post','render']);assert.equal(ctx.busy,false);assert.equal(ctx.running,false);
}
(async()=>{await prepareTest(true);await prepareTest(false);await prepareTest(true,true);console.log('OK: request-local regional preparation, existing coverage behavior and fixed revision');await designTest(false);await designTest(true);await designTest(false,true);console.log('OK: direct preparation before readiness, frozen bypass and cancellation/error cleanup');adoptionTest();})().catch(e=>{console.error(e);process.exitCode=1;});
