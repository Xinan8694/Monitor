# HDR OSD 联动

Windows HDR 开关一变，自动把 Redmi G Pro 32U 的两项设置切过去：

| HDR | 色域 | 分区控光 |
|---|---|---|
| 关 | sRGB | 关 |
| 开 | 自动 | 高 |

**其它设置一律不碰**。就一个 [`hdrosd.py`](hdrosd.py)，纯标准库；托盘常驻，没有界面、没有设置窗口。

## 准备

1. Windows 10 1709+ / 11，装 Python 3.8+。
2. 显示器联网，和电脑同一局域网；在显示器上打开 **设置 → 账号与安全 → ADB 调试**，第一次连接会弹授权，选「始终允许」。
3. 电脑上有 `adb`（Android platform-tools 里的 `adb.exe` + 两个 `AdbWin*.dll`），放进 PATH 或程序目录。
4. 改 `hdrosd.py` 顶部的 `MONITOR_IP`（留空会自动扫一次局域网）、`ADB`（如果需要）。档位在 `SDR` / `HDR` 两行。

## 跑

```bat
python hdrosd.py --discover     :: 找显示器 IP（不确定就先跑这个）
python hdrosd.py --once         :: 按当前 HDR 状态写一次，去 OSD 看一眼
双击 启动.vbs                   :: 托盘常驻（或 pythonw hdrosd.py）
```

托盘右键只有「立即同步」「退出」，双击图标也是立即同步。想开机自启：把 `启动.vbs` 的快捷方式丢进
`shell:startup`。日志在 `%LOCALAPPDATA%\hdrosd.log`。

想换档位就改常量：`SDR = (3, 0)` / `HDR = (0, 3)`，格式 `(色域, 控光)`：

- 色域：0 自动 / 3 sRGB / 4 AdobeRGB / 5 BT2020 / 6 DCI-P3 / 7 BT709
- 控光：0 关 / 1 低 / 2 中 / 3 高

## 原理（两句）

DDC/CI 不含色域和分区控光，只能走显示器内置系统的无线 ADB。用
`DisplayConfigGetDeviceInfo` 读 Windows HDR，状态翻转后等 1.5 秒，再通过 `adb shell`
直写两个 MTK 寄存器 + 写 4 个 Android settings 键 + 发一次画质刷新广播，最后回读确认。
只在翻转时写，失败下一轮重试。

`MtkDirectTool.jar`（5 KB）是直写寄存器用的 helper，来自
[HanHan666666/redmi-g-pro-27u-monitorswitch](https://github.com/HanHan666666/redmi-g-pro-27u-monitorswitch)（MIT，
其 README 说明原出自 [YiHoooong/Mimonitor_Toolbox](https://github.com/YiHoooong/Mimonitor_Toolbox)）。
第一次连接会 push 到显示器缓存。**没有使用那些工具箱的程序代码**。不想带这个文件就把它删掉，
程序会退化成只写 settings（这台固件上可能只改菜单数字、不改实际画面）。

## 出问题

- 连不上：确认 ADB 调试开关、同一局域网、首次授权；IP 变了就改 `MONITOR_IP` 或重跑 `--discover`。
- 写了没变化：确认 `MtkDirectTool.jar` 和 `hdrosd.py` 在同一目录，看 `%LOCALAPPDATA%\hdrosd.log`。
- 多屏：默认按 EDID 里的 `XMI` 选屏，两块都是小米时改 `MONITOR_MATCH` 为具体型号片段。
- 显示器重启后 ADB 可能被关掉，重新打开即可。
