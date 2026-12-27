#!/usr/bin/env python3
"""补充 Monitor 的只读差分采样。Python 3.8+，仅标准库，使用已经授权的 adb 连接。
没有自动连接、设置写入、调谐、输入注入、屏幕抓取或原始按键读取。
依据 TCLOpenSource/mt9653 85db067e 的属性实现选择文件，未在 32U 上验证。
没有读数时不把它折算成零。一个快照内的不同文件由系统依次读取。
"""
import argparse
import datetime
import json
from pathlib import Path
import re
import subprocess
import time

SCHEMA = "merak-delta/1"
BASE = "/sys/devices/platform/"
DIR = re.compile(re.escape(BASE) + r"(?:[a-zA-Z0-9_@][a-zA-Z0-9,.:_+@-]*/){1,4}mtk_dbg")
DISCOVER = "ls -d " + " ".join(BASE + "*/"*n + "mtk_dbg" for n in range(1,5))
KMS = {"debug_info", "blend_hw_version", "frame_sync_status", "output_frame_rate",
       "panel_out_model", "mtk_drm_capability_GOP_Num", "mtk_drm_capability_GOP_Dual",
       "mtk_drm_capability_GOP_ENGINE", "mtk_drm_capability_GOP_VOP_PATH"}
KMS.update("mtk_drm_capability_GOP%d_%s" % (i,k) for i in range(5)
           for k in ("TransColor","BlendXcIp","CSC","HDRMode","AFBC_Width"))
SRC = {"src_data_sync_port_num", "active_port", "ipdma_count", "hdmi_count",
       "discrete_buffer_mode_support", "color_fmt_support", "color_fmt_recommend",
       "dscl_scaling_cap", "crop_align", "video_device_num"}
DYNAMIC = {"debug_info", "frame_sync_status", "output_frame_rate", "active_port"}
# 只读主机看到的物理树、速率、设备类与端口角色，不读取序列号、字符串描述符和输入事件。
USB = r'''
for d in /sys/bus/usb/devices/*; do
    [ -f "$d/idVendor" ] || continue
    printf 'dev %s' "${d##*/}"
    for n in idVendor idProduct speed bDeviceClass; do
        v=$(cat "$d/$n" 2>/dev/null) || v=?
        printf ' %s' "$v"
    done
    printf '\n'
done
for n in /sys/class/typec/port*/data_role /sys/class/typec/port*/power_role /sys/class/usb_role/*/role; do
    [ -f "$n" ] || continue
    v=$(cat "$n" 2>/dev/null) || v=?
    printf 'role %s %s\n' "$n" "$v"
done
printf 'end\n'
'''.strip()


def decode_debug(s):
    # 老版画面 debug_info 是十六进制，且有两段不同列号和重复的 postfillEnable。
    # 只认表头后的等长行。使用显式列号，保留原文。绝不把非零列数当作活动窗口数。
    result, cols, section = {}, [], None
    for line in s.splitlines():
        if "|" not in line:
            continue
        label, *parts = (p.strip() for p in line.split("|"))
        if parts and not parts[-1]:
            parts.pop()
        if not parts or any(not re.fullmatch(r"[a-fA-F0-9]{1,16}", p) for p in parts):
            if label in ("Video plane type", "Video window"):
                section = None
            continue
        if label in ("Video plane type", "Video window"):
            cols = [str(int(p,16)) for p in parts]
            section = label if len(set(cols)) == len(cols) else None
            continue
        if section and len(parts) == len(cols) and label:
            key = section + "/" + label
            if key in result:
                key += "#2"
            result[key] = dict(zip(cols, [int(x,16) for x in parts]))
    return result


def decode_map(s):
    return [[int(p) for p in row.split()] for row in s.splitlines()
            if re.fullmatch(r"\s*\d{1,9}\s+\d{1,9}\s+\d{1,9}\s*", row)]


def decode_usb(s):
    devices, roles = {}, {}
    for row in s.splitlines():
        m = re.fullmatch(r"dev (usb\d+|\d+-[.\d]+) ([0-9A-Fa-f?]+) ([0-9A-Fa-f?]+) ([0-9.?]+) ([0-9A-Fa-f?]+)", row)
        if m:
            node, vid, pid, rate, device_class = m.groups()
            devices[node] = dict(vid_pid=vid+":"+pid, speed=rate, device_class=device_class)
        r = re.fullmatch(r"role (/sys/class/(?:typec|usb_role)/[.\w:@,+-]+/(?:data_role|power_role|role)) ([-\w?\[\] ]+)", row)
        if r:
            roles[r[1]] = r[2]
    return {"devices":devices or None, "roles":roles or None}


def choose(names):
    # 拒绝只凭 debug_info 这个通用名字去读未知设备。只取同时有显示证据的分组。
    selected = set()
    if "frame_sync_status" in names or any(n.startswith("mtk_drm_capability_") for n in names):
        selected.update(names & KMS)
    if "src_data_sync_port_num" in names or {"ipdma_count","active_port"} <= names:
        selected.update(names & SRC)
    return sorted(selected)


def shell_reader(serial, adb):
    if not re.fullmatch(r"[A-Za-z0-9_.:\[\]-]+",serial):
        raise ValueError("invalid adb selector")
    def read(command, partial=False):
        p = subprocess.run([adb, "-P", "5037", "-s", serial, "shell", command],
                           capture_output=True, timeout=15, check=False)
        s = p.stdout.decode("utf-8","replace").strip()
        if p.returncode and not (partial and s):
            err = (s + p.stderr.decode("utf-8","replace")).lower()
            raise RuntimeError(next((q for q in ("permission denied","no such file","unauthorized",
                                                  "offline","not found") if q in err), "adb error"))
        if not s or re.match(r"(?i)(error:|securityexception|permission denial)", s):
            raise RuntimeError("empty or unavailable")
        return s
    return read


def snapshot(read, samples, interval):
    start = time.monotonic()
    out = dict(schema=SCHEMA, utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
               groups={}, static={}, samples=[], errors={})
    def get(k, cmd, partial=False):
        try:
            return read(cmd, partial)
        except (RuntimeError,subprocess.TimeoutExpired) as exc:
            out["errors"][k] = str(exc) if isinstance(exc,RuntimeError) else "timeout"
            return ""
    def node(path, key):
        name = path.rsplit("/",1)[-1]
        if name not in KMS | SRC or not DIR.fullmatch(path.rsplit("/",1)[0]):
            raise ValueError("not allowlisted")
        raw = get(key, "cat " + path)
        if not raw:
            return None
        item = {"raw":raw[:8192]}
        if name == "debug_info":
            item["reference_hex"] = decode_debug(raw) or None
        if name == "src_data_sync_port_num":
            item["possible_src_data_sync"] = decode_map(raw) or None
        return item

    found = get("discover",DISCOVER,True)
    dynamic = []
    for d in sorted({v.strip() for v in found.splitlines() if DIR.fullmatch(v.strip())}):
        names = set(get(d,"ls -1 " + d).split())
        selection = choose(names)
        if not selection:
            continue
        out["groups"][d] = selection
        for name in selection:
            path = d + "/" + name
            if name in DYNAMIC:
                dynamic.append(path)
            else:
                out["static"][path] = node(path,path)
    if not out["groups"]:
        out["errors"]["groups"] = "no matching visible display group; support unknown"
    out["usb"] = decode_usb(get("usb",USB))
    for i in range(samples):
        mark = round(time.monotonic()-start,4)
        values = {p:node(p, str(i)+" "+p) for p in dynamic}
        out["samples"].append(dict(start_s=mark, end_s=round(time.monotonic()-start,4),
                                   readings=values))
        if i+1 < samples and dynamic:
            time.sleep(interval)
        if not dynamic:
            break
    return out


def compare(a,b):
    if a.get("schema") != SCHEMA or b.get("schema") != SCHEMA:
        raise ValueError("unsupported format")
    def flatten(s):
        out = {"usb":s["usb"]}
        for path, item in s["static"].items():
            out[path] = item and item["raw"]
        for sample in s["samples"]:
            for path, item in sample["readings"].items():
                val = item and item["raw"]
                dst = out.setdefault(path,[])
                if val not in dst:
                    dst.append(val)
        return out
    x,y = flatten(a),flatten(b)
    return dict(note="Distinct readings only. Null or missing means unknown; no latency inference.",
                errors=[a["errors"],b["errors"]],
                changed={p: [x.get(p),y.get(p)] for p in sorted(set(x)|set(y))
                         if p not in x or p not in y or x[p]!=y[p]})


def self_test():
    d = BASE + "mediatek-drm-tv-kms/mtk_dbg"
    s = BASE + "soc/1234.src/mtk_dbg"
    rows = ("Video plane type | 0 | 1 |\n  old_layer | 1 | a |\n"
            "Video window | 0 | a |\n rwdiff | 0 | 1 |\n disp W | f00 | 780 |\n"
            "bad | 42 |\n  src_h | xyz | 10 |")
    values = {DISCOVER:d+"\n"+s+"\n"+d+";echo NO\n"+d+"/../mtk_dbg",
              "ls -1 "+d:"frame_sync_status\ndebug_info\npanel_Backlight_off\nmain_video_pixel_mute",
              "ls -1 "+s:"src_data_sync_port_num\nactive_port",
              "cat "+d+"/debug_info":rows, "cat "+d+"/frame_sync_status":"lock flag = 1",
              "cat "+s+"/src_data_sync_port_num":"1 2 3\n2 3 4\nwrong",
              USB:"dev 1-2.3 1234 abcd 480 00\nrole /sys/class/typec/port0/data_role [host] device\nend"}
    def fake(cmd,partial=False):
        if cmd == "cat "+s+"/active_port":
            raise RuntimeError("permission denied")
        return values[cmd]
    a=snapshot(fake,2,0)
    assert len(a["groups"]) == 2 and len(a["errors"]) == 2
    assert a["usb"]["devices"]["1-2.3"]["speed"] == "480"
    assert a["usb"]["roles"]["/sys/class/typec/port0/data_role"] == "[host] device"
    assert a["static"][s+"/src_data_sync_port_num"]["possible_src_data_sync"] == [[1,2,3],[2,3,4]]
    x=a["samples"][0]["readings"][d+"/debug_info"]["reference_hex"]
    assert x["Video window/disp W"] == {"0":3840,"10":1920} and len(x) == 3
    assert not choose({"debug_info","panel_Backlight_on"})
    assert not compare(a,a)["changed"]
    values["cat "+d+"/debug_info"]=rows.replace("rwdiff | 0","rwdiff | 1")
    assert set(compare(a,snapshot(fake,1,0))["changed"]) == {d+"/debug_info"}
    print("PASS synthetic adb only")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    modes.add_parser("self-test")
    q = modes.add_parser("snap")
    q.add_argument("--serial", required=True)
    q.add_argument("--adb", default="adb")
    q.add_argument("--samples", type=int, default=3)
    q.add_argument("--interval", type=float, default=0.5)
    q.add_argument("output", type=Path)
    q = modes.add_parser("diff")
    q.add_argument("files", type=Path, nargs=2)
    args=p.parse_args()
    try:
        if args.mode == "self-test":
            self_test()
        elif args.mode == "diff":
            print(json.dumps(compare(*(json.loads(z.read_text(encoding="utf8"))
                                       for z in args.files)), indent=2))
        else:
            if not (1<=args.samples<=30 and 0.1<=args.interval<=60):
                p.error("samples 1..30, interval 0.1..60")
            if args.output.exists():
                p.error("output exists")
            info = snapshot(shell_reader(args.serial,args.adb),args.samples,args.interval)
            with args.output.open("x",encoding="utf8") as f:
                json.dump(info,f,indent=2)
            print("display groups:",len(info["groups"]),"errors:",len(info["errors"]))
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
