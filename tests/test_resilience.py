import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, Mock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import hdrosd
import tray_icon


class FakeTray:
    def update(self, *args):
        pass

    def show_brightness(self, *args):
        pass


class ResilienceTests(unittest.TestCase):
    def test_adb_nonzero_exit_is_reported_as_error(self):
        process = Mock()
        process.communicate.return_value = ("device offline", None)
        process.returncode = 1
        with patch("hdrosd.subprocess.Popen", return_value=process):
            output = hdrosd.adb("get-state")
        self.assertTrue(output.startswith("ERR "))
        self.assertIn("device offline", output)
        self.assertNotIn(process, hdrosd._ADB_PROCESSES)

    def test_deploy_does_not_report_success_when_copy_command_fails(self):
        with patch("hdrosd.os.path.isfile", return_value=True), \
             patch("hdrosd.adb", return_value="pushed"), \
             patch("hdrosd.shell", return_value="ERR device offline"):
            self.assertFalse(hdrosd.deploy_jar())

    def test_shutdown_terminates_children_and_only_isolated_adb_server(self):
        process = Mock()
        process.poll.return_value = None
        with patch.object(hdrosd, "_SHUTTING_DOWN", False), \
             patch.object(hdrosd, "_ADB_PROCESSES", {process}), \
             patch("hdrosd.subprocess.run") as run:
            hdrosd.stop_runtime()
            self.assertTrue(hdrosd._SHUTTING_DOWN)
        process.terminate.assert_called_once()
        process.wait.assert_called_once()
        self.assertEqual(run.call_args.args[0], [hdrosd.ADB, "kill-server"])
        self.assertEqual(run.call_args.kwargs["env"]["ANDROID_ADB_SERVER_PORT"], "5038")

    def test_autostart_writes_current_script_path_and_handles_os_error(self):
        registry = MagicMock()
        registry.HKEY_CURRENT_USER = 1
        registry.KEY_SET_VALUE = 2
        registry.REG_SZ = 3
        with patch("hdrosd._winreg", return_value=registry):
            self.assertTrue(hdrosd.ensure_autostart())
            args = registry.SetValueEx.call_args.args
            self.assertEqual(args[1], hdrosd.RUN_VALUE)
            self.assertIn(os.path.abspath(hdrosd.__file__), args[4])
            registry.CreateKeyEx.side_effect = OSError("access denied")
            with patch("hdrosd.log") as log:
                self.assertFalse(hdrosd.ensure_autostart())
                log.assert_called_once()

    def test_disconnect_invalidates_remote_deployment(self):
        with patch("hdrosd.connect", return_value=False):
            snapshot, deployed = hdrosd.collect_monitor_snapshot(True)
        self.assertFalse(snapshot["connected"])
        self.assertFalse(deployed)

    def test_lost_helper_after_device_restart_is_redeployed_on_retry(self):
        values = {hdrosd._REGISTER_CS: 3, hdrosd._REGISTER_LD: 0,
                  hdrosd._REGISTER_BACKLIGHT: 42}
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.read_mtk_values", side_effect=({}, values)), \
             patch("hdrosd.deploy_jar", return_value=True) as deploy, \
             patch("hdrosd.log"):
            snapshot, deployed = hdrosd.collect_monitor_snapshot(True)
            self.assertFalse(snapshot["connected"])
            self.assertFalse(deployed)
            snapshot, deployed = hdrosd.collect_monitor_snapshot(deployed)
        deploy.assert_called_once()
        self.assertTrue(snapshot["connected"])
        self.assertTrue(deployed)
        self.assertEqual(snapshot["brightness"], 42)

    def test_connection_failures_back_off_and_recovery_resets_delay(self):
        agent = hdrosd.MonitorAgent(FakeTray())
        values = {"connected": True, "color": 3, "dimming": 0, "brightness": 42}
        with patch("hdrosd.connect", side_effect=[False] * 5 + [True]), \
             patch("hdrosd.deploy_jar", return_value=True), \
             patch("hdrosd.read_mtk_values", return_value={
                 hdrosd._REGISTER_CS: 3, hdrosd._REGISTER_LD: 0,
                 hdrosd._REGISTER_BACKLIGHT: 42}), \
             patch("hdrosd.read_hdr", return_value=False), \
             patch("hdrosd.time.monotonic", return_value=100.0):
            for delay in (5, 10, 20, 40, 60):
                agent._refresh(100)
                self.assertEqual(agent.next_connect, 100 + delay)
            agent._refresh(100)
        self.assertEqual(agent.snapshot, values)
        self.assertEqual(agent.connection_failures, 0)
        self.assertEqual(agent.next_refresh, 100 + hdrosd.STATUS_REFRESH_SEC)

    def test_partial_read_does_not_redeploy_helper(self):
        with patch("hdrosd.connect", return_value=True), \
             patch("hdrosd.read_mtk_values", return_value={hdrosd._REGISTER_BACKLIGHT: 42}), \
             patch("hdrosd.deploy_jar") as deploy:
            snapshot, deployed = hdrosd.collect_monitor_snapshot(True)
        self.assertTrue(snapshot["connected"])
        self.assertTrue(deployed)
        deploy.assert_not_called()

    def test_unknown_hdr_is_published_and_same_known_mode_recovers(self):
        tray = Mock()
        agent = hdrosd.MonitorAgent(tray)
        agent.snapshot = {"connected": True, "color": 3, "dimming": 0, "brightness": 42}
        agent.next_refresh = float("inf")
        with patch("hdrosd.read_hdr", side_effect=(True, None, True)), \
             patch("hdrosd.time.monotonic", return_value=10.0):
            agent._monitor_tick()
            agent._monitor_tick()
            agent._monitor_tick()
        self.assertEqual([call.args[2] for call in tray.update.call_args_list],
                         ["hdr", None, "hdr"])
        self.assertTrue(tray.update.call_args_list[1].args[0].startswith("?"))

    def test_known_hdr_recovers_after_another_thread_published_unknown(self):
        tray = Mock()
        agent = hdrosd.MonitorAgent(tray)
        agent.snapshot = {"connected": True, "color": 0, "dimming": 3, "brightness": 42}
        agent.next_refresh = float("inf")
        agent._publish(True)
        agent._publish(None)
        with patch("hdrosd.read_hdr", return_value=True), \
             patch("hdrosd.time.monotonic", return_value=10.0):
            agent._monitor_tick()
        self.assertEqual(tray.update.call_args.args[2], "hdr")

    def test_refresh_exception_invalidates_remote_helper(self):
        agent = hdrosd.MonitorAgent(FakeTray())
        agent.deployed = True
        with patch("hdrosd.collect_monitor_snapshot", side_effect=OSError("connection lost")), \
             patch("hdrosd.read_hdr", return_value=None), patch("hdrosd.log"):
            agent._refresh(0)
        self.assertFalse(agent.deployed)
        self.assertFalse(agent.snapshot["connected"])
        self.assertEqual(agent.connection_failures, 1)

    def test_shutdown_continues_when_child_wait_raises_oserror(self):
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = OSError("process already gone")
        with patch.object(hdrosd, "_SHUTTING_DOWN", False), \
             patch.object(hdrosd, "_ADB_PROCESSES", {process}), \
             patch("hdrosd.subprocess.run") as run:
            hdrosd.stop_runtime()
        run.assert_called_once()

    def test_start_failure_still_stops_runtime_and_closes_tray(self):
        tray = Mock()
        tray._hotkeys = {1: 5, 2: -5}
        agent = Mock()
        agent.start.side_effect = RuntimeError("worker start failed")
        with patch.object(hdrosd.sys, "platform", "win32"), \
             patch.object(tray_icon, "WindowsTray", return_value=tray), \
             patch("hdrosd.acquire_single_instance", return_value=True), \
             patch("hdrosd.enable_kill_on_close_job"), patch("hdrosd.ensure_autostart"), \
             patch("hdrosd.MonitorAgent", return_value=agent), \
             patch("hdrosd.stop_runtime", side_effect=OSError("cleanup failure")):
            with self.assertRaises(OSError):
                hdrosd.tray_run()
        agent.stop.assert_called_once()
        tray.close.assert_called_once()

    def test_monitor_thread_recovers_after_unexpected_exception(self):
        agent = hdrosd.MonitorAgent(FakeTray())
        completed = threading.Event()
        def tick():
            if not completed.is_set():
                completed.set()
                raise RuntimeError("transient")
            agent.stop()
        with patch.object(agent, "_monitor_tick", side_effect=tick) as monitor, \
             patch("hdrosd.log") as log:
            worker = threading.Thread(target=agent._run)
            worker.start()
            worker.join(2.5)
        self.assertFalse(worker.is_alive())
        self.assertGreaterEqual(monitor.call_count, 2)
        self.assertTrue(any("监测线程异常" in call.args[0] for call in log.call_args_list))

    def test_brightness_thread_recovers_after_unexpected_exception(self):
        agent = hdrosd.MonitorAgent(FakeTray())
        agent.request_brightness_step(5)
        tries = []
        def apply(now):
            tries.append(now)
            if len(tries) == 1:
                raise RuntimeError("transient")
            agent.stop()
        with patch.object(agent, "_apply_pending_brightness", side_effect=apply), \
             patch("hdrosd.log") as log:
            worker = threading.Thread(target=agent._brightness_worker)
            worker.start()
            worker.join(2.5)
        self.assertFalse(worker.is_alive())
        self.assertGreaterEqual(len(tries), 2)
        self.assertTrue(any("亮度线程异常" in call.args[0] for call in log.call_args_list))

    def test_log_is_rotated_at_size_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "hdrosd.log")
            with open(path, "w", encoding="utf-8") as f:
                f.write("old log")
            with patch.object(hdrosd, "LOG", path), patch.object(hdrosd, "LOG_MAX_BYTES", 3):
                hdrosd.log("new event")
            with open(path, encoding="utf-8") as f:
                self.assertIn("new event", f.read())
            with open(path + ".1", encoding="utf-8") as f:
                self.assertEqual(f.read(), "old log")

    def test_tooltip_worker_recovers_after_unexpected_shell_exception(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock, tray._notify_lock = threading.RLock(), threading.Lock()
        tray._tip_event = threading.Event()
        tray._closed, tray._added = False, True
        tray._status, tray._mode = "SDR  亮度:42", "sdr"
        tray._icons = {"sdr": 1, "hdr": 2, "unknown": 3}
        tray._nid = tray_icon.NOTIFYICONDATAW()
        tray._shell32, tray._error_logger = Mock(), Mock()
        recovered = threading.Event()
        def notify(*args):
            if not tray._error_logger.called:
                raise RuntimeError("temporary shell failure")
            recovered.set()
            return True
        tray._shell32.Shell_NotifyIconW.side_effect = notify
        thread = threading.Thread(target=tray._tip_worker)
        thread.start()
        try:
            tray._tip_event.set()
            self.assertTrue(recovered.wait(2.5))
        finally:
            with tray._lock:
                tray._closed = True
                tray._tip_event.set()
            thread.join(1)
        self.assertFalse(thread.is_alive())
        tray._error_logger.assert_called_once()

    def test_initial_tray_add_failure_keeps_process_and_schedules_retry(self):
        user32, shell32, kernel32, gdi32 = Mock(), Mock(), Mock(), Mock()
        user32.RegisterClassW.return_value = 1
        user32.CreateWindowExW.return_value = 123
        user32.RegisterWindowMessageW.return_value = 50000
        user32.RegisterHotKey.return_value = 1
        kernel32.GetModuleHandleW.return_value = 456
        shell32.Shell_NotifyIconW.side_effect = (False, True)
        libraries = {"user32": user32, "shell32": shell32,
                     "kernel32": kernel32, "gdi32": gdi32}
        with patch.object(tray_icon.sys, "platform", "win32"), \
             patch.object(tray_icon.ctypes, "WinDLL", side_effect=lambda name, **kw: libraries[name], create=True), \
             patch.object(tray_icon.WindowsTray, "_setup_api"), \
             patch.object(tray_icon.WindowsTray, "_icon_layout_for_current_dpi", return_value=(24, 24, 20, 20)), \
             patch.object(tray_icon.WindowsTray, "_create_text_icon", side_effect=(1, 2, 3)), \
             patch.object(tray_icon, "_enable_per_monitor_dpi_awareness"):
            tray = tray_icon.WindowsTray()
            try:
                self.assertFalse(tray._added)
                user32.SetTimer.assert_called_with(123, tray_icon.TRAY_RETRY_TIMER, 2000, None)
                tray._restore_tray_icon()
                self.assertTrue(tray._added)
                user32.KillTimer.assert_called_with(123, tray_icon.TRAY_RETRY_TIMER)
            finally:
                tray.close()
                tray._tip_thread.join(1)
            self.assertFalse(tray._tip_thread.is_alive())

    def test_explorer_readd_failure_is_retried(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock = threading.RLock()
        tray._notify_lock = threading.Lock()
        tray._closed, tray._added, tray._hwnd = False, False, 123
        tray._mode, tray._status = "sdr", "SDR  亮度:42"
        tray._icons = {"sdr": 1, "hdr": 2, "unknown": 3}
        tray._nid = tray_icon.NOTIFYICONDATAW()
        tray._user32, tray._shell32 = Mock(), Mock()
        tray._shell32.Shell_NotifyIconW.side_effect = (False, True)
        tray._restore_tray_icon()
        self.assertFalse(tray._added)
        tray._user32.SetTimer.assert_called_once_with(123, tray_icon.TRAY_RETRY_TIMER, 2000, None)
        tray._restore_tray_icon()
        self.assertTrue(tray._added)
        tray._user32.KillTimer.assert_called_once_with(123, tray_icon.TRAY_RETRY_TIMER)

    def test_initial_window_messages_do_not_require_created_handle(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._hwnd = None
        tray._taskbar_created = 0
        tray._user32 = Mock()
        tray._user32.DefWindowProcW.return_value = 1
        self.assertEqual(tray._window_proc(123, 0x0081, 0, 0), 1)


if __name__ == "__main__":
    unittest.main()
