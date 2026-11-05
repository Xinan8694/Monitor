import unittest
from unittest.mock import patch

import hdrosd


class FakeTray:
    def __init__(self):
        self.updates = []

    def update(self, status, kind="warn", mode=None):
        self.updates.append((status, kind, mode))


class MonitorAgentTests(unittest.TestCase):
    def setUp(self):
        self.tray = FakeTray()
        self.agent = hdrosd.MonitorAgent(self.tray)
        self.agent.snapshot = {"connected": True, "model": "test", "color": 3, "dimming": 0}

    def test_unknown_hdr_never_writes(self):
        with patch("hdrosd.apply", side_effect=AssertionError("must not write")):
            self.agent._sync(None)
        self.assertIsNone(self.agent.tracker.confirmed)

    def test_already_matching_registers_are_confirmed_without_write(self):
        with patch("hdrosd.read_hdr", return_value=False), \
             patch("hdrosd.apply", side_effect=AssertionError("unneeded write")):
            self.agent._sync(False)
        self.assertIs(self.agent.tracker.confirmed, False)

    def test_write_success_is_not_enough_without_matching_register_readback(self):
        self.agent.snapshot = {"connected": True, "model": "test", "color": 3, "dimming": 0}
        with patch("hdrosd.read_hdr", return_value=True), \
             patch("hdrosd.apply", return_value=(True, True)) as apply, \
             patch("hdrosd.collect_monitor_snapshot", return_value=(
                 {"connected": True, "model": "test", "color": 3, "dimming": 0}, True
             )):
            self.agent._sync(True)
        apply.assert_called_once_with(0, 3, False, expected_hdr=True)
        self.assertIsNone(self.agent.tracker.confirmed)

    def test_matching_register_readback_confirms_sync(self):
        self.agent.snapshot = {"connected": True, "model": "test", "color": 3, "dimming": 0}
        with patch("hdrosd.read_hdr", return_value=False), \
             patch("hdrosd.apply", side_effect=AssertionError("unneeded write")):
            self.agent._sync(False)
        self.assertIs(self.agent.tracker.confirmed, False)
        self.assertTrue(self.tray.updates)
        self.assertEqual(self.tray.updates[-1][0], "当前：SDR | 已同步")
        self.assertEqual(self.tray.updates[-1][2], "sdr")


if __name__ == "__main__":
    unittest.main()
