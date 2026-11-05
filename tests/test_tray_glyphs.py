import unittest

import tray_icon


class TrayGlyphTests(unittest.TestCase):
    def test_modes_use_full_labels_and_none_for_unknown(self):
        self.assertEqual(tray_icon.glyph_for_mode("sdr"), "SDR")
        self.assertEqual(tray_icon.glyph_for_mode("hdr"), "HDR")
        self.assertEqual(tray_icon.glyph_for_mode(None), "None")
        self.assertEqual(tray_icon.glyph_for_mode("other"), "None")

    def test_uses_windows_ui_font_and_white_text(self):
        self.assertEqual(tray_icon.FONT_FACE, "Segoe UI")
        self.assertEqual(tray_icon.ICON_TEXT_COLOR, 0x00FFFFFF)
        self.assertEqual((tray_icon.FONT_SIZE, tray_icon.UNKNOWN_FONT_SIZE), (14, 11))
        self.assertEqual(tray_icon.FONT_WEIGHT, 400)

    def test_global_hotkeys_are_alt_arrows_with_five_point_steps(self):
        self.assertEqual(tray_icon.MOD_ALT, 0x0001)
        self.assertEqual((tray_icon.VK_UP, tray_icon.VK_DOWN), (0x26, 0x28))
        self.assertEqual(tray_icon.HOTKEY_STEP, 5)


if __name__ == "__main__":
    unittest.main()
