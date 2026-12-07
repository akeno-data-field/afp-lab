"""Bounded deterministic store-and-forward schedule on frozen network routes.
Ideal conflict-free arbitration; not a simulation of a deployed MAC.
"""
import argparse
from collections import deque
import heapq
import json
import math
from pathlib import Path

from .network_flow import evaluate as evaluate_flow, first_candidates, SCHEMA_FLOW
from .network_capacity import default_model, validate_model, SCHEMA as CAPACITY
from .terrain import number

SCHEMA = 'afp-network-temporal-v1'
SETTINGS = 'afp-network-temporal-settings-v1'
US = 1_000_000
MAX_SAMPLES = 10_000
MAX_FRAMES = 20_000


def default_settings():
    return dict(schema=SETTINGS, duration_s=600, phase_policy='synchronous',
                aggregation_window_s=0, send_spread_s=10, phase_offsets_s={})


def micros(seconds):
    return max(0, round(seconds * US))


def validate_settings(report, settings):
    if (not isinstance(settings, dict) or set(settings) != set(default_settings())
            or settings['schema'] != SETTINGS
            or settings['phase_policy'] not in ('synchronous', 'staggered', 'staggered_send', 'explicit')):
        raise ValueError('Invalid temporal settings')
    duration = number(settings['duration_s'], 'duration_s', 1, 86400)
    window = number(settings['aggregation_window_s'], 'aggregation_window_s', 0, 3600)
    spread = number(settings['send_spread_s'], 'send_spread_s', 0, 3600)
    offsets = settings['phase_offsets_s']
    demands = {str(d['source_id']): d['demand'] for d in report['demands']}
    if not isinstance(offsets, dict) or (set(offsets) != set(demands) if settings['phase_policy']=='explicit' else bool(offsets)):
        raise ValueError('Explicit phase policy requires one offset per demand; otherwise offsets must be empty')
    phases = {}; send_offsets = {}
    for rank, key in enumerate(sorted(demands, key=int)):
        interval = number(demands[key]['interval_s'], 'interval_s', .1, 31_536_000)
        phase = (number(offsets[key], 'phase_offset_s', 0, interval) if settings['phase_policy']=='explicit'
                 else interval * rank / len(demands) if settings['phase_policy']=='staggered' else 0.)
        if micros(phase) >= micros(interval):
            raise ValueError('Phase offset must be smaller than the generation interval')
        phases[key] = micros(phase) / US
        send_offsets[key] = micros(min(spread, interval)*rank/len(demands))/US if settings['phase_policy']=='staggered_send' else 0.
    return dict(schema=SETTINGS, duration_s=micros(duration)/US, phase_policy=settings['phase_policy'],
                aggregation_window_s=micros(window)/US, send_spread_s=micros(spread)/US,
                phase_offsets_s=phases if settings['phase_policy']=='explicit' else {}), phases, send_offsets


def evaluate(report, chosen, model=None, settings=None):
    """No DEM lookup. Generate samples in [0,horizon), finish only exchanges ending <= horizon."""
    flow = evaluate_flow(report, chosen)
    model = validate_model(report, default_model(report) if model is None else model)
    settings, phases, send_offsets = validate_settings(report, default_settings() if settings is None else settings)
    models = model['profiles']
    if any(l['profile_id'] not in models for l in flow['links']):
        raise ValueError('Temporal simulation requires capacity models for every assigned link')
    # Packetization is explicit in this simulator, not the mean ideal packing bound.
    horizon = micros(settings['duration_s']); window = micros(settings['aggregation_window_s'])
    nodes = {n['id']: n for n in report['plan']['nodes']}
    sources = {s['source_id']: s for s in flow['sources']}
    demands = {d['source_id']: d for d in report['demands']}
    prepared = []; offered = frame_bound = 0
    for src in sorted(demands):
        d = demands[src]['demand']; size = d['bytes_per_sample']
        if type(size) is not int or not 1 <= size <= 1_000_000:
            raise ValueError('Invalid sample bytes')
        interval = micros(number(d['interval_s'], 'interval_s', .1, 31_536_000))
        if not math.isclose(d['offered_payload_bps'], 8*size/d['interval_s'], rel_tol=1e-12):
            raise ValueError('Saved payload rate differs from sample demand')
        phase = micros(phases[str(src)])
        count = max(0, (horizon-1-phase)//interval+1)
        offered += count
        path = []
        s = sources[src]
        if s['assignment_state']=='assigned':
            path = [(h['src'],h['dst'],h['profile_id']) for h in demands[src]['alternatives'][s['candidate_index']]['links']]
            frame_bound += count * sum((size + models[p]['payload_limit_bytes']-1)//models[p]['payload_limit_bytes'] for _,_,p in path)
        prepared.append((src, size, interval, phase, count, path))
    if offered > MAX_SAMPLES or frame_bound > MAX_FRAMES:
        raise ValueError(f'Temporal budget exceeded: {offered}/{MAX_SAMPLES} samples, {frame_bound}/{MAX_FRAMES} separate data frames. Shorten duration.')

    events = []; order = 0
    def event(t, kind, data):
        nonlocal order
        order += 1; heapq.heappush(events,(t,kind,order,data))
    for src,size,interval,phase,count,path in prepared:
        for k in range(count): event(phase+k*interval,1,(src,size,path))
    # Queues contain remaining fragments at one directed hop. Custody of a whole
    # sample moves only after the final fragment of that hop has completed.
    queues = {}; queued_bytes = {}; samples = {}; frames = []
    radio_busy = {}; tx_ready = {}; channel_busy = {}; radios = {}; channels = {}
    rows = {n: dict(node_id=n, role=v['role'], generated_samples=0, generated_bytes=0,
                    collected_samples=0, collected_bytes=0, unassigned_bytes=0,
                    backlog_bytes=0, peak_backlog_bytes=0, backlog=[[0,0]]) for n,v in nodes.items()}
    by_source = {s: dict(source_id=s, generated_samples=0, generated_bytes=0,
                        delivered_samples=0, delivered_bytes=0, unassigned_samples=0,
                        unassigned_bytes=0, pending_samples=0, pending_bytes=0) for s in sources}

    def change(n,t,delta):
        r=rows[n]; r['backlog_bytes']+=delta
        if r['backlog_bytes']<0: raise RuntimeError('Negative payload custody')
        r['peak_backlog_bytes']=max(r['peak_backlog_bytes'],r['backlog_bytes'])
        points=r['backlog']; point=[t/US,r['backlog_bytes']]
        if points[-1][0]==point[0]: points[-1]=point
        else: points.append(point)

    def enqueue(sid,t, custody=True):
        s=samples[sid]; key=s['path'][s['hop']]
        queues.setdefault(key,deque()).append([sid,s['size'],t])
        queued_bytes[key]=queued_bytes.get(key,0)+s['size']
        if custody: change(key[0],t,s['size'])

    def generate(t,data):
        src,size,path=data; n=rows[src]; r=by_source[src]
        for row in (n,r): row['generated_samples']+=1; row['generated_bytes']+=size
        sid=len(samples)+1
        s=dict(source=src,size=size,born=t,path=path,hop=0,finished=None)
        samples[sid]=s
        if not path:
            n['unassigned_bytes']+=size; r['unassigned_bytes']+=size; r['unassigned_samples']+=1
        else:
            hold=micros(send_offsets[str(src)])
            if hold:
                change(src,t,size); event(t+hold,2,sid)
            else: enqueue(sid,t)

    def release(t,data):
        key,finished=data
        for sid in finished:
            s=samples[sid]; change(key[0],t,-s['size']); s['hop']+=1
            if s['hop']==len(s['path']):
                s['finished']=t; r=rows[key[1]]; r['collected_samples']+=1; r['collected_bytes']+=s['size']
                r=by_source[s['source']]; r['delivered_samples']+=1; r['delivered_bytes']+=s['size']
            else: enqueue(sid,t)

    def resources(key):
        a,b,p=key; m=models[p]; g=m['radio_group']; return (a,g),(b,g),m['channel_group'],m

    def earliest(key):
        q=queues[key]; a,b,c,m=resources(key)
        ready=q[0][2]
        if window and nodes[key[0]]['role'] in ('relay','observation') and queued_bytes[key]<m['payload_limit_bytes']:
            ready+=window
        return max(ready,radio_busy.get(a,0),radio_busy.get(b,0),channel_busy.get(c,0),tx_ready.get(a,0))

    def count_radio(key, direction, duration, start, end):
        r=radios.setdefault(key,dict(node_id=key[0],radio_group=key[1],tx_us=0,rx_us=0,reserved_us=0,tx_frames=0,rx_frames=0))
        used=max(0,min(horizon,end)-start)
        r[direction+'_us']+=min(duration,used)
        if start<horizon: r[direction+'_frames']+=1

    def start_frame(t,key):
        q=queues[key]; a,b,c,m=resources(key); limit=m['payload_limit_bytes']
        aggregate=window>0 and nodes[key[0]]['role'] in ('relay','observation')
        chunks=[]; finished=[]; payload=0; oldest=q[0][2]
        while q and payload<limit:
            item=q[0]; sid,remaining,entered=item; take=min(remaining,limit-payload)
            chunks.append(dict(sample_id=sid,source_id=samples[sid]['source'],bytes=take)); payload+=take
            queued_bytes[key]-=take; item[1]-=take
            if item[1]==0: q.popleft(); finished.append(sid)
            if not aggregate: break
        # Ceil positive airtimes to integer microseconds. ACK is an explicit reverse
        # transmission, not an instantaneous receipt or a measured turnaround.
        dur=max(1,math.ceil(((payload+m['data_overhead_bytes'])*8/m['bit_rate_bps']+m['data_fixed_ms']/1000)*US))
        ack_dur=math.ceil((8*m['ack_wire_bytes']/m['bit_rate_bps']+m['ack_fixed_ms']/1000)*US)
        data_end=t+dur; ack_start=max(data_end,tx_ready.get(b,0)) if ack_dur else None
        end=ack_start+ack_dur if ack_dur else data_end
        tx_ready[a]=t+math.ceil(m['tx_start_interval_ms']*1000)
        if ack_dur: tx_ready[b]=ack_start+math.ceil(m['tx_start_interval_ms']*1000)
        radio_busy[a]=radio_busy[b]=channel_busy[c]=end
        count_radio(a,'tx',dur,t,data_end); count_radio(b,'rx',dur,t,data_end)
        if ack_dur:
            count_radio(b,'tx',ack_dur,ack_start,end); count_radio(a,'rx',ack_dur,ack_start,end)
        reserved=max(0,min(horizon,end)-t)
        for r in (a,b): radios[r]['reserved_us']+=reserved
        ch=channels.setdefault(c,dict(channel_group=c,airtime_us=0,reserved_us=0))
        ch['airtime_us']+=max(0,min(horizon,data_end)-t)+(max(0,min(horizon,end)-ack_start) if ack_dur else 0)
        ch['reserved_us']+=reserved
        frames.append(dict(src=key[0],dst=key[1],profile_id=key[2],radio_group=a[1],channel_group=c,
                           payload_bytes=payload,chunks=chunks,oldest_queued_s=oldest/US,
                           data_start_s=t/US,data_end_s=data_end/US,ack_start_s=ack_start/US if ack_dur else None,
                           exchange_end_s=end/US,complete=end<=horizon))
        event(end,0,(key,finished))

    now=0
    while now<=horizon:
        while events and events[0][0]<=now:
            t,kind,_,data=heapq.heappop(events)
            if kind==0: release(t,data)
            elif kind==1: generate(t,data)
            else: enqueue(data,t,custody=False)
        if now==horizon: break
        candidates=[(earliest(k),q[0][2],k) for k,q in queues.items() if q]
        if candidates:
            ready,_,key=min(candidates)
            if ready<=now:
                start_frame(now,key); continue
        else: ready=horizon
        now=min(horizon,ready,events[0][0] if events else horizon)

    delays=[]; sd={n:[] for n in sources}; sample_rows=[]
    for sid,s in samples.items():
        state='delivered' if s['finished'] is not None else 'pending' if s['path'] else 'unassigned'
        sample_rows.append(dict(sample_id=sid,source_id=s['source'],payload_bytes=s['size'],
                                generated_s=s['born']/US,delivered_s=s['finished']/US if state=='delivered' else None,
                                delay_s=(s['finished']-s['born'])/US if state=='delivered' else None,
                                state=state,collector_id=s['path'][-1][1] if s['path'] else None,
                                pending_node_id=s['path'][s['hop']][0] if state=='pending' else None))
        if s['finished'] is not None:
            delay=(s['finished']-s['born'])/US; delays.append(delay); sd[s['source']].append(delay)
        elif s['path']:
            r=by_source[s['source']]; r['pending_samples']+=1; r['pending_bytes']+=s['size']
    def delay_stats(values):
        v=sorted(values)
        return dict(mean_s=math.fsum(v)/len(v),p95_s=v[math.ceil(.95*len(v))-1],max_s=v[-1]) if v else dict(mean_s=None,p95_s=None,max_s=None)
    for src,r in by_source.items():
        r['delay']=delay_stats(sd[src])
        if r['generated_bytes']!=r['delivered_bytes']+r['pending_bytes']+r['unassigned_bytes']:
            raise RuntimeError('Temporal payload does not balance')
    for r in rows.values():
        if r['backlog'][-1][0]!=horizon/US: r['backlog'].append([horizon/US,r['backlog_bytes']])
    def total(k): return sum(r[k] for r in by_source.values())
    if sum(r['backlog_bytes'] for r in rows.values())!=total('pending_bytes'):
        raise RuntimeError('Temporal custody does not balance')
    rr=[]; cc=[]
    for key,r in sorted(radios.items()):
        rr.append(dict(node_id=key[0],radio_group=key[1],tx_seconds=r['tx_us']/US,rx_seconds=r['rx_us']/US,
                       reserved_seconds=r['reserved_us']/US,occupancy_pct=100*(r['tx_us']+r['rx_us'])/horizon,
                       reserved_pct=100*r['reserved_us']/horizon,tx_frames=r['tx_frames'],rx_frames=r['rx_frames']))
    for key,c in sorted(channels.items()):
        cc.append(dict(channel_group=key,airtime_seconds=c['airtime_us']/US,reserved_seconds=c['reserved_us']/US,
                       airtime_pct=100*c['airtime_us']/horizon,reserved_pct=100*c['reserved_us']/horizon))
    summary={k:total(k) for k in ('generated_samples','generated_bytes','delivered_samples','delivered_bytes','pending_samples','pending_bytes','unassigned_samples','unassigned_bytes')}
    summary.update(data_frames_started=len(frames),data_exchanges_completed=sum(f['complete'] for f in frames),
                   ack_frames_started=sum(f['ack_start_s'] is not None and f['ack_start_s']<horizon/US for f in frames),
                   delay=delay_stats(delays),max_node_backlog_bytes=max((r['peak_backlog_bytes'] for r in rows.values()),default=0))
    return dict(schema=SCHEMA,source_kind=report['source_kind'],assignment=flow['assignment'],capacity_model=model,
                settings=settings,resolved_phase_offsets_s=phases,resolved_send_offsets_s=send_offsets,summary=summary,sources=list(by_source.values()),
                nodes=[rows[k] for k in sorted(rows)],radios=rr,channels=cc,samples=sample_rows,frames=frames,
                interpretation='Ideal deterministic, conflict-free centralized arbitration. Each selected hop uses affine capacity timing and one modeled ACK if configured. No spatial reuse inside channel_group. Both radios and channel reserved through ACK wait; independent radios/domains can run concurrently. TX-start pacing per previous frame. Optional staggered_send holds each local sample until its source offset without changing generation time. FIFO within directed link; earliest eligible start, then oldest queued and link key. Aggregation only at observation/relay nodes on same outgoing hop, send full frames immediately or at oldest queued fragment deadline. Complete sample forwarded only after last fragment exchange. Backlog is logical payload custody including in-flight and reassembly, not physical RAM. Finite horizon: unfinished is pending, not failed. Unassigned generation counted separately. No retries, RF collisions, stochastic loss, external traffic, CPU overhead, buffer drops, actual MAC, or regulatory/delivery guarantee. Mean packing policy is not used; aggregation window controls temporal packetization.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--report',type=Path,required=True)
    g=p.add_mutually_exclusive_group(required=True); g.add_argument('--first',action='store_true');g.add_argument('--assignment',type=Path)
    p.add_argument('--model',type=Path);p.add_argument('--settings',type=Path);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args(argv)
    def load(path): return json.loads(path.read_text(encoding='utf-8-sig'))
    try:
        report=load(a.report); chosen=first_candidates(report) if a.first else load(a.assignment); model=None; settings=None
        if chosen.get('schema')==SCHEMA: model=chosen['capacity_model']; settings=chosen['settings']
        elif chosen.get('schema')==CAPACITY: model=chosen['model']
        if chosen.get('schema') in (SCHEMA,CAPACITY,SCHEMA_FLOW): chosen=chosen['assignment']
        result=evaluate(report,chosen,load(a.model) if a.model else model,load(a.settings) if a.settings else settings)
        a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n')
        for k,v in result['summary'].items(): print(f'{k}: {v}')
        print(a.out)
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,RuntimeError) as exc: p.exit(1,f'Error: {exc}\n')


if __name__=='__main__': main()
