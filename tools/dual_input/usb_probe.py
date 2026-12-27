"""Read USB inventory hints on one authorized Android monitor. No input events."""
import argparse
from datetime import datetime, timezone
import json
import re
import subprocess
import time

from probe import Adb

SOURCE = "settings get system current_source_for_tvplayer"
INPUTS = "grep -E '^(I: Bus=|H: Handlers=)' /proc/bus/input/devices"
CLASSES = "cat /sys/bus/usb/devices/*:*/bInterfaceClass"


def usb_inputs(raw):
    """Count handlers per Linux input node. A receiver may create several nodes."""
    nodes = []
    blocks = re.split(r"(?m)^I: ", raw)[1:]
    if not blocks:
        raise ValueError("no input inventory")
    for block in blocks:
        header = re.match(r"Bus=([\da-f]{4}) Vendor=([\da-f]{4}) Product=([\da-f]{4})\b",
                          block, re.I)
        handlers = re.search(r"(?m)^H: Handlers=(.*)$", block)
        if not header or not handlers:
            raise ValueError("incomplete input inventory")
        if header[1] != "0003":
            continue
        fields = handlers[1].split()
        nodes.append(dict(vid_pid=(header[2] + ":" + header[3]).lower(),
                          kbd="kbd" in fields,
                          mouse=any(re.fullmatch(r"mouse\d+", x) for x in fields)))
    return sorted(nodes, key=lambda n: (n["vid_pid"], n["kbd"], n["mouse"]))


def interfaces(raw):
    codes = raw.lower().split()
    if not codes or any(not re.fullmatch("[0-9a-f]{2}", x) for x in codes):
        raise ValueError("invalid USB interface list")
    return dict(hid=codes.count("03"), hub=codes.count("09"), total=len(codes))


def source_id(raw):
    if not re.fullmatch(r"[0-9]{1,5}", raw):
        raise ValueError("unavailable source")
    return int(raw)


def snapshot(adb):
    errors = {}

    def read(field, command, parse):
        try:
            return parse(adb.shell(command))
        except subprocess.TimeoutExpired:
            errors[field] = "timeout"
        except (ValueError, RuntimeError) as exc:
            errors[field] = str(exc)
        return None

    result = dict(utc=datetime.now(timezone.utc).isoformat())
    before = read("source_before", SOURCE, source_id)
    result["usb_inputs"] = read("usb_inputs", INPUTS, usb_inputs)
    result["interfaces"] = read("interfaces", CLASSES, interfaces)
    after = read("source_after", SOURCE, source_id)
    if before is not None and after is not None and before != after:
        errors["source"] = "source changed during sample"
    result["source_hint"] = before if before == after else None
    result["errors"] = errors
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True, help="authorized device from adb devices")
    parser.add_argument("--samples", type=int, default=1, help="1-120 snapshots, one second apart")
    args = parser.parse_args()
    if not 1 <= args.samples <= 120:
        parser.error("samples must be in 1..120")
    try:
        adb = Adb(args.serial)
        for i in range(args.samples):
            if i:
                time.sleep(1)
            report = snapshot(adb)
            print(json.dumps(report, sort_keys=True), flush=True)
            if all(report[k] is None for k in ("source_hint", "interfaces", "usb_inputs")):
                return 1
        return 0
    except OSError:
        parser.error("could not execute adb")
    except ValueError:
        parser.error("invalid adb selector")


if __name__ == "__main__":
    raise SystemExit(main())
