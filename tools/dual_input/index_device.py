"""Use authorized adb to index public system TV packages. Keep only local name reports."""
import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import zipfile

from firmware import index, LIMIT
from probe import Adb

PACKAGES = ("com.mediatek.tvinput", "mitv.service", "com.xiaomi.mitv.tvplayer")
FIXED = ("/system/framework/mitvmiddlewareimpl.jar",
         "/system_ext/priv-app/TvServices/TvServices.apk")
BASE = r"/(?:system|system_ext|product|vendor|odm)"


def apk_paths(raw):
    return [s[8:] for s in raw.splitlines() if re.fullmatch(
        r"package:" + BASE + r"/(?:priv-app|app)/(?:[A-Za-z0-9_+-][\w.+-]*/)*[\w+-][\w.+-]*\.apk", s)]


def collect(adb):
    results = {}
    found = set(FIXED)
    for pkg in PACKAGES:
        try:
            paths = apk_paths(adb.shell("pm path " + pkg))
            if not paths:
                results[pkg] = {"error": "no system APK path"}
            found.update(paths)
        except (RuntimeError, subprocess.TimeoutExpired):
            results[pkg] = {"error": "cannot resolve package"}
    for folder in ("/system/framework", "/system_ext/framework", "/vendor/framework"):
        try:
            for name in adb.shell("ls " + folder).splitlines():
                if re.fullmatch(r"[A-Za-z0-9_][\w.-]*\.jar", name) and re.search(
                        r"twoworlds|mediatek.*tv|mtk.*tv|tvinput|mitvmiddleware", name, re.I):
                    found.add(folder + "/" + name)
        except (RuntimeError, subprocess.TimeoutExpired):
            results[folder] = {"error": "not listed"}
    for path in sorted(found):
        try:
            if not 0 < int(adb.shell("stat -c %s " + path)) <= LIMIT:
                raise ValueError("size")
            with tempfile.TemporaryDirectory() as folder:
                local = Path(folder) / path.rsplit("/", 1)[-1]
                subprocess.run(adb.cmd + ["pull", path, str(local)], check=True,
                               capture_output=True, timeout=120)
                results[path] = index(local)
        except (RuntimeError, OSError, ValueError, IndexError, subprocess.SubprocessError,
                zipfile.BadZipFile, struct.error) as e:
            results[path] = {"error": type(e).__name__}
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--serial", required=True)
    p.add_argument("--adb", default="adb")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    try:
        device = Adb(args.serial, args.adb)
        device.shell("getprop ro.product.model")
        with args.output.open("x", encoding="utf-8") as dest:
            info = collect(device)
            json.dump(info, dest, indent=2)
        for name, value in info.items():
            print(name, value.get("error") or value.get("warning") or value["sha256"])
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
        p.error(str(e))
