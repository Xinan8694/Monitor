from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/dual_input"))
import latency


def pulses(starts, stops, size):
    def level(t, events):
        return 190 if any(x <= t < x+3 for x in events) else 25
    return [(level(t, starts), level(t, stops)) for t in range(size)]


class CameraLatency(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg")
    def test_recording_with_missing_response(self):
        # The physical stimulus has a small 4x12 region. One of 24 clicks is lost.
        raw = bytearray()
        for t in range(4800):
            i, phase = divmod(t, 200)
            trigger = 235 if 20 <= phase < 35 else 13
            screen = 255 if 23+i%4 <= phase < 50 and i != 20 else 35
            raw.extend((bytes([trigger])*4 + bytes([screen])*60)*12)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "camera.mkv"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "rawvideo",
                            "-pixel_format", "gray", "-video_size", "64x12", "-framerate", "480",
                            "-i", "-", "-c:v", "ffv1", str(path)], input=raw, check=True)
            result = latency.analyze(latency.levels(path, ((0, 0, 4, 12), (6, 2, 40, 8))), 480)
        self.assertEqual(result["delay_frames"], [3+i%4 for i in range(24) if i != 20])
        self.assertEqual(result["missed"], 1)
        self.assertEqual(result["p95_ms"], 12.5)

    def test_fractional_frame_median_and_zero(self):
        result = latency.analyze(pulses([10, 110], [10, 113], 200), 480)
        self.assertEqual(result["delay_frames"], [0, 3])
        self.assertEqual(result["median_ms"], 3.125)
        self.assertIsNone(result["p95_ms"])

    def test_tail_and_single_frame_noise(self):
        starts = [10 + i*30 for i in range(20)]
        values = pulses(starts, [x+i for i, x in enumerate(starts)], 610)
        values[5] = (255, 255)
        result = latency.analyze(values, 1000, window_ms=20)
        self.assertEqual(result["matched"], 20)
        self.assertEqual(result["median_ms"], 9.5)
        self.assertEqual(result["p95_ms"], 18)

    def test_bad_matches_kept_out_of_latency(self):
        result = latency.analyze(pulses([20, 120, 220, 320], [5, 29, 123, 130, 300, 322], 330), 480)
        self.assertEqual(result["delay_frames"], [9])
        self.assertEqual(result["missed"], 1)
        self.assertEqual(result["ambiguous"], 1)
        self.assertEqual(result["incomplete"], 1)
        self.assertEqual(result["other_screen_edges"], 3)

    def test_no_screen_signal(self):
        result = latency.analyze(pulses([5], [], 100), 480)
        self.assertIsNone(result["median_ms"])
        self.assertEqual(result["missed"], 1)

    def test_reject_overlap_absent_triggers_and_invalid_fps(self):
        values = pulses([3, 10], [6, 12], 150)
        for data, fps in [(values, 480), ([], 240), ([(255, 0)]*10, 240), (values, float("nan"))]:
            with self.assertRaises(ValueError):
                latency.analyze(data, fps)

    def test_region_checks(self):
        latency.check_regions([(0, 0, 4, 2), (4, 0, 4, 2)], 8, 2)
        for x in [3, 5]:
            with self.assertRaises(ValueError):
                latency.check_regions([(0, 0, 4, 2), (x, 0, 4, 2)], 8, 2)
