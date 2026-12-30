"""Interactive 32U field session. Use an authorized transport and an already installed probe."""
import argparse
from datetime import datetime, timezone
import math
from pathlib import Path
import re
import subprocess
import sys
import time

if __package__:
    from .probe import Adb
else:
    from probe import Adb

HERE = Path(__file__).resolve().parent
# Other processes can write the same tag. Only save the probe's structured messages.
STATUS = r" A=(?:true|false) B_requested=(?:true|false) B=(?:true|false) A_losses=\d+ callback_overlap_max_ms=\d+"
STAT = r"(?:unknown|\d+\.\d+/\d+\.\d+)"
MESSAGE = re.compile(
    r"\+\d+ms (?:duration_s=\d+|layout=(?:split|pip|full) subHint=(?:true|false) "
    r"overlayOnly=(?:true|false) renderer=(?:canvas|gles) format=rgba(?:8|10) rate=[\d.]+|"
    r"(?:mode|supported)=\d+ \d+x\d+@[\d.]+(?: root=\d+x\d+)?|requested_hz=[\d.]+|"
    r"[AB] (?:tune HW\d+ view=\d+x\d+|reported_size=\d+x\d+)|"
    r"(?:[AB] (?:available|unavailable=\d+|disconnected|failed)|timeout/complete|background)" + STATUS +
    r"|overlay=(?:small|full) (?:surface=\d+x\d+ format=-?\d+ logical=\d+x\d+ physical_estimate=\d+x\d+|"
    r"posts=\d+ submit_fps=(?:unknown|[\d.]+) callback_ms_median/p95=" + STAT +
    r" draw_post_ms_median/p95=" + STAT + r"))")


def log_lines(raw):
    for line in raw.decode("utf-8", "replace").splitlines():
        match = re.fullmatch(r"\s*(\d+\.\d+)\s+\d+\s+\d+\s+I\s+MonitorDual\s*:\s*(.*)", line)
        if not match:
            continue
        ts, msg = match.groups()
        if MESSAGE.fullmatch(msg):
            yield ts + " " + msg
        elif re.match(r"\+\d+ms (?:error=|invalid options|inventory only)", msg):
            yield ts + " probe unavailable"


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def session(args):
    adb = Adb(args.serial).cmd
    out = args.out
    dry = args.dry_run
    if not dry:
        out.mkdir(parents=True, exist_ok=True)
        if (out / "F0-display.json").exists():
            raise ValueError("choose a fresh output directory")

    def step(title):
        if dry:
            print(title)
        else:
            input(title + " [Enter] ")

    def run(cmd, save=None, timeout=30):
        if dry:
            plan = ["python", "-B", Path("tools/dual_input") / cmd[2].name, *cmd[3:]] if cmd[0] == sys.executable else cmd
            print(" ".join("SERIAL" if str(x) == args.serial else str(x) for x in plan),
                  "" if save is None else "[save %s]" % save.name)
            return b""
        result = subprocess.run(list(map(str, cmd)), capture_output=True, check=True,
                                timeout=timeout if cmd[0] == "adb" else None)
        if save is not None:
            with save.open("xb") as f:
                f.write(result.stdout)
        return result.stdout

    def script(name, *params, save=None):
        return run([sys.executable, "-B", HERE / name, *params], save)

    serial = ["--serial", args.serial]
    logcat = adb + ["logcat", "-d", "-v", "epoch", "-s", "MonitorDual:I"]
    reports = {}

    def snap(stage, options=None, overlay="off"):
        # Compare tagged log records on the device clock. Never clear the shared buffer.
        old = set(log_lines(run(logcat)))
        log = out / ("%s-%s.log" % (stamp(), stage))
        if options:
            component = "local.monitor.dual/.OverlayProbe" if stage.startswith("F0+overlay") else "local.monitor.dual/.Probe"
            run(adb + ["shell", "am", "start", "-W", "-n", component,
                       *options, "--ei", "seconds", str(args.seconds)])
            end = time.monotonic() + args.seconds + 3
            if not dry:
                time.sleep(3)
        report = out / (stage + "-display.json")
        script("probe.py", "snap", *serial, report)
        script("merak_delta.py", "snap", *serial, out / (stage + ".json"))
        reports[stage] = report
        if options and not dry:
            time.sleep(max(0, end - time.monotonic()))
        # The activity logs completion before Benchmark.stop() prints the final stats.
        marker = "submit_fps=" if overlay != "off" else " timeout/complete "
        poll = options and not dry
        deadline = time.monotonic() + 3
        lines = {}
        for attempt in range(11):
            remaining = deadline - time.monotonic()
            if poll and remaining <= 0:
                break
            try:
                raw = run(logcat, timeout=remaining if poll else 30)
            except subprocess.TimeoutExpired:
                if not poll:
                    raise
                break
            lines.update((s, None) for s in log_lines(raw) if s not in old)
            if not poll or any(marker in s for s in lines) or attempt == 10:
                break
            time.sleep(min(0.3, max(0, deadline - time.monotonic())))
        if dry:
            print("[filtered log %s]" % log.name)
        else:
            with log.open("x", encoding="utf-8") as f:
                for line in lines:
                    print(line, file=f)
            if options and not any(marker in s for s in lines):
                print(stage, "probe completion unconfirmed. Check A and repeat if needed.")

    def diff(before, after):
        script("merak_delta.py", "diff", out / (before + ".json"), out / (after + ".json"),
               save=out / ("%s-to-%s.json" % (before, after)))

    mode = "普通模式（游戏模式关）" if args.mode == "normal" else "游戏模式（准星关）"
    step(f"F0  手动确认{mode}，VRR 关，固定 4K 160 Hz，原厂 A 全屏，等菜单消失")
    snap("F0")
    if dry or (sys.platform == "win32" and input("在 Windows B 端采集 EDID 和时序？[y/N] ").lower() == "y"):
        print("[Windows B only]")
        script("host_timing.py", save=out / "host-timing.json")
    if not args.skip_index:
        step("index  保持 F0，索引系统文件")
        script("index_device.py", *serial, out / "firmware.json")
    if args.crosshair:
        step("F1  保持游戏模式开启、VRR 关闭，仅手动开启准星，等菜单消失")
        snap("F1")
        step("F1-off  仅手动关闭准星，等菜单消失")
        snap("F1-off")
        script("probe.py", "osd-diff", reports["F0"], reports["F1"], reports["F1-off"],
               save=out / "osd-diff.json")

    for stage, overlay, renderer in (("F0+overlay-canvas", "full", "canvas"),
                                     ("F0+overlay-gles", "full", "gles"),
                                     ("F2-off", "off", "canvas"), ("F2-full", "full", "canvas"),
                                     ("F2-small", "small", "canvas")):
        options = ["--es", "overlay", overlay, "--es", "renderer", renderer]
        if stage.startswith("F2"):
            options += ["--es", "a", args.a, "--es", "layout", "full"]
        if args.rate and overlay != "off":
            options += ["--ef", "rate", str(args.rate)]
        step(stage + "  确认原厂 A 已恢复，回车启动限时探针" + ("并接管 A" if stage.startswith("F2") else ""))
        snap(stage, options, overlay)
    step(f"restore  退出探针后，恢复原厂 A 全屏，确认仍为{mode}，VRR 关，固定 4K 160 Hz")
    snap("restore")
    script("probe.py", "compare", *reports.values(), save=out / "compare.txt")
    for stage in reports:
        if stage != "F0":
            diff("F0", stage)
    for stage in ("F2-full", "F2-small"):
        diff("F2-off", stage)
    if args.mode == "game":
        print("对照结束，请手动恢复日常普通模式，核对 VRR 关、4K 160 Hz、HDR 和分区控光。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial")
    parser.add_argument("--out", type=Path, default=Path("dual-local") / stamp())
    parser.add_argument("--a", help="confirmed DP hardware input, e.g. HW9")
    parser.add_argument("--seconds", type=int, default=45)
    parser.add_argument("--rate", type=float, default=0)
    parser.add_argument("--mode", choices=("normal", "game"), default="normal",
                        help="manually selected picture mode (default: normal). Does not change settings")
    parser.add_argument("--crosshair", action="store_true",
                        help="include manual off/on/off crosshair comparison in --mode game only")
    parser.add_argument("--skip-index", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.crosshair and args.mode != "game":
        parser.error("--crosshair requires --mode game")
    if args.dry_run:
        args.serial = args.serial or "SERIAL"
        args.a = args.a or "HW9"
    if not args.serial or not re.fullmatch(r"HW[0-9]+", args.a or ""):
        parser.error("provide --serial and --a HW<number>")
    if not 15 <= args.seconds <= 600 or not math.isfinite(args.rate) or args.rate < 0:
        parser.error("seconds must be 15..600 and rate must be nonnegative")
    try:
        session(args)
    except (ValueError, OSError, subprocess.SubprocessError, EOFError) as exc:
        # The command and stderr may contain the transport selector.
        parser.exit(1, "Session interrupted (%s). Check the transport, probe and output directory.\n"
                    % type(exc).__name__)


if __name__ == "__main__":
    main()
