# 实机验证手册

[研究依据](hardware.md) · [工具目录](../../tools/dual_input/) · [离线复验](offline.md)

第一轮只需要回答一个问题。**DP 和 HDMI 能否在显示器内同时显示两个独立变化的画面？** 探针仅做显示诊断，未实现颜色键控。全屏 B 盖住 A 是可能的正常结果。

## 1. 记录单路基线

在 Windows CMD 中进入仓库根目录，使用已获显示器授权的 adb。将下面的地址改为实际地址。诊断使用 5037，原程序用 5038。实验时暂时退出托盘程序，避免画质切换干扰。先用自制 SDR 测试卡、固定刷新、RGB 完整范围，关闭 VRR、插帧和动态缩放。

~~~bat
set "TV=192.168.5.25:5555"
set "D=tools\dual_input"
mkdir dual-local
adb connect %TV%
adb -s %TV% get-state
python -B %D%\probe.py snap --serial %TV% dual-local\A-only.json
python -B %D%\host_timing.py > dual-local\A-windows.json
~~~

先 A 单接 DP，再 B 单接 HDMI 1，用不同文件名重复。两台 Windows 各运行一次 host_timing.py。记录 desktop、active、signal_hz 和位深，EDID 缓存只代表声明。再同时接线，仍用原厂单路页面，留一份 both-wired.json。不要假定系统的 Port 0 对应 HDMI 1。

可选的只读索引会临时拉取系统 TV APK 和框架 JAR，只留下匹配名称、签名描述符和摘要。普通 adb 无权读取的文件记为不可用。只在本地检查报告，分享前去除机器标识。不要上传系统包。

~~~bat
python -B %D%\index_device.py --serial %TV% dual-local\firmware.json
~~~

优先找 MtkTvMultiView、isMultiviewInputsourceAvailable、queryConflict、startSubVideo、onTune、onSetSurface、ColorKey。区分 definitions、references_only 和 literal_candidates。命中字符串只表明值得检查调用方。只看到 main/sub 不能确定选路规则。索引和快照不写寄存器，不改设置。下节安装和调谐会改变前台与输入会话，可能黑屏或暂时无声。

## 2. 运行诊断 APK

仓库内的 [MonitorDual.apk](../../tools/dual_input/MonitorDual.apk) 由 [SDK 34 构建](https://github.com/Xinan8694/Monitor/actions/runs/52089433758)生成，SHA-256 为
`d9720e525da37feedbd647641d03339a3992a33c046ff4a1642fe24e17c46037`。应用不申请网络、录屏、录音或系统悬浮窗权限，无桌面入口。先只枚举。未授权时请在设备上确认。

~~~bat
adb -s %TV% install %D%\MonitorDual.apk
adb -s %TV% shell am start -n local.monitor.dual/.Probe
~~~

记下实际 HW 编号并按返回键。只选没有 parent 的物理 HDMI 或 DP。下列示例假定 HW9 为 DP，HW5 为 HDMI 1。每轮结束或按返回键后再运行下一条。先用 1080p60 检验能否并发，低分辨率时可用两个不同的运动画面。4K 测试卡会主动拒绝非 4K 桌面。

~~~bat
adb -s %TV% shell am start -n local.monitor.dual/.Probe --es a HW9
adb -s %TV% shell am start -n local.monitor.dual/.Probe --es a HW5
adb -s %TV% shell am start -n local.monitor.dual/.Probe --es a HW9 --es b HW5 --es layout split --ei seconds 120
~~~

A 连续就绪 5 秒后请求 B，25 秒仍未满足条件则结束。默认观察 45 秒，seconds 范围 15–600。双路时长从发出 B 请求开始。退到后台或到时释放两路。观察期间执行以下命令，前两行在探针退出前运行，结束后再保存一次日志获取最终统计。日志可能包含前轮记录，按时间分段。

~~~bat
python -B %D%\probe.py snap --serial %TV% dual-local\split.json
adb -s %TV% logcat -d -s MonitorDual:I > dual-local\split.txt
python -B %D%\probe.py compare dual-local\A-only.json dual-local\both-wired.json dual-local\split.json
~~~

- 先暂停 A，再恢复 A、暂停 B。分别拍到另一幅继续运动。两个 available、两个绑定、两个端口锁定都不足以说明两幅画面在动。
- A 丢失或 B 黑屏时，交换 a/b，依次用 pip、full 替换 split。再对照 HW5 + HW6、HW9 + HW6。full 是遮挡对照，不能单凭看不到 A 判断资源抢占。若记录提示副路径使用 URI 子串，可额外给双路命令加 `--ez subHint true`，只对 B 追加实验参数 path=sub。默认关闭，未证实 Redmi 支持。
- 如果单路也不显示，先检查端口、前台、权限和原播放器是否释放。看不到 HDMI_INFO 或 frame_sync_status 时保留 errors，尤其不能拿 HDMI 表格判断 DP。回到原厂信号页以恢复输入和声音。仅卸载本次安装的独立测试包可用 `adb -s %TV% uninstall local.monitor.dual`。每个 CI 构建使用不同测试签名。

<a id="delta"></a>

## 补充对照　把“多开一路”和“缩小 A”分开测

用 split 初筛并发。它在第一次创建 A 时就把宽高各减半，B 启动前的 5 秒也不能当作全屏基线。测延迟时参考 [F0–F6 对照及旧驱动条件](deep-dive.md#latency)。沿用上文的 %TV% 和 %D%，先退出诊断 APK，再在原厂 A 全屏采样。以下每组命令在对应画面稳定时单独运行，尽量保持其他设置相同。

~~~bat
python -B %D%\merak_delta.py snap --serial "%TV%" dual-local/F0.json
~~~

若有原厂准星，只打开准星，等菜单消失后保存 F1。关闭准星后再采 F0-return。其他静态 OSD 也可替代，记下实际使用的控件。

~~~bat
python -B %D%\merak_delta.py snap --serial "%TV%" dual-local/F1.json
~~~

~~~bat
python -B %D%\merak_delta.py snap --serial "%TV%" dual-local/F0-return.json
python -B %D%\merak_delta.py diff dual-local/F0.json dual-local/F1.json
python -B %D%\merak_delta.py diff dual-local/F0.json dual-local/F0-return.json
~~~

再启动单路全屏探针，A 实际运动时采 F2。等本轮结束，改为 pip，在确认 B 也在更新时采 F4。HW 编号按本机枚举替换。每轮仍需同时保留原 probe.py 的输入和会话记录。F3 自绘、F5 仅缩 A 和 F6 无窗采集需要另做原型。

~~~bat
adb -s %TV% shell am start -n local.monitor.dual/.Probe --es a HW9 --ei seconds 120
~~~

等 A 实际运动后再执行。

~~~bat
python -B %D%\merak_delta.py snap --serial "%TV%" dual-local/F2.json
~~~

~~~bat
adb -s %TV% shell am start -n local.monitor.dual/.Probe --es a HW9 --es b HW5 --es layout pip --ei seconds 120
~~~

确认 A、B 都在更新后再执行。

~~~bat
python -B %D%\merak_delta.py snap --serial "%TV%" dual-local/F4.json
python -B %D%\merak_delta.py diff dual-local/F2.json dual-local/F4.json
~~~

核对窗口几何、rwdiff、protectVal 与同步源。不要用调试字段直接换算按下到亮屏延迟。完成短快照后停止诊断流量，另跑[光学对照](latency.md)。无法读到节点时保留错误，再看可见图层和录像。旧平台存在读取即改变背光的节点，避免整目录批量读取。仅分享脱敏摘要，原始记录留在已忽略的 dual-local 目录。

## 3. 升速、抠黑与验收

两路都升至 4K60 后，先只升 A 到 120、144、160，再升 B 到 120、144、160。跳过没有协商成功的档位并注明原因。另做 [A 固定在 160、只改变 B 的链路对照](deep-dive.md#links)。各档保留原厂单路、探针单路和双路读数。首个退化点先交换顺序，再检查 DSC、色度、窗口缩放和同步参考。最后以 300 秒复测，关注周期性丢帧。

两台电脑各打开 [pattern.html](../../tools/dual_input/pattern.html)，选择 A、B，用空格分别冻结。若并排时取景，分别框住缩小后的两条色码。用真实恒定采样、高速短曝光拍摄，建议至少 480 fps，避免插帧、变速、自动曝光和透视。浏览器 rAF 只能说明绘制回调频率，先核对两台单路基线。

~~~bat
python -B %D%\optical.py dual-local\clip.mp4 --fps 480 --a 128,1016,1536,128 --b 2176,1016,1536,128 --csv dual-local\samples.csv
~~~

上述坐标只适用于满幅对齐的 3840×2160 合成栅格。实拍时改成录像内每条码的左上 x,y,宽,高，横向正好 32 格，纵向可只取中部，单测可省略另一条。需要 FFmpeg。fps 填实际采集速率。invalid 多时不得判定降帧，检查对焦、裁切和曝光。other_steps 包括跳号、倒序和误码。两位同时出错可能逃过偶校验。

只有得到硬件键控或等效像素接口后，才进入最后一关。用 B 的 0、1、8、9、16、深蓝、红、白块对照 A 彩条，分别验证完全透底和保留非黑。严格目标要求 1 也保留，阈值 8 只是旧算法对照。检查九处十字、交替单像素竖线，无偏移、裁切或色度模糊。低分辨率摄影不能证明逐像素一致。用同一触发参考和同一屏幕行对照原厂单路与合成的光学响应，多次测中位数和高分位。两台独立电脑的帧号差不能当作毫秒延迟。最后单独复测 HDR、VRR。

保存每轮的端口、角色、输入时序、输出同步读数、窗口、光学计数、丢失/重复、键控、坐标和延迟。任何关键证据缺失都记为未知。
