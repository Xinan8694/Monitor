import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import unittest

import hdrosd


class DecodeHdrTests(unittest.TestCase):
    """Advanced Color readings must separate ACM/WCG from the real HDR toggle."""

    def test_type9_flags_without_new_api(self):
        # SDR display, ACM off: only the supported bit.
        self.assertIs(hdrosd.decode_hdr(None, 0x1), False)
        # SDR display with ACM on: enabled + wideColorEnforced (0x7) is WCG, not HDR.
        self.assertIs(hdrosd.decode_hdr(None, 0x7), False)
        # HDR toggle on without wide-color enforcement.
        self.assertIs(hdrosd.decode_hdr(None, 0x3), True)
        # Wide color enforced but advanced color not enabled: still not HDR.
        self.assertIs(hdrosd.decode_hdr(None, 0x5), False)

    def test_active_color_mode_wins_when_available(self):
        self.assertIs(hdrosd.decode_hdr(0, None), False)   # SDR
        self.assertIs(hdrosd.decode_hdr(1, None), False)   # WCG = ACM on SDR
        self.assertIs(hdrosd.decode_hdr(2, None), True)    # HDR
        # On 24H2+ the explicit mode resolves ambiguous flag combinations.
        self.assertIs(hdrosd.decode_hdr(2, 0x7), True)
        self.assertIs(hdrosd.decode_hdr(1, 0x3), False)

    def test_unreadable_state_stays_unknown(self):
        self.assertIsNone(hdrosd.decode_hdr(None, None))

    def test_read_hdr_is_unknown_off_windows(self):
        if sys.platform == "win32":
            self.skipTest("only asserts the non-Windows guard")
        self.assertIsNone(hdrosd.read_hdr())


if __name__ == "__main__":
    unittest.main()
