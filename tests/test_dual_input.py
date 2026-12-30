"""Fixtures are synthetic unless they explicitly read the project's bundled helper."""
import contextlib
import io
import json
import subprocess
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/dual_input"))
import edid
import firmware
import index_device
import optical
import probe
import run_session

TV = """com.mediatek.tvinput/.dp.DpInputService/HW9: info: TvInputInfo{}; state: 0
    com.mediatek.tvinput/.hdmi.HDMIInputService/HW5: info: TvInputInfo{}; state: 1
    com.mediatek.tvinput/.hdmi.HDMIInputService/HDMI100004: state: 0
    5: Connection{ mHardwareInfo: TvInputHardwareInfo {id=5, type=9, audio_addr=SECRET, hdmi_port=1, cable_connection_status=1}, mInfo: null, mCallback: null, mHardware: null, mConfigs: [TvStreamConfig {mStreamId=7;mType=1;mGeneration=4}], mCallingUid: 1234 }
    9: Connection{ mHardwareInfo: TvInputHardwareInfo {id=9, type=10}, mInfo: TvInputInfo{id=com.mediatek.tvinput/.dp.DpInputService/HW9}, mCallback: SECRET, mHardware: Impl@abc, mConfigs: [TvStreamConfig {mStreamId=1;mType=1;mGeneration=2}, TvStreamConfig {mStreamId=2;mType=2;mGeneration=2}] }
"""
RX = """                                Port 0          Port 1          Port 2          Port 3
Clock Detect                 1\t            0
DE Stable                    1\t            1
Width                     3840\t         3840
Height                    2160\t         2160
Refresh Rate(mHz)       159998\t       160000
FRL Rate               12G 4CH\t       Legacy
Dsc FSM                   RUN\t         INIT
"""
DISPLAY = """DisplayDeviceInfo{"SECRET": uniqueId="local:123456789", 3840 x 2160, modeId 2, renderFrameRate 60.0, defaultModeId 1, supportedModes [{id=1, width=1920, height=1080, fps=60.0, alternativeRefreshRates=[120.0]}, {id=2, width=3840, height=2160, fps=159.998}], FLAG_DEFAULT_DISPLAY}
  mActiveModeId=2
  mDefaultModeId=1
  mBaseDisplayInfo=DisplayInfo{"SECRET", displayId 0, real 1920 x 1080, mode 2}
DisplayDeviceInfo{"other": 800 x 600, modeId 3, supportedModes [{id=3, width=800, height=600, fps=75.0}]}
account=SECRET serial=123456789
"""
SF = """Display 123456789
    activeMode={fps=120.00 Hz, mode={id=1}}
Display 123456789 (physical, "SECRET")
   Composition Display State:
    displaySpace=ProjectionSpace{bounds=3840x2160}
   Composition RenderSurface State:
    size=[1920 1080] ANativeWindow=0xbeef
   2 Layers
  - Output Layer 0xbeef(SurfaceView[local.monitor.dual/.Probe]#SECRET)
    displayFrame=[0 0 3840 2160] sourceCrop=[0.0 0.0 3840.0 2160.0] bufferTransform=NONE (0)
    hwc: layer=0xbeef composition=DEVICE (2) mIs4KLayer=true
  - Output Layer 0x12(private.SECRET/account@SECRET#123456789)
    buffer=1920x1080 sourceCrop=[0, 0, 1920, 1080] displayFrame=[0, 0, 3840, 2160]
    hwc=CLIENT transform=ROT_0 mtk_4k=0 secret=SECRET
Composition layers
* Layer 0x23 (SurfaceView[local.monitor.dual/.Probe]#SECRET)
    geomBufferSize=[0 0 3840 2160] geomContentCrop=[0 0 0 0]
Offscreen Layers
* Layer 0x44 (SECRET)
    visible=false hwc=SOLID_COLOR
"""
DBG = "/sys/devices/platform/mtk_srccap0/mtk_dbg"


class MonitorFixture:
    cmd = ["adb", "-s", "TEST"]

    def __init__(self):
        self.commands = []

    def shell(self, command, allow_partial=False):
        self.commands.append(command)
        if command == probe.DISCOVER:
            return DBG+"\n/sys/devices/platform/mtk_drm;echo/mtk_dbg"
        if command.startswith("ls -d"):
            return DBG+"/hdmirx/HDMI_INFO\n/private/file"
        if command.startswith("cat "+DBG):
            return RX
        if command == "dumpsys display":
            return DISPLAY
        if command == "dumpsys SurfaceFlinger":
            return SF
        if command == "dumpsys tv_input":
            return TV
        if command == "getprop ro.vendor.support.4ksurfacescale":
            return "SECRET"
        if command == "getprop ro.surface_flinger.max_graphics_width":
            return "3840"
        if command == "getprop ro.product.unique":
            return "sensitive-MTK9655-SECRET"
        if command.startswith("pm path"):
            return "package:/data/app/local.apk"
        if command.startswith("ls -ldn "):
            return "-rw-r--r-- 1 0 0 13 file"
        raise RuntimeError("unavailable")


class ProbeTests(unittest.TestCase):
    def test_display_active_mode_and_redaction(self):
        d = probe.display_modes(DISPLAY)
        self.assertEqual(d["physical"], [3840, 2160])
        self.assertEqual(d["logical"], [1920, 1080])
        self.assertEqual(d["active"], [3840, 2160])
        self.assertEqual(d["render_hz"], 60)
        self.assertEqual((d["mDefaultModeId"], d["activeModeId"], d["refresh_hz"]), (1, 2, 159.998))
        self.assertEqual(d["supportedModes"], [
            {"id": 1, "width": 1920, "height": 1080, "fps": 60},
            {"id": 2, "width": 3840, "height": 2160, "fps": 159.998}])
        self.assertNotRegex(json.dumps(d), "SECRET|123456789")
        self.assertEqual(probe.display_modes("account=SECRET"), {})
        self.assertNotIn("refresh_hz", probe.display_modes("mDefaultModeId=1"))

    def test_viewport_and_current_rate_only(self):
        d = probe.display_modes("DisplayViewport{displayId=0, uniqueId='SECRET', "
                                "logicalFrame=Rect(0, 0 - 1920, 1080), "
                                "physicalFrame=Rect(0, 0 - 3840, 2160)}\n"
                                "supportedModes=[{id=2, width=3840, height=2160, refreshRate=160}]")
        self.assertEqual((d["physical"], d["logical"]), ([3840, 2160], [1920, 1080]))
        self.assertNotIn("refresh_hz", d)

    def test_frontend_request_is_not_hwc_and_offscreen_is_not_visible(self):
        sf = probe.sf_layers("""Composition layers
* Layer 0x10 (SurfaceView#SECRET)
    geomBufferSize=[0 0 512 128] composition type=DEVICE (2)
Offscreen Layers
* Layer 0x11 (TVPlayer)
    hwc=DEVICE
Display 1 (virtual, "SECRET")
   Composition Display State:
   size=[1280 720]
   - Output Layer 0x01 (SECRET)
      hwc=DEVICE
Display 2 (physical, "SECRET")
   Composition Display 3840x2160 @160Hz
   - Output Layer 0x12(SurfaceView#SECRET)
      hwc: layer=0x42 composition=CLIENT (1)
      sourceCrop=[0,0][512,128] displayFrame=Rect(100, 200 - 612, 328)
""")
        self.assertEqual((sf["size"], sf["refresh_hz"]), ([3840, 2160], 160))
        layer, = sf["layers"]
        self.assertEqual((layer["buffer"], layer["hwc"], layer["scale"]), ([512, 128], "CLIENT", [1, 1]))

    def test_sf_join_crop_scale_and_redaction(self):
        sf = probe.sf_layers(SF)
        self.assertEqual((sf["size"], sf["refresh_hz"]), ([3840, 2160], 120))
        self.assertEqual(sf["render_size"], [1920, 1080])
        full, scaled = sf["layers"]
        self.assertEqual(full["name"], "local.monitor.dual")
        self.assertEqual(full["buffer"], [3840, 2160])
        self.assertEqual(full["sourceCrop"], full["displayFrame"])
        self.assertEqual((full["hwc"], full["scale"], full["transform"]), ("DEVICE", [1, 1], "NONE"))
        self.assertTrue(full["flags"]["mis4klayer"])
        self.assertFalse(scaled["flags"]["mtk_4k"])
        self.assertEqual((scaled["name"], scaled["hwc"], scaled["buffer"], scaled["scale"]),
                         ("other", "CLIENT", [1920, 1080], [2, 2]))
        self.assertNotRegex(json.dumps(sf), "SECRET|private|123456789|beef")
        self.assertEqual(probe.sf_layers("permission denied"), {})

    def test_hwc_table_no_invented_buffer_or_rate(self):
        sf = probe.sf_layers("""Display 123 (active) HWC layers:
 Layer name
 Z | Window Type | Comp Type | Transform | Disp Frame | Source Crop | Frame Rate
 Crosshair#SECRET
 2 | 0 | SOLID_COLOR | NONE | 0 0 500 240 | 0 0 0 0 | 60
 SurfaceView#SECRET
 3 | 0 | DEVICE | ROT_90 | 0 0 128 512 | 0 0 512 128 | 120
""")
        solid, rotated = sf["layers"]
        self.assertEqual((solid["z"], solid["frame_rate"]), (2, 60))
        self.assertEqual((rotated["z"], rotated["frame_rate"]), (3, 120))
        self.assertEqual(solid["hwc"], "SOLID_COLOR")
        self.assertNotIn("scale", solid)
        self.assertEqual(rotated["scale"], [1, 1])
        self.assertNotIn("buffer", rotated)
        self.assertNotIn("refresh_hz", sf)

    def test_android14_indented_active_hwc_table(self):
        for kind in ("internal", "physical"):
            with self.subTest(kind=kind):
                sf = probe.sf_layers(f"""  Display 7 (external, inactive) HWC layers:
  Offscreen#SECRET
  0 | 0 | CLIENT | NONE | 0 0 1 1 | 0 0 1 1 | 60
  Display 4619827259835644672 ({kind}, active) HWC layers:
  -----------------------------------------------------------
  Layer name
  Z | Window Type | Comp Type | Transform | Disp Frame | Source Crop | Frame Rate
  -----------------------------------------------------------
  SurfaceView[local.monitor.dual/.Probe](BLAST)#428
  1 | 0 | DEVICE | NONE | 0 0 3840 2160 | 0 0 3840 2160 | 160
  -----------------------------------------------------------
  SurfaceView[SECRET](BLAST)#429
  2 | 0 | CLIENT | NONE | 0 0 3840 2160 | 0 0 1920 1080 | 60
  -----------------------------------------------------------
  Display 8 (physical, inactive) HWC layers:
  Hidden
  3 | 0 | DEVICE | NONE | 0 0 1 1 | 0 0 1 1 | 60
""")
                full, scaled = sf["layers"]
                self.assertEqual((full["name"], full["hwc"], full["scale"]),
                                 ("local.monitor.dual", "DEVICE", [1, 1]))
                self.assertEqual((scaled["hwc"], scaled["scale"]), ("CLIENT", [2, 2]))
                self.assertNotRegex(json.dumps(sf), "SECRET|BLAST|428|429|4619827259835644672")

    def test_mini_dump_enriches_only_the_matched_output(self):
        raw = SF.split("Composition layers")[0] + """Display 7 (internal, active) HWC layers:
 SurfaceView[local.monitor.dual/.Probe]#SECRET
 -1 | 0 | DEVICE | NONE | 0 0 3840 2160 | 0 0 3840 2160 | 159.98 Hz
 Other#SECRET
 9 | 0 | DEVICE | NONE | 0 0 1 1 | 0 0 1 1 | 60 Hz
"""
        full, other = probe.sf_layers(raw)["layers"]
        self.assertEqual((full["z"], full["frame_rate"]), (-1, 159.98))
        self.assertNotIn("frame_rate", other)
        self.assertNotIn("frame_rate", probe.sf_layers(raw.replace("159.98 Hz", "SECRET"))["layers"][0])

    def test_vendor_hwc_summary_is_structured_and_separate(self):
        raw = """Hardware Composer:
Display 985501234567 4K=true serial=SECRET
 HWC Layer 0xdeadbeef com.private.app/SECRET handle=0x1234
   GOP0 PlaneId=17 composition=DEVICE format=RGBA_1010102 blendMode=PREMULTIPLIED
 Layer 1 client=SECRET token=xyz GOP[2] Plane 7 CLIENT RGBX_8888 blend=NONE fallback
"""
        sf = probe.sf_layers(raw)
        self.assertNotIn("layers", sf)
        display, first, second = sf["hwc_summary"]
        self.assertEqual(display["4k"], "true")
        self.assertEqual((first["gop"], first["plane"], first["composition"]), ([0], [17], "DEVICE"))
        self.assertEqual((first["format"], first["blend"]), ("RGBA_1010102", "PREMULTIPLIED"))
        self.assertEqual((second["plane"], second["blend"], second["fallback"]), ([7], "NONE", "present"))
        self.assertNotRegex(json.dumps(sf), "SECRET|com.private|deadbeef|1234|xyz")
        self.assertNotIn("hwc_summary", probe.sf_layers(SF))

    def test_window_visibility_formats_and_labels(self):
        raw = """Window #0 Window{SECRET u0 com.private.app/GameBar}:
  mAttrs={(0,0) ty=APPLICATION_OVERLAY fmt=TRANSLUCENT}
  mFrame=[-1,2][511,130] isVisible=true token=SECRET
Window #1 Window{SECRET u0 user.account.name}:
  mViewVisibility=0x0 mHasSurface=true type=1 format=RGBA_8888
  Frames: parent=[0,0][10,10] frame=[0,0][3840,2160]
Window #2 Window{a u0 Osd}:
  mViewVisibility=0x0 mHasSurface=true isVisible=false
Window #3 Window{b u0 SECRET}:
  type=TYPE_SYSTEM_ALERT fmt=SECRET
Window #4 Window{c u0 Reticle}:
  isOnScreen=true type=TYPE_SYSTEM_OVERLAY fmt=SECRET
"""
        windows = probe.window_summary(raw)
        bar, app, aim = windows
        self.assertEqual(bar, {"name": "GameBar", "type": "TYPE_APPLICATION_OVERLAY", "visible": True,
                               "frame": [-1, 2, 511, 130], "format": "TRANSLUCENT"})
        self.assertEqual((app["name"], app["type"], app["frame"]), ("other", "TYPE_BASE_APPLICATION", [0, 0, 3840, 2160]))
        self.assertEqual(aim["type"], "TYPE_SYSTEM_OVERLAY")
        self.assertNotRegex(json.dumps(windows), "SECRET|private|account|token|Osd")
        for label in ("GameBar", "Osd", "Reticle", "Monitor", "Overlay"):
            self.assertEqual(probe.layer_summary("SurfaceView[private." + label + "]", "")["name"], label)

    def test_bulk_props_windows_and_filename_only_discovery(self):
        device = MonitorFixture()
        shell = device.shell
        other = "/sys/devices/platform/soc/xyz/mtk_dbg"
        props = {"ro.product.unique": "MT9655-SECRET", "ro.product.model": "32U",
                 "ro.vendor.display.serial": "1234", "debug.sf.token": "true",
                 "ro.display.mac": "777", "persist.vendor.hwc.uuid": "42", "ro.display.ip": "1",
                 "debug.sf.account": "123", "ro.vendor.support.4ksurfacescale": "SECRET",
                 "debug.sf.trace": "com.private.app", "ro.product.not_display": "1",
                 "sys.display.value": "10.0.0.2", "vendor.display-size": "3840x2160",
                 "persist.vendor.vrr.enable": "true", "debug.sf.disable_hwc": "0",
                 "ro.surface_flinger.max_graphics_width": "3840", "vendor.hwc.mode": "auto",
                 "debug.refresh_rate": "159.99", "ro.feature.graphics_4kui": "1"}
        data = {"getprop": "\n".join("[%s]: [%s]" % pair for pair in props.items()),
                probe.DISCOVER: DBG + "\n" + other + "\n" + DBG + ";echo",
                "ls -1 " + DBG: "DP_LINK\nVRR_mode\npanel_Backlight_off\n../unsafe\nbad;echo",
                "ls -1 " + other: "new_DSC_flag",
                "pm list packages -s": "package:com.private.tvinput",
                "dumpsys window windows": "Window #0 Window{xyz com.private/Osd}:\n isVisible=true"}

        def read(cmd, partial=False):
            if cmd not in data:
                return shell(cmd, partial)
            device.commands.append(cmd)
            return data[cmd]

        device.shell = read
        report = probe.snapshot(device, "F0", 1)
        info = report["info"]
        self.assertEqual(info["windows"], [{"name": "Osd", "visible": True}])
        self.assertEqual(info["platform_tokens"], ["MT9655"])
        self.assertEqual(info["ro.product.model"], "32U")
        self.assertEqual(info["ro.vendor.support.4ksurfacescale"], "")
        self.assertEqual(info["display_props"], {k: props[k] for k in (
            "vendor.display-size", "persist.vendor.vrr.enable", "debug.sf.disable_hwc",
            "ro.surface_flinger.max_graphics_width", "vendor.hwc.mode", "debug.refresh_rate",
            "ro.feature.graphics_4kui")})
        self.assertEqual([c for c in device.commands if c.startswith("getprop")], ["getprop"])
        self.assertEqual(info["mtk_dbg_files"], {DBG: ["DP_LINK", "VRR_mode", "panel_Backlight_off"],
                                                 other: ["new_DSC_flag"]})
        self.assertNotRegex(json.dumps(report), "SECRET|com.private|unsafe")
        self.assertEqual([c for c in device.commands if c.startswith("cat ") and "mtk_dbg" in c],
                         ["cat " + DBG + "/hdmirx/HDMI_INFO"])

    def test_osd_diff_uses_both_controls_and_preserves_duplicates(self):
        def report(*layers):
            return {"info": {"sf": {"layers": list(layers)}}}

        base = {"name": "other", "hwc": "DEVICE"}
        client = dict(base, hwc="CLIENT")
        aim = probe.layer_summary("SurfaceView[SECRET/Cross_Hair]#abc", "hwc=DEVICE")
        self.assertEqual(aim, {"name": "Crosshair", "hwc": "DEVICE"})
        off = report(base, base)
        on = report(client, base, aim)
        change = probe.osd_diff(off, on, off)
        self.assertTrue(change["controls_match"])
        self.assertEqual(change["fewer_when_on"], [base])
        self.assertCountEqual(change["more_when_on"], [aim, client])
        drift = probe.osd_diff(off, on, report(aim, base))
        self.assertFalse(drift["controls_match"])
        self.assertEqual(drift["more_when_on"], [client])
        self.assertEqual(drift["fewer_when_on"], [])
        self.assertIn("unknown", probe.osd_diff(off, on, report()))
        self.assertIn("unknown", probe.osd_diff({"info": {}}, on, off))

    def test_osd_diff_ignores_order_and_tokens(self):
        def report(token):
            return {"info": {"sf": probe.sf_layers(SF.replace("SECRET", token))}}

        off, on = report("one"), report("two")
        on["info"]["sf"]["layers"].reverse()
        self.assertEqual(probe.osd_diff(off, on, off),
                         {"controls_match": True, "more_when_on": [], "fewer_when_on": []})

    def test_state_is_not_binding(self):
        tv = probe.tv_input(TV)
        self.assertNotIn("SECRET", json.dumps(tv))
        self.assertEqual(len(tv["inputs"]), 2)
        self.assertFalse(tv["connections"]["5"]["hardware_bound"])
        self.assertEqual(tv["connections"]["9"]["stream_types"], [1, 2])

    def test_inactive_values_do_not_imply_lock(self):
        rx = probe.rx_table(RX)
        self.assertEqual(set(rx), {"0", "1"})
        self.assertEqual(rx["0"]["stable_hz"], 159.998)
        self.assertNotIn("stable_hz", rx["1"])
        self.assertEqual(rx["0"]["FRL Rate"], "12G 4CH")
        self.assertEqual(probe.rx_table("Permission denied"), {})

    def test_kms_keeps_raw_units(self):
        self.assertEqual(probe.node_value("/frame_sync_status",
            "frame_sync_status:\n - output frame rate = 160000\n - lock flag = 1\n"),
            {"output frame rate": 160000, "lock flag": 1})

    def test_read_only_commands_and_missing_nodes(self):
        device = MonitorFixture()
        report = probe.snapshot(device, "test", 2, 0)
        self.assertEqual(len(report["samples"]), 2)
        self.assertEqual(len(report["samples"][0]["nodes"]), 1)
        self.assertEqual(report["info"]["platform_tokens"], ["MTK9655"])
        self.assertIn("ro.hardware", report["errors"])
        self.assertIn("ro.feature.graphics_4kui", report["errors"])
        self.assertIn("ro.vendor.support.4ksurfacescale", report["errors"])
        self.assertEqual(report["info"]["ro.surface_flinger.max_graphics_width"], "3840")
        self.assertEqual(report["info"]["display"], probe.display_modes(DISPLAY))
        self.assertEqual(report["info"]["sf"], probe.sf_layers(SF))
        self.assertEqual(device.commands.count("dumpsys SurfaceFlinger"), 1)
        self.assertEqual(device.commands.count("dumpsys display"), 1)
        self.assertNotIn("SECRET", json.dumps(report))
        for cmd in device.commands:
            self.assertIn(cmd.split()[0], ["ls", "cat", "dumpsys", "pm", "getprop", "uname", "wm", "settings"])
            self.assertNotRegex(cmd, r"/private|;|settings put|service call|\bpush\b|>")

    def test_system_apk_restriction(self):
        good = "/system_ext/priv-app/TvServices/TvServices.apk"
        self.assertEqual(index_device.apk_paths("package:"+good+
            "\npackage:/data/app/test.apk\npackage:/product/app/../a.apk\npackage:"+good+";echo"), [good])

    def test_scanner_runs_on_real_dex(self):
        r = firmware.index(ROOT/"app/MtkDirectTool.jar")["dex"]["classes.dex"]
        self.assertIn("getConfigValue_native", r["literal_candidates"])
        self.assertFalse(any("MultiView" in v for v in r["definitions"]))

    @mock.patch("index_device.subprocess.run")
    def test_index_only_pulls_system_files_and_removes_temporary_files(self, run):
        def pull(cmd, **kwargs):
            self.assertEqual(cmd[-3], "pull")
            self.assertIn(cmd[-2], index_device.FIXED)
            Path(cmd[-1]).write_bytes((ROOT/"app/MtkDirectTool.jar").read_bytes())
        run.side_effect = pull
        result = index_device.collect(MonitorFixture())
        self.assertEqual(run.call_count, len(index_device.FIXED))
        self.assertIn("dex", result[index_device.FIXED[0]])
        self.assertFalse(Path(run.call_args.args[0][-1]).exists())

    @mock.patch("index_device.subprocess.run")
    def test_native_filter_size_and_preoptimized_framework(self, run):
        device = MonitorFixture()
        shell = device.shell
        listings = {
            "ls -1 /vendor/lib64/hw": "hwcomposer.mtk.so\nhwcomposer.mtk.so\ncamera.so",
            "ls -1 /vendor/lib64": "\n".join([
                "libMtkTv.so", "libdrm.so", "libG2D.so", "libPQ.so", "libSrccap.so",
                "../libDisplay.so", "/data/libdip.so", "bad;libtvinput.so", "libpq.so.bak",
                "unsafe display.so", "$(echo)pq.so", "libdisplay.so>file.so"]),
            "ls -1 /system_ext/lib64": "libMediaTekTV.so\nlibTVInput.so\nlibDisplay.so",
            "ls /system/framework": "mtkTV.jar\n../mtkTv.jar\nmtkTv.jar;echo",
        }

        def read(command):
            if command in listings:
                return listings[command]
            if command.endswith("/libPQ.so"):
                return "-rw-r--r-- 1 0 0 %d file" % (firmware.LIMIT + 1)
            if command.endswith("/libdrm.so"):
                return "lrwxrwxrwx 1 0 0 4 file -> /data/file"
            return shell(command)

        def pull(cmd, **kwargs):
            local = Path(cmd[-1])
            if local.suffix == ".so":
                local.write_bytes(b"broken" if local.name == "libG2D.so" else b"\x7fELF\0set4KUI")
            else:
                with zipfile.ZipFile(local, "w") as archive:
                    archive.writestr("resources.arsc", b"")

        device.shell = read
        run.side_effect = pull
        results = index_device.collect(device)
        paths = {c.args[0][-2] for c in run.call_args_list}
        self.assertEqual(paths, set(index_device.FIXED) | {
            "/system/framework/mtkTV.jar", "/vendor/lib64/hw/hwcomposer.mtk.so",
            "/vendor/lib64/libMtkTv.so", "/vendor/lib64/libG2D.so", "/vendor/lib64/libSrccap.so",
            "/system_ext/lib64/libMediaTekTV.so", "/system_ext/lib64/libTVInput.so",
            "/system_ext/lib64/libDisplay.so"})
        self.assertEqual(len(paths), run.call_count)
        for jar in ("framework.jar", "services.jar"):
            self.assertIn("preoptimized", results["/system/framework/" + jar]["warning"])
        self.assertEqual(results["/vendor/lib64/libG2D.so"]["error"], "ValueError")
        self.assertEqual(results["/vendor/lib64/libMtkTv.so"]["native_names_only"], ["set4KUI"])
        for call in run.call_args_list:
            self.assertFalse(Path(call.args[0][-1]).parent.exists())
        for cmd in device.commands:
            self.assertIn(cmd.split()[0], ("pm", "ls"))
            self.assertNotRegex(cmd, r"\.\.|/data|;|>|\$")

    @mock.patch("index_device.subprocess.run")
    def test_native_global_limit(self, run):
        device = MonitorFixture()
        shell = device.shell
        device.shell = lambda cmd: ("\n".join("libdip%d.so" % i for i in range(40))
                                    if cmd.startswith("ls -1 ") else shell(cmd))
        run.side_effect = OSError()
        results = index_device.collect(device)
        self.assertEqual(sum(p.endswith(".so") for p in results), index_device.LIB_LIMIT)
        self.assertIn("warning", results["libraries"])

    @mock.patch("index_device.subprocess.run", side_effect=OSError)
    def test_core_libraries_rank_before_generic_drm_across_directories(self, run):
        device = MonitorFixture()
        shell = device.shell
        generic = ["android.hardware.drm@1.%02d.so" % i for i in range(40)]
        listings = {
            "ls -1 /vendor/lib64/hw": "hwcomposer.mtk.so",
            "ls -1 /vendor/lib64": "\n".join(generic + ["libmtkDisplay.so", "libGoP.so",
                                                    "libutopia.so", "libgfx;echo.so"]),
            "ls -1 /system_ext/lib64": "libGFX.so\nlibMediaTekTV.so",
        }
        device.shell = lambda cmd: listings[cmd] if cmd in listings else shell(cmd)
        index_device.collect(device)
        pulled = {call.args[0][-2] for call in run.call_args_list if call.args[0][-2].endswith(".so")}
        core = {"/vendor/lib64/hw/hwcomposer.mtk.so", "/vendor/lib64/libmtkDisplay.so",
                "/vendor/lib64/libGoP.so", "/vendor/lib64/libutopia.so",
                "/system_ext/lib64/libGFX.so", "/system_ext/lib64/libMediaTekTV.so"}
        core.add("/system/lib64/libsurfaceflinger.so")
        remaining = index_device.LIB_LIMIT - len(core)
        self.assertEqual(pulled, core | {"/vendor/lib64/" + n for n in generic[:remaining]})

    def test_display_keywords_in_dex_and_elf(self):
        names = ["IMiTVProvider", "xiaomi.hardware.mitv", "set4KUI", "4k_ui", "UhdActivity", "uhd_list", "graphics_4k", "4kSurface",
                 "setCrossHair", "aim_point", "GameAssist", "showFPS", "fps_counter",
                 "MDrv_GOP_GWIN", "drvGOP", "UtopiaIoctl", "drmModeGetPlane", "drmModeSetCursor",
                 "GOPHighRefresh", "HWC_4K", "HighWayPath", "TransColor", "ColorKey",
                 "chromakey", "ICapture", "getCapturePointInfo", "CAPTURE_TV_INPUT"]
        # Minimal DEX string table, no methods or class definitions.
        strings = names + ["unrelated"]
        data = bytearray(112 + 4*len(strings))
        data[:8] = b"dex\n039\0"
        struct.pack_into("<II", data, 56, len(strings), 112)
        for i, value in enumerate(strings):
            struct.pack_into("<I", data, 112+4*i, len(data))
            data.extend(bytes([len(value)]) + value.encode() + b"\0")
        struct.pack_into("<I", data, 32, len(data))
        self.assertEqual(firmware.dex_index(data)["literal_candidates"], sorted(names))
        with tempfile.TemporaryDirectory() as directory:
            lib = Path(directory) / "libmtktv.so"
            lib.write_bytes(b"\x7fELF\0" + b"\0".join(s.encode() for s in strings))
            self.assertEqual(firmware.index(lib)["native_names_only"], sorted(names))

    def test_vdex_041(self):
        dex = bytearray(112)
        dex[:8] = b"dex\n041\0"
        struct.pack_into("<I", dex, 32, len(dex))
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "boot.vdex"
            f.write_bytes(b"vdex\0" + dex)
            result = firmware.index(f)
        self.assertEqual(result["dex"], {"vdex_dex0": firmware.dex_index(dex)})
        self.assertNotIn("vdex_names_only", result)

    def test_vdex_names_only(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "compact.vdex"
            f.write_bytes(b"vdex\0cdex\0IMiTVProvider\0unrelated\0IMiTVProvider")
            result = firmware.index(f)
        self.assertIn("warning", result)
        self.assertEqual(result["vdex_names_only"], ["IMiTVProvider"])

    def test_vdex_bounds_overlap_versions_and_invalid_tables(self):
        def dex(version=b"039", size=112):
            buf = bytearray(112)
            buf[:8] = b"dex\n" + version + b"\0"
            struct.pack_into("<I", buf, 32, size)
            return buf

        broken = dex()
        struct.pack_into("<II", broken, 56, 1, 999)
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "boot.vdex"
            bad = b"vdex021\0" + dex(b"042") + dex(size=60) + dex(size=2**32-1) + broken
            f.write_bytes(bad + b"dex\n039\0")
            report = firmware.index(f)
            self.assertEqual(report["dex"], {})
            self.assertIn("warning", report)
            f.write_bytes(bad + dex(b"035", 224) + dex() + dex(b"040"))
            with mock.patch.object(firmware, "dex_index", wraps=firmware.dex_index) as scan:
                report = firmware.index(f)
            self.assertEqual(list(report["dex"]), ["vdex_dex0", "vdex_dex1"])
            self.assertEqual([len(call.args[0]) for call in scan.call_args_list], [112, 224, 112])
            self.assertNotIn("warning", report)

    @mock.patch("index_device.subprocess.run")
    def test_package_discovery_sidecars_libraries_and_config_names(self, run):
        device = MonitorFixture()
        shell = device.shell
        apk = "/product/app/Game/Game.apk"
        base = "/product/app/Game/oat/"
        pkg = "org.private.game"
        listings = {
            "pm list packages -s": "package:" + pkg + "\npackage:org.osd.test\npackage:other.app\n"
                                   "package:bad.game;echo\npackage:com.mediatek.tvinput",
            "pm path " + pkg: "package:" + apk + "\npackage:/data/app/unsafe.apk",
            "ls -1 " + base + "arm64": "base.vdex\n../bad.vdex\nlink.vdex\nbig.vdex",
            "ls -1 " + base + "arm": "Game.vdex\nbad;echo.vdex",
            "ls -1 /system/framework/arm64": "boot-framework.vdex\nrandom.vdex",
            "ls -1 /system/framework/oat/arm64": "services.vdex\nmtk.vdex\nother.vdex",
            "ls -1 /vendor/bin/hw": "android.hardware.graphics.composer@2.4-service\ncamera\nbad;mtk",
            "ls -1 /vendor/lib/hw": "hwcomposer.mtk.so", "ls -1 /vendor/lib": "libdisplay.so",
            "ls -1 /vendor/etc": "panel.xml\naccount.conf\n../tv.xml\nhwc.conf;echo",
            "ls -1 /system/etc": "4k.ini", "ls -1 /odm/etc": "uhd.cfg",
            "ls -ldn " + base + "arm64/link.vdex": "lrwxrwxrwx 1 0 0 42 link",
            "ls -ldn " + base + "arm64/big.vdex": "-r--r--r-- 1 0 0 %d big" % (firmware.LIMIT+1)}
        commands = []

        def read(cmd):
            commands.append(cmd)
            return listings[cmd] if cmd in listings else shell(cmd)

        def pull(cmd, **kwargs):
            local = Path(cmd[-1])
            if cmd[-2] == apk:
                with zipfile.ZipFile(local, "w") as archive:
                    archive.writestr("resources.arsc", b"")
            elif local.suffix == ".vdex":
                local.write_bytes(b"vdex")
            elif local.suffix in (".jar", ".apk"):
                local.write_bytes((ROOT / "app/MtkDirectTool.jar").read_bytes())
            else:
                local.write_bytes(b"\x7fELF\0org.private.game.GameAssist")

        device.shell, run.side_effect = read, pull
        result = index_device.collect(device)
        paths = [call.args[0][-2] for call in run.call_args_list]
        self.assertCountEqual(paths, list(index_device.FIXED) + [apk, base + "arm64/base.vdex",
            base + "arm/Game.vdex", "/system/framework/arm64/boot-framework.vdex",
            "/system/framework/oat/arm64/services.vdex", "/system/framework/oat/arm64/mtk.vdex",
            "/vendor/bin/hw/android.hardware.graphics.composer@2.4-service",
            "/vendor/lib/hw/hwcomposer.mtk.so", "/vendor/lib/libdisplay.so"])
        self.assertEqual(result["config_files"], ["/vendor/etc/panel.xml", "/system/etc/4k.ini", "/odm/etc/uhd.cfg"])
        self.assertNotRegex(json.dumps(result), "org.private|org.osd|other.app|unsafe")
        self.assertNotIn("ls -1 /system_ext/priv-app/TvServices/oat/arm64", commands)
        self.assertEqual(commands.count("pm path com.mediatek.tvinput"), 1)
        self.assertNotIn("pm path other.app", commands)
        for cmd in commands:
            self.assertIn(cmd.split()[0], ("pm", "ls"))
            self.assertNotRegex(cmd, r"\.\.|/data|;|>|\$|settings put|service call|\bpush\b")
        raw = "\n".join("package:org.monitor.app%d" % n for n in range(30))
        self.assertEqual(len(index_device.system_packages(raw)), 15)

    def test_jar_is_not_a_dex(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/"example.jar"
            with zipfile.ZipFile(f, "w") as z:
                z.writestr("TV.class", b"\0queryConflict_native\0")
            self.assertIn("queryConflict_native", firmware.index(f)["jvm_names_only"]["TV.class"])


class SessionTests(unittest.TestCase):
    def test_dry_run_activity_routing(self):
        with contextlib.redirect_stdout(io.StringIO()) as plan:
            run_session.main(["--dry-run"])
        components = [line.split(" -n ")[1].split()[0] for line in plan.getvalue().splitlines()
                      if "am start" in line]
        self.assertEqual(components, ["local.monitor.dual/.OverlayProbe"] * 2 +
                         ["local.monitor.dual/.Probe"] * 3)

    def test_dry_run_is_offline_and_does_not_disclose_transport(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "new"
            plan = subprocess.check_output([sys.executable, "-B", str(ROOT / "tools/dual_input/run_session.py"),
                "--dry-run", "--serial", "SECRET", "--a", "HW12", "--out", str(out),
                "--seconds", "30", "--rate", "160"]).decode()
            self.assertFalse(out.exists())
        self.assertNotRegex(plan, r"SECRET|settings put|service call|\bpush\b|[;>]|force-stop|logcat -c")
        self.assertIn("host_timing.py", plan)
        self.assertLess(plan.index("index_device.py"), plan.index("F0+overlay-canvas-display"))
        self.assertIn("普通模式", plan)
        self.assertNotRegex(plan, r"准星|F1|osd-diff")
        for stage in ("F0+overlay-canvas", "F0+overlay-gles", "F2-off", "F2-full", "F2-small", "restore"):
            self.assertIn("F0-to-" + stage + ".json", plan)
        self.assertIn("merak_delta.py diff", plan)
        self.assertIn("restore-display.json", plan)
        self.assertIn("probe.py compare", plan)
        starts = [line for line in plan.splitlines() if "am start" in line]
        self.assertEqual(len(starts), 5)
        for line, renderer in zip(starts[:2], ["canvas", "gles"]):
            self.assertNotIn("--es a ", line)
            self.assertIn("--es overlay full --es renderer " + renderer, line)
        for line, mode in zip(starts[2:], ["off", "full", "small"]):
            self.assertIn("--es a HW12", line)
            self.assertIn("--es overlay " + mode, line)
        self.assertTrue(all("--ei seconds 30" in line for line in starts))
        self.assertEqual(sum("--ef rate 160" in line for line in starts), 4)

    def test_game_mode_and_crosshair_are_separate_opt_ins(self):
        for crosshair in (False, True):
            with self.subTest(crosshair=crosshair), contextlib.redirect_stdout(io.StringIO()) as plan:
                args = ["--dry-run", "--mode", "game", "--skip-index"]
                run_session.main(args + (["--crosshair"] if crosshair else []))
                output = plan.getvalue()
                self.assertIn("游戏模式（准星关）", output)
                self.assertIn("手动恢复日常普通模式", output)
                self.assertIn("F0-to-F0+overlay-canvas.json", output)
                if not crosshair:
                    self.assertNotRegex(output, r"开启准星|F1|osd-diff")
                    continue
                diff = next(line for line in output.splitlines() if "probe.py osd-diff" in line)
                self.assertEqual([Path(p).name for p in diff.split("osd-diff ")[1].split()[:3]],
                                 ["F0-display.json", "F1-display.json", "F1-off-display.json"])
                for stage in ("F1", "F1-off"):
                    self.assertEqual(output.count("F0-to-" + stage + ".json"), 1)

    @mock.patch("run_session.subprocess.run")
    def test_defaults_and_invalid_selectors(self, run):
        with contextlib.redirect_stdout(io.StringIO()) as plan, mock.patch("builtins.input") as prompt:
            run_session.main(["--dry-run", "--skip-index"])
            prompt.assert_not_called()
        self.assertNotIn("index_device.py", plan.getvalue())
        self.assertIn("--ei seconds 45", plan.getvalue())
        self.assertNotIn("--ef rate", plan.getvalue())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            run_session.main(["--serial", "TEST", "--a", "HW9", "--crosshair"])
        for flag, value in (("--serial", "box;echo"), ("--a", "HW9>out"), ("--rate", "nan"), ("--seconds", "1")):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                run_session.main(["--dry-run", flag, value])
        run.assert_not_called()

    @mock.patch("builtins.input", return_value="y")
    @mock.patch("run_session.time.sleep")
    @mock.patch("run_session.subprocess.run")
    def test_session_local_reports_and_filtered_stage_logs(self, run, sleep, prompt):
        calls = []
        old = b"100.001 123 456 I MonitorDual: +2ms duration_s=99\n"
        done = (b"100.002 123 456 I MonitorDual: +45000ms timeout/complete A=true B_requested=false "
                b"B=false A_losses=0 callback_overlap_max_ms=0\n")
        current = (b"100.002 123 456 I MonitorDual: +3ms duration_s=45\n"
                   b"100.003 123 456 I MonitorDual: +4ms A tune com.private/SECRET view=1x1\n"
                   b"100.004 123 456 I MonitorDual: +5ms overlay=full posts=12 submit_fps=159.10 "
                   b"callback_ms_median/p95=6.100/7.200 draw_post_ms_median/p95=1.000/1.300\n")

        # Overlay statistics arrive one poll after the activity's completion line.
        tagged = iter([old, old + current] * 3 + [old, done, done + current] * 2 +
                      [old, done] + [old, done, done + current] * 2 + [old, old + current])

        def fake(cmd, **kwargs):
            self.assertFalse(kwargs.get("shell"))
            if "logcat" in cmd:
                calls.append(cmd)
                return mock.Mock(stdout=next(tagged))
            return mock.Mock(stdout=b"{}")

        run.side_effect = fake
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(sys, "platform", "win32"), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            run_session.main(["--serial", "SECRET", "--a", "HW9", "--out", folder,
                              "--mode", "game", "--crosshair"])
            self.assertNotIn("SECRET", output.getvalue())
            logs = list(Path(folder).glob("*.log"))
            self.assertEqual(len(logs), 9)
            for log in logs:
                data = log.read_text()
                self.assertNotRegex(data, "99|SECRET|private")
                self.assertIn("timeout/complete" if "F2-off" in log.name else "submit_fps=159.10", data)
            for name in ("host-timing.json", "compare.txt", "osd-diff.json", "F0-to-restore.json",
                         "F2-off-to-F2-full.json", "F2-off-to-F2-small.json"):
                self.assertTrue((Path(folder) / name).is_file())
        self.assertTrue(all(c[-2:] == ["-s", "MonitorDual:I"] for c in calls))

    def test_translucent_probe_manifest_and_renderer_contract(self):
        folder = ROOT / "tools/dual_input/android"
        manifest = ET.parse(folder / "AndroidManifest.xml")
        self.assertFalse(manifest.findall("uses-permission"))
        ns = "{http://schemas.android.com/apk/res/android}"
        app = manifest.find("application")
        themes = {a.get(ns + "name"): a.get(ns + "theme") for a in app.findall("activity")}
        self.assertEqual(app.get(ns + "theme"), "@android:style/Theme.Material.NoActionBar.Fullscreen")
        self.assertEqual(themes[".Probe"], app.get(ns + "theme"))
        self.assertEqual(themes[".OverlayProbe"], "@android:style/Theme.Translucent.NoTitleBar.Fullscreen")
        src = (folder / "Probe.java").read_text(encoding="utf-8")
        for part in ('option("renderer", "canvas")', 'option("format", "rgba8")',
                     'getFloatExtra("rate", 0)', 'if (!overlayOnly) open(false)',
                     "PixelFormat.RGBA_1010102", "FRAME_RATE_COMPATIBILITY_FIXED_SOURCE",
                     "Build.VERSION.SDK_INT >= 30", "display.getSupportedModes()",
                     "GLES20.glScissor", "GLES20.glClearColor(0, 0, 0, 0)", "EGL14.eglDestroySurface",
                     "root.getWidth() / mode.getPhysicalWidth()", "root.getHeight() / mode.getPhysicalHeight()"):
            self.assertIn(part, src)


def page(raw):
    raw = bytearray(raw)
    raw.extend(bytes(127-len(raw)))
    raw.append(-sum(raw) % 256)
    return bytes(raw)


def example(dp=False):
    base = bytearray(127)
    base[:12] = bytes.fromhex("00ffffffffffff0061a9b327")
    base[126] = 1
    timing = bytes.fromhex("01ff0e6f089f")
    if dp:
        display = bytes.fromhex("200905002a0006") + timing
        return page(base) + page(b"\x70" + display + bytes([-sum(display) % 256]))
    return (page(base) + page(bytes.fromhex("02031500e278026dd85dc40178806b020000c36521")) +
            page(bytes.fromhex("02030d00e82a00") + timing))


class TimingTests(unittest.TestCase):
    def test_override_and_dsc(self):
        r = edid.decode(example())
        self.assertEqual((r["base_extensions"], r["actual_extensions"]), (1, 2))
        self.assertEqual(r["type_x"][0]["nominal_hz"], 160)
        self.assertEqual(r["type_x"][0]["width"], 3840)
        self.assertEqual(r["hdmi_forum"][0]["max_frl_code"], 6)
        self.assertTrue(r["hdmi_forum"][0]["dsc_1p2"])

    def test_dp_separate_encoding(self):
        r = edid.decode(example(True))
        self.assertEqual(r["type_x"][0]["height"], 2160)
        self.assertEqual(r["type_x"][0]["nominal_hz"], 160)
        self.assertEqual(r["hdmi_forum"], [])

    def test_reject_truncation_and_bad_checksum(self):
        for data in [example()[:256], example()[:-1]+b"\x00", example()[:90]]:
            with self.assertRaises(ValueError):
                edid.decode(data)

    def test_decode_all_numbers_both_roles(self):
        for role in "AB":
            for n in range(16384):
                value = 2*n + int(role=="B")
                value += (bin(value).count("1")%2)*32768
                strip = sum(([200, 60] if value & (1<<j) else [60, 200] for j in range(16)), [])
                self.assertEqual(optical.decode(strip, role), n)
        self.assertIsNone(optical.decode(strip, "A"))
        self.assertIsNone(optical.decode(strip[1::-1]+strip[2:], "B"))
        self.assertIsNone(optical.decode([120]*32, "A"))

    def test_wrap_invalid_freeze(self):
        r = optical.measure([16383, 0, 0, None, 3, 7, 7, 7], 480)
        self.assertEqual((r["invalid"],r["changes"],r["step_one"],r["other_steps"],
                          r["longest_equal_run"]), (1, 2, 1, 1, 3))
        self.assertIsNone(optical.measure([None]*100, 480)["observed_changes_per_s"])


class HostTests(unittest.TestCase):
    def test_distinguishes_desktop_from_active_signal(self):
        import ctypes as ct
        import host_timing as ht
        self.assertEqual([ct.sizeof(x) for x in (ht.PATH, ht.MODE, ht.Signal)], [72, 64, 48])
        path = ht.PATH()
        path.mode, path.src_mode = 1, 0
        src, dst = ht.MODE(), ht.MODE()
        src.type, dst.type = 1, 2
        size = (ht.U32 * 2)(1920, 1080)
        src.pad[:8] = bytes(size)
        data = ht.Signal(width=3840, height=2160, vn=160000, vd=1001)
        dst.pad[:] = bytes(data)
        result = ht.describe(path, [src, dst])
        self.assertEqual(result["active"], [3840, 2160])
        self.assertEqual(result["desktop"], [1920, 1080])
        self.assertAlmostEqual(result["signal_hz"], 159.84016, places=4)
        self.assertIsNone(result["path_hz"])
        path.mode = 0xffffffff
        self.assertNotIn("active", ht.describe(path, [src, dst]))
