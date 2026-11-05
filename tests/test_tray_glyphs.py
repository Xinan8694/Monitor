import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import threading
import unittest
from unittest.mock import Mock

import tray_icon


class TrayGlyphTests(unittest.TestCase):
    def test_modes_use_full_labels_and_question_mark_for_unknown(self):
        self.assertEqual(tray_icon.glyph_for_mode("sdr"), "SDR")
        self.assertEqual(tray_icon.glyph_for_mode("hdr"), "HDR")
        self.assertEqual(tray_icon.glyph_for_mode(None), "?")
        self.assertEqual(tray_icon.glyph_for_mode("other"), "?")

    def test_uses_windows_ui_font_and_white_text(self):
        self.assertEqual(tray_icon.FONT_FACE, "Segoe UI")
        self.assertEqual(tray_icon.ICON_TEXT_COLOR, 0x00FFFFFF)
        self.assertEqual(tray_icon.FONT_SIZE_SCALE, 0.85)
        self.assertEqual(tray_icon.FONT_WEIGHT, 500)
        self.assertEqual(tray_icon.icon_layout_for_metrics(16, 16), (16, 16, 14, 14))
        self.assertEqual(tray_icon.icon_layout_for_metrics(24, 24), (24, 24, 20, 20))
        self.assertEqual(tray_icon.icon_layout_for_metrics(32, 32), (32, 32, 27, 27))

    def test_hdr_can_try_an_extra_width_step_for_larger_text(self):
        self.assertEqual(tray_icon.font_width_reductions("HDR"), (1, 2))
        self.assertEqual(tray_icon.font_width_reductions("SDR"), (1,))
        self.assertEqual(tray_icon.font_width_reductions("?"), (1,))

    def test_centers_ink_without_resampling(self):
        width = height = 24
        pixels = bytearray(width * height * 4)
        for y in range(7, 18):
            for x in range(3, 21):
                i = (y * width + x) * 4
                pixels[i:i + 3] = b"\xff\xff\xff"
        tray_icon.normalize_label_pixels(pixels, width, height)
        visible = [(x, y) for y in range(height) for x in range(width)
                   if pixels[(y * width + x) * 4 + 3] >= 32]
        self.assertEqual((min(x for x, y in visible), max(x for x, y in visible)), (3, 20))
        self.assertEqual((min(y for x, y in visible), max(y for x, y in visible)), (6, 16))
        self.assertTrue(all(pixels[i] == pixels[i + 3] for i in range(0, len(pixels), 4)))

    def test_centering_preserves_antialiased_values(self):
        pixels = bytearray(24 * 24 * 4)
        i = (3 * 24 + 10) * 4
        pixels[i:i + 3] = bytes((91, 91, 91))
        tray_icon.normalize_label_pixels(pixels, 24, 24)
        j = (11 * 24 + 10) * 4
        self.assertEqual(bytes(pixels[j:j + 4]), bytes((91, 91, 91, 91)))
        self.assertEqual(sum(pixels[3::4]), 91)

    def test_wider_font_is_only_kept_when_it_fits(self):
        for widened, expected, deleted in ((24, 2, 1), (25, 1, 2), (22, 1, 2)):
            with self.subTest(widened=widened):
                tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
                tray._gdi32 = Mock()
                def metrics(dc, ptr):
                    ptr._obj.tmAveCharWidth = 7
                    return 1
                def extent(dc, glyph, count, ptr):
                    ptr._obj.cx = next(widths)
                    ptr._obj.cy = 20
                    return 1
                widths = iter((22, widened))
                tray._gdi32.GetTextMetricsW.side_effect = metrics
                tray._gdi32.GetTextExtentPoint32W.side_effect = extent
                tray._gdi32.CreateFontW.return_value = 2
                tray._gdi32.SelectObject.return_value = 1
                self.assertEqual(tray._try_wider_font(3, 1, 18, "SDR", 24, 24), expected)
                tray._gdi32.DeleteObject.assert_called_once_with(deleted)
                self.assertEqual(tray._gdi32.SelectObject.call_count, 1 if expected == 2 else 2)

    def test_empty_ink_is_safe(self):
        pixels = bytearray(24 * 24 * 4)
        tray_icon.normalize_label_pixels(pixels, 24, 24)
        self.assertFalse(any(pixels))

    def test_hud_updates_are_posted_to_ui_thread_and_validate_values(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock = threading.RLock()
        tray._closed = False
        tray._hwnd = 123
        tray._status = "SDR  分区控光:关  亮度:42"
        tray._tip_event = Mock()
        tray._user32 = Mock()
        tray.show_brightness(50, "target")
        tray._user32.PostMessageW.assert_called_with(123, tray_icon.WM_APP_BRIGHTNESS, 0, 50)
        tray.show_brightness(55, "confirmed")
        tray._user32.PostMessageW.assert_called_with(123, tray_icon.WM_APP_BRIGHTNESS, 1, 55)
        tray.show_brightness(101, "confirmed")
        tray._user32.PostMessageW.assert_called_with(123, tray_icon.WM_APP_BRIGHTNESS, 2, 0)
        tray._closed = True
        tray._user32.PostMessageW.reset_mock()
        tray.show_brightness(55, "confirmed")
        tray._user32.PostMessageW.assert_not_called()

    def test_brightness_preview_survives_background_status_refresh(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock, tray._notify_lock = threading.RLock(), threading.Lock()
        tray._closed, tray._added, tray._hwnd = False, True, 123
        tray._status, tray._mode = "SDR  分区控光:关  亮度:42", "sdr"
        tray._nid = tray_icon.NOTIFYICONDATAW()
        tray._icons = {"sdr": 1, "hdr": 2, "unknown": 3}
        tray._tip_event = Mock()
        tray._shell32, tray._user32 = Mock(), Mock()
        tray.show_brightness(47, "target")
        self.assertEqual(tray._status, "SDR  分区控光:关  亮度:47")
        tray.update("HDR  分区控光:高  亮度:42", "ok", "hdr")
        self.assertEqual(tray._nid.szTip, "HDR  分区控光:高  亮度:47")
        tray.show_brightness(46, "confirmed_silent")
        self.assertIsNone(tray._brightness_preview)
        self.assertEqual(tray._status, "HDR  分区控光:高  亮度:46")
        tray._tip_event.set.assert_called()

    def test_preview_is_published_and_worker_stops_on_close(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock, tray._notify_lock = threading.RLock(), threading.Lock()
        tray._closed, tray._added, tray._hwnd = False, True, 123
        tray._status, tray._mode = "SDR  分区控光:关  亮度:42", "sdr"
        tray._nid = tray_icon.NOTIFYICONDATAW()
        tray._icons = {"sdr": 1, "hdr": 2, "unknown": 3}
        tray._tip_event = threading.Event()
        tray._shell32, tray._user32 = Mock(), Mock()
        sent = threading.Event()
        tips = []
        def notify(op, ptr):
            tips.append(ptr._obj.szTip)
            sent.set()
        tray._shell32.Shell_NotifyIconW.side_effect = notify
        worker = threading.Thread(target=tray._tip_worker)
        worker.start()
        try:
            tray.show_brightness(47, "target")
            self.assertTrue(sent.wait(1))
            self.assertEqual(tips[-1], "SDR  分区控光:关  亮度:47")
        finally:
            with tray._lock:
                tray._closed = True
                tray._tip_event.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())

    def test_silent_confirmation_does_not_reopen_or_extend_hud(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._hud_class_registered = True
        tray._hud_hwnd = 123
        tray._user32 = Mock()
        tray._user32.IsWindowVisible.return_value = False
        tray._show_brightness_hud(3, 55)
        tray._user32.SetWindowPos.assert_not_called()
        tray._user32.SetTimer.assert_not_called()
        tray._user32.InvalidateRect.assert_not_called()
        tray._user32.IsWindowVisible.return_value = True
        tray._show_brightness_hud(3, 55)
        self.assertEqual(tray._hud_value, 55)
        tray._user32.InvalidateRect.assert_called_once()
        tray._user32.SetWindowPos.assert_not_called()
        tray._user32.SetTimer.assert_not_called()

    def test_hud_is_not_blocked_by_a_slow_tray_notification(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock = threading.RLock()
        tray._notify_lock = threading.Lock()
        tray._closed, tray._added, tray._hwnd = False, True, 123
        tray._status, tray._mode = "?", None
        tray._tip_event = Mock()
        tray._nid = tray_icon.NOTIFYICONDATAW()
        tray._icons = {"sdr": 1, "hdr": 2, "unknown": 3}
        tray._shell32, tray._user32 = Mock(), Mock()
        entered, release, posted = threading.Event(), threading.Event(), threading.Event()
        def slow_notify(*args):
            entered.set()
            release.wait(1)
        tray._shell32.Shell_NotifyIconW.side_effect = slow_notify
        tray._user32.PostMessageW.side_effect = lambda *args: posted.set()
        worker = threading.Thread(target=tray.update, args=("SDR", "ok", "sdr"))
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            caller = threading.Thread(target=tray.show_brightness, args=(55, "target"))
            caller.start()
            self.assertTrue(posted.wait(0.5))
            caller.join(1)
        finally:
            release.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())

    def test_global_hotkeys_are_alt_arrows_with_five_point_steps(self):
        self.assertEqual(tray_icon.MOD_ALT, 0x0001)
        self.assertEqual((tray_icon.VK_UP, tray_icon.VK_DOWN), (0x26, 0x28))
        self.assertEqual(tray_icon.HOTKEY_STEP, 5)

    def test_update_refreshes_the_icon_for_sdr_and_hdr(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock = threading.RLock()
        tray._notify_lock = threading.Lock()
        tray._closed = False
        tray._status = "?"
        tray._mode = None
        tray._added = True
        tray._nid = tray_icon.NOTIFYICONDATAW()
        tray._icons = {"sdr": 1, "hdr": 2, "unknown": 3}
        tray._shell32 = Mock()

        tray.update("?  分区控光:?  亮度:?", "warn", None)
        self.assertEqual(tray._nid.hIcon, 3)
        tray.update("HDR  分区控光:高  亮度:50", "ok", "hdr")
        self.assertEqual(tray._nid.hIcon, 2)
        self.assertEqual(tray._nid.szTip, "HDR  分区控光:高  亮度:50")
        self.assertEqual(tray._nid.uFlags, tray_icon.NIF_MESSAGE | tray_icon.NIF_ICON | tray_icon.NIF_TIP)
        self.assertEqual(tray._shell32.Shell_NotifyIconW.call_count, 2)

        tray.update("SDR  分区控光:关  亮度:50", "ok", "sdr")
        self.assertEqual(tray._nid.hIcon, 1)
        self.assertEqual(tray._nid.szTip, "SDR  分区控光:关  亮度:50")
        self.assertEqual(tray._shell32.Shell_NotifyIconW.call_count, 3)


if __name__ == "__main__":
    unittest.main()
