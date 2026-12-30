# 双输入实机清单 · 普通模式优先

[目标与判据](README.md) · [接口编号](hardware.md) · [响应与录像分析](latency.md) · [填写结果](results.md)

**首轮用普通画质，游戏模式和准星均关。两种模式都关 VRR，A 与 B 均以 3840×2160 固定 160 Hz 开始。** 第 0～5 节先在普通模式下完成。单项失败时恢复原厂 A，继续其余项目。普通模式能达到目标就跳过[游戏模式对照](#game)。

| 顺序 | 这一轮最少要留下什么 |
|---|---|
| 0 · 基线 | 原厂单路 A、B 的实际信号和画质设置，A 的 F0 快照 |
| 1 · 双输入 | 两路独立暂停的同框录像，三种布局是否抢源、降档、遮挡 |
| 2 · 色键 | 本机索引、全屏黑区实拍，以及是否有可用的视频色键开关 |
| 3 · 透明层 | 三组全屏实拍、缓冲尺寸、提交率和实际更新证据 |
| 4 · HDR 与恢复 | 同设置原厂对照、控光表现、恢复快照 |

## 0. 接线与基线

- [ ] A 只接 DP，用现有可暂停的运动画面，最好带可逐帧识别的标记。无需装软件、联网或参与合成。B 接 HDMI 1，在浏览器打开[本地测试卡](../../tools/dual_input/pattern.html)，选 B 黑底前景。空格暂停，Esc 退出。全屏尺寸报错时先核对桌面与活动信号。
- [ ] 在 B 或独立调试机的仓库根目录使用 Windows CMD、Python 3.8+ 和已授权的 ADB（5037）。若 B 全屏后无法操作命令行，可用独立调试机或另一块屏幕。把示例地址换成 `adb -P 5037 devices` 中状态为 `device` 的实际序列号。每次换一个新目录。
- [ ] 用 JDK 17、Android SDK 34、build-tools 34.0.0 和 `ANDROID_HOME` 构建并安装诊断 APK。也可使用与探针源码匹配的 CI 产物 `MonitorDual-test`，已安装匹配版本时跳过构建和安装。

~~~bat
set "TV=192.0.2.1:5555"
set "D=tools\dual_input"
set "OUT=dual-local\normal01"
mkdir "%OUT%"
set "PROBE=adb -P 5037 -s %TV% shell am start -n local.monitor.dual/.Probe"
set "OVERLAY=adb -P 5037 -s %TV% shell am start -n local.monitor.dual/.OverlayProbe"
python -B %D%\android\build.py
adb -P 5037 -s %TV% install -r "%D%\android\out\MonitorDual.apk"
%PROBE%
~~~

- [ ] 查 `parent=false` 的输入，按返回退出。用单线或逐口切换核实 DP 和 HDMI 1 的身份，把下方 HW9、HW5 换成本机编号。记录型号、完整固件号、内核、端口和线材。两线接好后分别用原厂播放器看 B、A，最后留在 A。
- [ ] 拍下两路原厂单独显示时的 OSD 和相同位置的细节，记录分辨率、实际刷新率、RGB/YCbCr、范围、色度、位深、亮度、HDR 与分区控光档位。避免控光工具自动切换。记下起始设置，先建立 SDR 基线，随后必须做第 4 节的 HDR 对照。若单路已达不到目标，标出该限制，别归因于并发。
- [ ] 等原厂 A 的菜单消失，保存 F0。最后一行仅在 Windows B 运行，记录桌面与活动信号，核对对应输出。EDID 缓存和 HDMI 状态无法确认 DP 的实际时序。

~~~bat
set "A=HW9"
set "B=HW5"
python -B %D%\probe.py snap --serial %TV% "%OUT%\F0.json"
python -B %D%\host_timing.py > "%OUT%\B-timing.json"
~~~

### 每轮如何留证

下文每条 `%PROBE%` 或 `%OVERLAY%` 命令单独执行。**不要整组粘贴。** 启动后等画面稳定，双窗等 B 出现或记下超时。录像和 ADB 采样错开。按下面示例给每轮换一个 `TAG`，活动期间采快照，退出后再存日志和比较。若黑屏、冻结或无声，按返回并恢复原厂 A，记下故障和是否恢复。启动前后核实模式未变。

~~~bat
set "TAG=split"
python -B %D%\probe.py snap --serial %TV% "%OUT%\%TAG%.json"
~~~

~~~bat
adb -P 5037 -s %TV% logcat -d -v epoch -s MonitorDual:I > "%OUT%\%TAG%.log"
python -B %D%\probe.py compare "%OUT%\F0.json" "%OUT%\%TAG%.json"
~~~

如果需要对照 `rwdiff` 或窗口数量，可以在 F0 和对应轮次额外用 `merak_delta.py snap` 只读记录本机状态，分别设置 `set "TAG=F0"` 和该轮标签。仅在两份文件都有时运行第二行，跳过缺失字段。

~~~bat
python -B %D%\merak_delta.py snap --serial %TV% "%OUT%\%TAG%-nodes.json"
python -B %D%\merak_delta.py diff "%OUT%\F0-nodes.json" "%OUT%\%TAG%-nodes.json"
~~~

日志可能含旧轮次，按时间、`duration_s` 和 `layout` 区分。快照独占新文件，日志重定向会覆盖同名文件。原始记录留在本地，分享前脱敏。读不到、超时、设置自动改变或证据不足的项目记为未知并说明原因。

## 1. 两路能否同时显示不同的运动画面

先做探针单路对照，再逐条测双窗。每轮退出并恢复 A 后再启动下一条。

~~~bat
%PROBE% --es a %A% --es layout full --ei seconds 120
%PROBE% --es a %B% --es layout full --ei seconds 120
%PROBE% --es a %A% --es b %B% --es layout split --ei seconds 120
%PROBE% --es a %A% --es b %B% --es layout pip --ei seconds 120
%PROBE% --es a %A% --es b %B% --es layout full --ei seconds 120
~~~

- [ ] **A-only / B-only**　单路参数均为 `a`。比较原厂与探针，排除 TvView 接管本身导致的降档、黑屏或画质变化。
- [ ] **split**　两窗都缩小。先同时运动，再暂停 B 看 A，恢复后暂停 A 看 B，最后两路恢复。同框录像。两路能分别暂停且另一侧继续，才确认该布局下可见并发。
- [ ] **pip**　A 保持全屏，B 在右下角。重复独立暂停，检查 A 是否降档、被抢源、重训或卡住。分屏和小窗都无法证明双路全屏逐像素合成。
- [ ] **full**　两个全屏窗口重叠。检查前后顺序、遮挡和 B 黑区。若只能看见 B，记为“B 遮挡，A 更新未知”。退出后看到 A 恢复也不能证明遮挡期间 A 一直在动。

双窗要等 A 连续就绪 5 秒才请求 B。若 25 秒内未满足条件，先查 `B_requested`。为 false 时本次未试到 B。`available`、`A_losses`、`callback_overlap_max_ms` 仅记录回调，不能代替画面证据。

目标档失败时保持 A 为 4K160，仅将 B 逐档降至 4K144、120、60，必要时用 1080p60 做连通性对照。每档先验 B 单路，再复测失败布局。可换 HDMI 2 并重新核对编号。记录最高实测成功档和失败档，恢复 B 到 4K160。任何降档结果都不计作目标通过。

## 2. 外部 B 视频层是否支持精确色键

- [ ] 回到原厂 A，运行一次本机只读索引。同一固件可复用结果，记录扫描错误和覆盖缺口。

~~~bat
python -B %D%\index_device.py --serial %TV% "%OUT%\firmware.json"
findstr /i "TransColor ColorKey Color_Key ChromaKey Chroma_Key LumaKey Luma_Key" "%OUT%\firmware.json"
~~~

- [ ] 区分接口定义、引用、字符串和原生符号。核对作用对象是否为外部 HDMI 的 B 视频面。GOP 图形透明、G2D 内存操作、亮度阈值、全局透明度都不足以证明精确 RGB 源色键。未命中也不能排除支持。
- [ ] 对照第 1 节 `full` 的默认画面。**现有探针只排布窗口，不能开启视频色键。** 若没有可验证的原厂入口，填“默认表现 + 接口未验证”，继续第 3 节。不要把普通遮挡判成硬件不支持。
- [ ] 若本机已有可操作、明确针对 B 的色键入口，保持其他设置一致，分别拍关→开→关，退出时恢复原值。B 暂停，确认纯黑区透出运动的 A，非黑区不随 A 变化。恢复 B 后检查扫过边缘及离开旧位置时有无残留。遮挡和局部透底需分别记录。
- [ ] 对照 B 单路与合成画面。测试卡含灰阶 0、1、8、9、16、深蓝、红和白。仅 RGB(0,0,0) 全透，其余原色不透。核对两端范围与色彩转换，避免近黑被压成零。相机和目测只做初筛，缺少可校验的像素数据时，精确性记未知。
- [ ] 在 B 原尺寸全屏显示[4K 近黑测试卡](../../tools/dual_input/B-black-key-4K.png)，让 A 持续运动。只有 01 应透出 A。重点检查 02–04 中央是否也能看见 A 的移动轮廓，用 05 和 08 对照。若误透，先查[色彩转换与比较位置](hardware.md#跨机型线索与判读)。

## 3. Android 全屏透明层能显示多大、更新多快

- [ ] 恢复原厂 A 全屏并保持运动。使用透明 Activity，不传 `a` 或 `b`，不接管视频。先比较两种渲染器，再只改 GLES 的速率请求。即使双窗失败也要做这组。

~~~bat
%OVERLAY% --es overlay full --es renderer canvas --ei seconds 120
%OVERLAY% --es overlay full --es renderer gles --ei seconds 120
%OVERLAY% --es overlay full --es renderer gles --ef rate 160 --ei seconds 120
~~~

- [ ] **覆盖与缩放**　记录 `mode`、`root`、`surface`、实际 buffer、sourceCrop、displayFrame、变换和 HWC 合成方式。微距核对四角、中心和横纵 1 px 梳齿。确认白块和青块扫到两端，旧位置完整露出 A。黑色梳齿故意不透明，这里测的是 alpha 混合，与 HDMI 视频抠黑分开判读。
- [ ] **更新率**　保存退出时的 `submit_fps`、回调间隔和绘制提交耗时中位数/P95。用固定曝光高速录像同框拍 A、移动块与翻转块，Canvas 可另读帧号，GLES 无帧号。偶数跳帧可能被翻转块漏掉。`mode` 只在请求速率前记录一次。请求 `rate 160` 后再查运行中快照的活动模式和渲染频率。面板档位、提交率和 SurfaceFlinger 合成率均不能证明实际每秒更新 160 次。
- [ ] **受限时的对照**　必要时在同一渲染器下将 `full` 换为 `small`（512×128），区别面积与提交瓶颈。可再用下列命令区分 TvView 接管 A 的影响。小层通过不能代表全屏达标。

~~~bat
%PROBE% --es a %A% --es layout full --es overlay off --ei seconds 120
%PROBE% --es a %A% --es layout full --es overlay full --es renderer gles --ei seconds 120
~~~

[run_session.py](../../tools/dual_input/run_session.py) 可批量复查透明层和接管差异。默认按普通模式提示，跳过准星。它不切换显示器设置，不测双输入，也不启用视频色键。预演用 `python -B tools/dual_input/run_session.py --dry-run`。

## 4. HDR、Mini-LED 与最终恢复

- [ ] A 开启 HDR，保留日常 Mini-LED 分区控光档位。复核本轮画质模式、VRR 关、准星关、固定 4K160。重拍原厂 HDR 亮暗场景，另存 `F0-HDR.json`。每轮使用新标签（如 `pip-HDR`），比较命令中的 `F0.json` 换成 `F0-HDR.json`。

~~~bat
python -B %D%\probe.py snap --serial %TV% "%OUT%\F0-HDR.json"
~~~

- [ ] 复测可用的双窗、色键及透明层配置。保持相同内容、曝光和 OSD 参数，比较高光细节、暗部、色偏、亮度、文字细线、局部亮暗区响应和光晕。检查 A 有没有退出 HDR、位深或色度回落、控光失效。缺少可比测量时注明观察范围。
- [ ] 透明层在 HDR 下单独比较以下两轮。10 位缓冲或 HDR 标识不能单独证明原厂画质保留。

~~~bat
%OVERLAY% --es overlay full --es renderer gles --ef rate 160 --es format rgba8 --ei seconds 120
%OVERLAY% --es overlay full --es renderer gles --ef rate 160 --es format rgba10 --ei seconds 120
~~~

- [ ] 退出探针，恢复原厂输入、原 HDR 和分区控光设置，检查画面、声音和时序。若恢复到 HDR，下方最后一行改用 `F0-HDR.json`。与同设置 F0 对照，记录新增掉帧、重复帧、最长冻结和可测的响应变化。`FreeRun`、`frame_sync_status` 和 `rwdiff` 只作诊断，均无单项否决权，不要求 `rwdiff=0`。

~~~bat
python -B %D%\probe.py snap --serial %TV% "%OUT%\restore.json"
python -B %D%\probe.py compare "%OUT%\F0.json" "%OUT%\restore.json"
~~~

## 5. 汇总证据

将本轮观察填入[实机记录表](results.md)，分开报告双输入并发、视频层色键和 Android 透明层的结果。

<a id="game"></a>

## 6. 可选对照 · 仅当普通模式仍有阻碍时开启游戏模式

- [ ] **记录受限项。** 写明要复测的现象，例如双窗抢源或全屏透明层降速。先排除单路信号、输入编号和测试工具问题。缺少视频色键入口仍记未知。
- [ ] **先比较两种原厂画面。** 保留普通模式的 F0 和 F0-HDR。手动打开游戏模式，保持准星关、VRR 关和固定 4K160。换新目录（如 `dual-local\game01`），按第 0 节和第 4 节分别采集游戏模式原厂 SDR 和 HDR 基线。记录两个输入各自的设置。若无法关闭 VRR，或与普通模式相比损失画质、HDR、Mini-LED 分区控光，则该配置不满足目标。
- [ ] **只改模式，先不开准星。** 用同一信号、内容、布局和渲染参数重复受限项。对照各自的原厂基线，再比较两种模式的结果。若限制解除，按第 1～4 节补齐候选配置的验证，保留游戏模式自己的 SDR 和 HDR 基线。
- [ ] **按需查原厂准星。** 仅在寻找可复用叠加图层时，在游戏模式内依次测准星关、开、关。等菜单消失再采样。检查 `osd-diff.json` 中的 `controls_match`，两次关闭状态不一致时先排除菜单、通知和输入变化。发现图层只提供线索，仍需证明能显示任意位置的真实 B 像素。

批量脚本的 `--mode game` 只改变提示，需手动切换显示器。以下命令二选一，沿用第 0 节变量，每次用新目录。第二条在透明层测试前增加准星对照。加 `--dry-run` 可离线预演。

~~~bat
python -B %D%\run_session.py --serial %TV% --a %A% --mode game --out dual-local\game-batch01
python -B %D%\run_session.py --serial %TV% --a %A% --mode game --crosshair --out dual-local\game-sight01
~~~

- [ ] **恢复并核对。** 在游戏模式内关准星，退出探针，先与游戏模式 F0 比较。然后手动恢复日常普通模式、输入、HDR 和控光设置，核对 VRR 关与固定 4K160，和普通模式同设置的原厂画面对照。中途退出也要恢复。

## 最终验收

只有真实 B 与 A 同时全屏合成后，才核对双路逐像素对齐、精确抠黑和持续更新。用 A 已有的已知坐标参照与 B 的九处十字、四角、中心、1 px 细线核验，缺少 A 参照时对齐记未知。还要覆盖分散文字、线框和大面积同时变化。用[高速录像和光学分析](latency.md)分别核实两路实际更新，目标配置连续观察至少 300 秒。回调、屏内自绘或仅见一侧帧号均不足以宣布双路 4K160 通过。
