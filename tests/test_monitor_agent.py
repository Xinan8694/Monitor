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
        self.agent.snapshot = {"connected": True, "color": 3, "dimming": 0, "brightness": 42}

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
        with patch("hdrosd.read_hdr", return_value=True), \
             patch("hdrosd.apply", return_value=(True, True)) as apply, \
             patch("hdrosd.collect_monitor_snapshot", return_value=(
                 {"connected": True, "color": 3, "dimming": 0, "brightness": 42}, True
             )):
            self.agent._sync(True)
        apply.assert_called_once_with(0, 3, False, expected_hdr=True)
        self.assertIsNone(self.agent.tracker.confirmed)

    def test_tooltip_contains_only_requested_fields(self):
        self.agent._publish(False)
        self.assertEqual(self.tray.updates[-1][0], "SDR  分区控光:关  亮度:42")
        self.assertEqual(self.tray.updates[-1][2], "sdr")
        self.assertNotIn("同步", self.tray.updates[-1][0])
        self.assertNotIn("ADB", self.tray.updates[-1][0])

    def test_unknown_hdr_is_not_assumed_to_be_sdr(self):
        self.agent._publish(None)
        self.assertEqual(self.tray.updates[-1][0], "?  分区控光:关  亮度:42")
        self.assertIsNone(self.tray.updates[-1][2])

    def test_hdr_tooltip_shows_actual_local_dimming_and_backlight(self):
        self.agent.snapshot.update(dimming=3, brightness=68)
        self.agent._publish(True)
        self.assertEqual(self.tray.updates[-1][0], "HDR  分区控光:高  亮度:68")
        self.assertEqual(self.tray.updates[-1][2], "hdr")

    def test_backlight_register_is_batched_with_display_state(self):
        actual = {
            hdrosd._REGISTER_CS: 0,
            hdrosd._REGISTER_LD: 3,
            hdrosd._REGISTER_BACKLIGHT: 57,
        }
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.read_mtk_values", return_value=actual) as read_values:
            snapshot, deployed = hdrosd.collect_monitor_snapshot(True)
        read_values.assert_called_once_with((
            hdrosd._REGISTER_CS, hdrosd._REGISTER_LD, hdrosd._REGISTER_BACKLIGHT
        ))
        self.assertTrue(deployed)
        self.assertEqual(snapshot["brightness"], 57)


if __name__ == "__main__":
    unittest.main()
