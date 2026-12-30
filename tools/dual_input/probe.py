"""Snapshot selected display diagnostics through an already authorized adb transport."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import time

GRAPHICS_PROPS = ("ro.feature.graphics_4kui", "ro.surface_flinger.max_graphics_width",
                  "ro.surface_flinger.max_graphics_height", "ro.vendor.support.4ksurfacescale")
PROPS = ("ro.product.model", "ro.product.device", "ro.hardware", "ro.board.platform",
         "ro.soc.model", "ro.soc.manufacturer", "ro.build.display.id", "ro.build.version.sdk",
         "ro.boot.panel_type", "vendor.display-size", "sys.inputsource.have_signal") + GRAPHICS_PROPS
NODES = ("hdmirx/HDMI_INFO", "frame_sync_status", "active_port", "ipdma_count",
         "hdmi_count", "video_device_num", "mtk_drm_capability_WINDOW_NUM",
         "mtk_drm_capability_DMA_SCL_NUM", "mtk_drm_capability_MGW_NUM",
         "mtk_drm_capability_MEMC_NUM")
INPUT = re.compile(r'[\w.]+/[\w.]+/(HW\d+)\b')
COLUMNS = ("Clock Detect", "DE Stable", "Width", "Height", "Htotal", "Vtotal",
           "Pixel Freq(KHz)", "Refresh Rate(mHz)", "Color Space(1)", "Color Space(2)",
           "Color Depth", "AV Mute", "FRL Rate", "Lane Cnt", "YUV420 Flag", "Dsc FSM", "I/P", "5V")
ROOT = r"/sys/devices/platform/(?:[\w@][\w.@,:+-]*/){1,4}mtk_dbg/"
DISCOVER = "ls -d " + " ".join("/sys/devices/platform/" + "*/"*i + "mtk_dbg"
                               for i in (1, 2, 3, 4))


def node_names(raw):
    return sorted({n for n in raw.splitlines() if re.fullmatch(r"[A-Za-z0-9_][\w.@:+-]*", n, re.ASCII)
                   and ".." not in n})


def rx_table(raw):
    """Parse only the labelled rows. A four-port header may have fewer actual columns."""
    ports, rows = [], {}
    for line in raw.splitlines():
        if re.match(r'^\s*Port\s*\d', line, re.I):
            ports = re.findall(r'Port\s*(\d+)', line, re.I)
            continue
        line = line.strip()
        for name in COLUMNS:
            if not line.startswith(name) or not line[len(name):len(name)+1].isspace():
                continue
            tail = line[len(name):].strip()
            rows[name] = [x.strip() for x in tail.split("\t")] if "\t" in tail else tail.split()
            break
    if not ports or len(set(ports)) != len(ports):
        return {}
    result = {}
    for i, p in enumerate(ports):
        values = {name: row[i] for name, row in rows.items() if i < len(row) <= len(ports)}
        if not values:
            continue
        if values.get("Clock Detect") == values.get("DE Stable") == "1":
            try:
                hz = int(values["Refresh Rate(mHz)"]) / 1000
                if hz > 0 and int(values["Width"]) > 0 and int(values["Height"]) > 0:
                    values["stable_hz"] = hz
            except (KeyError, ValueError, OverflowError):
                pass
        result[p] = values
    return result


def tv_input(raw):
    # No account identifiers, audio addresses, channel URIs, or process/session tokens.
    inputs, connections = {}, {}
    for line in raw.splitlines():
        ids = INPUT.findall(line)
        for name in ids:
            inputs.setdefault(name, {})
            state = re.search(r'\bstate[:=]\s*(\d+)', line)
            if state:
                inputs[name]["state"] = int(state[1])
        m = re.match(r'\s*(\d+):\s*Connection\s*\{', line)
        if not m:
            continue
        record = dict(ids=sorted(set(ids)), stream_types=[int(t) for t in
                      re.findall(r'TvStreamConfig\s*\{[^}]*?mType=(\d+)', line)])
        hw = re.search(r'\bmHardware:\s*([^,}]+)', line)
        if hw:
            record["hardware_bound"] = hw[1].strip() != "null"
        for field in ("type", "hdmi_port", "cable_connection_status"):
            value = re.search(r'\b' + field + r'=(\d+)', line)
            if value:
                record[field] = int(value[1])
        connections[m[1]] = record
    return dict(inputs=inputs, connections=connections)


SIZE = r"(\d{1,5})\s*[xX×, ]\s*(\d{1,5})\b"
RATE = r"(\d{1,3}(?:\.\d+)?)(?=Hz\b|\b)"
NUMBER = r"-?\d{1,6}(?:\.\d+)?"
PAIR = "(" + NUMBER + r")[ ,\t]+(" + NUMBER + ")"
RECT = r"(?:Rect)?[\[({ ]*" + PAIR + r"(?:[ ,\t]+| *\] *\[ *| +\- +)" + PAIR


def dimensions(pattern, raw):
    m = re.search(pattern + SIZE, raw, re.I)
    if m:
        return [int(m[1]), int(m[2])]


def display_modes(raw):
    """Keep only mode data for the default display, never whole DisplayInfo lines."""
    lines = raw.splitlines()
    devices = [s for s in lines if "DisplayDeviceInfo{" in s]
    device = next((s for s in devices if "FLAG_DEFAULT_DISPLAY" in s),
                  devices[0] if devices else "")
    logical = next((s for s in lines if "DisplayInfo{" in s and
                    re.search(r"\bdisplayId[= ]+0\b", s)), "")
    # Ignore other devices, historical events and app-requested modes.
    fields = "\n".join(s for s in lines if re.match(
        r"\s*(?:m?(?:DefaultModeId|ActiveModeId|RefreshRate)|renderFrameRate|"
        r"(?:physical|logical)(?:Size| size))\b", s, re.I))
    result = {}
    physical = (dimensions(r"\bphysical(?:Size| size)\s*[:=]\s*", fields) or
                dimensions(r'"\s*[:,]\s*', device) or
                dimensions(r"\b", device.split("supportedModes")[0].rsplit('"', 1)[-1]))
    logical_size = (dimensions(r"\breal\s+", logical) or
                    dimensions(r"\blogical(?:Size| size)\s*[:=]\s*", fields))
    viewport = next((s for s in lines if "DisplayViewport{" in s and
                     re.search(r"\bdisplayId=0\b", s)), "")
    for key, size in (("physical", physical), ("logical", logical_size)):
        if size:
            result[key] = size
            continue
        frame = re.search(key + r"Frame\s*=\s*" + RECT, viewport)
        if frame:
            result[key] = [int(float(frame[i+2]) - float(frame[i])) for i in (1, 2)]
    for key, aliases in (("activeModeId", r"m?activeModeId|modeId|mode"),
                         ("mDefaultModeId", r"m?defaultModeId|defaultMode")):
        m = re.search(r"\b(?:" + aliases + r")\s*[:= ]\s*(\d{1,6})\b",
                      "\n".join([fields, device, logical]), re.I)
        if m:
            result[key] = int(m[1])
    for key, field in (("refresh_hz", "m?refreshRate"), ("render_hz", "renderFrameRate")):
        hz = re.search(r"\b" + field + r"\s*[:= ]\s*" + RATE,
                       device.split("supportedModes")[0] + "\n" + fields, re.I)
        if hz:
            result[key] = float(hz[1])
    modes = {}
    standalone = next((s for s in lines if s.lstrip().startswith("supportedModes")), "")
    for line in (device, logical, standalone):
        if "supportedModes" not in line:
            continue
        for block in re.findall(r"\{([^{}]+)\}", line.split("supportedModes", 1)[1]):
            values = dict(re.findall(r"\b(id|width|height|fps|refreshRate)\s*[:=]\s*"
                                     r"(\d{1,6}(?:\.\d+)?)\b", block))
            fps = values.get("fps", values.get("refreshRate"))
            if fps and all(values.get(k, "").isdigit() for k in ("id", "width", "height")):
                mode = {k: int(values[k]) for k in ("id", "width", "height")}
                mode["fps"] = float(fps)
                modes.setdefault(mode["id"], mode)
    if modes:
        result["supportedModes"] = list(modes.values())
    active = modes.get(result.get("activeModeId"))
    if active:
        result["active"] = [active["width"], active["height"]]
        result.setdefault("refresh_hz", active["fps"])
    elif physical:
        result["active"] = physical
    return result


def layer_label(name):
    return next((s for s in ("Crosshair", "AimPoint", "GameAssist", "FpsCounter", "FpsOverlay",
                             "local.monitor.dual", "GameBar", "Osd", "Reticle", "Monitor",
                             "Overlay", "TvView", "SurfaceView", "TVPlayer", "Sideband",
                             "Dim Layer", "StatusBar", "NavigationBar")
                 if s.lower() in name.lower().replace("_", "")), "other")


def layer_summary(name, body):
    # Never emit debug names, package names, handles, pointers or arbitrary vendor values.
    layer = {"name": layer_label(name)}
    hwc = re.search(r"\b(?:hwc(?:CompositionType)?|composition(?:Type| type)?|type)\s*[:=]\s*"
                    r"(DEVICE|CLIENT|SOLID_COLOR|SIDEBAND|CURSOR)\b", body, re.I)
    if hwc:
        layer["hwc"] = hwc[1].upper()
    size = dimensions(r"\b(?:activeBuffer|buffer(?:Size)?)\s*[:=]\s*[\[(]?\s*", body)
    geom = re.search(r"\bgeomBufferSize\s*=\s*" + RECT, body)
    if geom:
        size = [int(float(geom[i+2]) - float(geom[i])) for i in (1, 2)]
    if size and min(size) > 0:
        layer["buffer"] = size
    for key in ("sourceCrop", "displayFrame"):
        m = re.search(r"\b" + key + r"\s*[:=]\s*" + RECT, body, re.I)
        if m:
            layer[key] = list(map(float, m.groups()))
    transform = re.search(r"\b(?:buffer)?transform\s*[:=]\s*"
                          r"(NONE|IDENTITY|ROT_(?:0|90|180|270)|FLIP_[HV]|0x[0-7]|[0-7])\b", body, re.I)
    if transform:
        layer["transform"] = transform[1].upper()
    if "sourceCrop" in layer and "displayFrame" in layer:
        crop, frame = layer["sourceCrop"], layer["displayFrame"]
        src = [crop[2]-crop[0], crop[3]-crop[1]]
        dst = [frame[2]-frame[0], frame[3]-frame[1]]
        if layer.get("transform") in ("ROT_90", "ROT_270", "4", "5", "6", "7", "0X4", "0X5", "0X6", "0X7"):
            src.reverse()
        if min(src + dst) > 0:
            layer["scale"] = [round(d/s, 6) for d, s in zip(dst, src)]
    for key, value in re.findall(r"\b((?:m|mtk_?)?(?:is|support|enable)?4k(?:ui|layer|surface(?:scale)?|flag)?)"
                                 r"\s*[:=]\s*(true|false|[01])\b", body, re.I):
        layer.setdefault("flags", {})[key.lower()] = value.lower() in ("1", "true")
    return layer


PIXEL_FORMAT = (r"RGBA_?8888|RGBX_?8888|BGRA_?8888|RGB_?888|RGB_?565|RGBA_?1010102|"
                r"RGBA_F16|YCBCR_420_888|YV12|NV12|NV21|P010|IMPLEMENTATION_DEFINED|"
                r"OPAQUE|TRANSPARENT|TRANSLUCENT|UNKNOWN")
WINDOW_TYPES = {"1": "BASE_APPLICATION", "2": "APPLICATION", "2002": "PHONE",
                "2003": "SYSTEM_ALERT", "2006": "SYSTEM_OVERLAY", "2008": "SYSTEM_DIALOG",
                "2010": "SYSTEM_ERROR", "2038": "APPLICATION_OVERLAY"}


def window_summary(raw):
    """Only positively visible windows. Never retain the header or attributes verbatim."""
    windows = []
    parts = re.split(r"(?m)^[ \t]*(?:Window #\d+\s+)?Window\{([^\n}]*)\}[^\n]*$", raw)
    for name, body in zip(parts[1::2], parts[2::2]):
        if re.search(r"\b(?:isVisible(?:Now)?|isOnScreen|visible|mHasSurface|mPolicyVisibility|"
                     r"mSurfaceShown|shown|isReadyForDisplay|isVisibleRequested)\s*=\s*false\b|\bmHidden=true\b|"
                     r"\bmViewVisibility=(?:0x)?[48]\b", body, re.I):
            continue
        if not (re.search(r"\b(?:isVisible(?:Now)?|isOnScreen|visible|mSurfaceShown|shown)\s*=\s*true\b", body, re.I)
                or (re.search(r"\bmViewVisibility=(?:0x)?0\b", body)
                    and re.search(r"\bmHasSurface=true\b", body))):
            continue
        item = {"name": layer_label(name), "visible": True}
        kind = re.search(r"\b(?:ty|type|mType)\s*[:=]\s*(?:TYPE_)?(BASE_APPLICATION|APPLICATION(?:_OVERLAY|_STARTING)?|"
                         r"SYSTEM_(?:ALERT|OVERLAY|DIALOG|ERROR)|STATUS_BAR|NAVIGATION_BAR|INPUT_METHOD|"
                         r"ACCESSIBILITY_OVERLAY|TOAST|WALLPAPER|PHONE|\d{1,4})\b", body, re.I)
        if kind:
            value = WINDOW_TYPES.get(kind[1], kind[1].upper())
            if not value.isdigit():
                item["type"] = "TYPE_" + value
        frame = re.search(r"\b(?:mFrame|frame)\s*[:=]\s*" + RECT, body)
        if frame:
            item["frame"] = list(map(float, frame.groups()))
        fmt = re.search(r"\b(?:fmt|format|mFormat)\s*[:=]\s*(" + PIXEL_FORMAT + r"|-?\d{1,3})\b", body, re.I)
        if fmt:
            item["format"] = fmt[1].upper()
        windows.append(item)
    return windows


def hwc_summary(raw):
    section = re.search(r"(?ims)^[ \t]*Hardware Composer\b(.*?)(?=^[ \t]*(?:Composition layers|"
                        r"Offscreen Layers|SurfaceFlinger|Scheduler|TimeStats|FrameTimeline|"
                        r"Display [^\n]*HWC layers:)|\Z)", raw)
    if not section:
        return []
    records = []
    for block in re.split(r"(?im)(?=^[ \t]*(?:[-*+|][ \t]*)?(?:HWC[ \t]*)?(?:layer|display)\b)", section[1]):
        item = {}
        for kind, number in re.findall(r"\b(GOP|Plane)(?:[ _-]?id)?[ #=:\[\]_-]*(\d{1,4})\b", block, re.I):
            item.setdefault(kind.lower(), []).append(int(number))
        for key, pattern in (("composition", r"DEVICE|CLIENT|SOLID_COLOR|SIDEBAND|CURSOR"),
                             ("format", PIXEL_FORMAT), ("blend", r"PREMULTIPLIED|PREMULT|COVERAGE")):
            value = re.search(r"(?<![\w.])(?:HAL_PIXEL_FORMAT_|HWC2_(?:COMPOSITION|BLEND_MODE)_)?("
                              + pattern + r")(?![\w.=])", block, re.I)
            if value:
                item[key] = value[1].upper()
        if re.search(r"\bblend(?:[ _]?mode)?\s*[:=]\s*NONE\b", block, re.I):
            item["blend"] = "NONE"
        for word, val in re.findall(r"\b((?:m?is)?4k(?:ui|layer|surface)?|fallback)\b"
                                    r"(?:\s*[:=]\s*(true|false|[01])\b)?", block, re.I):
            item[word.lower()] = val.lower() if val else "present"
        if item:
            item["kind"] = "display" if re.match(r"[\s*+|-]*(?:HWC\s*)?display\b", block, re.I) else "layer"
            records.append(item)
    return records


def sf_layers(raw):
    """Join front-end geometry to visible outputs by exact debug name, in memory only."""
    result, geometry, layers = {}, {}, []
    hwc = hwc_summary(raw)
    if hwc:
        result["hwc_summary"] = hwc
    # A front-end composition type is a request. Only the output has the HWC decision.
    front = re.search(r"(?ms)^Composition layers\s*$(.*?)(?=^Offscreen Layers|^Display |\Z)", raw)
    if front:
        blocks = re.split(r"(?m)^\* Layer \S+ \((.*)\)[ \t]*$", front[1])
        for name, body in zip(blocks[1::2], blocks[2::2]):
            summary = layer_summary(name, body)
            geometry[name] = {k: summary[k] for k in ("buffer", "flags") if k in summary}
        raw = raw[:front.start()] + raw[front.end():]

    # Exclude offscreen trees and virtual outputs before choosing the physical display.
    raw = re.sub(r"(?ms)^Offscreen Layers\b.*?(?=^Display |^[ \t]*Composition Display|\Z)", "", raw)
    raw = re.sub(r"(?ms)^Display \d+ \(virtual,.*?(?=^Display |\Z)", "", raw)
    display = re.search(r"(?im)^[ \t]*Composition Display\b", raw)
    if display:
        raw_output = re.split(r"(?m)^[ \t]*(?:Display |Hardware Composer|Composition layers)", raw[display.start():], 1)[0]
        state = re.split(r"(?im)^[ \t]*(?:\d+ Layers|[-*]?[ \t]*(?:Output )?Layer\b)", raw_output, 1)[0]
        size = (dimensions(r"\bdisplaySpace\s*=[^\n]*?bounds[=: ]+[\[(]?", state) or
                dimensions(r"Composition Display[^\n]*?\b", state) or
                dimensions(r"\b(?:size|resolution)\s*[:=]\s*[\[(]?\s*", state))
        render = dimensions(r"Composition RenderSurface State:\s*size\s*=\s*\[?", state)
        if render:
            result["render_size"] = render
        if size:
            result["size"] = size
        hz = re.search(r"(?:\b(?:refreshRate|fps)\s*[:=]\s*|@\s*)" + RATE, state, re.I)
        if hz:
            result["refresh_hz"] = float(hz[1])
    else:
        raw_output = re.split(r"(?im)^[ \t]*Hardware Composer\b", raw, 1)[0]
    if "refresh_hz" not in result:
        hz = re.search(r"(?im)^\s*activeMode\s*[:=][^\n]*?\b(?:fps|refreshRate)\s*[:=]\s*" + RATE, raw)
        if hz:
            result["refresh_hz"] = float(hz[1])

    header = re.compile(r"(?im)^[ \t]*(?:[-*+][ \t]*)?(?:Output )?Layer(?:[ \t]+0x[0-9a-f]+)?"
                        r"(?:[ \t]*\((.*)\)[ \t]*$|[ :]+([^\n]+))")
    blocks = list(header.finditer(raw_output))
    for i, m in enumerate(blocks):
        name = m[1] or m[2] or ""
        end = blocks[i+1].start() if i+1 < len(blocks) else len(raw_output)
        body = raw_output[m.end():end]
        if m[2]:
            # Compact vendor records may put all fields after the name on the same line.
            body = name + "\n" + body
        if re.search(r"\b(?:invisible|visible\s*[:=]\s*(?:false|0))\b", body, re.I):
            continue
        layer = layer_summary(name, body)
        if "hwc" in layer or "displayFrame" in layer:
            layers.append((name, layer))

    # Also enrich the physical output when the same name appears in both dumps.
    table = re.search(r"(?im)^[ \t]*Display[ \t]+\S+[ \t]+\([^\r\n)]*\bactive\b[^\r\n)]*\)"
                      r"[ \t]+HWC layers:[ \t]*\r?$", raw)
    if table:
        output = dict(layers)
        lines = raw[table.end():].strip().splitlines()
        for name, row in zip(lines, lines[1:]):
            if not row.strip() or re.match(r"\s*Display .* HWC layers:", row, re.I):
                break
            cells = [c.strip() for c in row.split("|")]
            if len(cells) < 6 or cells[2] not in ("DEVICE", "CLIENT", "SOLID_COLOR", "SIDEBAND", "CURSOR"):
                continue
            name = name.strip()
            if output:
                if name not in output:
                    continue
                layer = output[name]
            else:
                body = "hwc=%s transform=%s displayFrame=%s sourceCrop=%s" % tuple(cells[2:6])
                layer = layer_summary(name, body)
                layers.append((name, layer))
            if re.fullmatch(r"-?\d{1,6}", cells[0]):
                layer["z"] = int(cells[0])
            if len(cells) > 6:
                rate = re.fullmatch(RATE + r"(?:\s*Hz)?", cells[6], re.I)
                if rate:
                    layer["frame_rate"] = float(rate[1])
    if layers:
        result["layers"] = [{**geometry.get(name, {}), **layer} for name, layer in layers]
    return result


def osd_diff(before, enabled, restored):
    """Compare off/on/off summaries, preserving counts of indistinguishable layers."""
    counts = []
    for report in (before, enabled, restored):
        layers = report["info"].get("sf", {}).get("layers")
        if not layers or "sf" in report.get("errors", {}):
            return {"unknown": "missing SurfaceFlinger layers in off/on/off comparison"}
        counts.append(Counter(json.dumps(layer, sort_keys=True) for layer in layers))
    first, on, last = counts
    # Only highlight changes present against both controls. A changed HWC decision
    # can replace a summary even if the same physical plane remains in use.
    return {"controls_match": first == last,
            "more_when_on": [json.loads(s) for s in (on - (first | last)).elements()],
            "fewer_when_on": [json.loads(s) for s in ((first & last) - on).elements()]}


def node_value(path, raw):
    if path.endswith("/HDMI_INFO"):
        return rx_table(raw)
    if path.endswith("/frame_sync_status"):
        return {k.strip(): int(v) for k, v in re.findall(
            r'(?m)^\s*-?\s*([\w ]+?)\s*=\s*(-?\d+)\s*$', raw)}
    return raw[:300].strip()


class Adb:
    def __init__(self, serial, exe="adb", *, timeout=12):
        if not re.fullmatch(r"[A-Za-z0-9_.:\[\]-]+", serial):
            raise ValueError("invalid adb transport selector")
        self.cmd = [exe, "-P", "5037", "-s", serial]
        self.timeout = timeout

    def shell(self, command, allow_partial=False):
        result = subprocess.run(self.cmd + ["shell", command], capture_output=True,
                                timeout=self.timeout)
        out = result.stdout.decode("utf-8", "replace").strip()
        if result.returncode and not (allow_partial and out):
            err = (out + " " + result.stderr.decode("utf-8", "replace")).lower()
            for kind in ("permission denied", "no such file", "unauthorized", "offline", "not found"):
                if kind in err:
                    raise RuntimeError(kind)
            raise RuntimeError("adb exit %d" % result.returncode)
        if not out or re.match(r"(?i)(permission denial|can't find service|securityexception|error:)", out):
            raise RuntimeError("empty, denied or unavailable")
        return out


DISPLAY_KEY = re.compile(
    r"(?:(?:ro|persist|sys|debug|vendor|boot|feature|support|config|mtk|product|hw)\.)*"
    r"(?:display|surface_?flinger|sf|hwc\d?|vrr|graphics|4k|uhd|refresh|frame_?rate|fps|panel)"
    r"[a-z0-9_.-]*", re.I)
SCALAR = re.compile(r"-?\d{1,9}(?:\.\d{1,6})?(?:hz)?|\d{2,5}x\d{2,5}(?:@\d{1,3}(?:\.\d+)?)?|"
                    r"true|false|yes|no|on|off|enabled?|disabled?|auto|default|fixed|dynamic|"
                    r"normal|native|adaptive|performance|standard|high|low|gpu|cpu|gles|skiagl|"
                    r"skiavk|vulkan|opengl|hwc|client|device|sdr|hdr(?:10)?|rgb|yuv|4k|uhd", re.I)
SENSITIVE = re.compile(r"serial|account|token|secret|password|mac|uuid|imei|addr|user|"
                       r"(?:^|[_.-])(?:ip\d*|ipv[46]|wifi|package|uid|com|org|net|app|email)(?:[_.-]|$)", re.I)


def display_props(props):
    return {k: v for k, v in props.items() if DISPLAY_KEY.fullmatch(k) and
            not SENSITIVE.search(k) and SCALAR.fullmatch(v)}


def snapshot(adb, label, count=3, interval=0.35):
    errors = {}
    start = time.monotonic()

    def read(key, cmd, partial=False):
        try:
            return adb.shell(cmd, partial)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            errors[key] = str(e) if isinstance(e, RuntimeError) else "timeout"
            return ""

    props = dict(re.findall(r"(?m)^\[([\w.-]+)\]: \[([^\r\n]*)\]\r?$", read("display_props", "getprop")))
    # Older builds may deny a bulk listing but allow individual reads.
    def prop_value(name):
        if not props:
            return read(name, "getprop " + name)
        if not props.get(name):
            errors[name] = "property unavailable"
        return props.get(name, "")

    info = {p: prop_value(p) for p in PROPS}
    info["display_props"] = display_props(props)
    for prop in GRAPHICS_PROPS:
        if not re.fullmatch(r"[0-9]{1,5}|true|false|yes|no|on|off", info[prop], re.I):
            info[prop] = ""
            errors.setdefault(prop, "empty or unrecognized property")
    # ro.product.unique can contain other identifying information. Keep only MT model tokens.
    info["platform_tokens"] = re.findall(r"(?i)MTK?\d{4,5}", prop_value("ro.product.unique"))
    info["kernel"] = read("kernel", "uname -r")
    info["source_setting"] = read("source_setting", "settings get system current_source_for_tvplayer")
    info["screen"] = read("screen", "wm size")
    info["dt_compatible"] = read("dt_compatible", "cat /proc/device-tree/compatible").split("\0")
    for key, command, parse in (("display", "dumpsys display", display_modes),
                                ("sf", "dumpsys SurfaceFlinger", sf_layers)):
        info[key] = parse(read(key, command))
        if not info[key]:
            errors.setdefault(key, "unrecognized layout")
        elif key == "sf" and not info[key].get("layers"):
            errors.setdefault(key, "no recognized visible layers")
    info["windows"] = window_summary(read("windows", "dumpsys window windows"))
    inventory = {}
    for key, cmd in [
        ("modules", "ls /vendor/lib/modules /vendor_dlkm/lib/modules"),
        ("libraries", "ls /vendor/lib64 /system_ext/lib64 /system/framework"),
        ("services", "dumpsys -l"), ("video", "cat /sys/class/video4linux/video*/name"),
        ("packages", "pm list packages -s"), ("drm", "ls /sys/class/drm")]:
        items = read(key, cmd, True).splitlines()
        if key == "packages":
            items = [s for s in items if s in ("package:com.mediatek.tvinput", "package:mitv.service",
                                              "package:com.xiaomi.mitv.tvplayer")]
        inventory[key] = sorted({s.strip() for s in items
                                 if (key == "packages" or not SENSITIVE.search(s)) and re.search(r"mtk|mediatek|mt\d{4}|d[pr]m|hdmi|^dp|tvinput|tv_input|"
                                              r"tvservice|tvplayer|pq|scaler|composer|srccap|v4l|panel|dip|inputsource|ambilight|"
                                              r"video|display|card\d|mixer|dsc|multiview", s, re.I)})
    xml = read("product_xml", "cat /system/etc/mitv.config_product.xml")
    flags = re.findall(r'<item\s+key="([\w.]+)"\s+value="([\w.]+)"', xml)
    info["product_flags"] = {k: v for k, v in flags if re.search(
        r'pip\b|pbp|multi_screen|multiview|hdmi_game|display_dlg|^4k_|port_usb|4k_ui', k, re.I)}
    discovered = sorted({p for p in read("mtk_dbg", DISCOVER, True).splitlines()
                         if re.fullmatch(ROOT, p + "/", re.ASCII)})
    info["mtk_dbg_files"] = {p: node_names(read(p, "ls -1 " + p)) for p in discovered}
    roots = [p for p in discovered if re.search("src.?cap|drm|kms|disp", p, re.I)]
    if not roots:
        errors.setdefault("mtk_dbg", "no recognized display sysfs roots")
    nodes = set()
    for root in roots[:12]:
        paths = [root + "/" + n for n in NODES]
        listing = read(root, "ls -d " + " ".join(paths), True)
        nodes.update(set(listing.splitlines()).intersection(paths))

    samples = []
    for i in range(count):
        if i:
            time.sleep(interval)
        sample = {"start_s": round(time.monotonic()-start, 3), "nodes": {}}
        for path in sorted(nodes):
            raw = read("%d %s" % (i, path), "cat " + path)
            value = node_value(path, raw)
            if not value:
                errors.setdefault("%d %s" % (i, path), "unrecognized layout")
            sample["nodes"][path] = value
        sample["tv"] = tv_input(read("%d tv_input" % i, "dumpsys tv_input"))
        if not (sample["tv"]["inputs"] or sample["tv"]["connections"]):
            errors.setdefault("%d tv_input" % i, "no recognized records")
        sample["end_s"] = round(time.monotonic()-start, 3)
        samples.append(sample)
    return {"schema": 1, "label": label, "utc_end": datetime.now(timezone.utc).isoformat(),
            "info": info, "inventory": inventory, "samples": samples, "errors": errors}


def summary(report):
    print(report["label"], report["info"].get("ro.hardware"),
          report["info"].get("ro.build.display.id"), "unavailable:", len(report["errors"]))
    display = report["info"].get("display", {})
    if display:
        modes = ["{id}:{width}x{height}@{fps:g}".format(**m) for m in display.get("supportedModes", [])]
        print("  display", {k: v for k, v in display.items() if k != "supportedModes"}, " ".join(modes))
    sf = report["info"].get("sf", {})
    if sf:
        print("  SF", sf.get("size", "?"), sf.get("refresh_hz", "?"), "Hz",
              "render", sf.get("render_size", "?"))
        for layer in sf.get("layers", []):
            print("   ", layer["name"], layer.get("hwc", "?"),
                  " ".join("%s=%s" % (k, v) for k, v in layer.items() if k not in ("name", "hwc")))
    for s in report["samples"]:
        print("  %.2f–%.2fs" % (s["start_s"], s["end_s"]),
              "bound device IDs:", [i for i, v in s["tv"]["connections"].items()
                                    if v.get("hardware_bound")], "TIF:", s["tv"]["inputs"])
        for path, v in s["nodes"].items():
            if path.endswith("HDMI_INFO"):
                for port, data in v.items():
                    print("   ", path, port, data.get("Width"), data.get("Height"),
                          data.get("stable_hz", "?"), "Hz", data.get("FRL Rate"), data.get("Dsc FSM"))
            else:
                print("   ", path, v)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    snap = sub.add_parser("snap")
    snap.add_argument("--serial", required=True)
    snap.add_argument("--adb", default="adb")
    snap.add_argument("--count", type=int, choices=range(1, 11), default=3)
    snap.add_argument("output", type=Path)
    sub.add_parser("compare").add_argument("files", nargs="+", type=Path)
    osd = sub.add_parser("osd-diff", help="compare three local probe reports in off/on/off order")
    osd.add_argument("files", nargs=3, type=Path)
    a = p.parse_args()
    try:
        if a.action == "osd-diff":
            reports = [json.loads(f.read_text(encoding="utf-8")) for f in a.files]
            print(json.dumps(osd_diff(*reports), indent=2))
            return
        if a.action == "compare":
            for f in a.files:
                summary(json.loads(f.read_text(encoding="utf-8")))
            return
        adb = Adb(a.serial, a.adb)
        report = snapshot(adb, a.output.stem, a.count)
        if not report["info"]["ro.product.model"] and "display_props" in report["errors"]:
            raise RuntimeError("cannot read device properties")
        with a.output.open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        summary(report)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, KeyError) as exc:
        p.error("timeout" if isinstance(exc, subprocess.TimeoutExpired) else str(exc))


if __name__ == "__main__":
    main()
