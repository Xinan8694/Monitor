"""Windows sender-side timing and cached EDID metadata. Never changes display settings."""
import ctypes as ct
import json
from pathlib import Path
import re
import sys

from edid import decode

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))
from hdrosd import COLOR, MODE, PATH, TARGET, U32


class Signal(ct.Structure):
    _fields_ = [("pixel_rate", ct.c_uint64)] + [
        (key, U32) for key in ("hn", "hd", "vn", "vd", "width", "height",
                               "total_width", "total_height", "standard", "scan")]


def rate(n, d):
    return n / d if d and n else None


def describe(path, modes):
    result = dict(connector_code=path.tech, path_hz=rate(path.rate_num, path.rate_den))
    if path.mode < len(modes) and modes[path.mode].type == 2:
        s = Signal.from_buffer_copy(modes[path.mode].pad)
        result.update(active=[s.width, s.height], total=[s.total_width, s.total_height],
                      signal_hz=rate(s.vn, s.vd), pixel_rate=s.pixel_rate, scan=s.scan)
    if path.src_mode < len(modes) and modes[path.src_mode].type == 1:
        result["desktop"] = list((U32*2).from_buffer_copy(modes[path.src_mode].pad))
    return result


def cached_edid(path):
    import winreg
    parts = path.split("#")
    if len(parts) != 4 or not parts[0].upper().endswith("DISPLAY") or not all(
            re.fullmatch(r"[A-Za-z0-9_&.-]+", s) for s in parts[1:3]):
        return {"warning": "unrecognized monitor path"}
    subkey = "SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\%s\\%s\\Device Parameters" % tuple(parts[1:3])
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey) as k:
            data, kind = winreg.QueryValueEx(k, "EDID")
        if kind == winreg.REG_BINARY:
            info = decode(data)
            info.pop("sha256", None)
            return info
    except ValueError as e:
        return {"warning": str(e)}
    except OSError:
        pass
    return {"warning": "EDID cache unavailable"}


def read(user):
    for attempt in range(3):
        n, m = U32(), U32()
        rc = user.GetDisplayConfigBufferSizes(2, ct.byref(n), ct.byref(m))
        if rc:
            raise OSError(rc, "GetDisplayConfigBufferSizes")
        paths, modes = (PATH*n.value)(), (MODE*m.value)()
        rc = user.QueryDisplayConfig(2, ct.byref(n), paths, ct.byref(m), modes, None)
        if rc != 122:  # ERROR_INSUFFICIENT_BUFFER while topology changed
            break
    if rc:
        raise OSError(rc, "QueryDisplayConfig")
    output = []
    for path in paths[:n.value]:
        result = describe(path, modes[:m.value])
        for kind, item in ((2, TARGET()), (9, COLOR())):
            item.header.type, item.header.size = kind, ct.sizeof(item)
            item.header.adapter, item.header.id = path.adapter, path.id
            if user.DisplayConfigGetDeviceInfo(ct.byref(item)):
                continue
            if kind == 2:
                result.update(name=item.name, edid_cache=cached_edid(item.path))
            else:
                result.update(color_encoding_code=item.encoding, bits_per_channel=item.bits)
        output.append(result)
    return output


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("Windows only")
    print(json.dumps(read(ct.windll.user32), indent=2))
