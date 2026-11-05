import pathlib
import struct
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class TrayIconAssetTests(unittest.TestCase):
    def test_state_icons_include_common_tray_sizes(self):
        for name in ("sdr", "hdr", "unknown"):
            with self.subTest(icon=name):
                data = (ROOT / "assets" / (name + ".ico")).read_bytes()
                reserved, image_type, count = struct.unpack_from("<HHH", data)
                self.assertEqual((reserved, image_type), (0, 1))
                self.assertGreaterEqual(count, 4)
                sizes = set()
                for index in range(count):
                    width, height, _, _, _, _, length, offset = struct.unpack_from(
                        "<BBBBHHII", data, 6 + index * 16
                    )
                    sizes.add((width or 256, height or 256))
                    self.assertEqual(data[offset:offset + 8], b"\x89PNG\r\n\x1a\n")
                    self.assertGreater(length, 32)
                self.assertTrue({(16, 16), (24, 24), (32, 32)}.issubset(sizes))


if __name__ == "__main__":
    unittest.main()
