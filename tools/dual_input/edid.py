"""Read-only, narrow decoder for G Pro-style EDID samples. Not a link tester."""
import argparse
import hashlib
import json
from pathlib import Path


def blocks(data, cta):
    """Yield (tag, payload) from a CTA extension or DisplayID 2.0."""
    if cta:
        start, end = 4, data[2] or 4
        if not 4 <= end <= 127:
            raise ValueError("bad CTA data block boundary")
    else:
        start, end = 5, 5 + data[2]
        if end > 126 or sum(data[1:end + 1]) % 256:
            raise ValueError("bad DisplayID length/checksum")
    while start < end:
        if cta:
            tag, n = divmod(data[start], 32)
            start += 1
            if tag == 7:
                if not n or start >= end:
                    raise ValueError("missing extended CTA tag")
                tag, n, start = 0x700 + data[start], n - 1, start + 1
        else:
            if not any(data[start:end]):
                return
            if start + 3 > end:
                raise ValueError("short DisplayID header")
            tag, rev, n = data[start:start + 3]
            start += 3
        if start + n > end:
            raise ValueError("data block overrun")
        yield tag, (b"" if cta else bytes([rev])) + data[start:start + n]
        start += n


def decode(data):
    if len(data) < 128 or len(data) % 128 or data[:8] != bytes.fromhex("00ffffffffffff00"):
        raise ValueError("EDID header/length")
    pages = [data[i:i+128] for i in range(0, len(data), 128)]
    if any(sum(p) % 256 for p in pages):
        raise ValueError("bad EDID block checksum")
    count = data[126]
    if count == 1 and len(pages) >= 2 and pages[1][0] == 2 and pages[1][4:6] == b"\xe2\x78":
        if pages[1][2] < 7 or pages[1][6] < 2:
            raise ValueError("malformed HF-EEODB")
        count = pages[1][6]
    if count != len(pages) - 1:
        raise ValueError("incomplete or surplus blocks (including HDMI override)")
    mfg = int.from_bytes(data[8:10], "big")
    model = "".join(chr(64 + ((mfg >> s) & 31)) for s in (10, 5, 0))
    result = dict(sha256=hashlib.sha256(data).hexdigest(), model=model + data[10:12][::-1].hex().upper(),
                  cm=list(data[21:23]), base_extensions=data[126], actual_extensions=count,
                  type_x=[], hdmi_forum=[])
    for index, page in enumerate(pages[1:], 1):
        cta = page[0] == 2
        if not cta and page[:2] != b"\x70\x20":
            continue
        for tag, b in blocks(page, cta):
            if cta and tag == 3 and b[:3] == b"\xd8\x5d\xc4" and len(b) >= 7:
                result["hdmi_forum"].append({
                    "max_frl_code": b[6] >> 4,
                    "dsc_1p2": bool(len(b) > 10 and b[10] & 128),
                    "dsc_max_frl_code": b[11] >> 4 if len(b) > 11 else None,
                    "dsc_max_slices_code": b[11] & 15 if len(b) > 11 else None})
            if tag != (0x72a if cta else 0x2a):
                continue
            if not b:
                raise ValueError("empty Type X")
            size = 6 + ((b[0] >> 4) & 7)
            if size > 8 or len(b) == 1 or (len(b) - 1) % size:
                raise ValueError("unsupported Type X size")
            for j in range(1, len(b), size):
                x = b[j:j+size]
                result["type_x"].append(dict(
                    block=index, width=1 + int.from_bytes(x[1:3], "little"),
                    height=1 + int.from_bytes(x[3:5], "little"),
                    nominal_hz=1 + x[5] + (((x[6] & 3) << 8) if size > 6 else 0),
                    blanking_code=x[0] & 7))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path)
    for path in parser.parse_args().files:
        try:
            print(json.dumps(dict(name=path.name, **decode(path.read_bytes()))))
        except (OSError, ValueError) as exc:
            parser.error("%s: %s" % (path.name, exc))
