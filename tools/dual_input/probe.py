"""Snapshot selected display diagnostics through an already authorized adb transport."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import time

PROPS = ("ro.product.model", "ro.product.device", "ro.hardware", "ro.board.platform",
         "ro.soc.model", "ro.soc.manufacturer", "ro.build.display.id", "ro.build.version.sdk",
         "ro.boot.panel_type", "vendor.display-size", "sys.inputsource.have_signal")
NODES = ("hdmirx/HDMI_INFO", "frame_sync_status", "active_port", "ipdma_count",
         "hdmi_count", "video_device_num", "mtk_drm_capability_WINDOW_NUM",
         "mtk_drm_capability_DMA_SCL_NUM", "mtk_drm_capability_MGW_NUM",
         "mtk_drm_capability_MEMC_NUM")
INPUT = re.compile(r'[\w.]+/[\w.]+/HW\d+\b')
COLUMNS = ("Clock Detect", "DE Stable", "Width", "Height", "Htotal", "Vtotal",
           "Pixel Freq(KHz)", "Refresh Rate(mHz)", "Color Space(1)", "Color Space(2)",
           "Color Depth", "AV Mute", "FRL Rate", "Lane Cnt", "YUV420 Flag", "Dsc FSM", "I/P", "5V")
ROOT = r"/sys/devices/platform/(?:[\w@][\w.@,:+-]*/){1,3}mtk_dbg/"
DISCOVER = "ls -d " + " ".join("/sys/devices/platform/" + "*/"*i + "mtk_dbg"
                               for i in (1, 2, 3))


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


def snapshot(adb, label, count=3, interval=0.35):
    errors = {}
    start = time.monotonic()

    def read(key, cmd, partial=False):
        try:
            return adb.shell(cmd, partial)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            errors[key] = str(e) if isinstance(e, RuntimeError) else "timeout"
            return ""

    info = {p: read(p, "getprop " + p) for p in PROPS}
    # ro.product.unique can contain other identifying information. Keep only MT model tokens.
    info["platform_tokens"] = re.findall(r"(?i)MTK?\d{4,5}",
                                        read("platform_tokens", "getprop ro.product.unique"))
    info["kernel"] = read("kernel", "uname -r")
    info["source_setting"] = read("source_setting", "settings get system current_source_for_tvplayer")
    info["screen"] = read("screen", "wm size")
    info["dt_compatible"] = read("dt_compatible", "cat /proc/device-tree/compatible").split("\0")
    inventory = {}
    for key, cmd in [
        ("modules", "ls /vendor/lib/modules /vendor_dlkm/lib/modules"),
        ("libraries", "ls /vendor/lib64 /system_ext/lib64 /system/framework"),
        ("services", "dumpsys -l"), ("video", "cat /sys/class/video4linux/video*/name"),
        ("packages", "pm list packages -s"), ("drm", "ls /sys/class/drm")]:
        inventory[key] = sorted({s.strip() for s in read(key, cmd, True).splitlines()
                                 if re.search(r"mtk|mediatek|mt\d{4}|d[pr]m|hdmi|^dp|tvinput|tv_input|"
                                              r"tvservice|tvplayer|pq|scaler|composer|srccap|v4l|panel|dip|inputsource|ambilight|"
                                              r"video|display|card\d|mixer|dsc|multiview", s, re.I)})
    xml = read("product_xml", "cat /system/etc/mitv.config_product.xml")
    flags = re.findall(r'<item\s+key="([\w.]+)"\s+value="([\w.]+)"', xml)
    info["product_flags"] = {k: v for k, v in flags if re.search(
        r'pip\b|pbp|multi_screen|multiview|hdmi_game|display_dlg|^4k_|port_usb|4k_ui', k, re.I)}
    roots = [p for p in read("mtk_dbg", DISCOVER, True).splitlines()
             if re.fullmatch(ROOT, p + "/") and re.search("src.?cap|drm|kms|disp", p, re.I)]
    if not roots:
        errors.setdefault("mtk_dbg", "no recognized display sysfs roots")
    nodes = set()
    for root in sorted(set(roots))[:12]:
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
    a = p.parse_args()
    try:
        if a.action == "compare":
            for f in a.files:
                summary(json.loads(f.read_text(encoding="utf-8")))
            return
        adb = Adb(a.serial, a.adb)
        adb.shell("getprop ro.product.model")
        report = snapshot(adb, a.output.stem, a.count)
        with a.output.open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        summary(report)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired, KeyError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
