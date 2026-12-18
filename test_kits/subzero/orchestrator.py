#!/usr/bin/env python3
"""Supervised subzero experiment; Mac terminal, Stage 3 hardware interfaces."""
import argparse
import json
import math
import select
import sys
import termios
import tty
import os
from rich.live import Live
from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.progress_bar import ProgressBar
from rich.text import Text
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from archive_result import archive
from check_power import Logger, discover_port, evaluate, require, PSU, serial, verify_start


def load_plan(path):
    p = json.loads(Path(path).read_text())
    for k in ('stable_sec','continuous_sec','soak_sec','cold_sec','on_sec','off_sec','settle_sec','tolerance_c','drift_c','temperature_timeout_sec'):
        require(type(p[k]) in (int,float) and math.isfinite(p[k]) and p[k]>0, 'Invalid '+k)
    require(type(p['cycles']) is int and 1<=p['cycles']<=20, 'Invalid cycles')
    require(1<=p['settle_sec']<=10 and p['on_sec']>=3 and p['off_sec']>=3, 'Invalid power timing')
    require(isinstance(p['targets'],list) and 1<=len(p['targets'])<=20, 'Invalid targets')
    require(all(x is None or (type(x) in (int,float) and math.isfinite(x) and -30<=x<=40) for x in p['targets']), 'Invalid target')
    p.setdefault('thermal_window_sec',p['stable_sec'])
    require(type(p['thermal_window_sec']) in (int,float) and 0<p['thermal_window_sec']<=min(p['stable_sec'],p['soak_sec']), 'Invalid thermal window')
    require(p.get('mode', 'subzero') in ('subzero', 'ambient_endurance'), 'Invalid mode')
    if p.get('mode') == 'ambient_endurance':
        require(p['targets'] == [None], 'Endurance requires one ambient target')
    return p


class Keys:
    def __enter__(self):
        require(sys.stdin.isatty(), 'Interactive terminal required')
        self.fd=sys.stdin.fileno(); self.old=termios.tcgetattr(self.fd); tty.setcbreak(self.fd); return self
    def __exit__(self,*args): termios.tcsetattr(self.fd,termios.TCSADRAIN,self.old)
    def get(self):
        return os.read(self.fd,1).decode("ascii",errors="ignore").upper() if select.select([sys.stdin],[],[],0)[0] else ''


class Dashboard:
    def __init__(self, live):
        self.live=live; self.history=deque(maxlen=6); self.measurement=None
        self.stage='Preparing'; self.target='Ambient'; self.index=0; self.total=0
        self.elapsed=0; self.seconds=0; self.status='PREPARING'; self.manual=False; self.paused=False
        self.reason=''; self.state='UNKNOWN'; self.v=0; self.a=0; self.session='-'
    def note(self, message):
        self.history.append(time.strftime('%H:%M:%S')+' '+message)
    def render(self):
        mode='MANUAL' if self.manual else 'AUTO'
        header=Text(f'Temperature {self.index}/{self.total} | {self.target} | {mode} | {self.status}',style='bold yellow' if self.manual or self.paused else 'bold cyan')
        progress=ProgressBar(total=max(1,self.seconds),completed=min(self.elapsed,self.seconds))
        table=Table(expand=True); [table.add_column(x) for x in ('DUT','Voltage','Current','Power')]
        m=self.measurement
        if m:
            for r in m['power']:
                table.add_row(str(r['channel']+1)+(' REF' if r['channel']==3 else ''),f"{r['voltage_v']:.3f} V",f"{r['current_a']*1000:.2f} mA",f"{r['power_w']*1000:.1f} mW")
        temps='Waiting for measurements' if not m else f"DUT1: {m['temperature'][0]['probe_c']:.2f} C   REF: {m['temperature'][1]['probe_c']:.2f} C"
        return Group(Panel(Group(header,Text(self.stage,style='bold'),Text(f'{self.elapsed:.1f} / {self.seconds:g} s'),progress,Text(self.reason)),title='AFP SUBZERO'),Panel(Group(table,Text(temps),Text(f'PSU {self.state} | {self.v:.3f} V / {self.a:.3f} A | SD {self.session}')),title='Measurements'),Panel(Text('\n'.join(self.history) or 'No events'),title='Recent events'),Panel(Text('S Start | N Finish | P Pause/Resume | R Reset timer\nM Auto/Manual | E Emergency stop | H Help | Ctrl+C Abort'),title='Controls'))
    def refresh(self): self.live.update(self.render(),refresh=True)


class Engine:
    def __init__(self,psu,logger,p,emit,key,ui):
        self.psu,self.logger,self.p,self.emit,self.key=psu,logger,p,emit,key
        self.manual=False; self.paused=False; self.overrides=0; self.on=False; self.ui=ui
    def sample(self, settled=True):
        state=self.psu.state(); v=self.psu.number('meas_v'); a=self.psu.number('meas_a'); m=self.logger.sample(True)
        self.emit('SAMPLE',state=state,voltage=v,current=a,logger=m)
        require(state==('ON' if self.on else 'OFF'),'PSU state mismatch')
        require(0<=v<=5.3 and abs(a)<=.5,'PSU safety limit')
        for r in m['power']: require(abs(r['voltage_v'])<=5.3 and abs(r['current_a'])<=.5,'DUT safety limit')
        if settled:
            require(4.7<=v<=5.3 if self.on else abs(v)<=.1,'PSU not settled')
            evaluate(m,self.on,.005)
        self.ui.measurement=m; self.ui.state=state; self.ui.v=v; self.ui.a=a
        return m,v,a
    def mark(self,name,**kw):
        m=self.logger.request('marker',True)
        require(m['recording'] and m['folder']==self.logger.session[0],'Marker failed')
        self.emit(name,logger=m,**kw)
    def power(self,on):
        self.ui.reason=''; self.ui.stage='Switching power '+('ON' if on else 'OFF'); self.ui.status='SETTLING'; self.ui.note(self.ui.stage); self.ui.refresh()
        self.mark('POWER_COMMAND',on=on); self.psu.switch(on); self.on=on; start=time.monotonic()
        while True:
            if self.key()=='E': raise KeyboardInterrupt('Emergency stop')
            m,v,a=self.sample(False); self.ui.refresh()
            try:
                require(4.7<=v<=5.3 if on else abs(v)<=.1,'PSU settling'); evaluate(m,on,.005)
            except RuntimeError:
                require(time.monotonic()-start<self.p['settle_sec'],'Power settling timeout')
            else:
                require(time.monotonic()-start<=self.p['settle_sec'],'Power settling timeout')
                self.emit('SETTLED',on=on,elapsed_s=time.monotonic()-start); self.ui.note('Power settled'); self.ui.refresh(); return
            time.sleep(.5)
    def stage(self,name,seconds,target=None,thermal=False,gate=False):
        self.mark('STAGE_ENTER',stage=name,target=target); self.ui.stage=name; self.ui.seconds=seconds; self.ui.note(name)
        window=self.p['thermal_window_sec']; self.ui.reason=''; started=not (gate or self.manual); elapsed=0.; last=time.monotonic(); wall=last; hist=deque(); last_sample=None; self.paused=False
        while True:
            m,_,_=self.sample(); now=time.monotonic(); k=self.key(); dt=now-last; last=now
            if k=='E': raise KeyboardInterrupt('Emergency stop')
            if k=='H': self.ui.note('S starts waiting stage; N finishes started stage; R resets timer')
            if k=='M': self.manual=not self.manual; self.emit('MODE',manual=self.manual); self.ui.note('Mode: '+('MANUAL' if self.manual else 'AUTO'))
            if k=='P': self.paused=not self.paused; self.emit('PAUSE',paused=self.paused); self.ui.note('Paused' if self.paused else 'Resumed')
            if k=='S' and not started: started=True; hist.clear(); elapsed=0; self.emit('MANUAL_START',stage=name); self.ui.note('Manual start')
            if k=='R': elapsed=0; hist.clear(); wall=now; self.emit('RETRY_TIMER',stage=name); self.ui.note('Timer reset')
            if started and not self.paused and k not in ('S','R','P'): elapsed+=dt
            t=m['temperature'][0]['probe_c']; stamp=m['temperature'][0]['sample_ms']
            if thermal and started and not self.paused and stamp!=last_sample:
                hist.append((now,t)); last_sample=stamp
                while len(hist)>1 and hist[1][0]<=now-window: hist.popleft()
            if self.paused: hist.clear()
            ready=elapsed>=seconds
            if thermal:
                span=now-hist[0][0] if hist else 0
                spread=max(x[1] for x in hist)-min(x[1] for x in hist) if hist else 0
                target_ok=target is None or bool(hist) and all(abs(x[1]-target)<=self.p['tolerance_c'] for x in hist)
                ready=ready and len(hist)>1 and span>=window and spread<=self.p['drift_c'] and target_ok
                self.ui.reason=f'Window {min(span,window):.1f}/{window:g}s | Range {spread:.2f}/{self.p["drift_c"]:.2f} C | Target {"OK" if target_ok else "WAIT"}'
                if not ready: self.ui.reason+=' | Waiting for '+('minimum duration' if elapsed<seconds else 'full window' if span<window else 'temperature range' if spread>self.p['drift_c'] else 'target')
                else: self.ui.reason+=' | Criteria met'
            elif gate: self.ui.reason='Press S only after confirming safe to energize' if not started else 'Safety confirmation received'

            self.ui.elapsed=elapsed; self.ui.manual=self.manual; self.ui.paused=self.paused
            self.ui.status='WAIT S' if not started else 'PAUSED' if self.paused else 'READY - N to finish' if ready and self.manual else 'READY' if ready else 'RUN'
            if k=='N' and not started: self.ui.note('Start with S first')
            if k=='S' and started: self.ui.note('Stage running')
            self.ui.refresh()
            if k=='N' and started:
                self.overrides+=1; self.mark('MANUAL_FINISH',stage=name,criteria_met=ready); break
            if started and ready and not self.manual and not self.paused: self.mark('AUTO_FINISH',stage=name); break
            if thermal and now-wall>=self.p['temperature_timeout_sec'] and not self.manual:
                self.manual=True; self.emit('THERMAL_TIMEOUT',stage=name); self.ui.note('Temperature timeout: MANUAL; N or R')
            time.sleep(.5)
        self.ui.note("Stage finished")
    def run(self):
        if self.p.get('mode') == 'ambient_endurance':
            self.ui.index=1; self.ui.total=1; self.ui.target='Ambient endurance'
            self.power(False)
            self.stage('Confirm safe to energize (ambient endurance)',0,gate=True)
            self.power(True)
            self.stage('Ambient continuous operation',self.p['continuous_sec'])
            self.power(False)
            self.stage('Ambient cooling observation',self.p['soak_sec'])
            return
        for i,target in enumerate(self.p['targets']):
            self.ui.index=i+1; self.ui.total=len(self.p['targets']); self.ui.target='Ambient rehearsal' if target is None else f'{target:g} C'
            self.power(False)
            self.stage('Confirm safe to energize (ambient rehearsal)' if target is None else f'Set chamber {target:g} C; confirm safe to energize (condensation check)',0,gate=True)
            self.power(True)
            self.stage('Powered temperature stability',self.p['stable_sec'],None if self.p.get('powered_ignore_target',False) else target,True)
            self.stage('Continuous operation',self.p['continuous_sec'])
            self.power(False)
            self.stage('Unpowered soak',self.p['soak_sec'],target,True)
            self.power(True); self.stage('Cold start',self.p['cold_sec']); self.power(False)
            for j in range(self.p['cycles']):
                self.stage(f'Cycle {j+1} OFF',self.p['off_sec']); self.power(True)
                self.stage(f'Cycle {j+1} ON',self.p['on_sec']); self.power(False)
            self.stage('Final OFF',self.p['off_sec'])


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--plan',required=True); ap.add_argument('--port'); ap.add_argument('--url',default='http://192.168.4.1'); ap.add_argument('--arm',action='store_true'); ap.add_argument('--log',type=Path,default=Path(datetime.now().strftime('orchestrator_%Y%m%d_%H%M%S.jsonl'))); a=ap.parse_args()
    if not a.arm: ap.error('--arm required')
    created=False
    try:
        p=load_plan(a.plan); port=a.port or discover_port(); print('USB port:',port)
        with a.log.open('x') as f, Keys() as keys, serial.Serial(port,115200,timeout=.5,write_timeout=1,exclusive=True) as ser:
            created=True
            def emit(event,**data):
                f.write(json.dumps(dict(event=event,utc=datetime.now(timezone.utc).isoformat(),monotonic=time.monotonic(),**data))+'\n'); f.flush()
            ser.reset_input_buffer(); psu=PSU(ser); print(psu.identify()); verify_start(psu.status()); logger=Logger(a.url)
            info=logger.request('info'); require(info['version'] in ('0.1.6','0.1.7') and info['api_version']==1 and info['power_period_ms']==100 and info['temperature_period_ms']==1000,'Wrong logger firmware')
            require(not logger.request('status')['recording'],'Existing recording; stop manually'); evaluate(logger.sample(False),False,.005)
            emit('PLAN',plan=p)
            try:
                s=logger.request('recording/start',True); require(s['recording'] and not s['storage_error'],'Start failed'); logger.session=(s['folder'],s['session_start_ms']); emit('START',session=logger.session)
                with Live(auto_refresh=False,screen=True) as live:
                    ui=Dashboard(live); ui.session=s['folder']; engine=Engine(psu,logger,p,emit,keys.get,ui); engine.run()
            finally:
                try:
                    psu.switch(False); require(psu.state()=='OFF','OFF not verified'); emit('OUTPUT_OFF')
                except BaseException:
                    print('\nOFF NOT VERIFIED: turn output OFF at front panel NOW',file=sys.stderr); raise
                finally:
                    try:
                        s=logger.request('recording/stop',True); require(not s['recording'] and not s['storage_error'],'Stop failed'); emit('STOP',logger=s)
                    except BaseException:
                        print('\nSD stop not verified; inspect Cardputer',file=sys.stderr); raise
            result='COMPLETE_WITH_MANUAL_OVERRIDES' if engine.overrides else 'COMPLETE'; emit(result,overrides=engine.overrides); print(result,logger.session)
        return 0
    except (Exception,KeyboardInterrupt) as e:
        print('\nABORT:',e,'; verify front-panel output OFF',file=sys.stderr); return 1
    finally:
        if created:
            try:
                path,complete=archive(a.log, a.url, Path(a.plan))
                print('Result archive:',path, 'COMPLETE' if complete else 'PARTIAL')
                if not complete: return 2
            except (Exception,KeyboardInterrupt) as e:
                print('Archive failed; original log retained:',e,file=sys.stderr); return 2

if __name__=='__main__': sys.exit(main())
