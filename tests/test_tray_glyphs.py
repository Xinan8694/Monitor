import unittest

import tray_icon


class TrayGlyphTests(unittest.TestCase):
    def test_modes_use_only_plain_s_h_or_unknown_glyph(self):
        self.assertEqual(tray_icon.glyph_for_mode("sdr"), "S")
        self.assertEqual(tray_icon.glyph_for_mode("hdr"), "H")
        self.assertEqual(tray_icon.glyph_for_mode(None), "?")
        self.assertEqual(tray_icon.glyph_for_mode("other"), "?")

    def test_uses_white_microsoft_ui_font(self):
        self.assertEqual(tray_icon.FONT_FACE, "Microsoft YaHei UI")
        self.assertEqual(tray_icon.ICON_TEXT_COLOR, 0x00FFFFFF)
        self.assertEqual(tray_icon.FONT_SIZE, 30)
        self.assertEqual(tray_icon.FONT_WEIGHT, 600)
        self.assertEqual((tray_icon.BRIGHTNESS_MIN, tray_icon.BRIGHTNESS_MAX), (1, 100))


if __name__ == "__main__":
    unittest.main()
