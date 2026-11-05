# HDR OSD 联动

Windows HDR 开关变化时，自动同步 Redmi G Pro 32U 的两项显示器设置：

| Windows HDR | 色域 | 分区控光 |
|---|---|---|
| 关闭 | sRGB | 关 |
| 开启 | 自动 | 高 |

程序没有主面板或自动跟随开关：自动跟随和当前用户开机自启都在后台固定开启。托盘图标用白色 Segoe UI 字体显示 **SDR**、**HDR**；状态暂时无法确认时显示同字号的 **?**。图标按 Windows 当前 DPI 和通知区域尺寸动态绘制，以 4K、150% 缩放为参考，优先使用正常字宽，必要时轻微收窄（HDR 可额外收窄一档以争取更大字高），使用略粗的字体直接绘制，尝试在不裁切的情况下加宽字形，并以整像素调整垂直位置，避免缩放造成模糊。系统 ENG 是更宽的区域，托盘图标无法保证与其完全同宽同高。悬停提示只显示当前模式、分区控光和从 `g_disp__disp_back_light` 实际寄存器读到的背光值（1–100）；不会把 `g_video__brightness`（画面黑色级别）误当成背光。按 **Alt+↑ / Alt+↓** 可每次将背光增减 5。

## 准备

1. Windows 10 1709+ / 11，安装 Python 3.8+。
2. 显示器联网并与电脑处于同一局域网；在显示器上打开 **设置 → 账号与安全 → ADB 调试**，首次连接时选择「始终允许」。
3. 电脑上安装 Android platform-tools，确保 `adb.exe` 和 `AdbWin*.dll` 在 PATH 中，或放在程序目录。
4. 显示器 IP 固定为 `192.168.5.25`；如网络配置有变，再修改 `hdrosd.py` 顶部 `MONITOR_IP`。档位常量为 `SDR = (3, 0)` / `HDR = (0, 3)`，格式是 `(色域, 控光)`。

## 启动与托盘操作

双击 `启动.vbs`，或运行：

```bat
pythonw.exe hdrosd.py
```

首次启动会为当前 Windows 用户注册开机自启，之后自动连接显示器并跟随 HDR。开机自启固定开启，不在托盘中提供开关。设备暂不可用时会自动重试：连接失败后间隔逐步从 5 秒延长至最多 60 秒；已连接时每 4 秒回读一次寄存器。HDR 状态每 250 毫秒检查一次，并需稳定 0.5 秒才触发配置切换。

托盘悬停提示格式为 `SDR  分区控光:关  亮度:XX`（HDR 时显示 HDR，未知时显示 `?`）；右键菜单只有“退出”。按 **Alt+↑** / **Alt+↓** 可每次增加 / 降低 5 个背光单位，范围限制在显示器支持的 1–100；按键时主屏幕底部会立即显示不抢焦点的亮度提示和进度条：有最近确认值时先显示按键计算出的预计值，回读确认后更新为实际值（预计值未必已在显示器生效）；无法确认时显示“未确认”。没有可用的初始值时等待回读，不猜测亮度。提示约 1.8 秒后自动消失。快捷键立即交给独立线程处理，优先使用最近一次确认的背光值计算目标，并只写入、回读 `g_disp__disp_back_light`；如果同时通过显示器菜单等外部方式修改亮度，最多等下次状态刷新（通常 4 秒）后快捷键才会以新值为基准。单实例运行可避免登录启动与手动启动重复运行。程序只使用 Python 标准库和 Win32 API，不加载 Tkinter 或第三方 UI 框架；常驻时使用监测线程和独立的快捷键处理线程，正常进程优先级保持默认，不会为了提高轮询优先级而占用前台应用资源。程序使用独立 ADB server（5038 端口），正常退出会结束本程序的 ADB 客户端并关闭该 server，不影响其他工具默认使用的 5037 端口。Windows Job Object 会尽力在进程被强制结束时终止其 ADB 子进程；任务管理器强杀时，任何应用层清理都不能保证在所有系统配置下执行。日志位于 `%LOCALAPPDATA%\hdrosd.log`。

也可用 `python hdrosd.py --discover` 诊断局域网内的显示器，或用 `python hdrosd.py --once` 按当前可明确读取的 Windows HDR 状态执行一次同步；HDR 状态未知时命令会安全退出，不会猜作 SDR。

色域值：0 自动 / 3 sRGB / 4 AdobeRGB / 5 BT.2020 / 6 DCI-P3 / 7 BT.709；分区控光值：0 关 / 1 低 / 2 中 / 3 高。色域“自动”(0)由显示器固件按输入信号决定，不代表固定色彩空间。

## 原理与核验

程序使用 `DisplayConfigGetDeviceInfo` 读取 Windows 当前 HDR enabled 标志；状态不明或多屏目标不确定时不写入。通过无线 ADB 直写 MTK 寄存器和对应 Android settings，再发送画质刷新广播。写入前后都会检查 HDR 状态；只有 MTK 寄存器实际回读值匹配目标，才显示为同步成功。寄存器以一次 `batchGet` 批量读取，状态不一致会自动退避重试。

`MtkDirectTool.jar`（约 5 KB）是寄存器读写 helper，来自 [HanHan666666/redmi-g-pro-27u-monitorswitch](https://github.com/HanHan666666/redmi-g-pro-27u-monitorswitch)（MIT；其 README 说明原出自 [YiHoooong/Mimonitor_Toolbox](https://github.com/YiHoooong/Mimonitor_Toolbox)）。请保留它与 `hdrosd.py` 在同一目录；缺少 helper 时不会把仅写入 Android settings 冒充为同步成功。

## 出问题

- 托盘显示 ADB 未连接：确认显示器 ADB 调试已打开、网络可达且首次授权已允许；检查 `adb.exe` 是否在 PATH。
- 快捷键响应慢：在 `%LOCALAPPDATA%\\hdrosd.log` 中查看“等待工作线程”“等待设备锁”和“写入及回读耗时”，以区分排队、后台设备操作和 ADB/显示器处理延迟。
- 寄存器未读取：确认 `MtkDirectTool.jar` 与脚本在同一目录，并查看 `%LOCALAPPDATA%\hdrosd.log`。
- 多屏时 HDR 状态未知：默认按 EDID 中的 `XMI` 选择目标屏；若连接多个小米显示器，可把 `MONITOR_MATCH` 改为目标型号片段。
- 显示器重启后若 ADB 调试服务关闭，请在显示器端重新打开。
