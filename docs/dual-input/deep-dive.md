# 历史资料 · 旧版 Merak 与副路采集（已暂停）

> 旧版驱动推演和无窗采集（F6）已暂停。下文保留旧假设、实验建议及来源，不列入当前计划。普通模式请直接使用[首轮实机清单](field-guide.md)。

[当前进度](README.md) · [机型与端口](hardware.md) · [实机手册](field-guide.md)

<a id="sub"></a>

## 哪段链路还没有证据

要区分两个动作。**先让指定 HDMI 口持续向副路送图，再从这条活动路径取帧。** 找到后一个函数，仍要查前一个动作由谁发起、释放时是否依赖第二个显示窗口。

下表来自 [旧 Merak 实现](https://github.com/TCLOpenSource/mt9653/tree/85db067ea371bb87753370ab99ced1e1f8ced3d8)。[输入枚举](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/linux/mtk-v4l2-srccap.h#L729-L765)未给出原生 DP 通路。以下结论限于该版本。

| 环节 | 可核实的逻辑 | 核对 32U 时看什么 |
|---|---|---|
| 分配源 | [输入时钟](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L330-L367)和 [HDMI 视频选择](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-hdmirx/mtk_srccap_hdmirx.c#L1294-L1303)带设备号 | B 绑定哪个实例，是否替换或暂停 A |
| 副路事件 | [SRC0 和 SRC1](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-common/mtk_srccap_common.c#L925-L975)分别选 IP0 和 IP1。[软件模式](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L2241-L2283)按实例挂接中断 | 观察 B 专属事件，系统总中断无法归因 |
| 写内存 | [IPDMA 路径](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-memout/mtk_srccap_memout.c#L355-L374)区分 0 和 1。[处理线程](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L1321-L1341)推进队列 | 取得带 B 独有标记的有效缓冲 |
| DIP 旁路采集 | [SUB 属于源端](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L2181-L2219)，走[实时采集分支](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L4464-L4499)，有[连续缓冲](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3001-L3019) | [选点](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L4445-L4461)只保存位置并清连续标志，没有启动另一物理口 |
| 窗口依赖 | [输入有效区](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L489-L523)描述采样范围。合法 SUB 在 [SetWinId 前返回](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3188-L3205) | 局部代码未要求新视频面。还需确认厂商会话、电源和实际显示窗口 |

<a id="firmware"></a>

## 优先核对本机接口

从原厂单路日志中的 `startMainVideo`、`onTune`、`onSetSurface` 向上找调用者。`startSubVideo`、`queryConflict`、`ICapture` 和 `getCapturePointInfo` 只是检索词。分开记录物理源 ID、采集点和写入引擎。用[同型号证据](hardware.md)校准标识。

原生 Android 14 r1 的 [JNI](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/services/core/jni/com_android_server_tv_TvInputHal.cpp#L56-L80)把配置标为独立视频源，而[抓帧入口](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/services/core/java/com/android/server/tv/TvInputHardwareManager.java#L1144-L1159)只接受缓冲生产者，并且[安排首帧后停止](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/services/core/java/com/android/server/tv/TvInputHardwareManager.java#L543-L564)。先确认小米是否另有实现。普通 TvView 就绪回调不能交付连续 B 像素。

## 三种容易误判的结果

- **缓冲完成或编号递增。** [硬件与旁路模式](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-memout/mtk_srccap_memout.c#L2811-L2830)入队即可完成，[出队](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-memout/mtk_srccap_memout.c#L3195-L3215)用软件自增 frame_id，另有[软件唤醒入口](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L3722-L3728)。逐帧核对内容。
- **拿到变化的整屏。** 让 B 单独暂停，再让 A 单独暂停。若缓冲跟随 A 或混入菜单，核查点位和回退策略。B 被遮挡、移出屏外或缩至极小仍可能占用视频面。
- **找到图形透明度。** [GOP 像素透明度](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L2432-L2446)和 [G2D 内存源色键](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/mtk-g2d-utp-wrapper.c#L488-L504)均不能证明外部视频面可按黑色直接透明。[GOP 的 TransColor 写入口](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L604-L609)直接返回。

<a id="latency"></a>

## A 变慢时才查这些条件

先分开比较原厂全屏、探针全屏、增加视频面和只采集 B。[旧 KMS](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L1834-L1891)的硬件缓冲分支检查窗口数、全屏和同步。`rwdiff` 为 0 也不能替代光学测量。[旧采集启动](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-memout/mtk_srccap_memout.c#L3440-L3474)用固定设备号 0 设置读写距离，需核实本机是否有同样行为。

<a id="links"></a>

## 低速通过、高速失败时才查这些条件

1. [DSC 初始化](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/utp/drv/hdmirx/mdrv_hdmi.c#L1082-L1102)查询实际数量。[监测代码](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-hdmirx/mtk_srccap_hdmirx.c#L735-L774)在特定变化下选到 D0。核实两口实际压缩、PPS、解压器归属和是否失锁，枚举数量不能回答并发能力。
2. [DIP 裁剪宽度](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3926-L3936)随源与目标引擎比值变化。例如 3840 输入、4 对 2 会回报 1920。[裁剪检查](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L2000-L2017)本身未强制该上限。验证同一帧左右边缘和中心是否同时保留，避免把放大的局部当作全幅。
3. 分开记录输入刷新、采集频率和最终显示的不同画面数。逐项核验[延迟](latency.md)、色度及 HDR。

<details>
<summary>历史资料，仅供追溯</summary>

<a id="plan"></a>
<a id="run"></a>

[当前验收流程](field-guide.md) · [原始长文与引用](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md) · [历史对照表](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#plan)

<a id="hud"></a>
<a id="hid"></a>
<a id="high-rate"></a>

[离线前景编码](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#hud) · [USB 拓扑](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#hid) · [鼠标报告率](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#high-rate)

</details>
