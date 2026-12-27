"""Exhaustively check synthetic 4K RGB8 selection, without scaling or a display."""
import argparse
import json

W, H = 3840, 2160


def check(frames):
    import numpy as np
    # Independent oracle: rectangles are specified as (x0,y0,x1,y1,color,opaque).
    # Overlap tests a transparent pixel written over another B foreground pixel.
    a = np.zeros((H, W, 3), dtype=np.uint8)
    a[:, :, 0] = np.arange(W) % 256
    a[:, :, 1] = np.arange(H)[:, None] % 256
    b, expected, actual = (np.empty_like(a) for _ in range(3))
    peak = np.empty((H, W), np.uint8)
    mask = np.empty((H, W), bool)
    kept = 0
    for t in range(frames):
        a[:, :, 2] = (t + 32) % 256
        b.fill(0)
        expected[:] = a
        x = (t * 37 + 3) % W
        y = (t * 19 + 7) % H
        for l, top, right, bottom, color, opaque in (
            (x, 0, x+1, H, (255, 255, 255), True),
            (0, y, W, y+1, (0, 0, 96), True),
            (0, 0, 1, 1, (9, 0, 0), True),
            (W-1, H-1, W, H, (0, 9, 0), True),
            (W-1, 0, W, 1, (0, 0, 9), True),
            (0, H-1, 1, H, (8, 8, 8), False),
            (x, y, x+1, y+1, (8, 0, 1), False),
            (120, 120, 500, 240, (16, 16, 16), True),
            (120, 220, 500, 221, (0, 0, 0), False),
        ):
            region = np.s_[top:bottom, l:right]
            b[region] = color
            expected[region] = color if opaque else a[region]
        np.maximum(b[:, :, 0], b[:, :, 1], out=peak)
        np.maximum(peak, b[:, :, 2], out=peak)
        np.greater(peak, 8, out=mask)
        kept += int(np.count_nonzero(mask))
        actual[:] = a
        np.copyto(actual, b, where=mask[:, :, None])
        if not np.array_equal(expected, actual):
            raise AssertionError("RGB mismatch in frame %d" % t)
    return dict(frames=frames, width=W, height=H, checked=frames*W*H,
                b_pixels=kept, a_pixels=frames*W*H-kept, mismatches=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=160)
    args = parser.parse_args()
    if not 1 <= args.frames <= 160:
        parser.error("use 1..160")
    print(json.dumps(check(args.frames)))
