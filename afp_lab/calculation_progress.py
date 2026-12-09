"""Cooperative cancellation of one local Planner calculation, not a job queue."""
import re
import threading
import time
from contextlib import contextmanager

ROUTES = frozenset(('/api/coverage', '/api/radio-comparison', '/api/network-plan', '/api/environment/compare'))
CONTROL_ROUTE = '/api/calculation/control'


class Cancelled(Exception):
    """Deliberately not a ValueError/RuntimeError: never an unavailable model."""


class Calculation:
    def __init__(self, ident, route):
        self.ident, self.route = ident, route
        self.lock = threading.Lock()
        self.started = time.monotonic()
        self.stage, self.done, self.total = 'preparing', 0, None
        self.model, self.model_index, self.model_count = None, None, None
        self.cancel_requested = False

    def _check(self):
        if self.cancel_requested:
            raise Cancelled('Calculation cancelled')

    def phase(self, stage, *, model=None, index=None, count=None):
        with self.lock:
            self._check()
            self.stage, self.done, self.total = stage, 0, None
            if model is not None:
                self.model, self.model_index, self.model_count = model, index, count

    def __call__(self, done, total):
        with self.lock:
            self._check()
            self.done, self.total = done, total

    def finish(self):
        """Atomic cancellation boundary: after this point output may be saved."""
        with self.lock:
            self._check()
            self.stage = 'saving'

    def control(self, action):
        with self.lock:
            if action == 'cancel' and self.stage != 'saving':
                self.cancel_requested = True
            return dict(state='cancelling' if self.cancel_requested else self.stage,
                        done=self.done, total=self.total, model=self.model,
                        model_index=self.model_index, model_count=self.model_count,
                        elapsed_s=round(time.monotonic()-self.started, 2),
                        cancellable=self.stage != 'saving' and not self.cancel_requested)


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
        if set(request) != {'calculation_id', 'action'} or request['action'] not in ('status', 'cancel'):
            raise ValueError('Invalid calculation control request')
        ident = request['calculation_id']
        self.validate(ident)
        with self.lock:
            if self.active is None or self.active.ident != ident:
                return {'state': 'not_active'}
            return self.active.control(request['action'])
