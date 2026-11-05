#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HDR 开关 -> 显示器色域 / 分区控光（Redmi G Pro 32U）

    HDR 关：色域 sRGB，分区控光 关
    HDR 开：色域 自动，分区控光 高

使用标准库 Tkinter 显示小面板。面板实时显示 Windows HDR、ADB 连接和 MTK 寄存器回读值；
勾选自动跟随后会在 HDR 切换时同步。双击 启动.vbs 打开面板，
或 `python hdrosd.py --once` 在命令行执行一次同步。
"""

import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

# ── 配置 ──────────────────────────────────────────────────────────
MONITOR_IP = "192.168.5.25"  # 显示器 IP；--discover 可单独扫描局域网
ADB = "adb"            # adb.exe 路径，或放进 PATH
SDR = (3, 0)           # (色域=sRGB, 控光=关)
HDR = (0, 3)           # (色域=自动, 控光=高)
MONITOR_MATCH = "XMI"  # 多屏时选 EDID 里带这个的屏
SETTLE = 0.5           # HDR 切换后短暂等待显示器完成握手（秒）
HDR_POLL_MS = 250      # Windows HDR 状态轮询间隔
STATUS_REFRESH_SEC = 4.0  # 寄存器状态刷新间隔，避免频繁访问 ADB

_ADB_GUARD = threading.RLock()
_ADB_PROCESSES = set()
_SHUTTING_DOWN = False

HERE = os.path.dirname(os.path.abspath(__file__))
JAR = os.path.join(HERE, "MtkDirectTool.jar")          # 5KB，直写 MTK 寄存器
REMOTE_JAR = "/data/data/mitv.service/cache/MtkDirectTool.jar"
LOG = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "hdrosd.log")
IFS = "\\${IFS}"
BROADCAST = "am broadcast -a com.xiaomi.mitv.action.PIC_MODE_CHANGED --ei picmode 7"

# 值表：色域 0自动 3sRGB 4AdobeRGB 5BT2020 6DCI-P3 7BT709；控光 0关 1低 2中 3高
KEYS_CS = ("tv_picture_advanced_video_color_space", "tv_picture_video_color_space")
KEYS_LD = ("picture_local_dimming", "tv_picture_video_local_dimming")


def log(msg):
    line = "%s %s" % (time.strftime("%H:%M:%S"), msg)
    print(line) if "--once" in sys.argv or "--discover" in sys.argv else None
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# ── Windows HDR 状态 ───────────────────────────────────────────────
U32, I32 = ctypes.c_uint32, ctypes.c_int32
class LUID(ctypes.Structure):
    _fields_ = [("low", U32), ("high", I32)]


class HEADER(ctypes.Structure):
    _fields_ = [("type", U32), ("size", U32), ("adapter", LUID), ("id", U32)]


class COLOR(ctypes.Structure):
    _fields_ = [("header", HEADER), ("value", U32), ("encoding", U32), ("bits", U32)]


class TARGET(ctypes.Structure):
    _fields_ = [("header", HEADER), ("flags", U32), ("tech", U32),
                ("mfg", ctypes.c_uint16), ("product", ctypes.c_uint16),
                ("instance", U32), ("name", ctypes.c_wchar * 64),
                ("path", ctypes.c_wchar * 128)]


# 把 DISPLAYCONFIG_PATH_INFO 摊平，只取用得到的字段（sizeof 仍是 72）
class PATH(ctypes.Structure):
    _fields_ = [("src_adapter", LUID), ("src_id", U32), ("src_mode", U32), ("src_flags", U32),
                ("adapter", LUID), ("id", U32), ("mode", U32), ("tech", U32),
                ("rotation", U32), ("scaling", U32), ("rate_num", U32), ("rate_den", U32),
                ("scan", U32), ("available", I32), ("tflags", U32), ("pflags", U32)]


class MODE(ctypes.Structure):   # 只占位，64 字节
    _fields_ = [("type", U32), ("id", U32), ("adapter", LUID), ("pad", ctypes.c_ubyte * 48)]


def _read_hdr_windows():
    """Windows API 实现；读不到或目标屏不确定返回 None。"""
    if sys.platform != "win32":
        return None
    u = ctypes.windll.user32
    np, nm = U32(), U32()
    if u.GetDisplayConfigBufferSizes(2, ctypes.byref(np), ctypes.byref(nm)):
        return None
    paths, modes = (PATH * np.value)(), (MODE * nm.value)()
    if u.QueryDisplayConfig(2, ctypes.byref(np), paths, ctypes.byref(nm), modes, None):
        return None
    found = []
    for p in paths[:np.value]:
        t = TARGET()
        t.header.type, t.header.size = 2, ctypes.sizeof(TARGET)
        t.header.adapter, t.header.id = p.adapter, p.id
        path = t.path.upper() if u.DisplayConfigGetDeviceInfo(ctypes.byref(t)) == 0 else ""
        c = COLOR()
        c.header.type, c.header.size = 9, ctypes.sizeof(COLOR)
        c.header.adapter, c.header.id = p.adapter, p.id
        # Advanced color flags: 0x1 = supported, 0x2 = currently enabled.
        # Use the enabled bit so this follows the Windows HDR toggle, not mere capability.
        hdr = bool(c.value & 0x2) if u.DisplayConfigGetDeviceInfo(ctypes.byref(c)) == 0 else None
        found.append((path, hdr))
    if len(found) == 1:
        return found[0][1]
    hits = [h for path, h in found if MONITOR_MATCH in path]
    return hits[0] if len(hits) == 1 else None


def read_hdr():
    """Return True/False only for a successful, unambiguous read; unknown stays None."""
    try:
        return _read_hdr_windows()
    except Exception:
        return None


class HDRTransitionGuard:
    """Debounce HDR/SDR changes; never treat an unknown reading as SDR."""
    def __init__(self, settle_seconds):
        self.settle_seconds = settle_seconds
        self.candidate = None
        self.candidate_since = 0.0
        self.confirmed = None
        self.retry_at = 0.0
        self.failures = 0

    def observe(self, state, now):
        if state is None:
            self.candidate = None
            self.candidate_since = now
            return False
        if state != self.candidate:
            self.candidate = state
            self.candidate_since = now
            self.failures = 0
            self.retry_at = 0.0
        return (state != self.confirmed
                and now - self.candidate_since >= self.settle_seconds
                and now >= self.retry_at)

    def mark_applied(self, state, now):
        self.confirmed = state
        self.candidate = state
        self.candidate_since = now
        self.failures = 0
        self.retry_at = 0.0

    def mark_failed(self, state, now):
        self.confirmed = None
        if state != self.candidate:
            self.candidate = state
            self.candidate_since = now
            self.failures = 0
        self.failures += 1
        self.retry_at = now + min(4.0, 0.5 * (2 ** min(self.failures - 1, 3)))

    def mark_changed_during_write(self, state, now):
        # The just-written profile may now be stale, even if HDR later returned
        # to the previously confirmed state. Force a fresh stable sync.
        self.confirmed = None
        self.candidate = state
        self.candidate_since = now
        self.failures = 0
        self.retry_at = 0.0

    def request_resync(self):
        self.confirmed = None
        self.retry_at = 0.0
        self.failures = 0


# ── ADB ────────────────────────────────────────────────────────────
def adb(*args, timeout=10):
    env = os.environ.copy()
    env["ANDROID_ADB_SERVER_PORT"] = "5038"   # 独立 server，退出时只清理本程序的 server
    kw = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
              env=env, text=True, errors="replace")
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000      # 不弹黑框
    try:
        with _ADB_GUARD:
            if _SHUTTING_DOWN:
                return "ERR 应用正在退出"
            process = subprocess.Popen([ADB] + list(args), **kw)
            _ADB_PROCESSES.add(process)
        try:
            output, _ = process.communicate(timeout=timeout)
            return (output or "").strip()
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
            return "ERR adb 命令超时：" + (output or "").strip()
        finally:
            with _ADB_GUARD:
                _ADB_PROCESSES.discard(process)
    except OSError as e:
        return "ERR " + str(e)


def stop_runtime():
    """Stop child adb clients and only this app's isolated ADB server (port 5038)."""
    global _SHUTTING_DOWN
    with _ADB_GUARD:
        _SHUTTING_DOWN = True
        processes = list(_ADB_PROCESSES)
    for process in processes:
        try:
            if process.poll() is None:
                process.terminate()
        except OSError:
            pass
    for process in processes:
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass
    env = os.environ.copy()
    env["ANDROID_ADB_SERVER_PORT"] = "5038"
    options = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
               "env": env, "timeout": 3}
    if sys.platform == "win32":
        options["creationflags"] = 0x08000000
    try:
        subprocess.run([ADB, "kill-server"], **options)
    except (OSError, subprocess.TimeoutExpired):
        pass


def serial():
    return "%s:5555" % MONITOR_IP


def shell(cmd, timeout=10):
    return adb("-s", serial(), "shell", cmd, timeout=timeout)


def discover():
    """扫同网段 5555 端口，返回第一个能连上的小米设备。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("223.5.5.5", 80))
        prefix = s.getsockname()[0].rsplit(".", 1)[0] + "."
    finally:
        s.close()
    ips = [prefix + str(i) for i in range(1, 255)]

    def probe(ip):
        sock = socket.socket()
        sock.settimeout(0.3)
        try:
            return ip if sock.connect_ex((ip, 5555)) == 0 else None
        finally:
            sock.close()

    with ThreadPoolExecutor(max_workers=64) as pool:
        for ip in pool.map(probe, ips):
            if not ip:
                continue
            adb("connect", ip + ":5555")
            model = adb("-s", ip + ":5555", "shell", "getprop ro.product.model")
            if any(k in model.lower() for k in ("mitv", "xmi", "redmi", "xiaomi")):
                return ip
    return ""


def connect():
    global MONITOR_IP
    if not MONITOR_IP:
        MONITOR_IP = discover()
        if MONITOR_IP:
            log("发现显示器 %s" % MONITOR_IP)
    if not MONITOR_IP:
        return False
    if adb("-s", serial(), "get-state") == "device":
        return True
    adb("disconnect", serial())
    adb("connect", serial())
    return adb("-s", serial(), "get-state") == "device"


def jni_command(*args):
    encoded = "".join(IFS + str(arg) for arg in ("MtkDirectTool",) + args)
    return ('service call TvService 3 s16 "sh -c eval' + IFS + "CLASSPATH=" + REMOTE_JAR
            + IFS + "/system/bin/app_process" + IFS + "/data/data/mitv.service/cache"
            + encoded + '"')


def jni(key, value):
    return jni_command("set", key, value, 3)


MTK_BATCH_RESULT = "/sdcard/Download/Mimonitor_Toolbox/.mtk_batch_result.txt"


def read_mtk_values(keys):
    """Read multiple real MTK register values in one helper invocation."""
    safe_keys = [key for key in keys if key and all(ch.isalnum() or ch == "_" for ch in key)]
    if not safe_keys:
        return {}
    command = (
        "rm -f " + MTK_BATCH_RESULT + "; "
        + jni_command("batchGet", *safe_keys) + " >/dev/null; "
        + "i=0; while [ $i -lt 20 ] && [ ! -f " + MTK_BATCH_RESULT
        + " ]; do sleep 0.05; i=$((i+1)); done; cat " + MTK_BATCH_RESULT + " 2>/dev/null"
    )
    output = shell(command, timeout=5)
    values = {key: None for key in safe_keys}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, raw = line.strip().split("=", 1)
        if key not in values or raw.startswith("ERROR"):
            continue
        try:
            values[key] = int(raw)
        except ValueError:
            pass
    return values


def read_mtk_value(key):
    """Compatibility wrapper for one register; prefer read_mtk_values for batches."""
    return read_mtk_values([key]).get(key)


def deploy_jar():
    if not os.path.isfile(JAR):
        return False
    if adb("-s", serial(), "push", JAR, "/sdcard/MtkDirectTool.jar", timeout=30).startswith("ERR "):
        return False
    cp = "".join(IFS + a for a in ("cp", "/sdcard/MtkDirectTool.jar", REMOTE_JAR))
    shell('service call TvService 3 s16 "sh -c eval' + cp + '"')
    return True


def apply(cs, ld, deployed):
    """写入目标设置，并以 MTK 寄存器回读结果确认是否真的生效。"""
    if not connect():
        log("显示器 ADB 连不上")
        return False, deployed
    if not os.path.isfile(JAR):
        log("缺少 MtkDirectTool.jar，不能确认或控制实际 OSD 寄存器")
        return False, False
    if not deployed:
        deployed = deploy_jar()
    if not deployed:
        log("MtkDirectTool.jar 部署失败")
        return False, False

    cmds = [jni("g_video__vid_gamut_mapping_mode", cs),
            jni("g_video__vid_local_dimming", ld)]
    cmds += ["settings put global %s %d" % (k, cs) for k in KEYS_CS]
    cmds += ["settings put global %s %d" % (k, ld) for k in KEYS_LD]
    cmds.append(BROADCAST)
    result = shell("; ".join(cmds), timeout=15)
    if result.startswith("ERR "):
        log("写入失败：%s" % result[:120])
        return False, False

    time.sleep(0.15)
    settings_output = shell(
        "settings get global %s; settings get global %s" % (KEYS_CS[0], KEYS_LD[0]),
        timeout=5,
    )
    settings_values = [line.strip() for line in settings_output.splitlines() if line.strip()]
    settings_ok = settings_values[-2:] == [str(cs), str(ld)]
    actual = read_mtk_values(("g_video__vid_gamut_mapping_mode", "g_video__vid_local_dimming"))
    actual_cs = actual.get("g_video__vid_gamut_mapping_mode")
    actual_ld = actual.get("g_video__vid_local_dimming")
    registers_ok = actual_cs == cs and actual_ld == ld
    if not settings_ok:
        log("Android settings 回读不一致")
    if actual_cs is None or actual_ld is None:
        log("未能从 MTK 寄存器回读实际值；不报告同步成功")
    elif not registers_ok:
        log("寄存器未到目标值：色域=%s（目标 %d），控光=%s（目标 %d）" %
            (actual_cs, cs, actual_ld, ld))
    else:
        log("MTK 寄存器确认：色域=%d，控光=%d" % (actual_cs, actual_ld))
    ok = settings_ok and registers_ok
    log("HDR %s -> 色域 %d / 控光 %d：%s" %
        ("开" if (cs, ld) == HDR else "关", cs, ld, "成功" if ok else "未生效/未确认"))
    return ok, deployed


# ── 可见状态面板 ───────────────────────────────────────────────────
def panel_run():
    if sys.platform != "win32":
        print("状态面板需要 Windows")
        return 1
    import tkinter as tk
    from tkinter import ttk

    colors = {0: "自动", 3: "sRGB", 4: "AdobeRGB", 5: "BT.2020", 6: "DCI-P3", 7: "BT.709"}
    dimming = {0: "关", 1: "低", 2: "中", 3: "高"}
    root = tk.Tk()
    root.title("HDR OSD 状态面板")
    root.geometry("540x440")
    root.resizable(False, False)

    win_var = tk.StringVar(value="读取中…")
    adb_var = tk.StringVar(value="读取中…")
    color_var = tk.StringVar(value="尚未读取")
    dimming_var = tk.StringVar(value="尚未读取")
    target_var = tk.StringVar(value="等待 HDR 状态")
    verify_var = tk.StringVar(value="等待寄存器回读")
    action_var = tk.StringVar(value="启动中")
    auto_var = tk.BooleanVar(value=True)
    busy = {"value": False}
    closing = {"value": False}
    runtime = {"deployed": False, "last_status": 0.0}
    tracker = HDRTransitionGuard(SETTLE)

    outer = ttk.Frame(root, padding=16)
    outer.pack(fill="both", expand=True)
    ttk.Label(outer, text="HDR OSD 联动", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(outer, text="Windows HDR 状态与显示器 MTK 寄存器实读值", foreground="#555").pack(anchor="w", pady=(0, 10))

    details = ttk.LabelFrame(outer, text="当前状态", padding=(12, 8))
    details.pack(fill="x")
    for label, variable in (("Windows HDR", win_var), ("显示器 ADB", adb_var),
                            ("色域寄存器", color_var), ("分区控光寄存器", dimming_var),
                            ("目标配置", target_var), ("核验", verify_var)):
        row = ttk.Frame(details)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=label, width=16).pack(side="left")
        ttk.Label(row, textvariable=variable, font=("Segoe UI", 10, "bold")).pack(side="left", fill="x", expand=True)

    def toggle_auto():
        if auto_var.get():
            tracker.request_resync()

    auto_check = ttk.Checkbutton(outer, text="Windows HDR 切换时自动同步", variable=auto_var,
                                 command=toggle_auto)
    auto_check.pack(anchor="w", pady=(9, 4))
    exit_btn = ttk.Button(outer, text="退出并清理")
    exit_btn.pack(anchor="w")
    ttk.Label(outer, textvariable=action_var, foreground="#555", wraplength=430).pack(anchor="w", pady=(8, 0))
    ttk.Label(outer, text="HDR 色域“自动”(0)由固件按输入信号决定；状态不明时不会写入。寄存器不匹配会自动重试。",
              foreground="#666", wraplength=490).pack(anchor="w", pady=(4, 0))

    def show_snapshot(snapshot):
        hdr = snapshot.get("hdr")
        win_var.set("开启" if hdr is True else "关闭" if hdr is False else "无法读取")
        adb_var.set(snapshot.get("adb", "未知"))
        actual_cs = snapshot.get("color")
        actual_ld = snapshot.get("dimming")
        color_var.set("无法读取" if actual_cs is None else "%s (%d)" % (colors.get(actual_cs, "未知"), actual_cs))
        dimming_var.set("无法读取" if actual_ld is None else "%s (%d)" % (dimming.get(actual_ld, "未知"), actual_ld))
        if hdr is None:
            target_var.set("Windows HDR 状态不可用")
            verify_var.set("无法核验目标")
        else:
            desired_cs, desired_ld = HDR if hdr else SDR
            target_var.set("%s / 分区控光 %s" % (colors[desired_cs], dimming[desired_ld]))
            if actual_cs is None or actual_ld is None:
                verify_var.set("读不到 MTK 寄存器，未确认生效")
            elif (actual_cs, actual_ld) == (desired_cs, desired_ld):
                verify_var.set("寄存器与目标一致")
            else:
                verify_var.set("不一致：当前 (%s, %s)，目标 (%s, %s)" %
                               (actual_cs, actual_ld, desired_cs, desired_ld))
        action_var.set(snapshot.get("message", "已刷新"))

    def collect_snapshot(hdr):
        if not connect():
            return {"hdr": hdr, "adb": "未连接（检查 IP / ADB 授权）", "color": None,
                    "dimming": None, "message": "无法连接显示器"}
        deployed = runtime["deployed"]
        if not deployed:
            deployed = deploy_jar()
            runtime["deployed"] = deployed
        if not deployed:
            return {"hdr": hdr, "adb": "已连接", "color": None, "dimming": None,
                    "message": "ADB 已连接，但 MtkDirectTool.jar 部署失败"}
        model = shell("getprop ro.product.model") or "设备已连接"
        actual = read_mtk_values(("g_video__vid_gamut_mapping_mode", "g_video__vid_local_dimming"))
        color_value = actual.get("g_video__vid_gamut_mapping_mode")
        dimming_value = actual.get("g_video__vid_local_dimming")
        return {"hdr": hdr, "adb": "已连接：" + model,
                "color": color_value, "dimming": dimming_value,
                "message": "状态已从显示器寄存器读取"}

    def set_busy(value, message=None):
        busy["value"] = value
        auto_check.configure(state="disabled" if value else "normal")
        if message:
            action_var.set(message)

    def run_job(job, on_done):
        if busy["value"] or closing["value"]:
            return
        set_busy(True, "正在读取/同步…")
        def worker():
            try:
                result = job()
            except Exception as exc:
                failed_at = time.monotonic()
                failed_state = read_hdr()
                if failed_state is not None:
                    tracker.mark_failed(failed_state, failed_at)
                runtime["last_status"] = failed_at
                result = {"hdr": failed_state, "adb": "状态异常", "color": None,
                          "dimming": None, "message": "%s: %s" % (type(exc).__name__, exc)}
            if closing["value"]:
                return
            try:
                root.after(0, lambda: (set_busy(False), on_done(result)))
            except tk.TclError:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def profile_matches(snapshot, hdr):
        if hdr is None:
            return False
        expected_cs, expected_ld = HDR if hdr else SDR
        return (snapshot.get("color"), snapshot.get("dimming")) == (expected_cs, expected_ld)

    def poll():
        if closing["value"]:
            return
        if not busy["value"]:
            try:
                hdr = read_hdr()
            except Exception:
                hdr = None
            now = time.monotonic()
            sync_due = auto_var.get() and tracker.observe(hdr, now)
            status_due = now - runtime["last_status"] >= STATUS_REFRESH_SEC
            if sync_due or status_due:
                auto_enabled = auto_var.get()
                requested_hdr = hdr

                def job():
                    note = "状态已读取"
                    if sync_due:
                        # Recheck just before writing: cancel a stale transition if
                        # Windows HDR changed during the debounce window.
                        current = read_hdr()
                        if current != requested_hdr:
                            tracker.observe(current, time.monotonic())
                            snapshot = collect_snapshot(current)
                            note = "状态在同步前又变化，已取消过期写入"
                        else:
                            cs, ld = HDR if requested_hdr else SDR
                            ok, deployed = apply(cs, ld, runtime["deployed"])
                            runtime["deployed"] = deployed
                            current = read_hdr()
                            snapshot = collect_snapshot(current)
                            completed_at = time.monotonic()
                            if current != requested_hdr:
                                tracker.mark_changed_during_write(current, completed_at)
                                note = "同步期间 HDR 又变化；等待新状态稳定后重试"
                            elif ok and profile_matches(snapshot, requested_hdr):
                                tracker.mark_applied(requested_hdr, completed_at)
                                note = "HDR 状态已同步并通过寄存器核验"
                            else:
                                tracker.mark_failed(requested_hdr, completed_at)
                                note = "寄存器未达到目标；将退避重试"
                    else:
                        current = read_hdr()
                        snapshot = collect_snapshot(current)
                        if auto_enabled and current is not None and not profile_matches(snapshot, current):
                            tracker.mark_failed(current, time.monotonic())
                            note = "实际寄存器与目标不一致；将自动重试"
                    runtime["last_status"] = time.monotonic()
                    snapshot["message"] = note if note != "状态已读取" else snapshot.get("message", note)
                    return snapshot

                run_job(job, show_snapshot)
        root.after(HDR_POLL_MS, poll)

    def close_panel():
        if closing["value"]:
            return
        closing["value"] = True
        set_busy(True, "正在关闭并清理本程序的 ADB 后台进程…")
        def cleanup():
            stop_runtime()
            try:
                root.after(0, root.destroy)
            except tk.TclError:
                pass
        threading.Thread(target=cleanup, daemon=True).start()

    exit_btn.configure(command=close_panel)
    root.protocol("WM_DELETE_WINDOW", close_panel)
    root.after(150, poll)
    root.mainloop()
    return 0


def main():
    if "--discover" in sys.argv:
        try:
            ip = discover()
        finally:
            stop_runtime()
        print(ip or "没找到，检查显示器 ADB 调试是否开启、是否同网段")
        return 0
    if "--once" in sys.argv:
        hdr = read_hdr()
        if hdr is None:
            print("读不到 HDR 状态（需要 Windows 10 1709+），可用 `python hdrosd.py sdr / hdr` 强制")
            stop_runtime()
            return 1
        cs, ld = HDR if hdr else SDR
        try:
            ok, _ = apply(cs, ld, False)
        finally:
            stop_runtime()
        return 0 if ok else 1
    if len(sys.argv) > 1 and sys.argv[1] in ("sdr", "hdr"):
        cs, ld = HDR if sys.argv[1] == "hdr" else SDR
        try:
            ok, _ = apply(cs, ld, False)
        finally:
            stop_runtime()
        return 0 if ok else 1
    if sys.platform != "win32":
        print("常驻需要 Windows；诊断用 --discover / --once")
        return 1
    log("启动，显示器=%s" % (MONITOR_IP or "自动发现"))
    return panel_run()


if __name__ == "__main__":
    sys.exit(main())
