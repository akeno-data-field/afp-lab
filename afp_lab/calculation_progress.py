"""Cooperative progress, cancellation and coverage budget confirmation.

One local Planner calculation, not a job queue. A paused worker keeps its
result grid and bounded caches; control requests use the separate control route.
"""
import json
from pathlib import Path
import re
import threading
import time
from contextlib import contextmanager

ROUTES = frozenset(('/api/coverage', '/api/radio-comparison', '/api/network-plan', '/api/environment/compare', '/api/link-design'))
CONTROL_ROUTE = '/api/calculation/control'
PAUSE_CONTACT_TIMEOUT_S = 300


class Cancelled(Exception):
    """Deliberately not a ValueError/RuntimeError: never an unavailable model."""


class Calculation:
    def __init__(self, ident, route):
        self.ident, self.route = ident, route
        self.lock = threading.Condition()
        self.started = time.monotonic()
        self.last_contact = self.started
        self.model, self.model_index, self.model_count = None, None, None
        self.cancel_requested = False
        self.continue_all = False
        self.pause_id = 0  # monotonic across models: stale resume cannot skip a new pause
        self.stage_times = {}
        self.timing_started = self.started
        self.timing_stage = 'preparing'
        self._reset_stage('preparing')

    def _reset_stage(self, stage):
        self.stage, self.done, self.total = stage, 0, None
        self.stage_started = time.monotonic()
        self.paused_at, self.paused_s = None, 0.0
        self.pause_reason = []
        self.sample_counts, self.sample_limits, self.sample_thresholds = {}, {}, {}
        self.work_done, self.work_total = 0, None
        self.remaining_s = None

    def _check(self):
        if self.cancel_requested:
            raise Cancelled('Calculation cancelled')

    def _active_s(self):
        now = self.paused_at if self.paused_at is not None else time.monotonic()
        return max(0.0, now - self.stage_started - self.paused_s)

    def _estimate(self):
        if not self.total or not self.done:
            return None
        if self.done >= self.total:
            return 0.0
        # Avoid a misleading estimate during warm-up. For coverage use nominal
        # path work (distance/step + a cell overhead); the observed elapsed time
        # reflects actual native sampling, data gaps and the current machine.
        if self.done < min(10, max(1, self.total // 4)):
            return None
        done, total = ((self.work_done, self.work_total) if self.work_total is not None
                       else (self.done, self.total))
        if not done or total is None or self._active_s() < 0.25:
            return None
        return round(max(0.0, total - done) * self._active_s() / done, 1)

    def _timing_transition(self, stage):
        now = time.monotonic()
        self.stage_times[self.timing_stage] = self.stage_times.get(self.timing_stage, 0.) + now-self.timing_started
        self.timing_started, self.timing_stage = now, stage

    def timing(self):
        with self.lock:
            now=time.monotonic(); times=self.stage_times.copy()
            times[self.timing_stage]=times.get(self.timing_stage,0.)+now-self.timing_started
            return {'elapsed_s':round(now-self.started,2),'phases_s':{k:round(v,2) for k,v in times.items()},
                    'basis':'wall-clock; includes budget confirmation waits'}

    def phase(self, stage, *, model=None, index=None, count=None):
        with self.lock:
            self._check()
            self._timing_transition(stage)
            self._reset_stage(stage)
            if model is not None:
                self.model, self.model_index, self.model_count = model, index, count

    def __call__(self, done, total):
        with self.lock:
            self._check()
            self.done, self.total = done, total
            if self.work_total is None:
                self.remaining_s = self._estimate()

    def begin_coverage(self, work_total, geometry_limit, evaluation_limit, classification_limit=4_000_000):
        """Called only for interactive coverage with a resolved environment."""
        with self.lock:
            self._check()
            self.work_total = work_total
            self.work_done = 0
            self.sample_limits = dict(geometry=geometry_limit, evaluation=evaluation_limit,
                                      classification=classification_limit)
            self.sample_counts = dict.fromkeys(self.sample_limits, 0)
            self.sample_thresholds = self.sample_limits.copy()

    def coverage_step(self, *, geometry, evaluation, classification, units):
        """At a completed grid boundary, after all its radio profiles.

        The caller has already recorded the completed cell and exact work. No
        link is retried on resume. Limits are confirmation thresholds, not
        memory allocations. One cell may cross more than one threshold.
        """
        with self.lock:
            self._check()
            self.work_done += units
            self.sample_counts = dict(geometry=geometry, evaluation=evaluation,
                                      classification=classification)
            self.remaining_s = self._estimate()
            crossed = [key for key, threshold in self.sample_thresholds.items()
                       if self.sample_counts[key] >= threshold]
            if (not crossed or self.continue_all or self.done >= self.total):
                return
            self.pause_id += 1
            self.pause_reason = crossed
            self.paused_at = time.monotonic()
            while self.paused_at is not None and not self.cancel_requested:
                # A disconnected browser must not leave the Planner permanently
                # locked. Active status polling renews this lease during a pause.
                if time.monotonic() - max(self.last_contact, self.paused_at) >= PAUSE_CONTACT_TIMEOUT_S:
                    self.cancel_requested = True
                    break
                self.lock.wait(timeout=1)
            self._check()

    def finish(self):
        """Atomic cancellation boundary: after this point output may be saved."""
        with self.lock:
            self._check()
            self._timing_transition('saving')
            self.stage = 'saving'
            self.remaining_s = None

    def control(self, action, pause_id=None):
        with self.lock:
            self.last_contact = time.monotonic()
            if action == 'cancel' and self.stage != 'saving':
                self.cancel_requested = True
                self.lock.notify_all()
            elif (action in ('resume', 'resume_all') and self.paused_at is not None
                  and not self.cancel_requested and pause_id == self.pause_id):
                if action == 'resume_all':
                    self.continue_all = True
                for key, quantum in self.sample_limits.items():
                    # A single expensive cell can cross several increments.
                    if self.sample_counts[key] >= self.sample_thresholds[key]:
                        self.sample_thresholds[key] = (self.sample_counts[key] // quantum + 1) * quantum
                self.paused_s += time.monotonic() - self.paused_at
                self.paused_at = None
                self.pause_reason = []
                self.lock.notify_all()
            paused = self.paused_at is not None and not self.cancel_requested
            return dict(state='cancelling' if self.cancel_requested else 'paused_budget' if paused else self.stage,
                        done=self.done, total=self.total, model=self.model,
                        model_index=self.model_index, model_count=self.model_count,
                        elapsed_s=round(time.monotonic()-self.started, 2),
                        stage_active_s=round(self._active_s(), 2), remaining_s=self.remaining_s,
                        sample_counts=self.sample_counts.copy(), sample_thresholds=self.sample_thresholds.copy(),
                        pause_id=self.pause_id if paused else None, pause_reason=list(self.pause_reason),
                        cancellable=self.stage != 'saving' and not self.cancel_requested)


def record_timing(progress, result, output):
    """Best-effort diagnostic sidecar; never change a frozen report or its SHA."""
    if progress is None or not isinstance(result,dict):return
    timing=progress.timing()
    result['calculation_timing']=timing
    directory=result.get('directory')
    if not isinstance(directory,str):return
    try:
        root=Path(output).resolve();dest=Path(directory).resolve()
        if dest!=root and dest.is_relative_to(root) and dest.is_dir():
            with (dest/'calculation-timing.json').open('x',encoding='utf-8') as f:
                json.dump(timing,f,ensure_ascii=False,indent=2);f.write('\n')
    except (OSError,ValueError) as exc:
        # A report that was saved successfully is still a success.
        print('Calculation timing not saved:',exc,flush=True)


class Calculations:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = None

    @staticmethod
    def validate(ident):
        if not isinstance(ident, str) or not re.fullmatch(r'[a-f0-9]{32}', ident):
            raise ValueError('Invalid calculation ID')

    @contextmanager
    def track(self, route, ident):
        if ident is None:
            yield None
            return
        self.validate(ident)
        if route not in ROUTES:
            raise ValueError('Unsupported calculation route')
        job = Calculation(ident, route)
        with self.lock:
            if self.active is not None:
                raise ValueError('Another calculation is tracked')
            self.active = job
        try:
            yield job
        finally:
            with self.lock:
                self.active = None

    def control(self, request):
        action = request.get('action')
        if action in ('status', 'cancel'):
            valid = set(request) == {'calculation_id', 'action'}
        elif action in ('resume', 'resume_all'):
            valid = (set(request) == {'calculation_id', 'action', 'pause_id'}
                     and type(request['pause_id']) is int and request['pause_id'] > 0)
        else:
            valid = False
        if not valid:
            raise ValueError('Invalid calculation control request')
        ident = request['calculation_id']
        self.validate(ident)
        with self.lock:
            if self.active is None or self.active.ident != ident:
                return {'state': 'not_active'}
            return self.active.control(action, request.get('pause_id'))
