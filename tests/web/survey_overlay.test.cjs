'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const api = require('../../afp_lab/web/survey_overlay.js');

// Synthetic observations only. Each technology owns its sequence space.
function report() {
  return {source:{id:1,label:'Fixture',lat:0,lon:0,antenna_m:2},rows:[
    {radio_mode:'lora',seq:7,result:'SUCCESS',lat:0,lon:.001,frequency_mhz:920.6},
    {radio_mode:'esp_now',seq:7,result:'TIMEOUT',lat:0,lon:.0011,frequency_mhz:2412},
    {radio_mode:'esp_now_lr',seq:7,result:'SUCCESS',lat:null,lon:null,frequency_mhz:2412},
    {radio_mode:'lora',seq:8,result:'TIMEOUT',lat:0,lon:.002,frequency_mhz:920.6},
    {radio_mode:'lora',seq:9,result:'TX_ERROR',lat:null,lon:null,frequency_mhz:920.6},
  ]};
}

test('mode switching preserves independent radio/sequence identity and missing-GPS counts', () => {
  const data=report(), original=JSON.stringify(data);
  assert.equal(new Set(data.rows.map(api.rowId)).size,5);
  const counts=api.countRows(api.rowsFor(data,'lora'));
  assert.deepEqual(counts,{total:3,SUCCESS:1,TIMEOUT:1,TX_ERROR:1,TX_REJECTED:0,positioned:2,known:2,success_pct:50});
  const lr=api.countRows(api.rowsFor(data,'esp_now_lr'));
  assert.equal(lr.total,1);assert.equal(lr.positioned,0);assert.equal(lr.SUCCESS,1);
  assert.equal(JSON.stringify(data),original);
});

test('measured snapshot equality ignores labels but rejects moved/raised or unbound sources', () => {
  const source=report().source;
  assert.equal(api.sameSource(source,{...source,label:'Display rename'}),true);
  assert.equal(api.sameSource(source,{...source,lat:.001}),false);
  assert.equal(api.sameSource(source,{...source,antenna_m:4}),false);
  assert.equal(api.sameSource(source,{...source,id:9}),false);
  assert.equal(api.sameSource(null,source),null);
});

test('a frequency mismatch is checked for the displayed technology without copying mobile power', () => {
  const data=report(), context={active:true,source:data.source,displayedProfile:{technology:'lora',settings:{frequency_mhz:923,tx_dbm:13}}};
  assert.equal(api.conditionMessages(data,context,'lora').length,1);
  context.displayedProfile.settings.frequency_mhz=920.6;
  assert.deepEqual(api.conditionMessages(data,context,'lora'),[]);
  context.source={...data.source,antenna_m:10};
  assert.equal(api.conditionMessages(data,context,'lora').length,1);
  context.source=null;
  assert.ok(api.conditionMessages(data,context,'lora')[0].includes('予測対象'));
  assert.ok(api.conditionMessages({...data,source:null},context,'lora')[0].includes('未関連付け'));
});

test('workspace references require a server report fingerprint and bounded run identifier', () => {
  const value={run_id:'20261208T000000Z-1234abcd',report_sha256:'a'.repeat(64)};
  assert.equal(api.validateReference(value),true);
  assert.equal(api.validateReference({...value,report_sha256:''}),false);
  assert.equal(api.validateReference({...value,run_id:'../../another-file'}),false);
});

test('a cleared or superseded import cannot own the display after its late response', () => {
  const gate=api.requestGate(), first=gate.advance();
  assert.equal(gate.owns(first),true);
  const next=gate.advance();
  assert.equal(gate.owns(first),false);assert.equal(gate.owns(next),true);
  gate.advance();assert.equal(gate.owns(next),false);
});

test('GNSS interruptions are preserved even when adjacent valid positions are close in time', () => {
  const a=[0,.001,1000],b=[0,.002,2000],c=[0,.003,4000];
  assert.deepEqual(api.trackSegments({track:[a,b,c],track_segments:[[a,b],[c]]}),[[a,b],[c]]);
  assert.deepEqual(api.trackSegments({track:[a,b,null,c]}),[[a,b],[c]]);
  const d=[0,.004,40000];
  assert.deepEqual(api.trackSegments({track:[a,b,d]}),[[a,b],[d]]);
});
