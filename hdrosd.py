#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HDR 开关 -> 显示器色域 / 分区控光（Redmi G Pro 32U）

    HDR 关：色域 sRGB，分区控光 关
    HDR 开：色域 自动，分区控光 高

只用标准库。改下面这几个常量就是全部配置。双击 启动.vbs 常驻，
或 `python hdrosd.py --once` 先写一次验证。
"""

import ctypes
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

# ── 配置 ──────────────────────────────────────────────────────────
MONITOR_IP = ""        # 显示器 IP；留空则启动时扫一次局域网（--discover 可单独扫）
ADB = "adb"            # adb.exe 路径，或放进 PATH
SDR = (3, 0)           # (色域=sRGB, 控光=关)
HDR = (0, 3)           # (色域=自动, 控光=高)
MONITOR_MATCH = "XMI"  # 多屏时选 EDID 里带这个的屏
SETTLE = 1.5           # HDR 切换后等显示器握手再写（秒）
POLL = 1.0             # 检测间隔（秒）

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
P = ctypes.c_void_p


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


def read_hdr():
    """返回 True/False；读不到或目标屏不确定返回 None。"""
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
        # DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO flags: bit 1 means supported,
        # bit 2 means currently enabled. We need the latter to follow the HDR toggle.
        hdr = bool(c.value & 4) if u.DisplayConfigGetDeviceInfo(ctypes.byref(c)) == 0 else None
        found.append((path, hdr))
    if len(found) == 1:
        return found[0][1]
    hits = [h for path, h in found if MONITOR_MATCH in path]
    return hits[0] if len(hits) == 1 else None


# ── ADB ────────────────────────────────────────────────────────────
def adb(*args, timeout=10):
    env = os.environ.copy()
    env["ANDROID_ADB_SERVER_PORT"] = "5038"   # 独立 server，不和其它 adb 工具抢
    kw = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
              env=env, text=True, errors="replace")
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000      # 不弹黑框
    try:
        return subprocess.run([ADB] + list(args), **kw).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return "ERR " + str(e)


def serial():
    return "%s:5555" % MONITOR_IP


def shell(cmd):
    return adb("-s", serial(), "shell", cmd)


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


def jni(key, value):
    args = "".join(IFS + a for a in ("MtkDirectTool", "set", key, str(value), "3"))
    return ('service call TvService 3 s16 "sh -c eval' + IFS + "CLASSPATH=" + REMOTE_JAR
            + IFS + "/system/bin/app_process" + IFS + "/data/data/mitv.service/cache"
            + args + '"')


def deploy_jar():
    if not os.path.isfile(JAR):
        return False
    if adb("-s", serial(), "push", JAR, "/sdcard/MtkDirectTool.jar", timeout=30).startswith("ERR "):
        return False
    cp = "".join(IFS + a for a in ("cp", "/sdcard/MtkDirectTool.jar", REMOTE_JAR))
    shell('service call TvService 3 s16 "sh -c eval' + cp + '"')
    return True


def apply(cs, ld, deployed):
    """只写色域和控光，别的一个不碰。"""
    if not connect():
        log("显示器 ADB 连不上")
        return False, deployed
    cmds = []
    if os.path.isfile(JAR):
        if not deployed:
            deployed = deploy_jar()
        if deployed:
            cmds += [jni("g_video__vid_gamut_mapping_mode", cs),
                     jni("g_video__vid_local_dimming", ld)]
    cmds += ["settings put global %s %d" % (k, cs) for k in KEYS_CS]
    cmds += ["settings put global %s %d" % (k, ld) for k in KEYS_LD]
    cmds.append(BROADCAST)
    for cmd in cmds:
        if shell(cmd).startswith("ERR "):
            log("写入失败：%s" % cmd[:60])
            return False, False
    # 回读确认，写账不动物件的情况能发现
    ok = (shell("settings get global " + KEYS_CS[0]) == str(cs)
          and shell("settings get global " + KEYS_LD[0]) == str(ld))
    log("HDR %s -> 色域 %d / 控光 %d：%s" % ("开" if (cs, ld) == HDR else "关", cs, ld,
                                            "成功" if ok else "回读不一致"))
    return ok, deployed if ok else False


# ── 常驻（托盘，只有 3 个菜单项） ──────────────────────────────────
class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", U32), ("wndproc", P), ("a", I32), ("b", I32), ("inst", P),
                ("icon", P), ("cursor", P), ("bg", P), ("menu", ctypes.c_wchar_p),
                ("cls", ctypes.c_wchar_p)]


class NID(ctypes.Structure):
    _fields_ = [("size", U32), ("hwnd", P), ("id", U32), ("flags", U32), ("msg", U32),
                ("icon", P), ("tip", ctypes.c_wchar * 128), ("state", U32), ("mask", U32),
                ("info", ctypes.c_wchar * 256), ("timeout", U32),
                ("title", ctypes.c_wchar * 64), ("info_flags", U32),
                ("guid", ctypes.c_ubyte * 16), ("balloon", P)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", P), ("msg", U32), ("w", ctypes.c_size_t),
                ("l", ctypes.c_ssize_t), ("time", U32), ("x", I32), ("y", I32)]


class POINT(ctypes.Structure):
    _fields_ = [("x", I32), ("y", I32)]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, P, U32, ctypes.c_size_t,
                             ctypes.c_ssize_t) if sys.platform == "win32" else None

state = {"last": None, "deployed": False, "force": True, "hwnd": None, "icon": False}


def tick():
    hdr = read_hdr()
    if not state["force"] and (hdr is None or hdr == state["last"]):
        return
    if hdr is None:
        return
    state["force"] = False
    time.sleep(SETTLE)
    cs, ld = HDR if hdr else SDR
    ok, state["deployed"] = apply(cs, ld, state["deployed"])
    state["last"] = hdr if ok else None     # 失败就下一轮重试


def tray_run():
    u = ctypes.windll.user32
    sh = ctypes.windll.shell32
    k = ctypes.windll.kernel32
    # 64 位 Windows：不给 argtypes/restype，句柄会被当 32 位 int 截断
    S, Z = ctypes.c_ssize_t, ctypes.c_size_t
    for name, args, ret in (
        ("GetModuleHandleW", [ctypes.c_wchar_p], P),
        ("LoadIconW", [P, P], P),
        ("RegisterClassW", [P], I32),
        ("CreateWindowExW", [U32, ctypes.c_wchar_p, ctypes.c_wchar_p, U32,
                             I32, I32, I32, I32, P, P, P, P], P),
        ("DefWindowProcW", [P, U32, Z, S], S),
        ("CreatePopupMenu", [], P),
        ("AppendMenuW", [P, U32, Z, ctypes.c_wchar_p], I32),
        ("GetCursorPos", [P], I32),
        ("TrackPopupMenu", [P, U32, I32, I32, I32, P, P], I32),
        ("DestroyMenu", [P], I32),
        ("SetTimer", [P, Z, U32, P], Z),
        ("PostQuitMessage", [I32], None),
        ("GetMessageW", [P, P, U32, U32], I32),
        ("TranslateMessage", [P], I32),
        ("DispatchMessageW", [P], S),
    ):
        f = getattr(k if name == "GetModuleHandleW" else u, name)
        f.argtypes, f.restype = args, ret
    sh.Shell_NotifyIconW.argtypes, sh.Shell_NotifyIconW.restype = [U32, P], I32

    hinst = k.GetModuleHandleW(None)
    icon = u.LoadIconW(None, P(32512))

    def proc(hwnd, msg, w, l):
        if msg == 0x8001:                       # 托盘回调
            if (l & 0xFFFF) == 0x0205:          # 右键
                menu = u.CreatePopupMenu()
                u.AppendMenuW(menu, 0, 1, "立即同步")
                u.AppendMenuW(menu, 0, 2, "退出")
                pt = POINT()
                u.GetCursorPos(ctypes.byref(pt))
                cmd = u.TrackPopupMenu(menu, 0x0102, pt.x, pt.y, 0, hwnd, None)
                u.DestroyMenu(menu)
                if cmd == 1:
                    state["force"] = True
                    tick()
                elif cmd == 2:
                    u.PostQuitMessage(0)
            elif (l & 0xFFFF) == 0x0203:        # 双击 = 立即同步
                state["force"] = True
                tick()
            return 0
        if msg in (0x0113, 0x007E, 0x001A, 0x0218):   # TIMER / 显示变化 / 设置变化 / 唤醒
            tick()
            return 0
        if msg in (0x0002, 0x0011, 0x0016):
            if state["icon"]:
                nim = NID()
                nim.size, nim.hwnd, nim.id = ctypes.sizeof(NID), hwnd, 1
                sh.Shell_NotifyIconW(2, ctypes.byref(nim))
            u.PostQuitMessage(0)
            return 0
        return u.DefWindowProcW(hwnd, msg, w, l)

    cb = WNDPROC(proc)
    wc = WNDCLASS()
    wc.wndproc = P(ctypes.cast(cb, P).value)
    wc.inst, wc.cls = P(hinst), APP_CLS
    u.RegisterClassW(ctypes.byref(wc))
    hwnd = u.CreateWindowExW(0, APP_CLS, APP_CLS, 0, 0, 0, 0, 0, None, None, P(hinst), None)
    state["hwnd"], state["icon"] = hwnd, True

    nid = NID()
    nid.size, nid.hwnd, nid.id = ctypes.sizeof(NID), hwnd, 1
    nid.flags, nid.msg, nid.icon = 7, 0x8001, icon
    nid.tip = "HDR OSD 联动：SDR=sRGB/控光关，HDR=自动/控光高"
    sh.Shell_NotifyIconW(0, ctypes.byref(nid))     # NIM_ADD

    u.SetTimer(hwnd, 1, int(POLL * 1000), None)
    tick()
    m = MSG()
    while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
        u.TranslateMessage(ctypes.byref(m))
        u.DispatchMessageW(ctypes.byref(m))
    sh.Shell_NotifyIconW(2, ctypes.byref(nid))     # NIM_DELETE


APP_CLS = "HdrOsdSyncWindow"


def main():
    if "--discover" in sys.argv:
        ip = discover()
        print(ip or "没找到，检查显示器 ADB 调试是否开启、是否同网段")
        return 0
    if "--once" in sys.argv:
        hdr = read_hdr()
        if hdr is None:
            print("读不到 HDR 状态（需要 Windows 10 1709+），可用 `python hdrosd.py sdr / hdr` 强制")
            return 1
        cs, ld = HDR if hdr else SDR
        ok, _ = apply(cs, ld, False)
        return 0 if ok else 1
    if len(sys.argv) > 1 and sys.argv[1] in ("sdr", "hdr"):
        cs, ld = HDR if sys.argv[1] == "hdr" else SDR
        return 0 if apply(cs, ld, False)[0] else 1
    if sys.platform != "win32":
        print("常驻需要 Windows；诊断用 --discover / --once")
        return 1
    log("启动，显示器=%s" % (MONITOR_IP or "自动发现"))
    tray_run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
