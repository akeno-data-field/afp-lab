'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const env = require('../../afp_lab/web/environment.js');
const {create, decodeField} = require('../../afp_lab/web/planner_state.js');
const {inputKey} = require('../../afp_lab/web/planner_evaluation.js');
function field() { return {geography:{origin_lat:0,origin_lon:0,dem_provider:'gsi_dem'}, nodes:[{id:1,lat:0,lon:0,antenna_m:2},{id:2,lat:.001,lon:0,antenna_m:2}],messages:[]}; }
const profile = () => ({id:'test',technology:'lora',settings:{frequency_mhz:923,tx_dbm:10,sensitivity_dbm:-120,extra_loss_db:15,antenna_gain_db:0}});
const clone = value => JSON.parse(JSON.stringify(value));

test('Field exports have an explicit version envelope, with no duplicated bare config', () => {
  const raw=field(); env.ensure(raw); const document=env.encodeField(raw);
  assert.equal(document.format,'afp-field'); assert.equal(document.schema_version,2);
  assert.deepEqual(document.created_by,{application:'afp-lab',version:'0.9.0'});
  assert.equal(document.nodes,undefined); assert.equal(document.geography,undefined);
  assert.deepEqual(env.unwrapField(document,{allowInternal:false}),raw);
  document.data.nodes[0].antenna_m=99; assert.equal(raw.nodes[0].antenna_m,2);
  assert.equal(raw.geography.dem_provider,undefined);
});
test('external inputs reject unknown versions and unversioned new settings', () => {
  const legacy=field(); assert.deepEqual(env.unwrapField(legacy,{allowInternal:false}),legacy);
  env.ensure(legacy); assert.throws(()=>env.unwrapField(legacy,{allowInternal:false}),/v2/);
  const document=env.encodeField(legacy);
  assert.throws(()=>env.unwrapField({...document,schema_version:3}),/バージョン/);
  assert.throws(()=>env.unwrapField({...document,format:'foreign'}),/バージョン/);
  assert.throws(()=>env.unwrapField({...document,nodes:[]}),/項目/);
  const future=clone(document); future.data.environment.schema='afp-environment-v2';
  assert.throws(()=>decodeField(future),/バージョン/);
});
test('Field envelope and internal config produce identical evaluation input keys', () => {
  const raw=field(); env.ensure(raw);
  assert.equal(inputKey({config:raw,profiles:[]}),inputKey({config:env.encodeField(raw),profiles:[]}));
});
test('inactive clutter drafts and evidence notes do not change numerical freshness', () => {
  const raw=field(); env.ensure(raw); const original=env.stable(env.activeInput(raw));
  raw.environment.sites['1']={clutter:env.defaultClutter('DENSE_URBAN')};
  assert.equal(env.stable(env.activeInput(raw)),original);
  raw.propagation.model_id='terrain-p2108-height-v1'; const active=env.stable(env.activeInput(raw));
  raw.environment.sites['1'].clutter.note='Checked in a synthetic fixture';
  assert.equal(env.stable(env.activeInput(raw)),active);
  raw.environment.sites['1'].clutter.reference_height_m=22;
  assert.notEqual(env.stable(env.activeInput(raw)),active);
});
test('DSM depends on an exact registered revision and requires a paired surface', () => {
  const raw=field(); env.ensure(raw); raw.propagation.model_id='surface-dominant-knife-edge-v1';
  assert.equal(env.preflight(raw,[])[0].code,'surface_missing');
  raw.environment.ground={kind:'registered_dem',dataset_id:'synthetic_pair',revision_sha256:'a'.repeat(64)};
  raw.environment.surface={kind:'dataset_surface'};
  assert.deepEqual(env.preflight(raw,[]),[]);
  const a=inputKey({config:raw,profiles:[]});raw.environment.ground.revision_sha256='b'.repeat(64);
  assert.notEqual(inputKey({config:raw,profiles:[]}),a);
});
test('P.2108 never invents endpoint clutter and validates every requested frequency', () => {
  const raw=field(); env.ensure(raw);raw.propagation.model_id='terrain-p2108-height-v1';
  const p=profile();p.settings.extra_loss_db=0;
  assert.equal(env.preflight(raw,[p],{sourceIds:[1],receiver:true}).filter(v=>v.code==='clutter_context_missing').length,2);
  raw.environment.sites['1']={clutter:env.defaultClutter('OPEN_RURAL')};raw.environment.receiver_clutter=env.defaultClutter('SUBURBAN');
  assert.deepEqual(env.preflight(raw,[p],{sourceIds:[1],receiver:true}),[]);
  p.settings.frequency_mhz=5000;
  assert.equal(env.preflight(raw,[p],{sourceIds:[1],receiver:true})[0].code,'model_out_of_range');
});
test('extra-loss decisions stay tied to original settings and retain requires a reason', () => {
  const raw=field(); env.ensure(raw);raw.propagation.model_id='surface-dominant-knife-edge-v1';
  raw.environment.ground={kind:'registered_dem',dataset_id:'synthetic',revision_sha256:'a'.repeat(64)};raw.environment.surface={kind:'dataset_surface'};
  const p=profile(),policies=raw.propagation.extra_loss_policy;
  assert.equal(env.preflight(raw,[p])[0].code,'extra_loss_policy_missing');
  policies.test={settings:env.settingsSnapshot(p.settings),action:'retain',basis:'non_clutter',note:''};
  assert.equal(env.preflight(raw,[p])[0].code,'extra_loss_policy_missing');
  policies.test.note='Cable loss hypothesis';assert.deepEqual(env.preflight(raw,[p]),[]);
  p.settings.tx_dbm=11;assert.equal(env.preflight(raw,[p])[0].code,'extra_loss_policy_missing');
  policies.test={settings:env.settingsSnapshot(p.settings),action:'omit',basis:'unspecified',note:''};assert.deepEqual(env.preflight(raw,[p]),[]);
  assert.equal(p.settings.extra_loss_db,15);
});
test('deleting a node removes only its environment, and undo restores it', () => {
  let raw=field(),selected=1;env.ensure(raw);raw.environment.sites={'1':{clutter:env.defaultClutter('URBAN')},'2':{clutter:env.defaultClutter('SUBURBAN')}};
  const state=create({getConfig:()=>raw,setConfig:v=>raw=v,getSelectedId:()=>selected,setSelectedId:v=>selected=v});
  state.removeNode(1);assert.equal(raw.environment.sites['1'],undefined);assert.equal(raw.environment.sites['2'].clutter.type,'SUBURBAN');
  state.undo();assert.equal(raw.environment.sites['1'].clutter.type,'URBAN');
  assert.deepEqual(decodeField(env.encodeField(state.exportField())).config.environment,raw.environment);
});

test('new fields use Delta-Bullington, old saved conditions remain single edge', () => {
  const raw=field(); env.ensure(raw);const old=env.encodeField(raw);
  assert.equal(env.diffractionId(env.unwrapField(old)), 'single-dominant-knife-edge-v1');
  assert.equal(env.diffractionId(env.newFieldDefaults()), 'p526-16-delta-bullington-land-v1');
  assert.equal(env.modelId(env.newFieldDefaults()), 'fspl-dominant-knife-edge-v1');
  assert.deepEqual(Object.keys(env.MODELS), ['fspl-dominant-knife-edge-v1','terrain-p2108-height-v1','surface-dominant-knife-edge-v1','obstacle-aware-hybrid-v1']);
});
test('new evaluation snapshots omit unspecified extra loss without rewriting saved inputs', () => {
  const raw=field();env.ensure(raw);const p=profile(),before=clone(raw);
  const frozen=env.preparePrediction(raw,[p]);
  assert.equal(frozen.propagation.extra_loss_policy.test.action,'omit');
  assert.deepEqual(raw,before);assert.equal(p.settings.extra_loss_db,15);
  assert.deepEqual(env.preflight(frozen,[p]),[]);
  frozen.propagation.extra_loss_policy.test.action='retain';
  frozen.propagation.extra_loss_policy.test.basis='non_clutter';
  frozen.propagation.extra_loss_policy.test.note='Cable';
  assert.deepEqual(env.preparePrediction(frozen,[p]),frozen);
  p.settings.tx_dbm++;
  assert.deepEqual(env.preparePrediction(frozen,[p]),frozen);
  assert.equal(env.preflight(frozen,[p])[0].code,'extra_loss_policy_missing');
  const legacy=field();assert.deepEqual(env.preparePrediction(legacy,[p]),legacy);
});
