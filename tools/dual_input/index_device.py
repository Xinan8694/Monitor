"""Use authorized adb to index system TV packages, frameworks and display libraries. Keep only local name reports."""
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
         "/system_ext/priv-app/TvServices/TvServices.apk",
         "/system/framework/framework.jar", "/system/framework/services.jar")
LIB_DIRS = ("/vendor/lib64/hw", "/vendor/lib64", "/system_ext/lib64")
LIB_LIMIT = 30
LIB_MATCH = re.compile(r"hwcomposer|mtk.*tv|mediatek.*tv|tvinput|srccap|dip|gop|utopia|gfx|g2d|drm|pq|display", re.I)
LIB_PRIORITY = re.compile(r"hwcomposer|mtk|mediatek|tvinput|srccap|dip|gop|utopia|gfx|g2d|pq", re.I)
BASE = r"/(?:system|system_ext|product|vendor|odm)"


def apk_paths(raw):
    return [s[8:] for s in raw.splitlines() if re.fullmatch(
        r"package:" + BASE + r"/(?:priv-app|app)/(?:[A-Za-z0-9_+-][\w.+-]*/)*[\w+-][\w.+-]*\.apk", s, re.ASCII)]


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
                if re.fullmatch(r"[A-Za-z0-9_][\w.-]*\.jar", name, re.ASCII) and re.search(
                        r"twoworlds|mediatek.*tv|mtk.*tv|tvinput|mitvmiddleware", name, re.I):
                    found.add(folder + "/" + name)
        except (RuntimeError, subprocess.TimeoutExpired):
            results[folder] = {"error": "not listed"}
    libraries = []
    for folder in LIB_DIRS:
        try:
            names = adb.shell("ls -1 " + folder).splitlines()
            libraries.extend(folder + "/" + n for n in sorted(set(names))
                             if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@+-]*\.so", n)
                             and LIB_MATCH.search(n))
        except (RuntimeError, subprocess.TimeoutExpired):
            results[folder] = {"error": "not listed"}
    if len(libraries) > LIB_LIMIT:
        results["libraries"] = {"warning": "scanning first %d of %d" % (LIB_LIMIT, len(libraries))}
    # Stable across all three directories: keep directory/name order within each tier.
    libraries.sort(key=lambda path: not LIB_PRIORITY.search(path.rsplit("/", 1)[-1]))
    found.update(libraries[:LIB_LIMIT])
    for path in sorted(found):
        try:
            # Android toybox ls: mode links uid gid bytes ... . Reject symlinks before pull.
            fields = adb.shell("ls -ldn " + path).split()
            if not fields[0].startswith("-") or not 0 < int(fields[4]) <= LIMIT:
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
