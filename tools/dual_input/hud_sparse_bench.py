#!/usr/bin/env python3
"""离线测试纯黑透明 HUD 的独立快照。仅依赖 NumPy，无网络和设备访问。
图样等价于 Xinan8694/Monitor c521e2ef tools/dual_input/native_check.py 的 B。
图样和随机噪点用于测试编码，输入不含真实用户图像。严格按 RGB24 == 0 去黑。
"""
import argparse
import json
import struct
import zlib

import numpy as np

W, H = 3840, 2160
# seq:uint32, number of rectangles:uint32. Each record is x,y,w,h:uint16 + R,G,B.
HEAD, RECT = struct.Struct("<II"), struct.Struct("<HHHHBBB")


def pattern(t):
    # 左闭右开，最后一次绘制覆盖之前的颜色。低位非黑保留。
    b = np.zeros((H, W), dtype=np.uint32)
    x, y = (37*t + 3) % W, (19*t + 7) % H
    b[:, x] = 0xffffff
    b[y, :] = 0x000060
    b[0, 0], b[-1, -1], b[0, -1] = 0x090000, 0x000900, 0x000009
    b[-1, 0], b[y, x] = 0x080808, 0x080001
    b[120:240, 120:500] = 0x101010
    b[220, 120:500] = 0
    return b


def counter(t):
    """合成 24 个七段数字与一圈带灰阶的移动圆边。没有抗锯齿字体库依赖。"""
    b = np.zeros((H, W), dtype=np.uint32)
    glyphs = (63, 6, 91, 79, 102, 109, 125, 7, 127, 111)
    bars = ((4,0,28,4), (28,4,32,30), (28,34,32,60), (4,60,28,64),
            (0,34,4,60), (0,4,4,30), (4,30,28,34))
    for row in range(3):
        digits = "%08d" % ((t*97 + 1379513*row) % 100000000)
        for pos, digit in enumerate(digits):
            x, y = 64 + pos*40, 72 + row*92
            for bit, (l, u, r, d) in enumerate(bars):
                if glyphs[int(digit)] & (1 << bit):
                    b[y+u:y+d, x+l:x+r] = (0xffffff, 0x00e382, 0x0060ff)[row]
    # 固定半径 300px，边缘强度在 1.5px 内线性衰减，圆心每帧移动。
    y, x = np.ogrid[-302:303, -302:303]
    k = np.clip((1.5 - np.abs(np.sqrt(x*x + y*y) - 300))*255, 0, 255)
    u, v = 800 + (t*11) % 2000, 600 + (t*7) % 800
    b[v:v+605, u:u+605] = k.astype(np.uint32) * 0x010101
    return b


def spans(b):
    """每条连续、同色、非黑的水平线只生成一个记录。"""
    for y, row in enumerate(b):
        cuts = np.flatnonzero(row[1:] != row[:-1]) + 1
        start = 0
        for end in cuts.tolist() + [len(row)]:
            rgb = int(row[start])
            if rgb:
                yield y, (start, end-start, rgb)
            start = end


def record(key, y, height):
    x, width, rgb = key
    return RECT.pack(x, y, width, height, rgb >> 16, rgb >> 8 & 255, rgb & 255)


def encode(b, seq, merge=True):
    body = bytearray()
    active = {}
    for y, key in spans(b):
        if not merge:
            body.extend(record(key, y, 1))
            continue
        if key in active:
            start, previous = active[key]
            if previous + 1 == y:
                active[key] = (start, y)
                continue
            body.extend(record(key, start, previous + 1 - start))
        active[key] = (y, y)
    for key, (start, last) in active.items():
        body.extend(record(key, start, last + 1 - start))
    return HEAD.pack(seq, len(body) // RECT.size) + body


def decode(data, seq, shape):
    """本地回环。每个包从空图开始，任何一个完整包都可恢复。"""
    frame, n = HEAD.unpack_from(data)
    height, width = shape
    if frame != seq or len(data) != HEAD.size + RECT.size*n or n > height*width:
        raise ValueError("bad header")
    out = np.zeros(shape, dtype=np.uint32)
    area = 0
    for x, y, w, h, r, g, b in RECT.iter_unpack(memoryview(data)[HEAD.size:]):
        area += w*h
        if not (w and h and x+w <= width and y+h <= height and area <= width*height):
            raise ValueError("bad rectangle")
        out[y:y+h, x:x+w] = (r << 16) | (g << 8) | b
    return out


def verify(data, b, seq):
    if not np.array_equal(decode(data, seq, b.shape), b):
        raise AssertionError("round trip failed: %d" % seq)


def summary(lengths, hz):
    return dict(bytes_total=sum(lengths), bytes_min=min(lengths), bytes_max=max(lengths),
                mbps_if_repeated=round(sum(lengths)*8*hz/len(lengths)/1e6, 6))


def run(frames, hz):
    groups = {k: [] for k in ("rows", "merged", "merged_zlib1")}
    alt = {k: [] for k in ("merged", "merged_zlib1")}
    strict = old = 0
    for seq in range(frames):
        b = pattern(seq)
        strict += int(np.count_nonzero(b))
        # 对照旧规则 max(R,G,B)>8，在 RGB24 上逐通道计算。
        old += int(np.count_nonzero(((b & 255) > 8) | (((b >> 8) & 255) > 8) | ((b >> 16) > 8)))
        rows = encode(b, seq, merge=False)
        merged = encode(b, seq)
        zipped = zlib.compress(merged, 1)
        verify(rows, b, seq)
        verify(merged, b, seq)
        if zlib.decompress(zipped) != merged:
            raise AssertionError("bad zlib frame")
        for k, data in zip(groups, (rows, merged, zipped)):
            groups[k].append(len(data))
        other = counter(seq)
        snap = encode(other, seq)
        verify(snap, other, seq)
        stream = zlib.compress(snap, 1)
        if zlib.decompress(stream) != snap:
            raise AssertionError("bad alternate zlib frame")
        alt["merged"].append(len(snap))
        alt["merged_zlib1"].append(len(stream))
    if frames == 160 and old != 8187914:
        raise AssertionError("fixture differs from reference")
    # 反例。第 0 帧无放回抽取 1% 的全屏位置，仅将其中纯黑改成蓝色码值 1。
    b = pattern(0)
    idx = np.random.default_rng(3200160).choice(b.size, b.size//100, replace=False)
    changed = idx[b.ravel()[idx] == 0]
    b.ravel()[changed] = 1
    noisy = encode(b, 0)
    verify(noisy, b, 0)
    return dict(shape=[W,H], frames=frames, assumed_hz=hz, pixels=frames*W*H,
                original_kept_gt8=old, strict_kept_nonblack=strict,
                strict_roundtrip_mismatches=0,
                snapshots={k: summary(v, hz) for k, v in groups.items()},
                digits_ring={k: summary(v, hz) for k, v in alt.items()},
                noisy_single_frame=dict(changed=int(changed.size), merged=len(noisy),
                    merged_zlib1=len(zlib.compress(noisy,1))),
                warning="Synthetic snapshot bytes only. No real-time, transport, display or USB test.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=160)
    parser.add_argument("--hz", type=int, default=160)
    args = parser.parse_args()
    if not (1 <= args.frames <= 160 and 1 <= args.hz <= 1000):
        parser.error("frames 1..160, hz 1..1000")
    print(json.dumps(run(args.frames, args.hz), indent=2))
