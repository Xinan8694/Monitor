# Redmi G Pro 32U 2026 双输入硬件调查

2026-12-27 · 目标为两台电脑各自直连、两路均为 3840×2160 160 Hz，在显示器内以 B 的黑色选通 A，输出同分辨率同刷新率。没有接触项目实机。下文的同型号记录来自第三方，代码结论标明平台，带宽为计算值。

**优先验证 DP 主路 + HDMI 副路。** 先分开验证两路接收、两个实际视频窗口和像素键控。新发现的关键区别是 DP 和 HDMI 在该固件上有不同的 TV Input Service。某些旧版 MTK 应用会拒绝同类型组合，驱动又可能限制多窗口缩放。双 HDMI 或并排测试单独失败时，还需要交换端口、主副角色和窗口几何。[上机操作](field-guide.md) · [离线复验](offline.md)

**后续调查**见 [单视频窗口的低延迟条件](deep-dive.md#latency)、[副路独立采集与色键调用链](deep-dive.md#sub)、[同平台机型及 4K 图层实测](deep-dive.md#firmware)。优先确定 A 保持全屏时能否持续获得 B 的新帧。旧版的 rwdiff、TransColor 和 ARGB 格式分别描述读写距离、图形能力及存储格式，不能单独证明已实现视频键控。

## 已锁定的范围

| 证据层级 | 可以确认的内容 | 不能据此确认的内容 |
|---|---|---|
| 同型号 [Aerial #1949](https://github.com/pengchujin/aerial-tv/issues/1949) | 用户标注 32U 2026。系统报告 MiTV-MFFU1、beekeeper、hardware mt9655、Android 14、OS3.0.120.0.UFFMAMN，界面 1920×1080@60。列出 4 个 HDMI/DP 直通 ID | 这份日志的四个连接状态均非 connected。无法从枚举确定实际接收、PHY 数量、板上独立芯片或本机固件 |
| 同型号 [ViceHUD-TV 设备报告](https://github.com/vyouweiyou/ViceHUD-TV/blob/f8b5a6ee670130ed6ef78b8c985c41b432c35c26/docs/DEVICE_REPORT.md#L42-L74) | 普通 APK 的单路 TvView 和应用内透明 PopupWindow 能在面板共存。HDMI 2 的输入日志有 4K60。该项目[筛选 HDMI](https://github.com/vyouweiyou/ViceHUD-TV/blob/f8b5a6ee670130ed6ef78b8c985c41b432c35c26/prototype/tif/TvViewActivity.java#L367-L385)，会漏掉 DP 类型 | Android 图形层可叠字不能证明第二路视频可键控。普通系统悬浮窗还曾被厂商停止。4K60 的信号日志不直接测量面板刷新 |
| 同型号 [MI-HDR-Control](https://github.com/Korhii/MI-HDR-Control/blob/4d9d82332ef9e2bfbeb4be1a8d509ba45f9e2a90/README.md#L31-L39) 及[模型注册表](https://github.com/Korhii/MI-HDR-Control/blob/4d9d82332ef9e2bfbeb4be1a8d509ba45f9e2a90/resources/models/registry.json#L4-L13) | 作者自用 32U 的内核记录为 5.15.148-android14-11-g37010446f523，32U 样本的背光配置名 ptbcn1l、led_type 113 | 背光算法里的 alpha 和 blend 控制区域控光。它们和视频合成是不同模块。屏型可能随批次变化 |
| 系列资料 [Beekeeper](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/README.md#L9) | 27U 也能报 MiTV-MFFU1。原始[产品 XML](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/magisk/src/4kui_switch/original/mitv.config_product.xml) 的 multi_screen_settings=NO、support_multi_screen_same_color=YES、support_hdmi_game_60_direct=YES | 多屏同色、游戏 60 Hz 控制项、设置页开关没有给出双输入能力。该文件未与本台 32U 做哈希核对 |
| 商品与芯片资料 | [发布参数](https://www.ithome.com/0/938/848.htm)列出 4K160 / FHD320、两 HDMI 2.1、DP 1.4 和 USB-C。[MediaTek Pentonic 800](https://www.mediatek.com/products/smart-home/pentonic-smart-tvs/pentonic-800) 分别标出显示上限 4K165 与 ME/MC 上限 4K120 | 只用该产品页说明显示与处理上限可以不同。未以此认定具体 SKU、实际内存位宽、双输入总吞吐或直通结构 |

**平台识别置信度高，板级拓扑未定。** 相同 Android 标识跨尺寸复用。另有[其他厂商样本](https://github.com/Gathin23/cleanyourtv/blob/b329a1d756f80663e97d2de29ab593e5b81fff66/docs/devices/hisense-85e7q.md)把 MT9655 与 mt5877 同列，故扫描时两个字符串都保留。缺少本机设备树、厂商模块和电路资料前，不给外置 DP 桥、TCON 或 DSC 数量下结论。未找到能核验适配本机的完整公开 OTA 或本机厂商显示驱动源码。公开 [TCL mt9655](https://github.com/TCLOpenSource/mt9655/blob/941c8ab356a90a1170388a21f6617a177731832a/README.md) 的[内核版本](https://github.com/TCLOpenSource/mt9655/blob/941c8ab356a90a1170388a21f6617a177731832a/Makefile#L2-L4)相似，构建说明使用 GKI。其 media/platform 和 DRM 目录未提供以下所需的 MTK TV 专用实现。

### 四套编号分开记录

| 物理标签 | 小米播放器 input 候选 | Aerial 日志中的 TIF id | Android 类型 |
|---|---:|---|---|
| HDMI 1 | 23 | com.mediatek.tvinput/.hdmi.HDMIInputService/HW5 | HDMI |
| HDMI 2 | 24 | com.mediatek.tvinput/.hdmi.HDMIInputService/HW6 | HDMI |
| DP | 29 | com.mediatek.tvinput/.dp.DpInputService/HW9 | DISPLAY_PORT |
| USB-C | 30 | com.mediatek.tvinput/.dp.DpInputService/HW10 | DISPLAY_PORT |

TIF ID 来自上述 32U 诊断，播放器编号是应用映射。[XHFlow 的机型表](https://github.com/XHFO/XHFlow/blob/88665d9953cb7e00faa4d5005881e73ecc383122/app/src/net/xhfo/tvwled/DisplayEnvironment.java#L74-L90)和 [27U 工具](https://github.com/HanHan666666/redmi-g-pro-27u-monitorswitch/blob/a4586cc23eace49974a31422dc891404dbb3f0b3/README.md#L189)提供交叉参考。XHFlow 还用 34 指内置画面。MTK 内部 sourceId 要从当前固件的 source record 确认，内核 Port 0/1 要靠单路插拔标定。切勿将任意两列按固定偏移量换算。DP 与 USB-C 属于同一服务，是否共享接收资源待测。

## 各层实际能回答什么

1. [XHFlow](https://github.com/XHFO/XHFlow/blob/88665d9953cb7e00faa4d5005881e73ecc383122/app/src/net/xhfo/tvwled/ColorClient.java#L44-L60)将采样点打包取色，适合当低速旁证。可在 A、B 的不同区域分别翻转大色块，看采样点跟随谁，判断取色位置可能在混合前还是混合后。需先独立校准坐标与采样延迟。没有看到独立 B 全帧像素出口。
2. Monitor 自带 JAR 与 HanHan 的 Assets 版本 Git blob 同为 a7bbc0e5327f98ead6a4acc35bf71bafc30e7ede。DEX 有 TVNative、工厂显示和画质配置字符串。[新版 Toolbox](https://github.com/YiHoooong/Mimonitor_Toolbox/blob/859ce4f3692e5288a877106391ce59c8043552db/tools/mtk_direct/MtkDirectTool.java#L939-L958)的 setInputSource 会停止原播放器再启动指定输入。这条路径会打断并发实验。没有替换生产 JAR，也不复用原有写入或提权通道。
3. [Android 14 硬件管理器](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/services/core/java/com/android/server/tv/TvInputHardwareManager.java#L405-L443)按 deviceId 管理连接，[dump](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/services/core/java/com/android/server/tv/TvInputHardwareManager.java#L802-L812)可记录绑定和配置。两个 TvView 对象不保证存在两条下游硬件通路。[流类型](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/media/java/android/media/tv/TvStreamConfig.java#L30-L35)中 1 是独立视频源，2 是缓冲区生产者。枚举 2 也不能证明普通 APK 能连续取帧，标准[抓帧入口](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/services/core/java/com/android/server/tv/TvInputManagerService.java#L2438-L2485)有权限检查。
4. [TvView.setMain](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/media/java/android/media/tv/TvView.java#L213-L251)涉及 HDMI-CEC 主设备，不能据此选择硬件主副视频。setZOrderMediaOverlay 仅安排 Surface 相对顺序。黑色 RGB 输入不带透明标志。常量 alpha 会使所有像素一起混合。没有视频面上的源色键、黑色到 alpha 的转换或等价的像素选择，B 的黑色仍会覆盖 A。

## 两个可检验的 MTK 路由假设

**假设一，主副视频需要单独选路。** 对 [Oceanus 中的历史 twoworlds JAR](https://github.com/chencong1254/oceanus/blob/92ec2d6e5a94159dae1ce7f1183dcc93dd85c7df/jar-project/SkyworthMtkTvInput_N/app/libs/com.mediatek.twoworlds.tv.jar)做了静态字节码分析。[复验命令](offline.md)给出文件摘要及类名。以下每一项都需要先匹配本机 APK/JAR，在现固件中确认方法体、签名、权限、输入编号和调用方。

| 历史类 | 字节码能确认的行为 | 对实机的意义 |
|---|---|---|
| MtkTvInputSourceBase | queryConflict(int,int) 先用 InputSourceRecord.getId 校验，再调 TVNativeWrapper.queryConflict_native。非法 ID 可抛异常，底层特定异常被捕获时局部变量仍可能是初值 false | 仅凭返回 false 不能判定组合可行。取证时要看调用是否实际完成 |
| MtkTvMultiViewBase | isMultiviewInputsourceAvailable(int,String) 校验 main/sub 路径并调同名 native。还有 setNewTvMode、startMainVideo、startSubVideo 和停止操作 | 至少在这套旧中间件里，选择输入、路径可用、切换多窗模式和启动窗口是不同步骤 |
| MtkTvMultiViewBase$Region_Info_T | x、y、width、height 四个整数 | 窗口尺寸信息没有给出色键或逐像素透明 |
| MtkTvConfigTypeBase | 例如 g_pip_pop__pip_pop_tv_mode、g_pip_pop__pip_pop_pip_size，另有焦点、位置和 Android POP 模式 | 这些是离线检索词。没有证据支持将旧值表或方法直接写入 Redmi |

[旧 HDMIInputService 的 onTune](https://github.com/chencong1254/oceanus/blob/92ec2d6e5a94159dae1ce7f1183dcc93dd85c7df/jar-project/SkyMtkAndroidTvInput/app/src/main/java/com/mediatek/tvinput/hdmi/HDMIInputService.java#L808-L855)在 URI 字符串中查 main/sub，常规路径可能都被选到 main。[同一个类的 acquireHardware](https://github.com/chencong1254/oceanus/blob/92ec2d6e5a94159dae1ce7f1183dcc93dd85c7df/jar-project/SkyMtkAndroidTvInput/app/src/main/java/com/mediatek/tvinput/hdmi/HDMIInputService.java#L502-L538)甚至为副路选择不同 deviceId。因此两次标准 tune 导致 A 被 B 替换时，先核对副路选择机制。Android 14 的 [TvContract](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/media/java/android/media/tv/TvContract.java#L719-L725)按路径判断 passthrough，实验探针的可选 subHint 保留标准路径，只给 B 增加查询参数。这个参数是为检验旧代码子串判断而设计，未发现 Redmi 对它作出承诺。新款同系列[代码](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/xposed/src/signal-keep/src/com/beekeeper/signalkeep/HookEntry.java#L102-L112)指向 AbstractTvInputServiceBase$AbstractTvInputSession 和 mStreamOpened，说明还要查继承的会话类及 Surface 生命周期。

**假设二，端口组合可能被上层策略拦截。** [旧 LiveTV 客户端](https://github.com/cybernhl/LiveTVdemo/blob/43e258d8412bb182971757c8d7eb2b61cc10d529/app/src/main/java/com/mediatek/wwtv/tvcenter/nav/input/AbstractInput.java#L187-L216)直接把同类型组合判为冲突，在后续分支才查询不同源的冲突。[MultiViewControl](https://github.com/cybernhl/LiveTVdemo/blob/43e258d8412bb182971757c8d7eb2b61cc10d529/app/src/main/java/com/mediatek/wwtv/tvcenter/nav/util/MultiViewControl.java#L586-L649)有重绑主副源的逻辑。这个发现支持优先测试异类组合。它没有证明当前固件必然禁止 HDMI + HDMI，也没有证明 DP 和 HDMI 会分到不同硬件资源。

## 驱动层能查到什么

下面都来自 **TCLOpenSource/mt9653 的 Merak 参考实现**。这些名字帮助定位本机证据。绝不把旧枚举数、限制或二进制 ABI 当成本机规格。

| 阶段 | 参考源码 | 应如何解读 |
|---|---|---|
| 端口与输入锁定 | [HDMI_INFO 字段](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-hdmirx/mtk_srccap_hdmirx_sysfs.c#L346-L445)、[表格输出](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-hdmirx/mtk_srccap_hdmirx_sysfs.c#L835-L902) | 固定表头可以多于实际列，未锁定时表格可能仍填值。只有 Clock Detect 和 DE Stable 同为 1 才标 stable_hz。再核对逐行、宽高、色深、FRL、DSC 状态。同表读数是顺序采样 |
| DSC 与采集 | [DSC PPS 与 MUX 查询](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/linux/mtk-v4l2-srccap.h#L221-L245)、[采集计数](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L5269-L5285) | 接口数、IPDMA 数、DSC 路由资源数各有含义。DSCL 通常指缩放，不能用名字判断 DSC 解压数量 |
| PQ 与窗口 | [PIP 与 4K PIP 独立字段](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/linux/mtk-v4l2-pq.h#L1639-L1647)、[按窗口与全屏采集枚举](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/linux/mtk-v4l2-pq.h#L504-L509) | 即使找到了 b4K2KPIP_Supported，也需追问是 4K 输出加小窗还是两个满幅 4K160 |
| 视频面 | [MEMC、MULTI_WIN、两个 SINGLE_WIN 和 BYPASS](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/drm/mtk_tv_drm.h#L332-L350)、[多窗缩放检查](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L3928-L3949) | 该实现的多个 MULTI_WIN 窗口若源尺寸与显示尺寸不等会报错。应试等尺寸几何，并对比小窗、同宽覆盖、两路各自单路。TvView 逻辑尺寸仍不等同物理视频面尺寸 |
| 图形与视频混合 | [GFX_ALPHA_MODE 限 GOP](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/drm/mtk_tv_drm.h#L71-L78)、[像素和常量 alpha](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L2432-L2446)、[视频窗口默认 alpha](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L2128-L2177) | 需要 B 视频输入一侧的源色键或像素遮罩。图形层 alpha、视频窗口整体 alpha、背景填充和目标色键都不足以推出这个效果 |
| 输出与同步 | [frame_sync_status](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1443-L1476) 和[能力节点](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1691-L1719) | 看同步参考源、ivs/ovs、输入/输出率和 lock flag 的变化。保留原单位，按单路 60/120/160 标定。一个面板同步源也可以带两个窗口，仍需测双路实际更新 |

## 路线排序与停止条件

1. **A 直通，B 经独立视频面，在最终混合之前做 B 源色键。** 最符合延迟目标。需确认接收、解压、视频面、同步参考和键控均能同时成立。优先找视频面属性的消费者、比较色域和容差定义，追到实际视频层的硬件写入位置。若只能整层半透明，纯黑将压暗 A。
2. **保留 A 直通，只把 B 变成带 alpha 的图形面。** 当视频面缺键控，检查是否能单独把 B 导出为未缩放缓冲，交给片上图形单元生成预乘 RGBA，再交给 GOP。要求 B 有独立可访问路径、可共享缓冲和同步栅栏，图形平面与面板同尺寸同速。若出口只有最终混合画面，容易形成反馈，无法获得干净 B。若只能走 1080p60 UI，退出该路线的满规格验收。
3. **独立 B 采集作为研究支线。** [HyperionCapture 在 TCL MT5896 上的记录](https://github.com/PatrikTheDev/HyperionCapture/blob/055e515b55af24aa6b00d9f46c964c694d21e80f/docs/mediatek-tv/findings.md#L159-L190)显示不同取样位置可能有不同节奏。可用作识别采集点的对照，不构成 32U 的全帧或并发能力证明。只研究自制、无保护测试内容。
4. **若只能单选外部视频源**，已有 Android 字幕方案能用于单外部输入叠加本地图形，但不能通过本项目双线验收。若 4K160 下切到单窗口旁路，低刷双窗只能作为诊断里程碑。没有本机读数前无法断言不可行。

## 速率和延迟预算

- 单路有效像素每秒 1,327,104,000，双路共 2,654,208,000。每路 RGB 4:4:4 的 8/10 bpc 仅有效像素分别为 31.850496/39.813120 Gbit/s。未计消隐与传输开销。[DP 1.4 HBR3 可用 25.92 Gbit/s](https://www.vesa.org/wp-content/uploads/2017/06/VESA-DP-Tech-Update-62117.pdf#page=13)，若坚持 RGB8 原尺寸，DP 这一路需要压缩或其他更高速传输。YCbCr 4:2:2 或 4:2:0 会削弱单像素彩色轮廓，不能默认等价。
- [HDMI FRL](https://docs.amd.com/r/en-US/2026.1/pg350-v-hdmi-txss1/HDMI-2.1-Transmitter)按 48 × 16/18 算出编码后的理论上界约 42.67 Gbit/s，仍有 FEC 和其他负担。不能仅凭有效像素预算断言必须或无需 DSC。双 HDMI 若均能确认未压缩，可用于隔离共享解压资源的影响。
- 举例假设外存按 4 字节/像素，无片上复用和压缩，每次完整读或写约 5.308416 GB/s。B 写入、读出、写 RGBA、扫描读取共约 21.23 GB/s。两路都写入、读出，再写合成结果并读出约 31.85 GB/s。行缓冲、片上直连、位宽、压缩、平铺与读写调度会改变流量，不能据此反推本机内存或否定硬件混合。
- 帧周期 6.25 ms，双机无共同时钟。相对漂移 100 ppm 时约 62.5 秒积累一帧相位差。即使都报告 160.000 Hz，稳定输出也可能需要异步缓冲或周期性重复/丢弃 B。优先以 A 为同步参考，分别记录两路的重复、跳号、撕裂和附加延迟。1 秒计数、45 秒探针都不足以证明长期无漂移。
