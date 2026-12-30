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
from probe import Adb, SENSITIVE

PACKAGES = ("com.mediatek.tvinput", "mitv.service", "com.xiaomi.mitv.tvplayer")
FIXED = ("/system/framework/mitvmiddlewareimpl.jar",
         "/system_ext/priv-app/TvServices/TvServices.apk",
         "/system/framework/framework.jar", "/system/framework/services.jar",
         "/system/lib64/libsurfaceflinger.so")
PACKAGE_MATCH = re.compile(r"xiaomi|mitv|miui|monitor|game|osd|crosshair|assist|tvinput|tvplayer|tvservice", re.I)
FRAMEWORK = re.compile(r"framework|services|mitv|mediatek|mtk|twoworlds", re.I)
LIB_DIRS = ("/vendor/lib64/hw", "/vendor/lib64", "/system_ext/lib64", "/vendor/lib/hw", "/vendor/lib")
LIB_LIMIT = 45
LIB_MATCH = re.compile(r"composer|hwc|mtk.*tv|mediatek.*tv|mitv|libtv|tvinput|tvservice|srccap|dip|gop|utopia|gfx|g2d|drm|pq|display", re.I)
LIB_PRIORITY = re.compile(r"composer|hwc|display|mtk.*tv|mediatek.*tv|mitv|libtv|tvinput|tvservice|srccap|dip|gop|utopia|gfx|g2d|pq", re.I)
BIN_MATCH = re.compile(r"composer|tv|display|mtk|mediatek|xiaomi|mitv", re.I)
CONFIG_MATCH = re.compile(r"4k|uhd|display|hwc|tv|mitv|panel", re.I)
BASE = r"/(?:system|system_ext|product|vendor|odm)"


def apk_paths(raw):
    return [s[8:] for s in raw.splitlines() if re.fullmatch(
        r"package:" + BASE + r"/(?:priv-app|app)/(?:[A-Za-z0-9_+-][\w.+-]*/)*[\w+-][\w.+-]*\.apk", s, re.ASCII)]


def system_packages(raw):
    packages = re.findall(r"(?m)^package:([a-zA-Z]\w*(?:\.[a-zA-Z]\w*)+)$", raw, re.ASCII)
    return sorted({p for p in packages if p not in PACKAGES and PACKAGE_MATCH.search(p)})[:15]


def collect(adb):
    results = {}
    found = set(FIXED)
    listed = {}

    def listing(folder, suffix="", pattern=None):
        if folder not in listed:
            try:
                cmd = "ls " if folder.endswith("/framework") else "ls -1 "
                names = adb.shell(cmd + folder).splitlines()
                listed[folder] = sorted({n for n in names if re.fullmatch(
                    r"[a-zA-Z0-9_][a-zA-Z0-9_.@+-]*", n) and ".." not in n})
            except (RuntimeError, subprocess.TimeoutExpired):
                listed[folder] = []
                results[folder] = {"error": "not listed"}
        return [folder + "/" + n for n in listed[folder]
                if n.endswith(suffix) and (pattern is None or pattern.search(n))]

    try:
        extra = system_packages(adb.shell("pm list packages -s"))
    except (RuntimeError, subprocess.TimeoutExpired):
        extra = []
        results["packages"] = {"error": "not listed"}
    for i, pkg in enumerate(list(PACKAGES) + extra):
        key = pkg if pkg in PACKAGES else "system_apk_%02d" % (i - len(PACKAGES))
        try:
            paths = apk_paths(adb.shell("pm path " + pkg))
            if not paths:
                results[key] = {"error": "no system APK path"}
            found.update(paths)
        except (RuntimeError, subprocess.TimeoutExpired):
            results[key] = {"error": "cannot resolve package"}

    for folder in ("/system/framework", "/system_ext/framework", "/vendor/framework"):
        found.update(listing(folder, ".jar", re.compile(r"twoworlds|mediatek.*tv|mtk.*tv|tvinput|mitvmiddleware", re.I)))
    for folder in ("/system/framework/arm64", "/system/framework/oat/arm64"):
        found.update(listing(folder, ".vdex", FRAMEWORK))

    results["config_files"] = [p for folder in ("/vendor/etc", "/system/etc", "/odm/etc")
                               for p in listing(folder, pattern=CONFIG_MATCH) if not SENSITIVE.search(p)]
    libraries = listing("/vendor/bin/hw", pattern=BIN_MATCH)
    for folder in LIB_DIRS:
        libraries.extend(listing(folder, ".so", LIB_MATCH))
    # Reserve one slot for SurfaceFlinger. Rank across ABIs before truncating.
    libraries.sort(key=lambda path: not LIB_PRIORITY.search(path.rsplit("/", 1)[-1]))
    if len(libraries) + 1 > LIB_LIMIT:
        results["libraries"] = {"warning": "scanning first %d of %d" % (LIB_LIMIT, len(libraries) + 1)}
    found.update(libraries[:LIB_LIMIT - 1])

    def scan(path):
        try:
            # Android toybox ls: mode links uid gid bytes ... . Reject symlinks before pull.
            fields = adb.shell("ls -ldn " + path).split()
            if not fields[0].startswith("-") or not 0 < int(fields[4]) <= LIMIT:
                raise ValueError("size")
            with tempfile.TemporaryDirectory() as folder:
                local = Path(folder) / path.rsplit("/", 1)[-1]
                subprocess.run(adb.cmd + ["pull", path, str(local)], check=True,
                               capture_output=True, timeout=120)
                return index(local)
        except (RuntimeError, OSError, ValueError, IndexError, subprocess.SubprocessError,
                zipfile.BadZipFile, struct.error) as e:
            return {"error": type(e).__name__}

    sidecars = set()
    for path in sorted(found):
        item = results[path] = scan(path)
        if path.endswith((".apk", ".jar")) and item.get("dex") == {}:
            parent = path.rsplit("/", 1)[0]
            for arch in ("arm64", "arm"):
                # Framework oat directories are shared by unrelated JARs.
                pattern = FRAMEWORK if parent == "/system/framework" else None
                sidecars.update(listing(parent + "/oat/" + arch, ".vdex", pattern))
    for path in sorted(sidecars - found):
        results[path] = scan(path)

    # A dynamically discovered package can recur in paths, DEX descriptors and literals.
    if extra:
        aliases = {name: "system_apk_%02d" % i for i, pkg in enumerate(extra)
                   for name in (pkg, pkg.replace(".", "/"))}
        names = re.compile("|".join(map(re.escape, sorted(aliases, key=len, reverse=True))))
        return json.loads(names.sub(lambda m: aliases[m[0]], json.dumps(results)))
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
            if isinstance(value, list):
                print(name, len(value))
                continue
            print(name, value.get("error") or value.get("warning") or value["sha256"])
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
        p.error("timeout" if isinstance(e, subprocess.TimeoutExpired) else str(e))
