# Windows 画质工具使用指南

[返回项目首页](../README.md) · [日常操作](#日常操作) · [故障排查](#故障排查) · [进阶与诊断](#进阶与诊断)

## 开始使用

### 1. 准备环境

1. 使用 Windows 10 1709 或更新版本，或 Windows 11。安装 Python 3.8 及以上版本，确保命令行能找到 `pythonw.exe`。
2. 安装 [Android SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)。将工具目录加入 `PATH`，或将 `adb.exe` 和 `AdbWin*.dll` 放在 `启动.vbs` 旁边。
3. 让电脑和显示器连接同一局域网。在显示器的 **设置 → 账号与安全** 里打开 **ADB 调试**。首次连接时在显示器上允许授权。

### 2. 解压并启动

1. [下载 main 的 ZIP](https://github.com/Xinan8694/Monitor/archive/refs/heads/main.zip)，解压到固定目录。保留 `启动.vbs` 和完整的 [app 文件夹](../app/)。
2. 打开 [app/hdrosd.py](../app/hdrosd.py)，将顶部的 `MONITOR_IP` 改成显示器的实际地址，默认值为 `192.168.5.25`。不清楚地址时可用[扫描命令](#进阶与诊断)。
3. 双击 **`启动.vbs`**。程序会尝试为当前用户注册开机自启，启动后常驻 Windows 通知区域。将鼠标悬停在托盘图标上，查看模式、分区控光和亮度。

默认寄存器配置针对 Redmi G Pro 32U。其他型号或固件可能不同，请先核实兼容性。

<details>
<summary>更新、移动程序与 Windows 发布者提示</summary>

从托盘右键退出旧版，再解压并启动新版。单实例机制会阻止两份程序同时运行。新版启动后会尝试更新自启路径，确认可用后再删除旧目录。启动脚本禁用 Python 字节码缓存，旧版留下的 `__pycache__` 可在退出后删除。

若 Windows 提示“未知发布者”，请先核实文件来源。确认可信后，可在 ZIP 属性中选择“解除锁定”再解压，或在提示窗口取消“打开此文件前总是询问”。不要对来源不明的文件解除锁定。

</details>

## 日常操作

### 托盘

| 图标 | Windows 状态 | 默认分区控光 |
| :---: | --- | --- |
| `SDR` | 标准动态范围 | 关 |
| `HDR` | 高动态范围 | 高 |
| `?` | 暂时无法确定 | 暂停写入 |

**托盘图标显示 Windows 的模式。** 要确认显示器是否已同步，请悬停查看寄存器回读值。右键选择 **退出** 可关闭程序。

HDR 联动只调整分区控光。色域请在显示器 OSD 中手动设置，SDR 配合 Windows「自动管理应用的颜色」时建议选择「自动」。

### 调节亮度

按 `Alt + ↑` 增加 5，按 `Alt + ↓` 降低 5。主屏底部会显示亮度和进度条，不抢焦点，约 1.8 秒后消失。

有最近确认值时，屏幕提示和托盘会先显示预计亮度，再用回读值校正。回读不会重新弹出已经消失的提示。无法确认时会提示“未确认”，没有可用的初始值时程序不会猜测亮度。

## 故障排查

### 程序打不开或托盘没有图标

- 确认命令行能找到 `pythonw.exe`，并检查 `启动.vbs` 旁的 `app/` 是否包含 `hdrosd.py`、`tray_icon.py` 和 `MtkDirectTool.jar`。
- 检查通知区域的隐藏图标，确认旧实例已经退出。刚登录或 Explorer 重启后请稍等。移动过程序时，从新目录启动一次以更新自启路径。

### 图标显示 `?`，或显示器没有同步

- 确认 Windows 能识别目标屏幕的 HDR 状态。多屏时程序默认匹配设备路径中的 `XMI`。如果接入了多台小米显示器，请在 `app/hdrosd.py` 中将 `MONITOR_MATCH` 改成能唯一匹配目标的片段。
- 检查显示器 IP、局域网、ADB 调试及首次授权。显示器重启后可能需要重新打开 ADB 调试。确认 `app/MtkDirectTool.jar` 仍在原位。

### 快捷键或亮度不正常

- 检查其他程序是否占用了 `Alt + ↑` 或 `Alt + ↓`。快捷键注册失败会写入日志。若亮度显示“未确认”，请检查 ADB、网络和显示器状态。
- 若响应较慢，查看日志中的“等待工作线程”“等待设备锁”和“写入及回读耗时”，区分排队与设备通信耗时。

### 查看日志

在资源管理器地址栏输入 `%LOCALAPPDATA%\hdrosd.log`。日志达到约 1 MB 后轮转，保留一个 `hdrosd.log.1` 备份。分享前请检查其中的本机信息。

## 进阶与诊断

在仓库根目录打开 Windows 命令提示符。前两条命令与托盘程序共用独立的 ADB 服务，建议先从托盘退出。按需选择一条运行。

```bat
REM 扫描同网段可连接的显示器，不会保存 IP 配置
python -B app\hdrosd.py --discover

REM 根据当前 Windows HDR 状态执行一次同步，可能写入分区控光
python -B app\hdrosd.py --once

REM 从命令行启动常驻程序
pythonw.exe -B app\hdrosd.py
```

在 `app/hdrosd.py` 顶部可修改 `SDR = 0` 和 `HDR = 3`。分区控光取值为 `0 关`、`1 低`、`2 中`、`3 高`。

## 后台行为与限制

<details>
<summary>刷新间隔、连续调节、断线恢复与显示缩放</summary>

- 程序约每 250 毫秒检查一次 Windows HDR 状态，变化稳定 0.5 秒后才尝试同步。正常连接时约每 4 秒读取一次显示器寄存器。从显示器菜单调节背光后，程序要等下次读数才能更新。
- 连续按键会逐次限制在 1–100 再合并处理。待处理的亮度请求优先于后台刷新和 HDR 同步，已经开始的设备操作无法中断。
- 断线或全部寄存器不可读时，重试间隔从约 5 秒逐步增加至最多 60 秒，必要时重新部署显示器端工具。忙碌或断线时刷新会变慢。
- 监测、亮度和托盘提示线程遇到异常时会记录并尝试继续。开机或 Explorer 重启后若图标添加失败，程序也会重试。实际恢复情况取决于 Windows、网络和显示器固件。
- 正常退出会关闭本程序的 ADB 服务，保留默认端口上的服务。强制结束进程时可能残留子进程。
- 托盘和屏幕提示使用启动时的系统 DPI。托盘采用白色文字，宽度可能与 Windows 输入法的 `ENG` 不同。更改缩放或主屏后若显示异常，请重启程序。

</details>

## 工作原理与致谢

Windows 工具使用 Python 标准库和 Win32 API。通过 `DisplayConfigGetDeviceInfo` 读取 Advanced Color 状态，优先采用 `GET_ADVANCED_COLOR_INFO_2` 的 `activeColorMode`。老系统根据启用标志和强制广色域标志判断 HDR，避免将 SDR 下的自动颜色管理误判为 HDR。多屏目标不明确或状态未知时，程序暂停 HDR 联动写入。

程序通过无线 ADB 写入 MTK 寄存器及对应 Android 设置，发送画质刷新广播，并在写入前后检查 HDR 状态。同步是否成功以寄存器回读为准。调节背光使用 `g_disp__disp_back_light`，画面黑电平寄存器 `g_video__brightness` 保持不变。

寄存器辅助工具 `app/MtkDirectTool.jar` 来自 [HanHan666666/redmi-g-pro-27u-monitorswitch](https://github.com/HanHan666666/redmi-g-pro-27u-monitorswitch)（MIT），该项目注明原始来源为 [YiHoooong/Mimonitor_Toolbox](https://github.com/YiHoooong/Mimonitor_Toolbox)。缺少此工具时，仅写入 Android 设置无法确认同步成功。

感谢 [ViceHUD-TV](https://github.com/vyouweiyou/ViceHUD-TV) 提供同型号视频叠字案例，以及 [XHFlow](https://github.com/XHFO/XHFlow) 提供输入源与显示环境的参考实现。
