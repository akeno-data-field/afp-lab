#!/usr/bin/env python3
"""AFP Sub-zero: DC310S controller, single-DUT bench rehearsal (v0.1.1)."""
import argparse
import csv
from datetime import datetime, timezone
import math
from pathlib import Path
import sys
import time

import serial
from serial.tools import list_ports

QUERIES = {
    'output': 'output?',
    'set_v': 'voltage?',
    'set_a': 'current?',
    'ovp_v': 'voltage:limit?',
    'ocp_a': 'current:limit?',
    'meas_v': 'measure:voltage?',
    'meas_a': 'measure:current?',
}
EXPECTED = {'set_v': 5.0, 'set_a': 0.5, 'ovp_v': 6.0, 'ocp_a': 0.6}
FIELDS = ['timestamp_utc', 'elapsed_s', 'attempt_id', 'event', 'output',
          'meas_v', 'meas_a', 'detail']


class PSU:
    def __init__(self, ser):
        self.ser = ser

    def send(self, cmd):
        self.ser.write((cmd + '\n').encode('ascii'))
        self.ser.flush()

    def query(self, cmd):
        self.send(cmd)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            raw = self.ser.readline()
            if not raw:
                continue
            if not raw.endswith(b'\n'):
                raise RuntimeError(f'Incomplete response to {cmd}: {raw!r}')
            value = raw.decode('ascii').strip()
            if not value or value.upper() == 'OK':
                continue
            if value.upper() == 'ERR':
                raise RuntimeError(f'DC310S returned ERR for {cmd}')
            return value
        raise TimeoutError(f'No response to {cmd}')

    def identify(self):
        ident = self.query('*idn?')
        fields = [x.strip().upper() for x in ident.split(',')]
        if len(fields) < 2 or fields[0] not in ('KIPRIM', 'OWON') or fields[1] != 'DC310S':
            raise RuntimeError(f'Expected KIPRIM or OWON DC310S, received {ident!r}; no control command sent')
        return ident

    def state(self):
        val = self.query('output?').upper()
        states = {'ON': 'ON', 'OFF': 'OFF', '1': 'ON', '0': 'OFF'}
        if val not in states:
            raise RuntimeError(f'Unexpected output state: {val!r}')
        return states[val]

    def number(self, key):
        val = float(self.query(QUERIES[key]))
        if not math.isfinite(val):
            raise RuntimeError(f'Invalid reading: {key}')
        return val

    def status(self):
        return {'output': self.state(), **{k: self.number(k) for k in QUERIES if k != 'output'}}

    def switch(self, on):
        self.send(f'output {int(on)}')
        time.sleep(0.2)
        expected = 'ON' if on else 'OFF'
        got = self.state()
        if got != expected:
            raise RuntimeError(f'Output verification failed: expected {expected}, got {got}')
        return got


def verify_start(s):
    if s['output'] != 'OFF':
        raise RuntimeError('Output must be OFF before starting; turn it off at the panel')
    for k, target in EXPECTED.items():
        if abs(s[k] - target) > 0.005:
            raise RuntimeError(f'{k}={s[k]:.3f}; expected {target:.3f}. Correct on front panel, then retry.')
    if abs(s['meas_v']) > 0.1:
        raise RuntimeError('Output voltage has not fallen to near zero; inspect before starting')


def show_status(s):
    print(f"OUTPUT: {s['output']}")
    print(f"SET:    {s['set_v']:.3f} V / {s['set_a']:.3f} A")
    print(f"LIMIT:  OVP {s['ovp_v']:.3f} V / OCP {s['ocp_a']:.3f} A")
    print(f"MEAS:   {s['meas_v']:.3f} V / {s['meas_a']:.3f} A")


class EventLog:
    def __init__(self, file):
        self.file = file
        self.writer = csv.DictWriter(file, fieldnames=FIELDS)
        self.writer.writeheader()
        self.t0 = time.monotonic()

    def log(self, attempt, event, output='', v='', a='', detail=''):
        row = dict(timestamp_utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
                   elapsed_s=f'{time.monotonic()-self.t0:.3f}', attempt_id=attempt,
                   event=event, output=output, meas_v=v, meas_a=a, detail=detail)
        self.writer.writerow(row)
        self.file.flush()
        print(f"{row['elapsed_s']:>8}s  {attempt:>2}  {event:<15} {output:<3}  {v} V  {a} A {detail}", flush=True)


def snapshot(psu, log, attempt, expected):
    state = psu.state()
    v, a = psu.number('meas_v'), psu.number('meas_a')
    log.log(attempt, 'READBACK', state, v, a)
    if state != expected:
        raise RuntimeError(f'Output unexpectedly {state}')
    if expected == 'ON' and not 4.7 <= v <= 5.3:
        raise RuntimeError(f'Unexpected supply voltage: {v} V')
    if expected == 'OFF' and abs(v) > 0.1:
        raise RuntimeError(f'Output still reads {v} V; verify complete power removal')


def change(psu, log, attempt, on):
    label = 'ON' if on else 'OFF'
    log.log(attempt, 'CMD_' + label)
    state = psu.switch(on)
    log.log(attempt, 'VERIFIED_' + label, state)


def cycle(psu, args):
    if not args.arm:
        raise RuntimeError('Cycle requires --arm after checking the wiring and front-panel settings')
    s = psu.status()
    show_status(s)
    verify_start(s)
    out = Path(args.csv) if args.csv else Path(datetime.now().strftime('controller_%Y%m%d_%H%M%S.csv'))
    print(f'CSV: {out.resolve()}')
    attempt = 0
    # Exclusive creation prevents accidentally overwriting a previous experiment.
    with out.open('x', newline='', encoding='utf-8') as f:
        log = EventLog(f)
        try:
            log.log(0, 'START', 'OFF')
            time.sleep(args.off_sec)
            snapshot(psu, log, 0, 'OFF')
            for attempt in range(1, args.count + 1):
                change(psu, log, attempt, True)
                time.sleep(args.on_sec)
                snapshot(psu, log, attempt, 'ON')
                change(psu, log, attempt, False)
                time.sleep(args.off_sec)
                snapshot(psu, log, attempt, 'OFF')
            log.log(attempt, 'COMPLETE', 'OFF')
        finally:
            # Never rely on file logging for the shutdown itself.
            try:
                state = psu.switch(False)
            except BaseException as exc:
                print(f'WARNING: OFF NOT VERIFIED ({exc}). Turn output OFF at the front panel immediately.', file=sys.stderr)
                raise
            log.log(attempt, 'FINAL_OFF', state)


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('ports', help='List serial ports; sends no commands')
    for name in ('status', 'off', 'cycle'):
        sp = sub.add_parser(name)
        sp.add_argument('--port', required=True, help='Explicit DC310S serial port, e.g. /dev/cu.usbserial-110')
        if name == 'cycle':
            sp.add_argument('--count', type=int, default=3)
            sp.add_argument('--on-sec', type=float, default=10)
            sp.add_argument('--off-sec', type=float, default=5)
            sp.add_argument('--csv', help='New CSV filename (must not exist)')
            sp.add_argument('--arm', action='store_true', help='Explicitly permit output energization')
    a = p.parse_args()
    if a.command == 'cycle':
        if not 1 <= a.count <= 100 or not (1 <= a.on_sec <= 600) or not (3 <= a.off_sec <= 600):
            p.error('Require 1-100 cycles, ON 1-600 s, OFF 3-600 s')
    return a


def main():
    args = parse_args()
    if args.command == 'ports':
        for port in list_ports.comports():
            print(f'{port.device}\t{port.description}\t{port.hwid}')
        return 0
    try:
        with serial.Serial(args.port, 115200, bytesize=8, parity='N', stopbits=1,
                           timeout=0.5, write_timeout=1, exclusive=True) as ser:
            ser.reset_input_buffer()
            psu = PSU(ser)
            print(psu.identify())
            if args.command == 'status':
                show_status(psu.status())
            elif args.command == 'off':
                print('OUTPUT:', psu.switch(False))
            else:
                cycle(psu, args)
    except KeyboardInterrupt:
        print('Interrupted. Check the front-panel output is OFF.', file=sys.stderr)
        return 130
    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        if args.command != 'status':
            print('Check the front-panel output is OFF; use its On/Off button if needed.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
