import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import threading
import unittest
from unittest.mock import patch

import hdrosd


class FakeTray:
    def __init__(self):
        self.updates = []
        self.hud_updates = []

    def show_brightness(self, value=None, state="pending"):
        self.hud_updates.append((value, state))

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

    def test_alt_arrow_steps_apply_without_waiting_for_monitor_poll(self):
        self.assertTrue(self.agent.request_brightness_step(5))
        self.assertTrue(self.agent.request_brightness_step(5))
        self.assertTrue(self.agent.request_brightness_step(-5))
        self.assertEqual(self.agent._pending_brightness_steps, 5)
        due = self.agent._brightness_due
        with patch("hdrosd.step_backlight", return_value=(True, True, 47)) as step, \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(due - 0.01)
            step.assert_not_called()
            self.agent._apply_pending_brightness(due + 0.01)
        step.assert_called_once_with(5, False, True, 42)
        self.assertEqual(self.agent.snapshot["brightness"], 47)

    def test_hud_shows_target_then_confirmed_or_failed(self):
        self.agent.request_brightness_step(5)
        self.assertEqual(self.tray.hud_updates[-1], (47, "target"))
        with patch("hdrosd.step_backlight", return_value=(True, True, 47)), \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(self.agent._brightness_due + 1)
        self.assertEqual(self.tray.hud_updates[-1], (47, "confirmed_silent"))
        self.agent.request_brightness_step(5)
        with patch("hdrosd.step_backlight", return_value=(False, True, 47)), \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(self.agent._brightness_due + 1)
        self.assertEqual(self.tray.hud_updates[-1], (None, "failed"))

    def test_older_completion_does_not_replace_new_target_hud(self):
        self.agent.request_brightness_step(5)
        def write(delta, deployed, known_connected, current):
            self.agent.request_brightness_step(5)
            return True, True, 47
        with patch("hdrosd.step_backlight", side_effect=write), \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(self.agent._brightness_due + 1)
        self.assertEqual(self.tray.hud_updates[-1], (52, "target"))

    def test_cancelled_queued_steps_clear_the_preview(self):
        self.agent.request_brightness_step(5)
        self.agent.request_brightness_step(-5)
        self.assertEqual(self.agent._pending_brightness_steps, 0)
        self.assertIsNone(self.agent._brightness_target)
        self.assertEqual(self.tray.hud_updates[-1], (42, "confirmed_silent"))

    def test_unknown_initial_value_shows_first_confirmed_hud(self):
        self.agent.snapshot["brightness"] = None
        self.agent.request_brightness_step(5)
        with patch("hdrosd.step_backlight", return_value=(True, True, 47)), \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(self.agent._brightness_due + 1)
        self.assertEqual(self.tray.hud_updates[-1], (47, "confirmed"))

    def test_hud_target_is_immediate_and_clamped(self):
        self.agent.snapshot["brightness"] = 97
        with patch("hdrosd.step_backlight", side_effect=AssertionError("must not block")):
            self.agent.request_brightness_step(5)
            self.agent.request_brightness_step(5)
        self.assertEqual(self.tray.hud_updates, [(100, "target"), (100, "target")])

    def test_unknown_brightness_never_fabricates_a_target(self):
        self.agent.snapshot["brightness"] = None
        self.agent.request_brightness_step(5)
        self.assertEqual(self.tray.hud_updates, [])
        with patch("hdrosd.step_backlight", return_value=(False, False, None)), \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(self.agent._brightness_due + 1)
        self.assertEqual(self.tray.hud_updates, [(None, "failed")])

    def test_hotkey_worker_wakes_without_waiting_for_monitor_poll(self):
        applied = threading.Event()
        worker = threading.Thread(target=self.agent._brightness_worker, daemon=True)

        def quick_step(delta, deployed, known_connected, current):
            applied.set()
            return True, True, 47

        with patch("hdrosd.step_backlight", side_effect=quick_step), \
             patch("hdrosd.read_hdr", return_value=False):
            worker.start()
            self.assertTrue(self.agent.request_brightness_step(5))
            self.assertTrue(applied.wait(1.0))
            self.agent.stop()
            worker.join(timeout=1.0)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.agent.snapshot["brightness"], 47)

    def test_hotkey_steps_during_a_register_write_are_not_lost(self):
        self.agent.request_brightness_step(5)
        due = self.agent._brightness_due

        def write_with_another_keypress(delta, deployed, known_connected, current):
            self.assertEqual(delta, 5)
            self.assertTrue(self.agent.request_brightness_step(5))
            return True, True, 47

        with patch("hdrosd.step_backlight", side_effect=write_with_another_keypress) as write, \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(due + 1)
        self.assertEqual(self.agent._pending_brightness_steps, 5)
        with patch("hdrosd.step_backlight", return_value=(True, True, 52)) as next_write, \
             patch("hdrosd.read_hdr", return_value=False):
            self.agent._apply_pending_brightness(self.agent._brightness_due + 1)
        write.assert_called_once_with(5, False, True, 42)
        next_write.assert_called_once_with(5, True, True, 47)
        self.assertEqual(self.agent.snapshot["brightness"], 52)

    def test_keypresses_while_waiting_for_device_lock_are_coalesced(self):
        self.agent.request_brightness_step(5)
        acquired = threading.Event()
        class BlockingLock:
            def __enter__(self):
                acquired.set()
                release.wait(1)
            def __exit__(self, *args):
                return False
        release = threading.Event()
        self.agent._device_io_lock = BlockingLock()
        with patch("hdrosd.step_backlight", return_value=(True, True, 52)) as step, \
             patch("hdrosd.read_hdr", return_value=False):
            worker = threading.Thread(target=self.agent._apply_pending_brightness,
                                      args=(self.agent._brightness_due + 1,))
            worker.start()
            try:
                self.assertTrue(acquired.wait(1))
                self.agent.request_brightness_step(5)
            finally:
                release.set()
                worker.join(1)
            self.assertFalse(worker.is_alive())
        step.assert_called_once_with(10, False, True, 42)
        self.assertEqual(self.tray.hud_updates[-1], (52, "confirmed_silent"))

    def test_step_backlight_reads_actual_register_then_writes_only_backlight(self):
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.os.path.isfile", return_value=True), \
             patch("hdrosd.deploy_jar", return_value=True), \
             patch("hdrosd.read_mtk_value", return_value=42) as read_value, \
             patch("hdrosd.shell", return_value="%s=47" % hdrosd._REGISTER_BACKLIGHT) as shell, \
             patch("hdrosd.time.sleep"), patch("hdrosd.log"):
            ok, deployed, actual = hdrosd.step_backlight(5, False)
        self.assertTrue(ok)
        self.assertTrue(deployed)
        self.assertEqual(actual, 47)
        shell.assert_called_once()
        command = shell.call_args.args[0]
        self.assertIn(hdrosd.jni(hdrosd._REGISTER_BACKLIGHT, 47), command)
        self.assertIn(hdrosd.jni_command("batchGet", hdrosd._REGISTER_BACKLIGHT), command)
        read_value.assert_called_once_with(hdrosd._REGISTER_BACKLIGHT)
        self.assertNotIn("g_video__brightness", command)

    def test_step_uses_confirmed_snapshot_to_write_without_first_read(self):
        with patch("hdrosd.os.path.isfile", return_value=True), \
             patch("hdrosd.read_mtk_value") as read_value, \
             patch("hdrosd.shell", return_value="%s=47" % hdrosd._REGISTER_BACKLIGHT) as shell, \
             patch("hdrosd.log"):
            ok, deployed, actual = hdrosd.step_backlight(5, True, True, 42)
        self.assertEqual((ok, deployed, actual), (True, True, 47))
        read_value.assert_not_called()
        self.assertIn(hdrosd.jni(hdrosd._REGISTER_BACKLIGHT, 47), shell.call_args.args[0])

    def test_step_backlight_retries_delayed_readback_without_reporting_target_early(self):
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.os.path.isfile", return_value=True), \
             patch("hdrosd.read_mtk_value", side_effect=(42, 47)) as read_value, \
             patch("hdrosd.shell", return_value="%s=44" % hdrosd._REGISTER_BACKLIGHT), \
             patch("hdrosd.time.sleep") as sleep, patch("hdrosd.log"):
            ok, deployed, actual = hdrosd.step_backlight(5, True)
        self.assertTrue(ok)
        self.assertEqual(actual, 47)
        self.assertEqual(read_value.call_count, 2)
        sleep.assert_called_once_with(0.08)

    def test_step_backlight_refuses_unknown_read_and_clamps_at_limits(self):
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.os.path.isfile", return_value=True), \
             patch("hdrosd.read_mtk_value", return_value=None), \
             patch("hdrosd.shell") as shell, patch("hdrosd.log"):
            ok, deployed, actual = hdrosd.step_backlight(5, True)
        self.assertFalse(ok)
        self.assertIsNone(actual)
        shell.assert_not_called()

        for current, delta, expected in ((1, -5, 1), (100, 5, 100), (100, -5, 95)):
            reads = (current, expected) if expected != current else (current,)
            with patch("hdrosd.connect", return_value=True), \
                 patch("hdrosd.os.path.isfile", return_value=True), \
                 patch("hdrosd.read_mtk_value", side_effect=reads), \
                 patch("hdrosd.shell", return_value="%s=%d" % (
                     hdrosd._REGISTER_BACKLIGHT, expected
                 )) as shell, \
                 patch("hdrosd.time.sleep"), patch("hdrosd.log"):
                ok, deployed, actual = hdrosd.step_backlight(delta, True)
            self.assertTrue(ok)
            self.assertEqual(actual, expected)
            if expected == current:
                shell.assert_not_called()
            else:
                shell.assert_called_once()
                command = shell.call_args.args[0]
                self.assertIn(hdrosd.jni(hdrosd._REGISTER_BACKLIGHT, expected), command)
                self.assertIn(
                    hdrosd.jni_command("batchGet", hdrosd._REGISTER_BACKLIGHT), command
                )
                self.assertEqual(shell.call_args.kwargs["timeout"], 10)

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
