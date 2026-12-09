"""Self-contained local visual report; no tiles, scripts or assets from the Internet."""
from html import escape
import json

from .environment import TERRAIN_MODEL, SURFACE_MODEL, P2108_MODEL, OBSTACLE_MODEL
from .formats import require_report
from .planning_environment import SOURCE_KINDS, validate_report_model


MODEL_LABELS = {
    TERRAIN_MODEL: '地形のみ（DEM）',
    SURFACE_MODEL: '地表面を使う（DEM＋DSM）',
    P2108_MODEL: '周辺環境で補正（DEM＋P.2108）',
    OBSTACLE_MODEL: '障害物を考慮する（DSM推定）',
}
MODEL_NOTES = {
    TERRAIN_MODEL: 'DEMの地面標高と実アンテナ高さから、自由空間損失と単一の卓越ナイフエッジによる回折を計算しています。建物・樹木の個別形状は含みません。',
    SURFACE_MODEL: 'DEMを地面、DSMを建物・樹木を含む上面として使い、実アンテナ位置から単一の卓越ナイフエッジによる回折を計算しています。材質による透過や横方向への回り込みは未評価です。',
    P2108_MODEL: '地上高と周辺環境の代表高さの大きい方を各端点の計算用参照高さにし、DEMの基礎伝搬とITU-R P.2108 §3.1の両端補正を合成しています。見通し判定は実アンテナ位置によるものです。',
    OBSTACLE_MODEL: 'DSMの地上高と水平通過長による分類不明障害物の未校正損失仮説。実アンテナ位置は変更していません。',
}


def _saved_evidence(report):
    """Describe frozen evidence only: rendering must not load any provider."""
    kind = report['source_kind']
    if kind not in SOURCE_KINDS:
        raise ValueError('Unsupported network report elevation source')
    names = {'gsi_dem': 'GSI DEM（国土地理院標高タイル）',
             'registered_raster': '登録標高データ（保存したデータセットを使用）',
             'synthetic_test': '人工標高データ（実測・実地形ではありません）'}
    lines = []
    if kind == 'gsi_dem':
        lines.append(report.get('attribution') or '国土地理院 標高タイルを加工')
    elif kind == 'registered_raster':
        provider = report.get('environment_snapshot', {}).get('provider') or {}
        ground = report['plan'].get('environment', {}).get('ground', {})
        if ground.get('kind') != 'registered_dem':
            raise ValueError('Registered network report requires its dataset reference')
        label = provider.get('label') or ground['dataset_id']
        lines.append(f"データセット: {label} / {ground['dataset_id']}")
        lines.append(f"登録版: {ground['revision_sha256']}")
        for field, title in (('source', '出典'), ('license', '利用条件')):
            value = provider.get(field)
            if value:
                text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                lines.append(f'{title}: {text}')
    else:
        lines.append('SYNTHETIC TEST DATA / NOT GSI')
    return names[kind], lines


def render(report):
    require_report(report, 'afp-network-plan')
    validate_report_model(report)
    source, evidence = _saved_evidence(report)
    model = report['plan']['model']
    conditions = (f"{source} / 基準マージン {report['plan']['margin_db']} dB / "
                  f"{report['summary']['link_count']} リンク・プロファイル / {MODEL_LABELS[model]}")
    evidence_html = ''.join('<p class="note">' + escape(line) + '</p>' for line in evidence)
    # Escape HTML-significant characters even inside the non-executable JSON tag.
    data=json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    data=data.replace('&','\\u0026').replace('<','\\u003c').replace('>','\\u003e')
    return '''<!doctype html>
<html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AFP Lab | Network Planning</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f4;color:#22352e;font:14px system-ui,sans-serif}main{max-width:1100px;margin:auto;padding:20px}header{padding:12px 0}h1{font-size:26px;margin:0 0 5px}h2{font-size:17px;margin:0 0 12px}p{line-height:1.6;margin:8px 0}.muted{color:#596d65}.panel{background:white;border:1px solid #d6e1db;border-radius:9px;padding:16px;margin:12px 0}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}.metric{padding:12px;background:#f4f7f5;border-radius:6px}.metric strong{display:block;font-size:24px}.controls{display:flex;gap:12px;flex-wrap:wrap}.controls label{flex:1;min-width:180px;font-weight:600}select{display:block;width:100%;margin-top:5px;font:inherit;padding:7px;border:1px solid #b4c6bb;border-radius:5px;background:white;color:inherit}svg{width:100%;height:auto;display:block;background:#f6f9f7;border:1px solid #dce5df;border-radius:6px;margin:14px 0 5px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{text-align:left;padding:9px 8px;border-bottom:1px solid #e0e7e2;vertical-align:top}th{background:#f5f7f5}button{font:inherit;cursor:pointer;background:#fff;color:inherit;border:1px solid #9cb5a8;border-radius:5px;padding:5px 9px}.scroll{overflow-x:auto}.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px}.legend span{white-space:nowrap}.state-predicted_feasible{color:#147353;font-weight:600}.state-unknown{color:#576777}.state-below_margin,.state-no_compatible_route{color:#aa4638;font-weight:600}#details{overflow-wrap:anywhere}.note{font-size:12px;color:#5b6d65}
.note{overflow-wrap:anywhere}
</style>
<main><header><h1>AFP Lab — Network Planning</h1><p class="muted">通信網設計の候補評価 · 伝搬モデルによる予測、未校正</p></header>
<section class="panel"><h2>データ需要の評価</h2><div class="metrics" id="summary"></div><p id="conditions" class="note">''' + escape(conditions) + '''</p><p id="modelAssumption" class="note">''' + escape(MODEL_NOTES[model]) + '''</p>''' + evidence_html + '''</section>
<section class="panel"><h2>配置と経路候補</h2><div class="controls"><label>データ発生源<select id="source"></select></label><label>経路候補<select id="route"></select></label></div><svg id="map" viewBox="0 0 800 480" role="img" aria-label="ノード配置と選択した経路"></svg><div class="legend"><span style="color:#25734e">● Sensor / Mobile</span><span style="color:#29798c">■ Observation / Relay</span><span style="color:#313d5d">◆ Collector</span><span style="color:#8554ae">━ LoRa</span><span style="color:#247b51">━ ESP-NOW</span><span style="color:#286fa4">━ ESP-NOW LR</span></div><p id="details"></p><p class="note">局所座標の平面図（北が上）。背景地図・地形の断面ではありません。破線は条件不足または未知のリンクを含む診断用経路です。</p></section>
<section class="panel"><h2>全データ需要と経路候補</h2><div class="scroll"><table><thead><tr><th>発生源</th><th>Payload bps</th><th>判定</th><th>候補数</th><th>確認</th></tr></thead><tbody id="demands"></tbody></table></div></section>
<section class="panel"><h2>選択中のデータ需要の候補</h2><div class="scroll"><table><thead><tr><th>経路</th><th>最小マージン (dB)</th><th>確認</th></tr></thead><tbody id="alternatives"></tbody></table></div><p class="note">第一ホップと通信プロファイルごとに代表経路を一つ提示します。全経路の列挙や最適化ではありません。ホップ数が少ない順、同数なら最小マージンが大きい順です。</p></section>
<section class="panel"><h2>仮定・根拠</h2><div class="scroll"><table><thead><tr><th>Radio profile</th><th>周波数 MHz</th><th>TX dBm</th><th>感度 dBm</th><th>状態・根拠</th></tr></thead><tbody id="profiles"></tbody></table></div><p class="note">同一プロファイルを使用可能と宣言した局間の対称リンク予測です。実際の配送確率、電力、費用、容量、異種無線の中継実装は未評価。位置情報を含むローカルファイルを公開しないでください。</p></section></main>
<script id="data" type="application/json">''' + data + '''</script>
<script>
'use strict';
const r=JSON.parse(document.getElementById('data').textContent), $=id=>document.getElementById(id), nodes=new Map(r.plan.nodes.map(n=>[n.id,n]));
const state={predicted_feasible:'予測条件を満たす',unknown:'環境データ・設置条件が不明',below_margin:'マージン不足',no_compatible_route:'対応経路なし'};
const mode={lora:'LoRa',esp_now:'ESP-NOW',esp_now_lr:'ESP-NOW LR'}, colors={lora:'#8554ae',esp_now:'#247b51',esp_now_lr:'#286fa4'};
const label=n=>'N'+n.id+' '+n.label;
function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function td(row,text,cls){row.append(el('td',text,cls));}
function button(text,fn){const b=el('button',text);b.type='button';b.onclick=fn;return b;}
function pathText(p){return p.links.map(s=>'N'+s.src+' — '+mode[s.technology]+' → ').join('')+'N'+p.collector_id;}
for(const k of Object.keys(state)){const div=el('div',undefined,'metric');div.append(el('span',state[k]),el('strong',r.summary[k]));$('summary').append(div);}
for(const p of r.plan.profiles){const row=el('tr');for(const v of [p.id,p.settings.frequency_mhz,p.settings.tx_dbm,p.settings.sensitivity_dbm,p.status+' — '+p.source])td(row,v);$('profiles').append(row);}
r.demands.forEach((d,i)=>{const name=label(nodes.get(d.source_id));$('source').add(new Option(name,i));const tr=el('tr');td(tr,name);td(tr,d.demand.offered_payload_bps.toFixed(3));td(tr,state[d.state],'state-'+d.state);td(tr,d.alternatives.length);const cell=el('td');cell.append(button('表示',()=>{$('source').value=i;setSource();}));tr.append(cell);$('demands').append(tr);});
function setSource(){const d=r.demands[Number($('source').value)];$('route').replaceChildren();$('alternatives').replaceChildren();d.alternatives.forEach((p,i)=>{$('route').add(new Option(pathText(p),i));const tr=el('tr');td(tr,pathText(p));td(tr,p.bottleneck_margin_db.toFixed(1));const cell=el('td');cell.append(button('表示',()=>{$('route').value=i;draw();}));tr.append(cell);$('alternatives').append(tr);});if(!d.alternatives.length){$('route').add(new Option(d.diagnostic_path?'診断用経路（条件未達）':'経路なし','-1'));const tr=el('tr');td(tr,d.diagnostic_path?pathText(d.diagnostic_path):'経路なし');td(tr,'—');td(tr,'候補ではない');$('alternatives').append(tr);}draw();}
const ns='http://www.w3.org/2000/svg';function svg(tag,attrs,text){const e=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;return e;}
const xs=r.plan.nodes.map(n=>n.x),ys=r.plan.nodes.map(n=>n.y),xmin=Math.min(...xs),xmax=Math.max(...xs),ymin=Math.min(...ys),ymax=Math.max(...ys),scale=Math.min(650/Math.max(1,xmax-xmin),340/Math.max(1,ymax-ymin));
function pos(n){return [400+(n.x-(xmin+xmax)/2)*scale,240-(n.y-(ymin+ymax)/2)*scale];}
function draw(){const d=r.demands[Number($('source').value)],p=d.alternatives[Number($('route').value)]||d.diagnostic_path,map=$('map');map.replaceChildren();map.append(svg('text',{x:20,y:25,'font-size':12,fill:'#52655b'},'N ↑ / 局所座標'));const dist= [1,5,10,20,50,100,200,500,1000,2000,5000,10000].filter(v=>v*scale<=140).pop();if(dist){map.append(svg('line',{x1:25,y1:445,x2:25+dist*scale,y2:445,stroke:'#52655b','stroke-width':3}),svg('text',{x:25,y:463,'font-size':12,fill:'#52655b'},dist+' m'));}
 if(p)for(const l of p.links){const [x1,y1]=pos(nodes.get(l.src)),[x2,y2]=pos(nodes.get(l.dst)),cx=(x1+x2)/2,cy=(y1+y2)/2;map.append(svg('line',{x1,y1,x2,y2,stroke:colors[l.technology],'stroke-width':3,'stroke-dasharray':l.state==='eligible'?'none':'6 5'}));map.append(svg('text',{x:cx,y:cy-6,'text-anchor':'middle','font-size':12,fill:colors[l.technology],stroke:'#f6f9f7','stroke-width':4,'paint-order':'stroke'},mode[l.technology]+' / '+(l.margin_db==null?'不明':l.margin_db.toFixed(1)+' dB')));}
 for(const n of r.plan.nodes){const [x,y]=pos(n),selected=n.id===d.source_id,active=p?.nodes.includes(n.id);const c=n.role==='collector'?'#313d5d':['observation','relay'].includes(n.role)?'#29798c':'#25734e';if(selected)map.append(svg('circle',{cx:x,cy:y,r:17,fill:'none',stroke:'#1d5d43','stroke-width':2}));const attrs={fill:c,stroke:'white','stroke-width':2,opacity:active||selected?1:.65};if(n.role==='collector')map.append(svg('polygon',{points:`${x},${y-12} ${x+12},${y} ${x},${y+12} ${x-12},${y}`,...attrs}));else if(['observation','relay'].includes(n.role))map.append(svg('rect',{x:x-10,y:y-10,width:20,height:20,rx:3,...attrs}));else map.append(svg('circle',{cx:x,cy:y,r:9,...attrs}));const name=label(n),left=x>580,above=r.plan.nodes.indexOf(n)%2===1;const text=svg('text',{x:x+(left?-14:14),y:y+(above?-13:18),'text-anchor':left?'end':'start','font-size':12,fill:'#23382d',stroke:'#f6f9f7','stroke-width':3,'paint-order':'stroke'},name.length>26?name.slice(0,25)+'…':name);text.append(svg('title',{},name));map.append(text);}
 $('details').textContent=state[d.state]+(p?' / '+pathText(p)+' / 最小マージン '+(p.bottleneck_margin_db===null?'不明':p.bottleneck_margin_db.toFixed(1)+' dB'):'');}
$('source').onchange=setSource;$('route').onchange=draw;setSource();
</script></html>'''
