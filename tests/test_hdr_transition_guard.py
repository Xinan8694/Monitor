import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import unittest

import hdrosd


class HDRTransitionGuardTests(unittest.TestCase):
    def setUp(self):
        self.guard = hdrosd.HDRTransitionGuard(settle_seconds=0.5)

    def test_unknown_never_becomes_sdr(self):
        self.assertFalse(self.guard.observe(None, 0.0))
        self.assertFalse(self.guard.observe(None, 1.0))
        self.assertIsNone(self.guard.candidate)
        self.assertIsNone(self.guard.confirmed)

    def test_sdr_requires_stable_reading(self):
        self.assertFalse(self.guard.observe(False, 0.0))
        self.assertFalse(self.guard.observe(False, 0.49))
        self.assertTrue(self.guard.observe(False, 0.5))
        self.guard.mark_applied(False, 0.5)
        self.assertFalse(self.guard.observe(False, 1.0))

    def test_rapid_toggle_discards_stale_candidate(self):
        self.assertFalse(self.guard.observe(False, 0.0))
        self.assertFalse(self.guard.observe(True, 0.2))
        self.assertFalse(self.guard.observe(True, 0.6))
        self.assertFalse(self.guard.observe(False, 0.65))
        self.assertFalse(self.guard.observe(False, 1.14))
        self.assertTrue(self.guard.observe(False, 1.16))

    def test_failed_write_retries_with_backoff(self):
        self.guard.observe(False, 0.0)
        self.assertTrue(self.guard.observe(False, 0.5))
        self.guard.mark_failed(False, 0.5)
        self.assertFalse(self.guard.observe(False, 0.99))
        self.assertTrue(self.guard.observe(False, 1.0))

    def test_failed_observation_of_new_state_restarts_debounce(self):
        self.guard.observe(False, 0.0)
        self.guard.observe(False, 0.5)
        self.guard.mark_applied(False, 0.5)
        self.guard.mark_failed(True, 0.6)
        self.assertFalse(self.guard.observe(True, 1.09))
        self.assertTrue(self.guard.observe(True, 1.1))

    def test_toggle_during_write_forces_final_state_resync(self):
        self.guard.observe(False, 0.0)
        self.assertTrue(self.guard.observe(False, 0.5))
        self.guard.mark_applied(False, 0.5)
        self.guard.observe(True, 1.0)
        self.assertTrue(self.guard.observe(True, 1.5))
        self.guard.mark_changed_during_write(False, 1.6)
        self.assertFalse(self.guard.observe(False, 2.09))
        self.assertTrue(self.guard.observe(False, 2.1))

    def test_hdr_api_failure_stays_unknown(self):
        original = hdrosd._read_hdr_windows
        try:
            hdrosd._read_hdr_windows = lambda: (_ for _ in ()).throw(OSError("display API failed"))
            self.assertIsNone(hdrosd.read_hdr())
        finally:
            hdrosd._read_hdr_windows = original


if __name__ == "__main__":
    unittest.main()
