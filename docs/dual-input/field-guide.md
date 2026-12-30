# 实机手册

[当前进度](README.md) · [编号对照](hardware.md) · [读数陷阱](deep-dive.md)

## 1. 一键完成首轮

在 B 或独立调试机上使用 Python 3.8+、已授权的 ADB（5037）和仓库根目录。A 只接 DP，播放可暂停的连续运动画面。B 接 HDMI 1，显示独立动画。先确认两路单独有画面，再保持双线连接。首轮用 A 原厂 4K160、固定刷新、SDR，B 可从 1080p60 开始。记录 OSD 时序、位深和色度。

使用 JDK 17、Android SDK 34 和 build-tools 34.0.0 运行 `python -B tools/dual_input/android/build.py`，或取同一提交的 CI 产物 `MonitorDual-test`。手动安装该版本的 `tools/dual_input/android/out/MonitorDual.apk`。不带参数启动 `local.monitor.dual/.Probe` 枚举输入，记下无 parent 的 DP 编号，返回原厂 A。下例用 Windows CMD，Linux 可直接运行 Python 命令并替换地址和 HW9。

~~~bat
set "TV=192.0.2.1:5555"
set "D=tools\dual_input"
set "OUT=dual-local\run01"
set "OVERLAY=adb -P 5037 -s %TV% shell am start -n local.monitor.dual/.OverlayProbe"
set "PROBE=adb -P 5037 -s %TV% shell am start -n local.monitor.dual/.Probe"
python -B tools/dual_input/run_session.py --dry-run
python -B tools/dual_input/run_session.py --serial 192.0.2.1:5555 --a HW9 --out dual-local/run01
~~~

每次复测换新目录。默认每次启动 45 秒，可用 `--seconds 120` 留足采样时间。脚本不安装、不自动连接、不改设置。按提示回车，探针轮次会启动前台 Activity，3 秒后自动采样。若 A 黑屏、无声或冻结，按返回退出并恢复原厂输入，记录异常。采样和光学测量错开。

| 阶段 | 操作和读数 |
|---|---|
| F0 | 原厂 A 全屏，准星关，等菜单消失。Windows B 上可选运行 `host_timing.py`，保存 EDID 缓存、桌面尺寸和活动信号时序。独立调试机跳过 |
| index | 保持 F0，先完成固件索引。相同固件复测可加 `--skip-index` |
| F1 → F1-off | 手动开准星再关，每次等菜单消失。脚本生成 `osd-diff.json` 和两次 Merak 差分 |
| F0+overlay | 保持原厂 A，用透明 `.OverlayProbe` 依次启动 full Canvas 和 GLES，不传 a，不创建 TvView。确认底层 A 仍在运动 |
| F2 | 不透明 `.Probe` 用 TvView 接管 A，依次运行 off、full、small。逐轮等自动退出并确认 A 恢复 |
| restore | 手动恢复原厂 A 全屏和准星关，再回车。核对 `compare.txt`、各轮对 F0 的差分及 full、small 对 F2-off 的差分 |

每轮保存 `阶段-display.json`、`阶段.json` 和按 UTC 时间、阶段区分的 MonitorDual 日志。日志只留本轮可识别的探针消息。报告保留在本地，分享前复核脱敏。仅列出新发现的 `mtk_dbg` 文件名，内容读取仍限原白名单。DP 状态不能由 HDMI_INFO 推断，缺失、拒绝读取和未识别都记为未知。

## 2. 判读与单项复测

### 固件和准星

`firmware.json` 包括固定目标、最多 15 个匹配的额外系统包、框架、预优化 VDEX、最多 45 个显示相关原生模块及配置路径清单。只临时拉取不超过 128 MiB 的普通二进制文件。区分 DEX 定义、引用和字面量，ELF 名称仅作线索。查看 warning 和 error，未命中不能排除接口。

- 查 `TransColor`、`ColorKey` 是否作用于外部 B 视频面，排除 GOP 透明度和 G2D 内存操作。结合 `IMiTVProvider`、`xiaomi.hardware.mitv`、4K UI 白名单与 GOP/HWC 线索追踪厂商路径。
- `osd-diff` 比较关→开→关的脱敏图层计数。合成方式变化也会造成一增一减。`controls_match=false` 先排除菜单、通知和输入变化。对照 `windows`、`sf.hwc_summary`、每层 z 和 frame_rate、`debug_info` 与视频窗口。空差分不能证明绕过 SF。

### 透明层与刷新率

以下命令按需逐条运行，等上一轮退出。首轮基线默认 `renderer=canvas`、`rate=0`、`format=rgba8`。整轮复测可给脚本加 `--rate 160`。仅叠加层发出帧率请求，系统可能不采纳。先单独换渲染器，再加速率请求，最后单独换格式。

~~~bat
%OVERLAY% --es overlay full --es renderer canvas
%OVERLAY% --es overlay full --es renderer gles
%OVERLAY% --es overlay full --es renderer gles --ef rate 160
%OVERLAY% --es overlay full --es renderer gles --ef rate 160 --es format rgba10
%PROBE% --es a HW9 --es layout full --es overlay small
~~~

- **像素**　full 请求 3840×2160，small 固定 512×128 缓冲。若面板 4K、逻辑屏 1080p，small 布局应为 256×64。日志中的物理覆盖是估算值，核对实际 buffer、sourceCrop、displayFrame、变换、1:1 和 DEVICE，再微距检查四角及横纵 1px 梳齿。梳齿黑线刻意不透明。灰阶 1、8、16 和红、蓝、白须可辨。
- **刷新**　比较当前及支持模式、root 逻辑尺寸、SF 合成率、每层请求、退出日志的 `submit_fps`、回调间隔与绘制提交耗时中位数/P95。GLES 用透明清屏和裁剪矩形，省去 Canvas 锁定与帧号文字。用固定曝光高速录像同框记录翻转块、移动块和 A。偶数跳帧可漏掉翻转，单靠提交率或面板档位无法证明 160 次独立更新。
- **A 的代价**　F0 对 F1 看原厂准星，F0 对 F0+overlay 看透明 Activity，F0 对 F2-off 看接管，F2-off 对 full、small 看面积。逐组核对视频窗口、`rwdiff`、同步、重训、跳帧和[光学延迟中位数/P95](latency.md)。`rwdiff=0` 单独不能证明低延迟。

### VRR 与 HDR 复测

每项先留同设置的 F0，再逐轮复测，最后核对目标组合与恢复。

1. **A 开 VRR** 时让 A 帧率波动，核对 `frame_sync_status` 持续锁定，面板刷新率随 A 变化。若 SF 将其拉成固定 FreeRun，则未通过。
2. **A 开 HDR10 和 Mini-LED 分区控光** 时使用相同亮暗场景，核对色域、亮度无回落，分区控光无异常。保持同一渲染器和速率，用 `format=rgba10` 对照 rgba8。10 位缓冲本身不能证明 HDR 保留。

### B 全屏验收与止损

`overlay=full` 测的是屏内自绘层。确认四角和中心同时翻转，白块横向、青块纵向均抵达两端，移走后旧位置完全透出 A。若只有 `small` 通过，记录两组提交耗时、缩放与 A 延迟差异，**全屏仍未通过**。

1. **真实 B 内容。** 有合成路径后，在 B 的 3840×2160 桌面全屏打开[测试卡](../../tools/dual_input/pattern.html)选 B。检查四角、九处十字、移动块、近黑色和帧号。B 随机暂停时 A 应继续运动。纯黑露出 A，非黑原色保留。再用分散于全屏的文字、线框和大面积同时变化的画面复测，不能只跑稀疏样本。
2. **DXGI 候选。** B 始终取完整桌面，首帧和失步恢复时同步全图。增量传输须覆盖任意坐标的移动、写入及变回纯黑的清除，按同一帧提交完整合成结果。核对源端新帧、传输积压、屏端提交、光学更新和端到端延迟。虚拟显示模式、提交 FPS 都不能单独证明 160 Hz。每色 5 位的 ARGB1555 无法保留全部 8 位原色。
3. **常规层未达标。** 排除 F2 接管与提交瓶颈，再核实 C1。C2 需有本机全屏图层的可用接口、资源归属、格式、尺寸、透明混合以及与 A 共存的证据。`GOP0～4` 是候选能力字段，不能据此推算空闲平面。系统 UID、静态准星或面板 160 Hz 也不能证明图层可独立更新 160 次。这里只做只读核查，不写驱动。

按[选路判据](README.md)优先验证合格的双视频面直连，其次验证 DXGI 与全屏层组合。若各路径均不能满足双路 4K160、精确抠黑及 A 无退化，停止投入 F6。缺少证据的项目保留为未知。

<a id="f6"></a>

## 3. 仍需 HDMI 直采时验证 F6

**现有脚本不会启动 F6。** 找不到[绑定并保持 B 的入口](deep-dive.md#sub)时，记录缺口，转到第 4 节做辅助诊断。若有匹配固件的可用接口，保持 A 原厂全屏，只向 B 请求小区域或低频采集，关闭自动回退。

1. 先在同一时间轴记录 A 的屏摄和 B 的实际采样。B 使用可识别标记，4K 时可在 B 打开[测试卡](../../tools/dual_input/pattern.html)选 B，按空格暂停。
2. 不规则地暂停、恢复 B，再单独暂停 A。采样应只随 B 变化。检查 A 无冻结、抢源或重训。确认视频面没增加，另记是否曾先建 B 窗口再撤销。
3. 下列命令只记录状态。第一组在采集期间执行，接着停掉 B 采集，保持 A 全屏再执行第二组。

~~~bat
python -B %D%\probe.py snap --serial %TV% "%OUT%\capturing.json"
python -B %D%\merak_delta.py snap --serial %TV% "%OUT%\F6.json"
~~~

~~~bat
python -B %D%\merak_delta.py snap --serial %TV% "%OUT%\return.json"
python -B %D%\probe.py compare "%OUT%\F0-display.json" "%OUT%\capturing.json"
python -B %D%\merak_delta.py diff "%OUT%\F0.json" "%OUT%\F6.json"
python -B %D%\merak_delta.py diff "%OUT%\F0.json" "%OUT%\return.json"
~~~

若看不到视频面数量，只能报告“面板显示 A，同时读到 B”，保留隐藏窗口的可能。若能直接按视频源色键合成，则单独验证前景和 A 的连续更新，无需等到有可导出的 B 缓冲。

<a id="delta"></a>

## 4. 可见窗口对照，按需运行

沿用第 1 节安装的探针和 PROBE 变量。按本机枚举替换 HW9、HW5。下面三次启动要逐条执行，每轮结束再开下一轮。第三条为双窗初筛。

~~~bat
%PROBE% --es a HW9
%PROBE% --es a HW5
%PROBE% --es a HW9 --es b HW5 --es layout split --ei seconds 120
~~~

A 连续就绪 5 秒后请求 B。若 25 秒内未达条件，测试结束。退到后台会释放两路。双窗时分别暂停两台电脑的画面，拍到另一幅继续运动。按时间区分历史日志。

~~~bat
adb -P 5037 -s %TV% logcat -d -s MonitorDual:I
~~~

| 对照 | 能回答的问题 |
|---|---|
| F0 原厂全屏 → F1 仅加原厂准星 | 普通 OSD 是否改变 A 的路径 |
| F0 → F2 仅探针 A 全屏 | 应用接管 A 是否有影响 |
| F2 → F4 将双窗命令的 split 换成 pip | 保持 A 全屏时，新增 B 窗口有何影响 |
| split 与 full | 前者从开始就缩小 A，后者可能完全遮住 A。都不能证明无窗采集 |

各轮可复用第 3 节的快照命令，按组改名。失败时换 HDMI 2、交换角色并检查单路能否恢复。

## 5. 证实并发后再提高 B 的速率

保持 A 为 4K160，将 B 逐档升到 4K60、120、144、160。每档对照单路和并发，记录实际链路、丢帧、最长冻结、色度和同步变化。每档都检查整幅四角、中心和单像素细线。

纯黑应透出 A，非黑码值 1、8、9、16 和红、蓝、白均应保留。核验 A 的[实际延迟](latency.md)、画质、HDR 和 VRR。最终配置连续复测 300 秒，分别记录 A、B 的独立更新。缺少内容或测量证据的指标留作未知。
