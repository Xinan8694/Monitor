"""Fixtures are synthetic unless they explicitly read the project's bundled helper."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/dual_input"))
import edid
import firmware
import index_device
import optical
import probe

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
        if command == "dumpsys tv_input":
            return TV
        if command == "getprop ro.product.unique":
            return "sensitive-MTK9655-SECRET"
        if command.startswith("pm path"):
            return "package:/data/app/local.apk"
        if command.startswith("stat"):
            return "13"
        raise RuntimeError("unavailable")


class ProbeTests(unittest.TestCase):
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
        self.assertEqual(run.call_count, 2)
        self.assertIn("dex", result[index_device.FIXED[0]])
        self.assertFalse(Path(run.call_args.args[0][-1]).exists())

    def test_jar_is_not_a_dex(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/"example.jar"
            with zipfile.ZipFile(f, "w") as z:
                z.writestr("TV.class", b"\0queryConflict_native\0")
            self.assertIn("queryConflict_native", firmware.index(f)["jvm_names_only"]["TV.class"])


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
