"""Offline regressions for the Merak snapshots and exact-black HUD experiment."""
import contextlib
import io
import json
from pathlib import Path
import random
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/dual_input"))
import merak_delta as delta

try:
    import numpy as np
except ImportError:
    np = None
else:
    import hud_sparse_bench as hud


class SnapshotTests(unittest.TestCase):
    def test_simulated_adb(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            delta.self_test()
        self.assertIn("PASS synthetic adb only", output.getvalue())

    def test_no_groups_is_unknown(self):
        def missing(command, partial=False):
            if command == delta.USB:
                return "end"
            self.assertEqual(command, delta.DISCOVER)
            raise RuntimeError("permission denied")

        snap = delta.snapshot(missing, 3, 0)
        self.assertIn("groups", snap["errors"])
        self.assertEqual(snap["errors"]["discover"], "permission denied")
        self.assertIsNone(snap["usb"]["devices"])
        self.assertIsNone(snap["usb"]["roles"])

    def test_no_side_effect_attributes(self):
        forbidden = {"panel_Backlight_on", "panel_Backlight_off", "main_video_pixel_mute",
                     "panel_resume_no_pattern", "force_freerun", "mtk_drm_query_GOP_CRC"}
        markers = {"frame_sync_status", "src_data_sync_port_num", "debug_info"}
        self.assertEqual(set(delta.choose(forbidden | markers)), markers)
        self.assertEqual(delta.choose({"debug_info"}), [])

    def test_hex_header_and_bad_columns(self):
        table = ("Video window | 0 | a |\n disp W | f00 | 780 |\n"
                 "  disp H | 870 |\nVideo window | a | a |\n rwdiff | 1 | 0 |")
        self.assertEqual(delta.decode_debug(table),
                         {"Video window/disp W": {"0": 3840, "10": 1920}})

    def test_diff_retains_denied_read(self):
        group = delta.BASE + "soc/1.drm/mtk_dbg"
        name = group + "/frame_sync_status"

        def read(cmd, partial=False):
            if cmd == "cat " + name:
                return "0"
            return {delta.DISCOVER: group, "ls -1 " + group: "frame_sync_status",
                    delta.USB: "end"}[cmd]

        def denied(cmd, partial=False):
            if cmd == "cat " + name:
                raise RuntimeError("permission denied")
            return read(cmd, partial)

        diff = delta.compare(delta.snapshot(read, 2, 0), delta.snapshot(denied, 1, 0))
        self.assertEqual(diff["changed"][name], [["0"], [None]])
        self.assertIn("permission denied", diff["errors"][1].values())

    def test_authorized_transport_only(self):
        with mock.patch.object(delta.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b"end\n"
            delta.shell_reader("192.0.2.1:5555", "adb")(delta.USB)
            self.assertEqual(run.call_args[0][0],
                             ["adb", "-P", "5037", "-s", "192.0.2.1:5555", "shell", delta.USB])
            with self.assertRaises(ValueError):
                delta.shell_reader("device; other", "adb")
            run.assert_called_once()


class PublishedResultsTests(unittest.TestCase):
    def test_sizes_and_units(self):
        result = json.loads((ROOT / "docs/dual-input/hud-sparse-results.json").read_text())
        self.assertEqual(result["pixels"], 3840 * 2160 * 160)
        self.assertEqual(result["strict_kept_nonblack"] - result["original_kept_gt8"], 313)
        self.assertEqual(result["strict_roundtrip_mismatches"], 0)
        for group in ("snapshots", "digits_ring"):
            for item in result[group].values():
                rate = item["bytes_total"] * 8 * result["assumed_hz"] / result["frames"] / 1e6
                self.assertAlmostEqual(rate, item["mbps_if_repeated"], places=6)


@unittest.skipIf(np is None, "HUD encoding requires optional NumPy")
class HudTests(unittest.TestCase):
    def test_random_snapshots_and_black(self):
        rng = random.Random(3200160)
        for seq in range(100):
            w, h = rng.randint(1, 25), rng.randint(1, 19)
            colors = [0, 0, 0, 1, 8, 9, 0x010000, 0x000100, 0xffffff, rng.randrange(1 << 24)]
            pixels = np.array(rng.choices(colors, k=w*h), dtype=np.uint32).reshape(h, w)
            for merge in (True, False):
                data = hud.encode(pixels, seq, merge)
                np.testing.assert_array_equal(hud.decode(data, seq, pixels.shape), pixels)

    def test_separated_runs_and_near_black(self):
        image = np.array([[1, 1], [1, 1], [0, 0], [1, 1]], dtype=np.uint32)
        data = hud.encode(image, 42)
        self.assertEqual(hud.HEAD.unpack_from(data), (42, 2))
        self.assertEqual(len(data), 8 + 2 * 11)
        np.testing.assert_array_equal(hud.decode(data, 42, image.shape), image)
        self.assertEqual(hud.encode(image*0, 43), hud.HEAD.pack(43, 0))

    def test_bad_snapshot(self):
        head = hud.HEAD.pack(7, 1)
        bad = head + hud.RECT.pack(1, 0, 2, 1, 255, 0, 0)
        for packet in (head, bad, hud.HEAD.pack(6, 0)):
            with self.assertRaises(ValueError):
                hud.decode(packet, 7, (1, 2))

    def test_full_resolution_overlap_and_erase(self):
        b = hud.pattern(0)
        self.assertEqual(b.shape, (2160, 3840))
        self.assertEqual(b[7, 3], 0x080001)
        self.assertEqual(b[-1, 0], 0x080808)
        self.assertEqual(b[220, 200], 0)
        self.assertEqual(b[221, 200], 0x101010)
        hud.verify(hud.encode(b, 0), b, 0)


if __name__ == "__main__":
    unittest.main()
