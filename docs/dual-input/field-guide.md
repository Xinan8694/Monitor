# 实机手册

[当前进度](README.md) · [编号对照](hardware.md) · [读数陷阱](deep-dive.md)

## 1. 留下原厂基线 F0

**所有命令都在副机 B 或独立调试机的 Windows CMD 里运行。** 主机 A 只接 DP，播放已有的可暂停、持续运动的非受保护内容。B 接 HDMI 1，显示另一组独立动画。先用固定刷新、SDR、1080p60 排除高速链路干扰。记录显示器 OSD 和系统自带显示设置中能看到的时序、位深及色度。

在仓库根目录用 Python 3.8+ 和已授权的 ADB。替换示例地址，诊断使用 5037 端口。先单独确认两路有画面，再保持双线连接，回到原厂 A 全屏。每次复测换新的输出目录。

~~~bat
set "TV=192.0.2.1:5555"
set "D=tools\dual_input"
set "OUT=dual-local\run01"
mkdir "%OUT%"
adb -P 5037 connect %TV%
adb -P 5037 -s %TV% get-state
python -B %D%\probe.py snap --serial %TV% "%OUT%\A.json"
python -B %D%\merak_delta.py snap --serial %TV% "%OUT%\F0.json"
~~~

检查输入绑定、采集服务、视频面和同步字段。差分快照默认跳过 USB。无法读取的项记为未知。HDMI_INFO 不能代替 DP 的状态。只查工具允许的节点，旧平台有读取即改变背光的属性。原始报告留在已忽略的 dual-local，分享前脱敏。

<a id="f6"></a>

## 2. 找到并验证无窗采集入口 F6

先看 A.json 中是否有独立的源选择及采集服务。必要时用以下索引查系统 TV 应用及框架的定义和调用线索。它会临时拉取可读的系统 APK/JAR，只保留本地摘要。不要上传系统包。

~~~bat
python -B %D%\index_device.py --serial %TV% "%OUT%\firmware.json"
~~~

**现有脚本不会启动 F6。** 找不到[绑定并保持 B 的入口](deep-dive.md#sub)时，记录缺口，转到第 3 节做辅助诊断。若有匹配固件的可用接口，保持 A 原厂全屏，只向 B 请求小区域或低频采集，关闭自动回退。

1. 先在同一时间轴记录 A 的屏摄和 B 的实际采样。B 使用可识别标记，4K 时可在 B 打开[测试卡](../../tools/dual_input/pattern.html)选 B，按空格暂停。
2. 不规则地暂停、恢复 B，再单独暂停 A。采样应只随 B 变化。检查 A 无冻结、抢源或重训。确认视频面没增加，另记是否曾先建 B 窗口再撤销。
3. 下列命令只记录状态。第一组在采集期间执行，接着停掉 B 采集，保持 A 全屏再执行第二组。

~~~bat
python -B %D%\probe.py snap --serial %TV% "%OUT%\capturing.json"
python -B %D%\merak_delta.py snap --serial %TV% "%OUT%\F6.json"
~~~

~~~bat
python -B %D%\merak_delta.py snap --serial %TV% "%OUT%\return.json"
python -B %D%\probe.py compare "%OUT%\A.json" "%OUT%\capturing.json"
python -B %D%\merak_delta.py diff "%OUT%\F0.json" "%OUT%\F6.json"
python -B %D%\merak_delta.py diff "%OUT%\F0.json" "%OUT%\return.json"
~~~

若看不到视频面数量，只能报告“面板显示 A，同时读到 B”，保留隐藏窗口的可能。若能直接按视频源色键合成，则单独验证前景和 A 的连续更新，无需等到有可导出的 B 缓冲。

<a id="delta"></a>

## 3. 可见窗口对照，按需运行

[诊断 APK](../../tools/dual_input/MonitorDual.apk)只做调谐与观察。安装后先枚举无 parent 的物理输入，按返回键退出。调谐会改变前台和输入会话，可能短暂黑屏或无声。

~~~bat
adb -P 5037 -s %TV% install %D%\MonitorDual.apk
adb -P 5037 -s %TV% shell am start -n local.monitor.dual/.Probe
~~~

按本机枚举替换 HW9、HW5。下面三次启动要逐条执行，每轮结束再开下一轮。第三条为双窗初筛。

~~~bat
set "PROBE=adb -P 5037 -s %TV% shell am start -n local.monitor.dual/.Probe"
%PROBE% --es a HW9
%PROBE% --es a HW5
%PROBE% --es a HW9 --es b HW5 --es layout split --ei seconds 120
~~~

A 连续就绪 5 秒后请求 B。若 25 秒内未达条件，测试结束。退到后台会释放两路。双窗时分别暂停两台电脑的画面，拍到另一幅继续运动。按时间区分历史日志。

~~~bat
adb -P 5037 -s %TV% logcat -d -s MonitorDual:I > "%OUT%\split.txt"
~~~

| 对照 | 能回答的问题 |
|---|---|
| F0 原厂全屏 → F1 仅加原厂准星 | 普通 OSD 是否改变 A 的路径 |
| F0 → F2 仅探针 A 全屏 | 应用接管 A 是否有影响 |
| F2 → F4 将双窗命令的 split 换成 pip | 保持 A 全屏时，新增 B 窗口有何影响 |
| split 与 full | 前者从开始就缩小 A，后者可能完全遮住 A。都不能证明无窗采集 |

各轮可复用第 1 节的快照命令，按组改名。失败时换 HDMI 2、交换角色并检查单路能否恢复。仅需卸载本次安装的测试包时运行 `adb -P 5037 -s %TV% uninstall local.monitor.dual`。更多诊断参数与 APK 校验值见[原手册](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/field-guide.md#L31-L59)。

## 4. 证实并发后再升速

先把 A 升到 4K160，保持 B 低速。再将 B 升到 4K60、120、144、160。每档对照单路和并发，记录实际链路、丢帧、最长冻结、色度和同步变化。小区域成功后检查整幅四角、中心和单像素细线。

纯黑应透出 A，非黑码值 1、8、9、16 和红、蓝、白均应保留。核验 A 的[实际延迟](latency.md)、画质、HDR 和 VRR。最终配置连续复测 300 秒，分别记录 A、B 的独立更新。缺少内容或测量证据的指标留作未知。
