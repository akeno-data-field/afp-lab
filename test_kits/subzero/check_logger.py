#!/usr/bin/env python3
"""Read-only live acceptance check and optional SD CSV audit (stdlib only)."""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import statistics
import sys
import time
from urllib.request import Request, build_opener, ProxyHandler
import zipfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def live(base, duration, interval, recording=True):
    opener = build_opener(ProxyHandler({}))
    def get(path):
        with opener.open(base.rstrip('/') + '/api/' + path, timeout=3) as response:
            return json.load(response)
    info = get('info')
    require(info['api_version'] == 1, 'Unsupported API version')
    require(info['power_period_ms'] == 100 and info['temperature_period_ms'] == 1000, 'Unexpected periods')
    print('INFO:', info)
    previous = None
    first = None
    count = 0
    start = time.monotonic()
    while True:
        status = get('status')
        m = get('measurements')
        for s in (status, m):
            require(s['hub_ok'] and s['sd_ok'] and s['recording'] == recording and not s['storage_error'], 'Logger not ready/recording')
            require(0 <= s['snapshot_age_ms'] <= 500, 'Stale snapshot')
        require(status['sequence'] <= m['sequence'], 'Sequence reversed')
        if previous:
            require(m['sequence'] > previous['sequence'] and m['uptime_ms'] > previous['uptime_ms'], 'Snapshot stopped or rebooted')
            require(m['folder'] == previous['folder'] and m['session_start_ms'] == previous['session_start_ms'], 'Recording session changed')
        for key, channels, fields, age in [('power', range(4), ('voltage_v','current_a','power_w'), 500), ('temperature', range(4,6), ('probe_c','internal_c'), 2500)]:
            rows = m[key]
            require([r['channel'] for r in rows] == list(channels), 'Wrong channel layout')
            for i,r in enumerate(rows):
                require(r['found'] and r['valid'], f"Invalid CH{r['channel']}")
                require(all(isinstance(r[f], (int,float)) and math.isfinite(r[f]) for f in fields), 'Invalid numeric value')
                require(0 <= m['uptime_ms'] - r['sample_ms'] <= age, 'Stale channel')
                if previous:
                    require(r['errors'] == previous[key][i]['errors'], 'Sensor error counter changed')
                if first:
                    require(r['sample_ms'] >= first[key][i]['sample_ms'], 'Sample clock reversed')
        if first is None:
            first = m
        previous = m
        count += 1
        print(f"{time.monotonic()-start:6.1f}s seq={m['sequence']} " + ' '.join(f"CH{r['channel']}={r['voltage_v']:.3f}V/{r['current_a']*1000:.1f}mA" for r in m['power']) + ' ' + ' '.join(f"CH{r['channel']}={r['probe_c']:.2f}C" for r in m['temperature']), flush=True)
        if time.monotonic()-start >= duration:
            break
        time.sleep(interval)
    require(all(r['sample_ms'] > first[k][i]['sample_ms'] for k in ('power','temperature') for i,r in enumerate(previous[k])), 'Channel did not advance')
    print(f'PASS: live API ({count} polls), session {previous["folder"]}')


def recording_check(base, duration, interval):
    opener = build_opener(ProxyHandler({}))
    def request(path, post=False):
        req = Request(base.rstrip('/') + '/api/' + path, data=b'' if post else None)
        with opener.open(req, timeout=8) as response:
            return json.load(response)
    initial = request('status')
    require(request('info')['version'] == '0.1.5', 'Stage 2 firmware required')
    require(not initial['recording'], 'Existing recording: stop manually before test')
    require(initial['sd_ok'] and not initial['storage_error'], 'SD not ready')
    live(base, 3, interval, recording=False)
    try:
        started = request('recording/start', True)
        require(started['recording'] and not started['storage_error'], 'Start failed')
        duplicate = request('recording/start', True)
        require(duplicate['recording'] and duplicate['folder'] == started['folder'] and duplicate['session_start_ms'] == started['session_start_ms'], 'Duplicate start changed session')
        live(base, duration, interval)
        marked = request('marker', True)
        require(marked['recording'] and marked['folder'] == started['folder'], 'Marker failed')
    finally:
        try:
            stopped = request('recording/stop', True)
            require(not stopped['recording'] and not stopped['storage_error'], 'Stop failed')
        except Exception:
            print('STOP not confirmed: check Cardputer and stop with S if REC', file=sys.stderr)
            raise
    duplicate = request('recording/stop', True)
    require(not duplicate['recording'] and duplicate['folder'] == stopped['folder'], 'Duplicate stop failed')
    live(base, 3, interval, recording=False)
    print('PASS: recording control; audit SD session', started['folder'])


def audit(read, session):
    events = list(csv.DictReader(io.StringIO(read('events.csv'))))
    require(events and events[0]['event'] == 'START' and events[-1]['event'] == 'STOP', 'Session lacks START/STOP')
    end = int(events[-1]['elapsed_ms'])
    require(end > 0, 'Empty session')
    print(f'SD session {session}: {end/1000:.3f}s')
    for name, channels, period in [('power',range(4),100),('temperature',range(4,6),1000)]:
        groups = {c:[] for c in channels}
        for r in csv.DictReader(io.StringIO(read(name+'.csv'))):
            require(r['valid']=='1' and r['status']=='OK', f'Invalid {name} row: {r}')
            groups[int(r['channel'])].append(int(r['elapsed_ms']))
        for c,ts in groups.items():
            require(len(ts)>1, f'Insufficient CH{c} samples')
            gaps = [b-a for a,b in zip(ts,ts[1:])]
            require(min(gaps)>0 and max(gaps)<=period*1.5, f'CH{c} sample gap')
            require(0<=ts[0]<=period*1.5 and 0<=end-ts[-1]<=period*1.5, f'CH{c} boundary gap')
            print(f'CH{c}: n={len(ts)} interval min/median/max={min(gaps)}/{statistics.median(gaps):g}/{max(gaps)} ms')
    print('PASS: SD audit')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url',default='http://192.168.4.1')
    p.add_argument('--duration',type=float,default=60)
    p.add_argument('--interval',type=float,default=1)
    p.add_argument('--sd',type=Path,help='Stopped session directory or ZIP')
    p.add_argument('--session',help='ZIP session directory, e.g. SZ0005')
    p.add_argument('--recording',action='store_true',help='Create and stop a test recording on v0.1.5')
    p.add_argument('--offline',action='store_true',help='Only audit SD')
    a=p.parse_args()
    try:
        require(math.isfinite(a.duration) and a.duration>=3 and math.isfinite(a.interval) and a.interval>=0.2,'Invalid timing')
        require(not a.offline or a.sd,'--offline requires --sd')
        if a.recording:
            require(not a.offline, '--recording conflicts with --offline')
            recording_check(a.url,a.duration,a.interval)
        elif not a.offline: live(a.url,a.duration,a.interval)
        if a.sd:
            if a.sd.is_dir(): audit(lambda n:(a.sd/n).read_text(),a.sd.name)
            else:
                require(a.session,'ZIP requires --session')
                with zipfile.ZipFile(a.sd) as z: audit(lambda n:z.read(a.session.rstrip('/')+'/'+n).decode('utf-8-sig'),a.session)
        return 0
    except (Exception, KeyboardInterrupt) as e:
        print(f'FAIL: {e}',file=sys.stderr); return 1

if __name__=='__main__': sys.exit(main())
