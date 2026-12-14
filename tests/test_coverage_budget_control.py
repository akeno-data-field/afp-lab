"""Deterministic control-plane tests; no external dependencies or radio data."""
import threading
import time
import unittest
from unittest.mock import patch

from afp_lab.calculation_progress import Calculation, Calculations, Cancelled


def wait_for_pause(job, after=0, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = job.control('status')
        if status['state'] == 'paused_budget' and status['pause_id'] > after:
            return status
        time.sleep(.005)
    raise AssertionError('Expected a coverage budget pause')


class CoverageBudgetControlTests(unittest.TestCase):
    def test_resume_preserves_completed_cells_and_stale_token(self):
        job = Calculation('a'*32, '/api/coverage')
        job.phase('coverage')
        job.begin_coverage(8, 4, 12)
        visited, errors = [], []
        def run():
            try:
                for i in range(1, 9):
                    visited.append(i)
                    job(i, 8)
                    job.coverage_step(geometry=i*2, evaluation=i*2, classification=0, units=1)
                job.finish()
            except Exception as exc:
                errors.append(exc)
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        try:
            first = wait_for_pause(job)
            self.assertEqual(first['done'], 2)
            self.assertEqual(first['sample_counts']['geometry'], 4)
            self.assertEqual(visited, [1,2])
            self.assertEqual(job.control('resume', first['pause_id'])['sample_thresholds']['geometry'], 8)
            second = wait_for_pause(job, first['pause_id'])
            self.assertEqual(second['done'], 4)
            self.assertEqual(job.control('resume_all', first['pause_id'])['state'], 'paused_budget')
            self.assertFalse(job.continue_all)
            job.control('resume_all', second['pause_id'])
            worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(visited, list(range(1,9)))
            self.assertEqual(job.control('status')['state'], 'saving')
        finally:
            job.control('cancel'); worker.join(5)

    def test_cancel_while_paused_releases_worker(self):
        job = Calculation('b'*32, '/api/coverage')
        job.phase('coverage'); job.begin_coverage(5, 3, 9)
        errors = []
        def run():
            try:
                job(1, 5)
                job.coverage_step(geometry=7, evaluation=7, classification=0, units=1)
            except Cancelled as exc:
                errors.append(exc)
        worker = threading.Thread(target=run, daemon=True); worker.start()
        try:
            status = wait_for_pause(job)
            self.assertEqual(status['pause_reason'], ['geometry'])
            self.assertEqual(job.control('cancel')['state'], 'cancelling')
            worker.join(5)
            self.assertFalse(worker.is_alive())
            self.assertEqual(len(errors), 1)
        finally:
            job.control('cancel'); worker.join(5)

    def test_continue_all_is_per_calculation_not_per_model(self):
        job = Calculation('c'*32, '/api/environment/compare')
        job.phase('coverage', model='a', index=1, count=2)
        job.begin_coverage(2, 3, 9)
        done = threading.Event()
        def run():
            job(1, 2); job.coverage_step(geometry=4, evaluation=4, classification=0, units=1)
            job.phase('coverage', model='b', index=2, count=2)
            job.begin_coverage(2, 3, 9)
            job(1, 2); job.coverage_step(geometry=7, evaluation=13, classification=5_000_000, units=1)
            done.set()
        worker = threading.Thread(target=run, daemon=True);worker.start()
        try:
            status = wait_for_pause(job)
            job.control('resume_all', status['pause_id'])
            self.assertTrue(done.wait(5))
            self.assertEqual(job.control('status')['model'], 'b')
            self.assertEqual(job.control('status')['state'], 'coverage')
        finally:
            job.control('cancel'); worker.join(5)

    def test_eta_is_weighted_and_excludes_waiting(self):
        with patch('afp_lab.calculation_progress.time.monotonic', return_value=10.0) as clock:
            job = Calculation('d'*32, '/api/coverage')
            job.phase('coverage'); job.begin_coverage(1000, 10000, 12000)
            clock.return_value = 30.0
            job(20, 100)
            job.coverage_step(geometry=150, evaluation=150, classification=0, units=400)
            self.assertAlmostEqual(job.control('status')['remaining_s'], 30.0)
            # Simulate a pause/resume without sleeping in the test.
            job.paused_at = 30.0; job.pause_id = 1
            clock.return_value = 130.0
            self.assertEqual(job.control('status')['stage_active_s'], 20.0)
            job.control('resume', 1)
            clock.return_value = 140.0
            job(30, 100)
            job.coverage_step(geometry=200, evaluation=200, classification=0, units=100)
            self.assertAlmostEqual(job.control('status')['remaining_s'], 30.0)
            self.assertEqual(job.control('status')['stage_active_s'], 30.0)
            job.phase('coverage', model='next', index=2, count=2)
            self.assertIsNone(job.control('status')['remaining_s'])

    def test_no_pause_at_last_cell_and_control_validation(self):
        registry = Calculations()
        with registry.track('/api/coverage', 'e'*32) as job:
            job.phase('coverage');job.begin_coverage(1, 3, 9)
            job(1,1);job.coverage_step(geometry=10, evaluation=10, classification=0, units=1)
            self.assertEqual(job.control('status')['remaining_s'], 0.0)
            self.assertEqual(job.control('status')['state'], 'coverage')
            with self.assertRaises(ValueError):registry.control(dict(calculation_id=job.ident, action='resume'))
            with self.assertRaises(ValueError):registry.control(dict(calculation_id=job.ident, action='resume', pause_id=True))
            self.assertEqual(registry.control(dict(calculation_id='f'*32, action='resume', pause_id=1)), {'state':'not_active'})
            job.finish()
            self.assertEqual(job.control('cancel')['state'], 'saving')

    def test_timeout_prevents_orphaned_pause(self):
        job = Calculation('a'*32, '/api/coverage')
        job.phase('coverage');job.begin_coverage(2, 3, 9);job(1,2)
        with patch('afp_lab.calculation_progress.PAUSE_CONTACT_TIMEOUT_S', 0):
            with self.assertRaises(Cancelled):
                job.coverage_step(geometry=3, evaluation=3, classification=0, units=1)
        self.assertEqual(job.control('status')['state'], 'cancelling')
