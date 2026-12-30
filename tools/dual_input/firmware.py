"""Index display-related names in local APK/JAR/DEX/VDEX and native modules. No execution."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import zipfile

LIMIT = 128 << 20
DEX_MAGIC = re.compile(rb"dex\n0(?:3[5-9]|4[01])\x00")
MATCH = re.compile(
    # Graphics policy, high refresh paths and vendor allowlists.
    r"4k_?ui|UhdActivity|uhd_?list|graphics_?4k|4kSurface|HighWayPath|"
    r"(?:gop|hwc).{0,24}(?:4k|high_?(?:fps|refresh)|120hz|160hz)|4k_?(?:gop|hwc)|"
    # Stock gaming OSD and plane ownership clues. No assumption of a writable interface.
    r"cross_?hair|aim_?(?:point|sight)|game_?(?:sight|assist|osd)|fps_?(?:counter|overlay|view)|"
    r"(?:show|display|set)_?fps|(?:drv|api|mtk|drm)_?gop|gop_?(?:gwin|flip|layer|plane)|"
    r"utopia(?:open|ioctl)|drmMode(?:GetPlane|SetPlane|SetCursor|AtomicCommit)|"
    # Color key and capture point candidates. A name alone does not identify a plane.
    r"TransColor|Color_?Key|Chroma_?Key|Luma_?Key|ICapture|getCapturePointInfo|CAPTURE_TV_INPUT|"
    r"Multi.?View|Multi.?Win|PipPop|(?:^|_)pip(?:_|$)|[gGsS]etPip|[gGsS]etPbp|"
    r"queryConflict|_pip_pop_|(?:start|stop)(?:Main|Sub)Video|[sS]ub(?:Input|Source|Path|Win)|WinAlpha|"
    r"TransparentColor|BlendMode|PixelAlpha|WindowAlpha|VideoPlane|FrameSync|"
    r"Cap.*Window|b4K2KPIP|PIP_Supported|STREAM_TYPE_INDEPENDENT|Dsc(?:Mux|Decoder|State)|HdmiRx|SrcCap|IPDMA|MGW_NUM|[sS]treamOpened|"
    r"IMiTVProvider|xiaomi\.hardware\.mitv|"
    r"MtkTvInputSource|setNewTvMode|AbstractTvInputSession|HDMIInputService|DpInputService|"
    r"onTune|onSetSurface|TvStreamConfig|[gG]etConfigValue_native|MtkTvFApiDisplay|TVNative", re.I)


def dex_index(buf):
    """Read ordinary DEX 035–041 tables. Report definitions separately from method IDs."""
    def u32(pos):
        return struct.unpack_from("<I", buf, pos)[0]

    def u16(pos):
        return struct.unpack_from("<H", buf, pos)[0]

    def leb(pos):
        value = 0
        for n in range(5):
            b = buf[pos]
            value |= (b & 127) << (7*n)
            pos += 1
            if b < 128:
                return value, pos
        raise ValueError("bad ULEB128")

    def table(off, size):
        count, pos = u32(off), u32(off+4)
        if count > 500000 or pos+size*count > len(buf):
            raise ValueError("bad table range")
        return range(pos, pos+size*count, size)

    if not DEX_MAGIC.fullmatch(buf[:8]) or u32(32) != len(buf):
        raise ValueError("unsupported or incomplete DEX")
    strings = []
    for i in table(56, 4):
        _, pos = leb(u32(i))
        end = buf.find(b"\0", pos, pos+2048)
        strings.append(buf[pos:end].decode("utf-8", "replace") if end >= 0 else "")
    types = [strings[u32(i)] for i in table(64, 4)]
    methods = table(88, 8)
    protos = table(72, 12)
    defined = set()
    for i in table(96, 32):
        pos = u32(i+24)
        if not pos:
            continue
        counts = []
        for _ in range(4):
            count, pos = leb(pos)
            if count > 65536:
                raise ValueError("bad member count")
            counts.append(count)
        for _ in range(sum(counts[:2])*2):
            _, pos = leb(pos)
        for count in counts[2:]:
            idx = 0
            for _ in range(count):
                delta, pos = leb(pos)
                idx += delta
                _, pos = leb(pos)
                _, pos = leb(pos)
                defined.add(idx)
    hits = {"definitions": [], "references_only": []}
    for idx, off in enumerate(methods):
        owner, name = types[u16(off)], strings[u32(off+4)]
        if not MATCH.search(owner+"."+name):
            continue
        proto = protos[u16(off+2)]
        params = u32(proto+8)
        if params and u32(params) > 256:
            raise ValueError("oversized prototype")
        args = "".join(types[u16(params+4+2*j)] for j in range(u32(params))) if params else ""
        key = "definitions" if idx in defined else "references_only"
        hits[key].append(owner+"->"+name+"("+args+")"+types[u32(proto+4)])
    hits["literal_candidates"] = sorted({s for s in strings if
        s in ("main", "sub", "content://main", "content://sub") or
        (re.fullmatch(r"[\w.$/;:-]{3,160}", s) and MATCH.search(s))})
    return hits


def binary_names(data):
    return sorted({s.decode("ascii") for s in re.findall(rb"[A-Za-z0-9_.$/-]{4,180}", data)
                   if MATCH.search(s.decode("ascii"))})


def index(path):
    if path.stat().st_size > LIMIT:
        raise ValueError("file over 128 MiB")
    data = path.read_bytes()
    result = {"name": path.name, "sha256": hashlib.sha256(data).hexdigest()}
    if data.startswith(b"dex\n"):
        result["dex"] = {path.name: dex_index(data)}
    elif data.startswith(b"vdex"):
        dex = result["dex"] = {}
        pos = 4
        while True:
            match = DEX_MAGIC.search(data, pos)
            if not match or match.start() + 112 > len(data):
                break
            start, pos = match.span()
            size, = struct.unpack_from("<I", data, start + 32)
            if size < 112 or start + size > len(data):
                continue
            try:
                dex["vdex_dex%d" % len(dex)] = dex_index(data[start:start + size])
            except (ValueError, IndexError, struct.error):
                continue
            pos = start + size
        if not dex:
            result["warning"] = "no valid embedded ordinary DEX in VDEX"
            result["vdex_names_only"] = binary_names(data)
    elif data.startswith(b"PK"):
        dex = {}
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries = [i for i in z.infolist() if re.fullmatch(r"classes\d*\.dex", i.filename)]
            if sum(i.file_size for i in entries) > LIMIT or len(entries) > 100:
                raise ValueError("DEX budget exceeded")
            for info in entries:
                dex[info.filename] = dex_index(z.read(info))
            result["dex"] = dex
            if not dex:
                classes = [i for i in z.infolist() if i.filename.endswith(".class")]
                if not classes:
                    result["warning"] = "no ordinary classes*.dex (possibly preoptimized)"
                elif sum(i.file_size for i in classes) > LIMIT or len(classes) > 5000:
                    raise ValueError("class budget exceeded")
                else:
                    # JVM class files hold modified UTF-8 names. These are clues, not declarations.
                    result["jvm_names_only"] = {}
                    for entry in classes:
                        names = sorted({s.decode("ascii") for s in
                            re.findall(rb"[A-Za-z0-9_.$/]{4,180}", z.read(entry))
                            if MATCH.search(s.decode("ascii"))})
                        if names:
                            result["jvm_names_only"][entry.filename] = names
    elif data.startswith(b"\x7fELF"):
        result["native_names_only"] = binary_names(data)
    else:
        raise ValueError("expected APK/JAR, standard DEX, VDEX or ELF")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    opts = parser.parse_args()
    for f in opts.paths:
        try:
            print(json.dumps(index(f), ensure_ascii=True))
        except (OSError, ValueError, IndexError, RuntimeError, struct.error, zipfile.BadZipFile) as e:
            parser.error("%s: %s" % (f.name, e))
