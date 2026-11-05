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
        self.assertEqual(tray_icon.FONT_WEIGHT, 400)
        self.assertEqual(tray_icon.icon_layout_for_metrics(16, 16), (17, 16, 14, 14))
        self.assertEqual(tray_icon.icon_layout_for_metrics(24, 24), (25, 24, 20, 20))
        self.assertEqual(tray_icon.icon_layout_for_metrics(32, 32), (33, 32, 27, 27))

    def test_normalizes_actual_ink_height_without_widening(self):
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
        self.assertEqual((min(y for x, y in visible), max(y for x, y in visible)), (5, 17))
        self.assertTrue(all(pixels[i] == pixels[i + 3] for i in range(0, len(pixels), 4)))

    def test_mode_label_can_fill_24_pixel_canvas(self):
        width = height = 24
        pixels = bytearray(width * height * 4)
        for y in range(7, 18):
            for x in range(3, 21):
                i = (y * width + x) * 4
                pixels[i:i + 3] = b"\xff\xff\xff"
        tray_icon.normalize_label_pixels(pixels, width, height, fill_width=True)
        visible = [(x, y) for y in range(height) for x in range(width)
                   if pixels[(y * width + x) * 4 + 3] >= 32]
        self.assertEqual((min(x for x, y in visible), max(x for x, y in visible)), (0, 23))
        self.assertEqual((min(y for x, y in visible), max(y for x, y in visible)), (5, 17))

    def test_empty_ink_is_safe(self):
        pixels = bytearray(24 * 24 * 4)
        tray_icon.normalize_label_pixels(pixels, 24, 24)
        self.assertFalse(any(pixels))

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
