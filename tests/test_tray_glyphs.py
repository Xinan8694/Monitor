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
        self.assertEqual((tray_icon.FONT_SIZE_SCALE, tray_icon.FONT_WIDTH_SCALE), (0.72, 0.57))
        self.assertEqual(tray_icon.UNKNOWN_FONT_SIZE_SCALE, 0.95)
        self.assertEqual(tray_icon.FONT_WEIGHT, 400)
        self.assertEqual(tray_icon.icon_layout_for_metrics(16, 16), (16, 16, 9, 15))
        self.assertEqual(tray_icon.icon_layout_for_metrics(24, 24), (24, 24, 14, 23))
        self.assertEqual(tray_icon.icon_layout_for_metrics(32, 32), (32, 32, 18, 30))

    def test_global_hotkeys_are_alt_arrows_with_five_point_steps(self):
        self.assertEqual(tray_icon.MOD_ALT, 0x0001)
        self.assertEqual((tray_icon.VK_UP, tray_icon.VK_DOWN), (0x26, 0x28))
        self.assertEqual(tray_icon.HOTKEY_STEP, 5)

    def test_update_refreshes_the_icon_for_sdr_and_hdr(self):
        tray = tray_icon.WindowsTray.__new__(tray_icon.WindowsTray)
        tray._lock = threading.RLock()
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
