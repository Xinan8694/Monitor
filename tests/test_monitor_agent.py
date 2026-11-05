import unittest
from unittest.mock import patch

import hdrosd


class FakeTray:
    def __init__(self):
        self.updates = []

    def update(self, status, kind="warn", mode=None, brightness=None):
        self.updates.append((status, kind, mode, brightness))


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

    def test_brightness_requests_debounce_and_apply_only_latest_slider_value(self):
        self.assertTrue(self.agent.request_brightness(61))
        self.assertTrue(self.agent.request_brightness(74))
        due = self.agent._brightness_due
        with patch("hdrosd.set_backlight", return_value=(True, True, 74)) as set_backlight, \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(due - 0.01)
            set_backlight.assert_not_called()
            self.agent._apply_pending_brightness(due + 0.01)
        set_backlight.assert_called_once_with(74, False)
        self.assertEqual(self.agent.snapshot["brightness"], 74)
        self.assertEqual(self.tray.updates[-1][3], 74)

    def test_brightness_slider_rejects_values_outside_supported_range(self):
        self.assertFalse(self.agent.request_brightness(0))
        self.assertFalse(self.agent.request_brightness(101))
        self.assertIsNone(self.agent._pending_brightness)
        self.assertTrue(self.agent.request_brightness(1))
        self.assertTrue(self.agent.request_brightness(100))

    def test_backlight_write_changes_only_actual_backlight_register(self):
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.os.path.isfile", return_value=True), \
             patch("hdrosd.deploy_jar", return_value=True), \
             patch("hdrosd.shell", return_value="") as shell, \
             patch("hdrosd.read_mtk_value", return_value=44) as read_value, \
             patch("hdrosd.log"):
            ok, deployed, actual = hdrosd.set_backlight(44, False)
        self.assertTrue(ok)
        self.assertTrue(deployed)
        self.assertEqual(actual, 44)
        shell.assert_called_once_with(hdrosd.jni(hdrosd._REGISTER_BACKLIGHT, 44), timeout=10)
        read_value.assert_called_once_with(hdrosd._REGISTER_BACKLIGHT)
        self.assertNotIn("g_video__brightness", hdrosd.jni(hdrosd._REGISTER_BACKLIGHT, 44))

    def test_backlight_writer_reports_actual_value_when_readback_mismatches(self):
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.os.path.isfile", return_value=True), \
             patch("hdrosd.deploy_jar", return_value=True), \
             patch("hdrosd.shell", return_value=""), \
             patch("hdrosd.read_mtk_value", return_value=43), \
             patch("hdrosd.log"):
            ok, deployed, actual = hdrosd.set_backlight(44, False)
        self.assertFalse(ok)
        self.assertTrue(deployed)
        self.assertEqual(actual, 43)

    def test_backlight_writer_rejects_zero_without_connecting(self):
        with patch("hdrosd.connect") as connect, patch("hdrosd.log"):
            result = hdrosd.set_backlight(0, False)
        self.assertEqual(result, (False, False, None))
        connect.assert_not_called()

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
