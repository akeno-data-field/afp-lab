#!/usr/bin/env python3
"""Stage 3: guarded four-channel power cycling and recording acceptance."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time
from urllib.request import Request, build_opener, ProxyHandler

from afp_dc310s_v0_1_1 import PSU, serial, verify_start, list_ports


def discover_port():
    candidates = [p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x1A86, 0x7523)]
    require(candidates, "DC310S USB serial adapter not detected; check power, USB cable/contact and port")
    require(len(candidates) == 1, "Multiple matching USB adapters; specify --port explicitly: " + ", ".join(candidates))
    return candidates[0]


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


class Logger:
    def __init__(self, url):
        self.url = url.rstrip('/') + '/api/'
        self.opener = build_opener(ProxyHandler({}))
        self.previous = None
        self.session = None

    def request(self, path, post=False):
        with self.opener.open(Request(self.url + path, data=b'' if post else None), timeout=8 if post else 3) as r:
            return json.load(r)

    def sample(self, recording):
        m = self.request('measurements')
        require(m['hub_ok'] and m['sd_ok'] and not m['storage_error'] and m['recording'] == recording, 'Logger state invalid')
        require(0 <= m['snapshot_age_ms'] <= 500, 'Stale snapshot')
        if self.previous:
            require(m['sequence'] > self.previous['sequence'] and m['uptime_ms'] > self.previous['uptime_ms'], 'Logger stopped/rebooted')
        if recording:
            require((m['folder'], m['session_start_ms']) == self.session, 'Session changed')
        for key, ids, fields, age in [('power', range(4), ('voltage_v','current_a','power_w'), 500), ('temperature', range(4,6), ('probe_c','internal_c'), 2500)]:
            rows = m[key]
            require([r['channel'] for r in rows] == list(ids), 'Channel layout invalid')
            for i,r in enumerate(rows):
                require(r['found'] and r['valid'] and 0 <= m['uptime_ms']-r['sample_ms'] <= age, 'Invalid/stale channel')
                require(all(math.isfinite(r[f]) for f in fields), 'Nonfinite reading')
                if self.previous:
                    require(r['errors'] == self.previous[key][i]['errors'], 'Sensor error increased')
        self.previous = m
        return m


def evaluate(m, on, min_current):
    for r in m['power']:
        v, a = r['voltage_v'], r['current_a']
        require((4.5 <= v <= 5.3 and min_current <= a <= .5) if on else (abs(v) <= .2 and abs(a) <= .005), f"CH{r['channel']} unexpected {'ON' if on else 'OFF'}: {v} V {a} A")


def run(psu, logger, args, emit):
    verify_start(psu.status())
    info = logger.request('info')
    require(info['version'] in ('0.1.5', '0.1.6', '0.1.7') and info['api_version']==1 and info['power_period_ms']==100 and info['temperature_period_ms']==1000, 'Wrong logger firmware')
    require(not logger.request('status')['recording'], 'Existing recording; stop manually')
    evaluate(logger.sample(False), False, args.min_ma/1000)
    attempted = False
    try:
        attempted = True
        s = logger.request('recording/start', True)
        require(s['recording'] and not s['storage_error'], 'Recording start failed')
        logger.session = (s['folder'], s['session_start_ms'])
        emit('START', session=logger.session)
        def phase(on, seconds, attempt):
            label = 'ON' if on else 'OFF'
            marker = logger.request('marker', True)
            require(marker['recording'] and marker['folder']==logger.session[0], 'Marker failed')
            emit('COMMAND', attempt=attempt, state=label, logger=marker)
            psu.switch(on)
            start = time.monotonic()
            settled = None
            while True:
                state = psu.state()
                v,a = psu.number('meas_v'),psu.number('meas_a')
                m = logger.sample(True)
                emit('SAMPLE', attempt=attempt, state=state, voltage=v, current=a, logger=m)
                require(state==label, 'PSU state mismatch')
                require(0 <= v <= 5.3 and abs(a) <= .5, 'PSU readback outside safety limits')
                for r in m['power']:
                    require(abs(r['voltage_v']) <= 5.3 and abs(r['current_a']) <= .5, 'DUT readback outside safety limits')
                now = time.monotonic()
                try:
                    require((4.7<=v<=5.3 and 0<=a<=.5) if on else abs(v)<=.1, 'PSU not settled')
                    evaluate(m,on,args.min_ma/1000)
                except RuntimeError as e:
                    if settled is not None or now-start >= args.settle_sec:
                        raise
                    emit('SETTLING', attempt=attempt, state=label, detail=str(e))
                else:
                    if settled is None:
                        require(now-start <= args.settle_sec, 'Settling deadline exceeded')
                        settled = now
                        emit('SETTLED', attempt=attempt, state=label, elapsed_s=now-start)
                    if now-settled >= seconds: break
                time.sleep(.5)
        phase(False,args.off_sec,0)
        for i in range(1,args.count+1):
            phase(True,args.on_sec,i)
            phase(False,args.off_sec,i)
    finally:
        try:
            psu.switch(False)
            require(abs(psu.number('meas_v'))<=.1, 'Residual PSU voltage')
        except BaseException:
            print('OFF NOT VERIFIED: turn OFF at front panel immediately',file=sys.stderr)
            raise
        finally:
            if attempted:
                try:
                    s=logger.request('recording/stop',True)
                    require(not s['recording'] and not s['storage_error'], 'Stop failed')
                    emit('STOP',logger=s)
                except BaseException:
                    print('Recording stop not confirmed; inspect Cardputer',file=sys.stderr)
                    raise
    print('PASS: power cycling; audit SD session',logger.session[0])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',help='Override automatic USB adapter detection')
    p.add_argument('--settle-sec',type=float,default=5)
    p.add_argument('--url',default='http://192.168.4.1')
    p.add_argument('--arm',action='store_true')
    p.add_argument('--count',type=int,default=3)
    p.add_argument('--on-sec',type=float,default=10)
    p.add_argument('--off-sec',type=float,default=5)
    p.add_argument('--min-ma',type=float,default=5)
    p.add_argument('--log',type=Path,default=Path(datetime.now().strftime('power_%Y%m%d_%H%M%S.jsonl')))
    a=p.parse_args()
    if not (a.arm and 1<=a.count<=20 and 3<=a.on_sec<=60 and 3<=a.off_sec<=60 and 0<a.min_ma<=100 and 1<=a.settle_sec<=10):
        p.error('Require --arm, count 1-20, durations 3-60 s, min-ma >0 and <=100')
    try:
        port = a.port or discover_port()
        print(f"USB port: {port}")
        with a.log.open('x',encoding='utf-8') as f:
            def emit(event,**data):
                f.write(json.dumps(dict(event=event,utc=datetime.now(timezone.utc).isoformat(),monotonic=time.monotonic(),**data))+'\n'); f.flush()
                print(event,data.get('attempt',''),data.get('state',''),flush=True)
            with serial.Serial(port,115200,bytesize=8,parity='N',stopbits=1,timeout=.5,write_timeout=1,exclusive=True) as ser:
                ser.reset_input_buffer()
                psu=PSU(ser)
                try:
                    print(psu.identify())
                except Exception as e:
                    raise RuntimeError(f"DC310S identification failed on {port}; check USB connection and device: {e}") from e
                run(psu,Logger(a.url),a,emit)
        return 0
    except (Exception,KeyboardInterrupt) as e:
        print(f'FAIL: {e}; check front-panel output OFF',file=sys.stderr)
        return 1

if __name__=='__main__': sys.exit(main())
