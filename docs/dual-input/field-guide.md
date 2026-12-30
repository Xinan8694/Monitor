# 实机手册

[当前进度](README.md) · [编号对照](hardware.md) · [读数陷阱](deep-dive.md)

## 1. 留下原厂基线 F0

**所有命令都在副机 B 或独立调试机的 Windows CMD 里运行。** 主机 A 只接 DP，播放已有的可暂停、持续运动的非受保护内容。B 接 HDMI 1，显示另一组独立动画。A 保持原厂 4K160，B 可先用 1080p60。先固定刷新、SDR，VRR 和 HDR 各自另留同设置基线。记录显示器 OSD 和系统自带显示设置中能看到的时序、位深及色度。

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

## 2. 扫查固件，再测透明层

保持 F0，先跑一次完整索引，结束后再测帧率。无需在每轮重复拉取。

~~~bat
python -B %D%\index_device.py --serial %TV% "%OUT%\firmware.json"
~~~

索引范围包括系统 TV APK、`mitvmiddlewareimpl.jar`、`framework.jar`、`services.jar` 和匹配的 TV 框架，以及 `/vendor/lib64/hw`、`/vendor/lib64`、`/system_ext/lib64` 中匹配的前 30 个显示/TV 库。每个普通文件最多 128 MiB，临时拉取后删除。只留本地摘要。查看 `warning` 和 `error`，预优化无普通 DEX、库数量超限或文件不可读时，不能据此排除接口。

| 线索 | 必须核对 |
|---|---|
| `TransColor`、`ColorKey`、`ChromaKey` | 是否作用于外部 B 视频面，区分 GOP 透明度、G2D 内存操作与视频源色键 |
| `set4KUI`、`UhdActivity`、`uhd_list`、`4kSurface`、`HighWayPath`、GOP/HWC | 查调用者、包名限制和生效前后缓冲、合成及实际更新率 |
| `ICapture`、`getCapturePointInfo`、`CAPTURE_TV_INPUT` | 区分物理源选择、启动副路、取帧和释放，排除只能抓当前屏幕的入口 |

区分 DEX 定义、仅引用和字面量。ELF 只报名称线索，不能证明可调用或可持续工作。不要上传系统包。

### 分开测准星、输入接管和新增图层

先在原厂 A 全屏只打开准星，按下方采样命令记录 F1，再关准星。后面三轮用同一版探针。**仓库中的旧版 `tools/dual_input/MonitorDual.apk` 不含新增模式。** 用 JDK 17、Android SDK 34 和 build-tools 34.0.0 在仓库根目录构建，或取对应提交的 `dual-input.yml` 产物 `MonitorDual-test`，按实际位置替换安装路径。不同测试签名无法直接覆盖安装。

~~~bat
python -B %D%\android\build.py
adb -P 5037 -s %TV% install %D%\android\out\MonitorDual.apk
set "PROBE=adb -P 5037 -s %TV% shell am start -n local.monitor.dual/.Probe"
%PROBE%
~~~

首次启动只枚举输入，按返回键退出。用无 parent 的 DP 物理输入替换 HW9。调谐会改变前台和输入会话，可能短暂黑屏或无声。以下三条**逐轮运行**，每轮确认 A 持续运动，完成采样、等待退出，再启动下一轮。不要传 `b`。默认 `overlay=off` 保留原有调谐行为。

~~~bat
%PROBE% --es a HW9 --es layout full --es overlay off --ei seconds 120
%PROBE% --es a HW9 --es layout full --es overlay small --ei seconds 120
%PROBE% --es a HW9 --es layout full --es overlay full --ei seconds 120
~~~

每轮稳定后执行以下命令，把 `G` 依次设为 `F1`、`F2`、`small`、`full`。结束后恢复原厂 A 全屏再采一次 `restore`。采样和光学测量错开，避免 ADB 查询干扰。

~~~bat
set "G=F1"
python -B %D%\probe.py snap --serial %TV% "%OUT%\%G%-display.json"
python -B %D%\merak_delta.py snap --serial %TV% "%OUT%\%G%.json"
python -B %D%\merak_delta.py diff "%OUT%\F0.json" "%OUT%\%G%.json"
~~~

~~~bat
python -B %D%\probe.py compare "%OUT%\A.json" "%OUT%\F1-display.json" "%OUT%\F2-display.json" "%OUT%\small-display.json" "%OUT%\full-display.json" "%OUT%\restore-display.json"
python -B %D%\merak_delta.py diff "%OUT%\F2.json" "%OUT%\small.json"
python -B %D%\merak_delta.py diff "%OUT%\F2.json" "%OUT%\full.json"
adb -P 5037 -s %TV% logcat -d -s MonitorDual:I
~~~

- **像素。** `small` 在左上申请 512×128，`full` 申请 3840×2160。按 F2 前后差异识别新增层。核对实际缓冲、`sourceCrop`、`displayFrame`、变换和合成输出。全屏通过需见 3840×2160 缓冲、完整等大裁剪与送显、无缩放、`DEVICE`，再微距检查四角 1 像素边界和横竖黑白梳齿。只有 4K 标记或 1080p `CLIENT` 放大均不算通过。透明区应透出 A，色块依次为灰阶 1、8、16 和红、蓝、白。梳齿的黑线刻意不透明，此图不验证 B 的抠黑。
- **刷新。** 分开记支持模式、当前模式、合成刷新率和退出日志。日志按时间区分各轮，`submit_fps` 按成功提交间隔计算，另列回调间隔和绘制至提交耗时的中位数/P95（毫秒）。固定曝光高速拍摄（如 480 fps），同框记录帧号、逐帧黑白翻转块和 A 的可辨连续运动。按实际录制时间数不同帧，核对重帧与跳号，分别报告 60 / 120 / 160 Hz 档或未知。翻转会因偶数跳帧漏计。提交慢或仅测到某一档，无法证明硬件上限。
- **A 的代价。** F0→F1 看原厂 OSD，F0→F2 看应用接管，F2→small/full 看新增层。逐组核对视频窗口数、`rwdiff`、同步、跳帧、重训和[光学延迟中位数/P95](latency.md)。再分别按相同设置复测 VRR、HDR 和目标组合，检查画质与恢复。F2 已退化时先查接管路径。`rwdiff=0` 单独不能证明低延迟。

按[选路判据](README.md)决定是否继续。视频面源色键实测通过且 A 无损就验证直连。无可用色键、透明层达标且 A 无损，优先 B 端 DXGI 脏块直推。如果所有叠加都拖慢 A，或已确认图形层只能 1080p60 且不接受降格，停止追查 F6。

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
python -B %D%\probe.py compare "%OUT%\A.json" "%OUT%\capturing.json"
python -B %D%\merak_delta.py diff "%OUT%\F0.json" "%OUT%\F6.json"
python -B %D%\merak_delta.py diff "%OUT%\F0.json" "%OUT%\return.json"
~~~

若看不到视频面数量，只能报告“面板显示 A，同时读到 B”，保留隐藏窗口的可能。若能直接按视频源色键合成，则单独验证前景和 A 的连续更新，无需等到有可导出的 B 缓冲。

<a id="delta"></a>

## 4. 可见窗口对照，按需运行

沿用第 2 节安装的探针和 PROBE 变量。按本机枚举替换 HW9、HW5。下面三次启动要逐条执行，每轮结束再开下一轮。第三条为双窗初筛。

~~~bat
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

各轮可复用第 1 节的快照命令，按组改名。失败时换 HDMI 2、交换角色并检查单路能否恢复。仅需卸载本次安装的测试包时运行 `adb -P 5037 -s %TV% uninstall local.monitor.dual`。旧版诊断参数与旧 APK 校验值见[原手册](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/field-guide.md#L31-L59)。

## 5. 证实并发后再提高 B 的速率

保持 A 为 4K160，将 B 逐档升到 4K60、120、144、160。每档对照单路和并发，记录实际链路、丢帧、最长冻结、色度和同步变化。小区域成功后检查整幅四角、中心和单像素细线。

纯黑应透出 A，非黑码值 1、8、9、16 和红、蓝、白均应保留。核验 A 的[实际延迟](latency.md)、画质、HDR 和 VRR。最终配置连续复测 300 秒，分别记录 A、B 的独立更新。缺少内容或测量证据的指标留作未知。
