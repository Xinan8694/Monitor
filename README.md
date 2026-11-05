# HDR OSD 联动

Windows HDR 开关一变，自动把 Redmi G Pro 32U 的两项设置切过去：

| HDR | 色域 | 分区控光 |
|---|---|---|
| 关 | sRGB | 关 |
| 开 | 自动 | 高 |

**其它设置一律不碰**。[`hdrosd.py`](hdrosd.py) 使用 Python 标准库 Tkinter 提供一个小状态面板：显示 Windows HDR 状态、ADB 连接、显示器色域/分区控光的 MTK 寄存器实读值，并提供“读取实际状态”和“立即同步”按钮。默认勾选 HDR 切换时自动同步。

## 准备

1. Windows 10 1709+ / 11，装 Python 3.8+。
2. 显示器联网，和电脑同一局域网；在显示器上打开 **设置 → 账号与安全 → ADB 调试**，第一次连接会弹授权，选「始终允许」。
3. 电脑上有 `adb`（Android platform-tools 里的 `adb.exe` + 两个 `AdbWin*.dll`），放进 PATH 或程序目录。
4. 改 `hdrosd.py` 顶部的 `MONITOR_IP`（留空会自动扫一次局域网）、`ADB`（如果需要）。档位在 `SDR` / `HDR` 两行。

## 跑

```bat
python hdrosd.py --discover     :: 找显示器 IP（不确定就先跑这个）
python hdrosd.py --once         :: 按当前 HDR 状态写一次，去 OSD 看一眼
双击 启动.vbs                   :: 打开可见状态面板并自动监测
```

双击 `启动.vbs` 会打开状态面板；点窗口关闭或“退出并清理”会结束本程序启动的 ADB 客户端，并关闭本程序专用的 ADB server（5038 端口，不影响其他工具的默认 5037 server）。想开机自启：把 `启动.vbs` 的快捷方式丢进 `shell:startup`。日志在 `%LOCALAPPDATA%\hdrosd.log`。面板读的是 MTK 寄存器的实际回读值；仅 Android settings 写入成功不再算作同步成功。

想换档位就改常量：`SDR = (3, 0)` / `HDR = (0, 3)`，格式 `(色域, 控光)`：

- 色域：0 自动 / 3 sRGB / 4 AdobeRGB / 5 BT2020 / 6 DCI-P3 / 7 BT709
- 控光：0 关 / 1 低 / 2 中 / 3 高

## 原理（两句）

DDC/CI 不含色域和分区控光，只能走显示器内置系统的无线 ADB。用
`DisplayConfigGetDeviceInfo` 每 250 毫秒检测 Windows HDR，状态翻转后短等 0.5 秒，再通过 `adb shell`
直写两个 MTK 寄存器 + 写 4 个 Android settings 键 + 发一次画质刷新广播，最后回读确认。
面板每 250 毫秒检查 Windows HDR 状态，寄存器状态每 4 秒刷新一次；检测到 HDR 翻转后短等 0.5 秒并自动同步。两个 MTK 寄存器通过一次 batchGet 批量回读，不能确认就明确显示未确认。JNI 回读思路参考 [YiHoooong/Mimonitor_Toolbox](https://github.com/YiHoooong/Mimonitor_Toolbox/releases/tag/v2.9.2)。

`MtkDirectTool.jar`（5 KB）是直写寄存器用的 helper，来自
[HanHan666666/redmi-g-pro-27u-monitorswitch](https://github.com/HanHan666666/redmi-g-pro-27u-monitorswitch)（MIT，
其 README 说明原出自 [YiHoooong/Mimonitor_Toolbox](https://github.com/YiHoooong/Mimonitor_Toolbox)）。
第一次连接会 push 到显示器缓存。桌面界面仍是本项目的小面板，寄存器回读协议参考上述项目。请保留此文件；缺少 helper 时程序会明确报错，不会把 settings-only 写入冒充为成功。

## 出问题

- 连不上：确认 ADB 调试开关、同一局域网、首次授权；IP 变了就改 `MONITOR_IP` 或重跑 `--discover`。
- 写了没变化：确认 `MtkDirectTool.jar` 和 `hdrosd.py` 在同一目录，看 `%LOCALAPPDATA%\hdrosd.log`。
- 多屏：默认按 EDID 里的 `XMI` 选屏，两块都是小米时改 `MONITOR_MATCH` 为具体型号片段。
- 显示器重启后 ADB 可能被关掉，重新打开即可。
