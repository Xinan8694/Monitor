"""Compare physical trigger and screen patches in one fixed-cadence camera recording."""
import argparse
from bisect import bisect_left, bisect_right
import json
import math
from pathlib import Path
from statistics import median
import subprocess

from optical import read_video


def region(text):
    try:
        x, y, w, h = map(int, text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("expected x,y,width,height")
    if min(x, y) < 0 or min(w, h) < 2:
        raise argparse.ArgumentTypeError("nonnegative origin and at least 2x2 required")
    return x, y, w, h


def check_regions(regions, width, height):
    # FFmpeg crop can silently move an out-of-bounds origin.
    for x, y, w, h in regions:
        if x + w > width or y + h > height:
            raise ValueError("region outside video")
    (x, y, w, h), (u, v, a, b) = regions
    if x < u + a and u < x + w and y < v + b and v < y + h:
        raise ValueError("trigger and screen regions overlap")


def levels(video, regions):
    meta = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height:stream_side_data=rotation", "-of", "json", str(video.resolve())])
    streams = json.loads(meta)["streams"]
    if not streams:
        raise ValueError("no video stream")
    stream = streams[0]
    if any(x.get("rotation", 0) for x in stream.get("side_data_list", [])):
        raise ValueError("use a recording with rotation applied to pixels")
    check_regions(regions, stream["width"], stream["height"])
    for pair in read_video(video, regions):
        yield tuple(sum(p) / len(p) for p in pair)


def edges(values, threshold):
    """Require two dark frames to arm and two bright frames to confirm the first bright frame."""
    armed = False
    dark = bright = 0
    indices = []
    for i, value in enumerate(values):
        dark = dark + 1 if value < threshold else 0
        bright = bright + 1 if value >= threshold else 0
        if dark >= 2:
            armed = True
        if armed and bright == 2:
            indices.append(i - 1)
            armed = False
    return indices


def analyze(samples, fps, trigger_level=128, screen_level=128, window_ms=150):
    if not (0 < fps <= 100000 and 0 < window_ms <= 60000 and
            0 < trigger_level <= 255 and 0 < screen_level <= 255):
        raise ValueError("invalid capture rate, window or threshold")
    limit = math.floor(window_ms * fps / 1000)
    if limit < 1:
        raise ValueError("window shorter than one sample")
    samples = list(samples)
    if not samples:
        raise ValueError("no frames")
    trigger, screen = zip(*samples)
    starts = edges(trigger, trigger_level)
    stops = edges(screen, screen_level)
    if not starts:
        raise ValueError("no trigger edges, check region and threshold")
    if any(b - a <= limit for a, b in zip(starts, starts[1:])):
        raise ValueError("overlapping trigger windows, space clicks further apart")
    missed = ambiguous = incomplete = inside = 0
    delays = []
    for start in starts:
        end = start + limit
        # Require a full observation window plus one frame to confirm the last edge.
        if end + 1 >= len(samples):
            incomplete += 1
            continue
        lo, hi = bisect_left(stops, start), bisect_right(stops, end)
        inside += hi - lo
        if hi == lo:
            missed += 1
        elif hi - lo > 1:
            ambiguous += 1
        else:
            delays.append(stops[lo] - start)

    def ms(frames):
        return round(1000 * frames / fps, 4)

    return dict(camera_fps=fps, frame_ms=ms(1), window_ms=window_ms,
                trigger_range=[min(trigger), max(trigger)], screen_range=[min(screen), max(screen)],
                triggers=len(starts), matched=len(delays), missed=missed, ambiguous=ambiguous,
                incomplete=incomplete, other_screen_edges=len(stops) - inside,
                median_ms=ms(median(delays)) if delays else None,
                p95_ms=ms(sorted(delays)[math.ceil(.95 * len(delays)) - 1]) if len(delays) >= 20 else None,
                delay_frames=delays)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path)
    p.add_argument("--fps", type=float, required=True, help="physical capture rate, not playback fps")
    for name in ("trigger", "screen"):
        p.add_argument("--" + name, type=region, required=True, help="camera x,y,width,height")
        p.add_argument("--" + name + "-level", type=int, default=128, help="brightness threshold 1..255")
    p.add_argument("--window-ms", type=float, default=150)
    a = p.parse_args()
    try:
        report = analyze(levels(a.video, (a.trigger, a.screen)), a.fps,
                         a.trigger_level, a.screen_level, a.window_ms)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
