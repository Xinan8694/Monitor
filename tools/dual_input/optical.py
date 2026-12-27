"""Decode one or both pattern.html counters from constant-cadence footage via FFmpeg."""
import argparse
import csv
import json
import math
import subprocess
from collections import Counter
from pathlib import Path


def decode(strip, role, minimum=35):
    if len(strip) != 32:
        raise ValueError("need exactly 32 cells")
    word = 0
    for bit in range(16):
        delta = strip[2*bit] - strip[2*bit+1]
        if abs(delta) < minimum:
            return None
        word |= int(delta > 0) << bit
    if bin(word).count("1") % 2 or (word & 1) != int(role == "B"):
        return None
    return (word >> 1) & 16383


def measure(seq, fps):
    # Never bridge illegible samples. Changes count only adjacent readable frames.
    pairs = [(a, b) for a, b in zip(seq, seq[1:]) if a is not None and b is not None]
    steps = Counter((b - a) % 16384 for a, b in pairs)
    changes = len(pairs) - steps[0]
    longest = run = 0
    prev = None
    for v in seq:
        run = 0 if v is None else (run + 1 if v == prev else 1)
        longest = max(longest, run)
        prev = v
    return dict(samples=len(seq), invalid=seq.count(None), valid_pairs=len(pairs),
                repeats=steps[0], changes=changes, step_one=steps[1],
                other_steps=changes-steps[1], longest_equal_run=longest,
                observed_changes_per_s=round(changes*fps/(len(seq)-1), 3)
                if len(seq) > 1 and pairs else None)


def rectangle(s):
    try:
        x, y, w, h = map(int, s.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError("x,y,width,height required")
    if min(x, y) < 0 or w < 64 or h < 2:
        raise argparse.ArgumentTypeError("nonnegative x,y and at least 64x2 required")
    return x, y, w, h


def read_video(path, regions):
    # Process both streams in the same decode pass. No output FPS conversion.
    parts = ["[0:v]format=gray" + (",split=2[a][b]" if len(regions) == 2 else "[a]")]
    for label, (x, y, w, h) in zip("ab", regions):
        parts.append("[%s]crop=%d:%d:%d:%d:exact=1,scale=32:1:flags=area[%s1]"
                     % (label, w, h, x, y, label))
    if len(regions) == 2:
        parts.append("[a1][b1]vstack[out]")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path.resolve()),
           "-filter_complex", ";".join(parts), "-map", "[out]" if len(regions) == 2 else "[a1]",
           "-vsync", "0", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    n = 32 * len(regions)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        try:
            while True:
                data = proc.stdout.read(n)
                if not data:
                    break
                if len(data) != n:
                    raise ValueError("incomplete frame")
                yield [data[i:i+32] for i in range(0, n, 32)]
            if proc.wait():
                raise ValueError("ffmpeg failed")
        finally:
            if proc.poll() is None:
                proc.kill()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("video", type=Path)
    p.add_argument("--a", type=rectangle, help="A strip x,y,width,height")
    p.add_argument("--b", type=rectangle, help="B strip x,y,width,height")
    p.add_argument("--fps", type=float, required=True, help="actual camera capture fps")
    p.add_argument("--minimum", type=int, default=35, help="minimum pair contrast")
    p.add_argument("--csv", type=Path)
    a = p.parse_args()
    if not (a.a or a.b) or not math.isfinite(a.fps) or a.fps <= 0 or not 1 <= a.minimum <= 255:
        p.error("specify at least one ROI, positive fps, and contrast 1..255")
    regions = {role: xy for role, xy in zip("AB", [a.a, a.b]) if xy}
    series = {role: [] for role in regions}
    try:
        for strips in read_video(a.video, regions.values()):
            for role, pixels in zip(regions, strips):
                series[role].append(decode(pixels, role, a.minimum))
        if not any(series.values()):
            p.error("no frames")
        if a.csv:
            with a.csv.open("x", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["sample", *series])
                for i, values in enumerate(zip(*series.values())):
                    w.writerow([i, *values])
    except (OSError, ValueError) as exc:
        p.error(str(exc))
    print(json.dumps({k: measure(v, a.fps) for k, v in series.items()}, indent=2))


if __name__ == "__main__":
    main()
