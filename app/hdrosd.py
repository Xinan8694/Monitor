#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Follow Windows HDR in the notification area; verify changes via MTK registers."""

import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

# Keep extracted application folders free of Python bytecode caches.
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ── 配置 ──────────────────────────────────────────────────────────
MONITOR_IP = "192.168.5.25"  # 显示器 IP；--discover 可单独扫描局域网
ADB = next((path for path in (os.path.join(ROOT, "adb.exe"), os.path.join(HERE, "adb.exe"))
            if os.path.isfile(path)), "adb")
SDR = 0                # SDR 分区控光=关；色域不写入，交给显示器 OSD 与系统颜色管理
HDR = 3                # HDR 分区控光=高
MONITOR_MATCH = "XMI"  # 多屏时选 EDID 里带这个的屏
SETTLE = 0.5           # HDR 切换后短暂等待显示器完成握手（秒）
HDR_POLL_MS = 250      # Windows HDR 状态轮询间隔
STATUS_REFRESH_SEC = 4.0  # 寄存器状态刷新间隔，避免频繁访问 ADB

_ADB_GUARD = threading.RLock()
_ADB_PROCESSES = set()
_SHUTTING_DOWN = False
_LOG_LOCK = threading.Lock()
LOG_MAX_BYTES = 1024 * 1024

JAR = os.path.join(HERE, "MtkDirectTool.jar")          # 5KB，直写 MTK 寄存器
REMOTE_JAR = "/data/data/mitv.service/cache/MtkDirectTool.jar"
LOG = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "hdrosd.log")
IFS = "\\${IFS}"
BROADCAST = "am broadcast -a com.xiaomi.mitv.action.PIC_MODE_CHANGED --ei picmode 7"

# 值表：控光 0关 1低 2中 3高；色域寄存器不再由本程序写入
KEYS_LD = ("picture_local_dimming", "tv_picture_video_local_dimming")


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line) if "--once" in sys.argv or "--discover" in sys.argv else None
    with _LOG_LOCK:
        try:
            if os.path.isfile(LOG) and os.path.getsize(LOG) >= LOG_MAX_BYTES:
                try:
                    os.replace(LOG, LOG + ".1")
                except OSError:
                    pass  # Logging should never prevent monitoring.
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


class COLOR2(ctypes.Structure):  # GET_ADVANCED_COLOR_INFO_2，36 字节
    _fields_ = [("header", HEADER), ("value", U32), ("encoding", U32),
                ("bits", U32), ("mode", U32)]


# Advanced Color 有三种状态：SDR=0 / WCG=1（SDR 屏开了 ACM）/ HDR=2。
_AC_INFO2_TYPE = 15     # DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO_2（Win11 24H2+）
_AC_MODE_HDR = 2
_AC_ENABLED = 0x2       # type 9 标志位：advancedColorEnabled
_AC_WCG = 0x4           # type 9 标志位：wideColorEnforced（ACM/WCG 时置位）


def decode_hdr(mode, flags):
    """把 Advanced Color 读数映射为 HDR 开关状态；读不到返回 None。

    ACM 开启时 type 9 的 enabled 位同样置位（flags=0x7），单看它会把它当成 HDR；
    因此新 API 的 activeColorMode 优先，老系统用 enabled 且未强制广色域来判定 HDR。
    """
    if mode is not None:
        return mode == _AC_MODE_HDR
    if flags is None:
        return None
    return bool(flags & _AC_ENABLED) and not bool(flags & _AC_WCG)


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
        c2 = COLOR2()
        c2.header.type, c2.header.size = _AC_INFO2_TYPE, ctypes.sizeof(COLOR2)
        c2.header.adapter, c2.header.id = p.adapter, p.id
        mode = c2.mode if u.DisplayConfigGetDeviceInfo(ctypes.byref(c2)) == 0 else None
        c = COLOR()
        c.header.type, c.header.size = 9, ctypes.sizeof(COLOR)
        c.header.adapter, c.header.id = p.adapter, p.id
        flags = c.value if u.DisplayConfigGetDeviceInfo(ctypes.byref(c)) == 0 else None
        found.append((path, decode_hdr(mode, flags)))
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
            output = (output or "").strip()
            if process.returncode:
                return "ERR adb 退出码 %s：%s" % (process.returncode, output)
            return output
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
    if adb("-s", serial(), "get-state", timeout=2) == "device":
        return True
    adb("disconnect", serial(), timeout=2)
    adb("connect", serial(), timeout=3)
    return adb("-s", serial(), "get-state", timeout=2) == "device"


def jni_command(*args):
    encoded = "".join(IFS + str(arg) for arg in ("MtkDirectTool",) + args)
    return ('service call TvService 3 s16 "sh -c eval' + IFS + "CLASSPATH=" + REMOTE_JAR
            + IFS + "/system/bin/app_process" + IFS + "/data/data/mitv.service/cache"
            + encoded + '"')


def jni(key, value):
    return jni_command("set", key, value, 3)


MTK_BATCH_RESULT = "/sdcard/Download/Mimonitor_Toolbox/.mtk_batch_result.txt"


def _batch_read_shell_command(keys):
    safe_keys = [key for key in keys if key and all(ch.isalnum() or ch == "_" for ch in key)]
    if not safe_keys:
        return "", []
    command = (
        "rm -f " + MTK_BATCH_RESULT + "; "
        + jni_command("batchGet", *safe_keys) + " >/dev/null; "
        + "i=0; while [ $i -lt 50 ] && [ ! -f " + MTK_BATCH_RESULT
        + " ]; do sleep 0.02; i=$((i+1)); done; cat " + MTK_BATCH_RESULT + " 2>/dev/null"
    )
    return command, safe_keys


def _parse_mtk_values(output, keys):
    values = {key: None for key in keys}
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


def read_mtk_values(keys):
    """Read multiple real MTK register values in one helper invocation."""
    command, safe_keys = _batch_read_shell_command(keys)
    if not safe_keys:
        return {}
    return _parse_mtk_values(shell(command, timeout=5), safe_keys)


def read_mtk_value(key):
    """Compatibility wrapper for one register; prefer read_mtk_values for batches."""
    return read_mtk_values([key]).get(key)


def deploy_jar():
    if not os.path.isfile(JAR):
        return False
    if adb("-s", serial(), "push", JAR, "/sdcard/MtkDirectTool.jar", timeout=30).startswith("ERR "):
        return False
    cp = "".join(IFS + a for a in ("cp", "/sdcard/MtkDirectTool.jar", REMOTE_JAR))
    result = shell('service call TvService 3 s16 "sh -c eval' + cp + '"')
    return not result.startswith("ERR ")


def apply(ld, deployed, expected_hdr=None):
    """写入目标分区控光，并以 MTK 寄存器回读结果确认是否真的生效。"""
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
    if expected_hdr is not None and read_hdr() is not expected_hdr:
        log("写入前 HDR 状态已变化，取消过期配置")
        return False, deployed

    cmds = [jni("g_video__vid_local_dimming", ld)]
    cmds += ["settings put global %s %d" % (k, ld) for k in KEYS_LD]
    cmds.append(BROADCAST)
    result = shell("; ".join(cmds), timeout=15)
    if result.startswith("ERR "):
        log("写入失败：%s" % result[:120])
        return False, False

    time.sleep(0.15)
    settings_output = shell(
        "settings get global %s" % KEYS_LD[0],
        timeout=5,
    )
    settings_values = [line.strip() for line in settings_output.splitlines() if line.strip()]
    settings_ok = settings_values[-1:] == [str(ld)]
    actual = read_mtk_values(("g_video__vid_local_dimming",))
    actual_ld = actual.get("g_video__vid_local_dimming")
    registers_ok = actual_ld == ld
    if not settings_ok:
        log("Android settings 回读不一致")
    if actual_ld is None:
        log("未能从 MTK 寄存器回读实际值；不报告同步成功")
    elif not registers_ok:
        log("寄存器未到目标值：控光=%s（目标 %d）" % (actual_ld, ld))
    else:
        log("MTK 寄存器确认：控光=%d" % actual_ld)
    ok = settings_ok and registers_ok
    log("HDR %s -> 控光 %d：%s" %
        ("开" if ld == HDR else "关", ld, "成功" if ok else "未生效/未确认"))
    return ok, deployed


# ── 托盘常驻、开机自启与轻量重连 ─────────────────────────────────────
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "HDR OSD"


def _winreg():
    import winreg
    return winreg


def _startup_command():
    executable = sys.executable
    if os.path.basename(executable).lower() == "python.exe":
        pythonw = os.path.join(os.path.dirname(executable), "pythonw.exe")
        if os.path.isfile(pythonw):
            executable = pythonw
    return '"%s" -B "%s"' % (executable, os.path.abspath(__file__))


def ensure_autostart():
    """Keep a current-user Run entry pointing at this script; startup is fixed on."""
    try:
        winreg = _winreg()
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, _startup_command())
        return True
    except OSError as exc:
        log("开机自启注册表更新失败：%s" % exc)
        return False


_INSTANCE_MUTEX = None
_JOB_HANDLE = None


def acquire_single_instance():
    global _INSTANCE_MUTEX
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.SetLastError.argtypes = [ctypes.c_uint32]
    kernel32.SetLastError.restype = None
    kernel32.SetLastError(0)
    handle = kernel32.CreateMutexW(None, False, "Local\\Monitor.HDROSD.Singleton")
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False
    _INSTANCE_MUTEX = handle
    return True


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", ctypes.c_uint32),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", ctypes.c_uint32), ("Affinity", ctypes.c_size_t),
                ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32)]


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint64) for name in
                ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                 "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", _IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


def enable_kill_on_close_job():
    """Best-effort containment: closing the app also terminates its ADB descendants."""
    global _JOB_HANDLE
    if sys.platform != "win32":
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    kernel32.CreateJobObjectW.restype = ctypes.c_void_p
    kernel32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int,
                                                  ctypes.c_void_p, ctypes.c_uint32]
    kernel32.SetInformationJobObject.restype = ctypes.c_int
    kernel32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    kernel32.AssignProcessToJobObject.restype = ctypes.c_int
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_int
    handle = kernel32.CreateJobObjectW(None, None)
    if not handle:
        log("创建 ADB 子进程清理 Job Object 失败")
        return False
    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = (kernel32.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info))
          and kernel32.AssignProcessToJobObject(handle, kernel32.GetCurrentProcess()))
    if not ok:
        log("启用 ADB 子进程强制清理失败：%s" % ctypes.WinError(ctypes.get_last_error()))
        kernel32.CloseHandle(handle)
        return False
    _JOB_HANDLE = handle  # Keep open until process exit; Windows then terminates job members.
    return True


_REGISTER_LD = "g_video__vid_local_dimming"
_REGISTER_BACKLIGHT = "g_disp__disp_back_light"
BACKLIGHT_MIN = 1
BACKLIGHT_MAX = 100
_DIMMING_LABELS = {0: "关", 1: "低", 2: "中", 3: "高"}


def profile_matches(snapshot, hdr):
    if hdr is None:
        return False
    expected = HDR if hdr else SDR
    return snapshot.get("dimming") == expected


def collect_monitor_snapshot(deployed):
    """Read actual MTK values; reset deployment after disconnect or helper loss."""
    unavailable = {"connected": False, "dimming": None, "brightness": None}
    if not connect():
        return unavailable, False
    if not deployed:
        deployed = deploy_jar()
    if not deployed:
        return unavailable, False
    actual = read_mtk_values((_REGISTER_LD, _REGISTER_BACKLIGHT))
    if all(actual.get(key) is None for key in (_REGISTER_LD, _REGISTER_BACKLIGHT)):
        # The device can reboot between polls and lose the remote jar while ADB
        # already appears connected again. Retry deployment with connection backoff.
        log("显示器寄存器全部不可读；下次重连将重新部署工具")
        return unavailable, False
    return {"connected": True,
            "dimming": actual.get(_REGISTER_LD),
            "brightness": actual.get(_REGISTER_BACKLIGHT)}, deployed


def set_backlight(value, deployed):
    """Set only the physical backlight register and verify its read-back value."""
    if isinstance(value, bool) or not isinstance(value, int) or not BACKLIGHT_MIN <= value <= BACKLIGHT_MAX:
        log("拒绝超出范围的背光值：%r" % (value,))
        return False, deployed, None
    if not connect():
        log("设置背光失败：显示器 ADB 未连接")
        return False, deployed, None
    if not os.path.isfile(JAR):
        log("设置背光失败：缺少 MtkDirectTool.jar")
        return False, False, None
    if not deployed:
        deployed = deploy_jar()
    if not deployed:
        log("设置背光失败：MtkDirectTool.jar 部署失败")
        return False, False, None

    result = shell(jni(_REGISTER_BACKLIGHT, value), timeout=10)
    if result.startswith("ERR "):
        log("设置背光命令失败：%s" % result[:120])
        return False, deployed, None
    time.sleep(0.15)
    actual = read_mtk_value(_REGISTER_BACKLIGHT)
    if actual != value:
        log("背光寄存器回读不匹配：实际=%s，目标=%d" % (actual, value))
        return False, deployed, actual
    log("背光寄存器确认：亮度=%d" % actual)
    return True, deployed, actual


class BrightnessPlan:
    """Compact, ordered composition of clamped key presses for any starting value."""
    def __init__(self):
        self.offset = 0
        self.low = BACKLIGHT_MIN
        self.high = BACKLIGHT_MAX
        self.count = 0

    def __bool__(self):
        return self.count > 0

    def apply(self, value):
        return max(self.low, min(self.high, value + self.offset))

    def add(self, delta):
        self.offset += delta
        self.low = max(BACKLIGHT_MIN, min(BACKLIGHT_MAX, self.low + delta))
        self.high = max(BACKLIGHT_MIN, min(BACKLIGHT_MAX, self.high + delta))
        # Once constant, offsets outside this range do not affect the result.
        self.offset = max(BACKLIGHT_MIN - BACKLIGHT_MAX,
                          min(BACKLIGHT_MAX - BACKLIGHT_MIN, self.offset))
        self.count += 1

    def extend(self, other):
        if not other:
            return
        self.low, self.high = other.apply(self.low), other.apply(self.high)
        self.offset = max(BACKLIGHT_MIN - BACKLIGHT_MAX,
                          min(BACKLIGHT_MAX - BACKLIGHT_MIN, self.offset + other.offset))
        self.count += other.count

    def __repr__(self):
        return "BrightnessPlan(count=%d, offset=%d, range=%d..%d)" % (
            self.count, self.offset, self.low, self.high)


def step_backlight(delta, deployed, known_connected=False, current=None):
    """Use a confirmed snapshot when available; always verify the resulting write."""
    if not ((isinstance(delta, BrightnessPlan) and delta) or
            (not isinstance(delta, bool) and isinstance(delta, int) and delta and not delta % 5)):
        log("拒绝无效的背光步进：%r" % (delta,))
        return False, deployed, None
    if not known_connected and not connect():
        log("快捷键调节背光失败：显示器 ADB 未连接")
        return False, deployed, None
    if not os.path.isfile(JAR):
        log("快捷键调节背光失败：缺少 MtkDirectTool.jar")
        return False, False, None
    if not deployed:
        deployed = deploy_jar()
    if not deployed:
        log("快捷键调节背光失败：MtkDirectTool.jar 部署失败")
        return False, False, None

    if (not known_connected or isinstance(current, bool) or not isinstance(current, int)
            or not BACKLIGHT_MIN <= current <= BACKLIGHT_MAX):
        current = read_mtk_value(_REGISTER_BACKLIGHT)
    if current is None and known_connected:
        if connect():
            current = read_mtk_value(_REGISTER_BACKLIGHT)
    if (isinstance(current, bool) or not isinstance(current, int)
            or not BACKLIGHT_MIN <= current <= BACKLIGHT_MAX):
        log("快捷键调节背光失败：读不到有效的当前背光值")
        return False, deployed, None
    target = (delta.apply(current) if isinstance(delta, BrightnessPlan) else
              max(BACKLIGHT_MIN, min(BACKLIGHT_MAX, current + delta)))
    if target == current:
        return True, deployed, current

    readback_command, readback_keys = _batch_read_shell_command((_REGISTER_BACKLIGHT,))
    write_started = time.monotonic()
    result = shell(
        jni(_REGISTER_BACKLIGHT, target) + "; " + readback_command,
        timeout=10,
    )
    log("快捷键背光写入及回读耗时：%.0fms" % ((time.monotonic() - write_started) * 1000))
    if result.startswith("ERR "):
        log("设置背光命令失败：%s" % result[:120])
        return False, deployed, None
    actual = _parse_mtk_values(result, readback_keys).get(_REGISTER_BACKLIGHT)
    if actual != target:
        time.sleep(0.08)
        actual = read_mtk_value(_REGISTER_BACKLIGHT)
    if actual != target:
        log("快捷键背光回读不匹配：实际=%s，目标=%d" % (actual, target))
        return False, deployed, actual
    log("快捷键背光确认：亮度=%d" % actual)
    return True, deployed, actual


class MonitorAgent:
    def __init__(self, tray):
        self.tray = tray
        self.stop_event = threading.Event()
        self.thread = None
        self.tracker = HDRTransitionGuard(SETTLE)
        self.snapshot = {"connected": False, "dimming": None, "brightness": None}
        self.deployed = False
        self.next_refresh = 0.0
        self.next_connect = 0.0
        self.connection_failures = 0
        self._brightness_lock = threading.Lock()
        self._brightness_condition = threading.Condition(self._brightness_lock)
        self._device_io_lock = threading.RLock()
        self._pending_brightness_plan = BrightnessPlan()
        self._brightness_due = 0.0
        self._brightness_thread = None
        self._brightness_target = None
        self._brightness_queued_at = None
        self._brightness_hud_shown = False
        self._brightness_inflight = False

    def request_brightness_step(self, delta):
        """Queue a five-point hotkey step and wake the dedicated worker immediately."""
        if isinstance(delta, bool) or not isinstance(delta, int) or delta not in (-5, 5):
            return False
        with self._brightness_condition:
            if not self._pending_brightness_plan:
                self._brightness_queued_at = time.monotonic()
            self._pending_brightness_plan.add(delta)
            self._brightness_due = time.monotonic()
            current = self._brightness_target
            if current is None and self.snapshot.get("connected"):
                current = self.snapshot.get("brightness")
            if (not isinstance(current, bool) and isinstance(current, int)
                    and BACKLIGHT_MIN <= current <= BACKLIGHT_MAX):
                self._brightness_target = max(BACKLIGHT_MIN, min(BACKLIGHT_MAX, current + delta))
                self._show_brightness_hud(self._brightness_target, "target")
                self._brightness_hud_shown = True
            self._brightness_condition.notify()
        return True

    def _show_brightness_hud(self, value, state):
        try:
            show = getattr(self.tray, "show_brightness", None)
            if show:
                show(value, state)
        except Exception as exc:
            log("亮度提示显示失败：%s" % exc)

    def _apply_pending_brightness(self, now):
        with self._brightness_lock:
            delta = self._pending_brightness_plan
            if not delta or now < self._brightness_due:
                return
            self._pending_brightness_plan = BrightnessPlan()
            self._brightness_inflight = True
            queued_at = self._brightness_queued_at
            self._brightness_queued_at = None
        ok, actual = False, None
        started = time.monotonic()
        if queued_at is not None:
            log("快捷键等待工作线程：%.0fms" % ((started - queued_at) * 1000))
        try:
            with self._device_io_lock:
                lock_wait = time.monotonic() - started
                # Coalesce keys that arrived while background device I/O held the lock.
                with self._brightness_lock:
                    delta.extend(self._pending_brightness_plan)
                    self._pending_brightness_plan = BrightnessPlan()
                    self._brightness_queued_at = None
                if delta:
                    ok, self.deployed, actual = step_backlight(
                        delta, self.deployed, bool(self.snapshot.get("connected")),
                        self.snapshot.get("brightness")
                    )
                    self.snapshot["brightness"] = actual if actual is not None else None
                else:
                    actual = self.snapshot.get("brightness")
                    ok = (not isinstance(actual, bool) and isinstance(actual, int)
                          and BACKLIGHT_MIN <= actual <= BACKLIGHT_MAX)
                log("快捷键等待设备锁：%.0fms" % (lock_wait * 1000))
        except Exception as exc:
            log("快捷键调节背光失败：%s" % exc)
        log("快捷键背光处理耗时：%.0fms" % ((time.monotonic() - started) * 1000))
        if not ok:
            log("手动设置背光未确认：步进=%r，实际=%s" % (delta, actual))
        # Do not let an older completion replace a newer requested target.
        with self._brightness_lock:
            self._brightness_inflight = False
            if not self._pending_brightness_plan:
                self._brightness_target = None
                state = ("confirmed_silent" if self._brightness_hud_shown else "confirmed") if ok else "failed"
                self._brightness_hud_shown = False
                self._show_brightness_hud(actual if ok else None, state)
            elif not ok:
                # A later request will be recalculated from the next real read.
                self._brightness_target = None
            more_pending = bool(self._pending_brightness_plan)
        # Do not hold the next keypress behind an unrelated HDR read or tray update.
        if not more_pending:
            self._publish(read_hdr())

    def _brightness_worker(self):
        while not self.stop_event.is_set():
            try:
                with self._brightness_condition:
                    while not self.stop_event.is_set() and not self._pending_brightness_plan:
                        self._brightness_condition.wait()
                    while not self.stop_event.is_set() and self._pending_brightness_plan:
                        delay = self._brightness_due - time.monotonic()
                        if delay <= 0:
                            break
                        self._brightness_condition.wait(delay)
                if self.stop_event.is_set():
                    break
                self._apply_pending_brightness(time.monotonic())
            except Exception as exc:
                log("亮度线程异常，继续运行：%s: %s" % (type(exc).__name__, exc))
                with self._brightness_condition:
                    self._brightness_inflight = False
                    self._brightness_target = None
                    self._brightness_hud_shown = False
                    self.snapshot["brightness"] = None
                    self._show_brightness_hud(None, "failed")
                self.stop_event.wait(1.0)

    def start(self):
        self._brightness_thread = threading.Thread(
            target=self._brightness_worker, name="Backlight hotkeys", daemon=True
        )
        self._brightness_thread.start()
        self.thread = threading.Thread(target=self._run, name="HDR monitor", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        with self._brightness_condition:
            self._brightness_condition.notify_all()

    def _publish(self, hdr):
        snap = self.snapshot
        mode = "hdr" if hdr is True else "sdr" if hdr is False else None
        mode_text = "HDR" if hdr is True else "SDR" if hdr is False else "?"
        dimming = _DIMMING_LABELS.get(snap.get("dimming"), "?")
        brightness = snap.get("brightness")
        brightness_text = "?" if brightness is None else str(brightness)
        status = "%s  分区控光:%s  亮度:%s" % (mode_text, dimming, brightness_text)
        kind = "warn" if hdr is None or not snap.get("connected") else "ok"
        self.tray.update(status, kind, mode)


    def _try_background_device_io(self):
        # Make the pending check and non-blocking acquisition atomic relative to
        # hotkey enqueueing; once I/O starts it cannot safely be preempted.
        with self._brightness_lock:
            if self._brightness_inflight or self._pending_brightness_plan:
                return False
            return self._device_io_lock.acquire(blocking=False)

    def _refresh(self, now):
        if not self._try_background_device_io():
            return
        try:
            self.snapshot, self.deployed = collect_monitor_snapshot(self.deployed)
        except Exception as exc:
            log("读取显示器状态失败：%s: %s" % (type(exc).__name__, exc))
            self.snapshot = {"connected": False,
                             "dimming": None, "brightness": None}
            self.deployed = False
        finally:
            self._device_io_lock.release()
        completed = time.monotonic()
        if self.snapshot.get("connected"):
            self.connection_failures = 0
            self.next_connect = completed
            self.next_refresh = completed + STATUS_REFRESH_SEC
        else:
            self.connection_failures += 1
            delay = min(60.0, 5.0 * (2 ** min(self.connection_failures - 1, 4)))
            self.next_connect = completed + delay
            self.next_refresh = self.next_connect
        hdr = read_hdr()
        if hdr is not None and self.tracker.candidate == hdr and completed - self.tracker.candidate_since >= SETTLE:
            if profile_matches(self.snapshot, hdr):
                self.tracker.mark_applied(hdr, completed)
            elif self.tracker.confirmed == hdr:
                self.tracker.mark_failed(hdr, completed)
        self._publish(hdr)

    def _sync(self, hdr):
        if not self._try_background_device_io():
            return
        try:
            self._sync_locked(hdr)
        finally:
            self._device_io_lock.release()

    def _sync_locked(self, hdr):
        if hdr is None or self.stop_event.is_set():
            return
        before = read_hdr()
        now = time.monotonic()
        if before is not hdr:
            self.tracker.observe(before, now)
            self._publish(before)
            return
        if not self.snapshot.get("connected"):
            self._publish(hdr)
            return
        if profile_matches(self.snapshot, hdr):
            self.tracker.mark_applied(hdr, now)
            self._publish(hdr)
            return
        ld = HDR if hdr else SDR
        ok, self.deployed = apply(ld, self.deployed, expected_hdr=hdr)
        after = read_hdr()
        if after is not hdr:
            self.tracker.mark_changed_during_write(after, time.monotonic())
            self._publish(after)
            return
        try:
            self.snapshot, self.deployed = collect_monitor_snapshot(self.deployed)
        except Exception as exc:
            log("写入后寄存器回读失败：%s" % exc)
        completed = time.monotonic()
        if ok and profile_matches(self.snapshot, hdr) and after is hdr:
            self.tracker.mark_applied(hdr, completed)
            log("托盘自动跟随同步确认：HDR=%s" % ("开" if hdr else "关"))
            self._publish(hdr)
        else:
            self.tracker.mark_failed(hdr, completed)
            self._publish(hdr)
        self.next_refresh = time.monotonic() + STATUS_REFRESH_SEC

    def _monitor_tick(self):
        now = time.monotonic()
        if now >= self.next_refresh:
            self._refresh(now)
        hdr = read_hdr()
        sync_due = self.tracker.observe(hdr, time.monotonic())
        # Publish unknown transitions immediately, and restore a known value if
        # a concurrent device operation previously published an unknown state.
        # WindowsTray.update avoids shell calls when nothing changed.
        self._publish(hdr)
        if sync_due:
            if self.snapshot.get("connected"):
                self._sync(hdr)
            elif time.monotonic() >= self.next_connect:
                # Connection retries are exponentially backed off when the display is offline.
                self._refresh(time.monotonic())
                if self.snapshot.get("connected"):
                    self._sync(hdr)
                else:
                    self._publish(hdr)

    def _run(self):
        initial = True
        while not self.stop_event.is_set():
            try:
                if initial:
                    self.tray.update("?  分区控光:?  亮度:?", "warn", None)
                    initial = False
                self._monitor_tick()
            except Exception as exc:
                log("监测线程异常，稍后重试：%s: %s" % (type(exc).__name__, exc))
                self.stop_event.wait(1.0)
                continue
            self.stop_event.wait(HDR_POLL_MS / 1000.0)


def tray_run():
    if sys.platform != "win32":
        print("托盘常驻需要 Windows；诊断用 --discover / --once")
        return 1
    from tray_icon import WindowsTray

    if not acquire_single_instance():
        return 0
    enable_kill_on_close_job()
    ensure_autostart()
    try:
        tray = WindowsTray()
    except Exception as exc:
        log("创建托盘图标失败：%s: %s" % (type(exc).__name__, exc))
        stop_runtime()
        return 1

    tray.set_error_logger(log)
    agent = MonitorAgent(tray)
    tray.set_brightness_step_callback(agent.request_brightness_step)
    if len(tray._hotkeys) != 2:
        log("Alt+方向键快捷键注册失败（可能与其他程序冲突）")
    try:
        agent.start()
        tray.run()
    finally:
        agent.stop()
        try:
            stop_runtime()
        finally:
            tray.close()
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
            print("读不到 HDR 状态（需要 Windows 10 1709+）；为安全起见不猜测 SDR")
            stop_runtime()
            return 1
        ld = HDR if hdr else SDR
        try:
            ok, _ = apply(ld, False, expected_hdr=hdr)
        finally:
            stop_runtime()
        return 0 if ok else 1
    if len(sys.argv) > 1 and sys.argv[1] in ("sdr", "hdr"):
        ld = HDR if sys.argv[1] == "hdr" else SDR
        try:
            ok, _ = apply(ld, False)
        finally:
            stop_runtime()
        return 0 if ok else 1
    log("启动托盘常驻，显示器=%s" % MONITOR_IP)
    return tray_run()


if __name__ == "__main__":
    sys.exit(main())
