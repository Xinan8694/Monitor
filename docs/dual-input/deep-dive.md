# Redmi G Pro 32U 2026｜保住 A 的 4K160，再把 B 变成一层字

**增量调查 · 2026-12-27 · 没有项目真机**

对照 [Monitor 的双输入文档与工具](https://github.com/Xinan8694/Monitor/tree/c521e2ef2ed707a0879297bbc0357580d9774bfd/docs/dual-input)，固定到 `c521e2ef2ed707a0879297bbc0357580d9774bfd`。只研究自己的电脑、授权设备和无保护测试画面。文中不包含刷机、驱动写入或修改权限的步骤。

**优先做三件事。** 让 A 保持原厂全屏路径，用原厂准星测出图形层的代价。让 B 输出独立、可丢帧的文字或轮廓快照。让键鼠控制独立于视频，给两台主机各留一个常在线的 USB 设备。若必须让 B 的视频线直接进屏，先找“副路采集但不占第二个视频窗口”的证据。

[双路研究首页](README.md) · [上机手册](field-guide.md) · [延迟对照](latency.md) · [离线输出](hud-sparse-results.json)

[1 单窗口与延迟](#latency) · [2 副采集与色键](#sub) · [3 同芯固件与 4K 图层](#firmware) · [4 稀疏传输](#hud) · [5 双机键鼠](#hid) · [6 链路与外围设备](#links) · [7 到机决策](#plan) · [运行脚本](#run)

### 证据口径

- **实证**分为【32U 记录】【同系记录】【异机记录】【源码】【规格】【本次离线】。记录是第三方在其设备上的报告。源码只保证该版本存在相应逻辑。规格限于声明的功能。
- **推演**给出必要条件、失败判据和替代解释。**脑洞**指尚缺关键设备证据或需要另做硬件的设计。
- 本文把“满血”拆开检查。A 需有 3840×2160 的不同画面以 160 Hz 更新，保持单路可用的 RGB / 4:4:4、位深、HDR 与 VRR 能力，比较画质、延迟和尾部抖动。固定 160 和 VRR 变帧分开验。B 的栅格、更新率和响应另记。严格抠黑以约定颜色域中的 RGB 全零透明，码值 1 也保留。若以美观为先，可另测带真实覆盖率的抗锯齿。
- [仓库严格目标](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/docs/dual-input/hardware.md)要求双线各自 4K160 并在显示器内合成。下表中只有前两项有机会通过该目标。其余方案保留体验的不同部分，不能混报。

| 方案 | 对 A 的影响 | B 的代价或上限 | 建议 |
|---|---|---|---|
| 两路外部视频，B 所在视频面直接色键 | 多窗口可能改变读写间距和同步 | 未找到本机视频面键控消费者 | 保留严格目标，先取证 |
| B 保持接收，只采集副路，再生成图形面 | 争取 A 独占视频窗口，仍有总线竞争 | 需证实无窗采集、格式、授权与 160 次独立更新 | 最值得钻的屏内路线 |
| B 发送绘图数据到原厂 A 上方的图形层 | 不需要 A 上装接收软件，不新开第二个视频输入 | 32U 的第三方图形层可能只有 1080p60，甚至被清理 | 首选无主机改动实验 |
| B 发送绘图数据到 A 的合成器 | 保持一根视频直连，可能改变 A 的呈现模式 | A 能运行接收器，独占全屏和 HDR 另验 | 首选追求 4K 字形和高频指针 |
| B 的 HDMI 单独接采集器 | A 不穿过采集器 | B 有采集与转换延迟，严格抠黑受颜色格式影响 | B 只能给视频时的退路 |
| 光学合束或外部 FPGA | 光学方案不碰电气链路，FPGA 放弃物理直连 | 前者只能加光，后者成本与协议风险高 | 研究样机 |

<a id="latency"></a>

## 1　全屏单视频窗口与低延迟的关系

**【源码 · 旧 Merak】** 以下代码来自 [TCLOpenSource/mt9653 的固定版本](https://github.com/TCLOpenSource/mt9653/tree/85db067ea371bb87753370ab99ced1e1f8ced3d8)。未核验它与 Redmi MT9655 使用相同驱动、设备树或 ABI。

1. [视频窗口计数和判定](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L1825-L1854)把 MEMC、MULTI_WIN、SINGLE_WIN1、SINGLE_WIN2 四类计入 `windowNum`。图形 GOP 没进入这个求和。在 `BUF_MODE_HW` 分支，要求 **窗口数恰为 1、输出锁定、目标宽高等于屏幕有效区**，再满足 VTTV 的规定比例 1∶1、1∶2、1∶4 或 FRAMELOCK，才把 `rwdiff` 设成 0。条件失败时[设为 1](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L1886-L1896)。
2. 这条值走到了[读写保护和硬件提交](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L1984-L2006)，更新流程[确实调用它](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L3539-L3552)。但 SW、PRE_HW、PRE_SW 和[中断更新](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L3965-L4003)另有分支。[头文件对 BUF_MODE 另有 MEMC 限定注释](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/drm/mtk_tv_drm.h#L177-L186)。需要核对本机实际命中的分支及 A 是否被重新提交。不能从打开 B 直接推出 A 增加一帧。
3. [VTTV 相位算法](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_pnl/mtk_tv_drm_video_panel.c#L2341-L2375)还检查同步参照面是否为硬件缓冲和全屏。对普通非 8K 分支，[常量](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_pnl/mtk_tv_drm_video_panel.h#L66-L69)给出 100/1000 与 500/1000 个垂直总行周期。按假设的 160 Hz 匀速扫描，相位设定差的量级为 0.4 × 6.25 = **2.50 ms**。这是相位预算示例，不能当成点击延迟，也不能与读写间距机械相加。
4. [仓库 Probe.open](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/android/Probe.java#L100-L111)在 `idB != null && layout == split` 时，连 A 首次创建的宽高都减半。`pip` 只改 B。因而 **split 在 B 出现之前就可能丢掉全屏优势**，包括 [A 回调稳定后等待的五秒](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/android/Trial.java#L38-L47)。TvView 的逻辑尺寸还要由真实视频面几何确认。

**【推演】** 把“能否同时看见”与“谁破坏了低延迟”拆成两个实验。前者沿用仓库 split。后者先做下表，保持同一输入、固定场景和同一高度的光学标记。原探针只覆盖部分行，表中注明需要新原型的项。

| 对照 | 保持 A 全屏时只改变一项 | 能排除什么 |
|---|---|---|
| F0 → F1 | 原厂画面 → 打开原厂准星，随后试 FPS 计数器 | A 自己的 OSD 就足以改变路径吗 |
| F0 → F2 | 原厂画面 → 探针单路全屏 | 托管 A 的应用变更有无代价 |
| F2 → F3 | 探针单路 → 加自绘透明静态层，再让它动。需新增绘制 | 透明面、实际绘制频率是否分别影响 A |
| F2 → F4 | 同一布局先保持全屏 A，再以 pip 加入确实在动的 B | 第二视频面代价，避免先缩 A |
| F2 → F5 | 只缩 A，不调 B。需另加几何对照 | 相位或缩放变化能否单独解释退化 |
| F0 → F6 | 原厂全屏 A，加 B 的独立采集，不创建可见 B 视频面。需先找到入口 | B 的接收或内存流量本身是否影响 A |

每个变化做 A→变化→A 的回切复核。先采短快照，再停止诊断流量测延迟。若只在 F4 恶化，优先转单视频面。F3 就恶化则先试更小的图形缓冲与更低的更新率，再比较主机侧合成。

### 为什么延迟字段可能误报零

**【源码】** [GET_VIDEO_DELAY 结构体](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/drm/mtk_tv_drm.h#L915-L921)包含 `mdgw_delay_ms[]` 和 `mdgw_rw_diff[]`。在[这份实际实现](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_video.c#L952-L991)中，前者用整数表达式 `(1000 / u32OutputVfreq) * rwdiff`，后者在该函数内没有逐项赋值。[常量](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_video.c#L24-L27)是 1000，而[面板初始化](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_pnl/mtk_tv_drm_video_panel.c#L1362-L1367)用 60000 表示 60 Hz。只要沿用毫赫兹单位，整数除法就先截成零。`sw_delay_ms` 也只是[提交开始至显示中断附近的时间差](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L3788-L3817)。**驱动报 0 ms 无法证明零延迟。**

**【源码】** 补看 [mtk_dbg/debug_info](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1303-L1353)。第一张表按视频面种类，第二张按窗口编号。格式是十六进制，`f00 × 870` 才是 3840 × 2160。对照 `rwdiff / protectVal / bufferwidth / disp W / disp H / crop W` 与 [frame_sync_status](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1443-L1476)。表里有旧状态和初始化值，不能拿非零列数判活，也不能把读数当成面板实测。

**【源码】** [若干属性登记为只读](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1715-L1727)，但[读取函数会操作背光、视频静音](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1557-L1598)，还有[读取就更改恢复模式的项](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1393-L1409)。不要对整个目录批量读取。附带探针只读选定项。

<a id="sub"></a>

## 2　从副路接收到键控，逐段追到调用方

**【推演】** 目标路径为 A 维持唯一全屏视频面和同步参考。B 由第二个接收路径送到 SRCCAP（输入采集），再由 IPDMA（输入端写内存）或 DIP（画面截取与处理引擎）单独输出。对 B 做图形处理后交给 GOP（图形平面）。把 A 带进任何一次全帧拷贝都会改变这条方案的性质。

这条路径是待验证的设计。图中的每条箭头都需要在本机找出真实的数据流，尤其要验证副路能否脱离可见视频窗口。

```mermaid
flowchart TB
    A["A · DP 4K160"] --> V["唯一全屏视频窗口"]
    B["B · HDMI"] --> S["SRCCAP_SUB 副路接收"]
    S --> D["DIP 或 IPDMA 取帧"]
    D --> G["G2D 或 GPU 去黑"]
    G --> O["GOP 透明图层"]
    V --> M["硬件混合"]
    O --> M
    M --> P["4K160 面板"]
```

### 2.1　比数 HDMI 口更有价值的三处证据

| 旧驱动实证 | 可以推出的实验 | 不能推出的结论 |
|---|---|---|
| [采集源设置](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L342-L366)按设备 0/1 分别选 IPDMA 时钟，又按 HDMI1–4 选时钟名。[MUX 实现](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-mux/mtk_srccap_mux.c#L142-L164)把设备号和源一起传下去，HDMI 和同序 DVI 使用同一 MUX 枚举 | 找两个独立采集实例的当前源。逐根插拔，对照不同设备路径 | 旧款两个 ID 不能证明 32U 双 FRL。DVI 名字也不能判定实物接了 DVI |
| [源映射导出](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L5176-L5198)按行输出 `source / data_port / sync_port`，[当前源](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L4428-L4439)甚至拼作 `actice`。[两个组都登记映射和缓冲能力](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L5294-L5356) | 记录 `src_data_sync_port_num`，比对主副实例映射、换口时的当前源和稳定标记。不同编号先标定，再谈共用 | 这是配置映射。相同映射表可由两个实例共同读取，表相同本身不能证明只有一个接收器。旧表 HDMI 段不直接标 DP |
| [DIP 源枚举](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/linux/mtk_dip.h#L104-L123)把 SRCCAP_MAIN、SRCCAP_SUB、PQ、ALL_VIDEO、OSD 分开。[选源](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L1635-L1671)、[时钟父项 0/1](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L1819-L1829)与[最终提交 SetMux](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3237-L3255)确实区分主副路 | 优先寻找能选择 **SRCCAP_SUB** 的现有厂商服务。先只取 B 的小区域，A、B 和 OSD 各给完全不同的时序签名 | SUB 是内部路由位置，并不固定指 HDMI 2。采集点存在不保证副路能在无可见窗口时运行 |

**关键反证实验。** A、B 和本地图形各放一个不同周期的二值标记，例如每 7、11、13 个自身更新翻转一次，另做静止与换色。先证明采到的只有 B。再撤掉 B 的可见面但保持接收请求，至少跨过多次 B 翻转，确认采到的是新帧。若只跟 A，取错了源。若跟着 OSD，混到了图形。若撤窗即停，说明当前会话仍依赖可见输出。把透明度改成 0、移到屏外或缩成 1×1 都可能触发裁剪、停流或继续占窗，均不能替代这次实验。

**【源码】** DIP 有[单次触发与连续缓冲两条分支](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3001-L3019)。其[帧率参数解释](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L5132-L5155)把分母和分子分别用作输入、输出速率，且设置输入时会[清掉连续标志](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L4445-L4461)。因此旧平台上能抓一张、第二张不动，不足以判定硬件只能单帧。也值得检查能否让 B 低频采集，减轻后级流量。接收器和 DSC 前端的负载仍可能保持原值。

**【源码 · 排除假阳性】** DIP 的 [V4L2_CID_ALPHA_COMPONENT](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L4396-L4405)只写一个标量，传给 [SetAlpha](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3250-L3259)。即使出来的是 ARGB，该操作本身也没有按黑色生成遮罩。还有一处容易误判的返回值。[设置采集时钟的函数](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L1853-L1869)可能返回 false，但[该处调用者](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3239-L3255)把结果放进 bRet，紧接着的判断却读上一步的 ret。至少这一处检查不能证明时钟切换成功。保留变化帧号与完成时标，避免用接口未报错代替像素证据。

**【源码】** [SRCCAP 队列](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L4213-L4254)两边使用 VB2_DMABUF，且有 [RGB / ARGB 内存输出分支](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-memout/mtk_srccap_memout.c#L2107-L2174)。另一边 [DIP 队列](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-caps/mtk_dip.c#L3844-L3870)采用自定义 USERPTR，图形加速器[接收的是缓冲布局和地址等信息](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/mtk-g2d-utp-wrapper.c#L322-L359)。这些接口不能按名字直接串接。必须逐层匹配同版本的分配器、像素排列、行步长、压缩修饰、可导入性和完成栅栏。普通应用可访问的合法出口优先，勿套用旧 ioctl 编号、地址或结构体。

**【异机记录】** [HyperionCapture 对 TCL 的运行记录](https://github.com/PatrikTheDev/HyperionCapture/blob/055e515b55af24aa6b00d9f46c964c694d21e80f/docs/mediatek-tv/findings.md#L33-L55)将实时捕获与内存间缩放分开，[参数记录](https://github.com/PatrikTheDev/HyperionCapture/blob/055e515b55af24aa6b00d9f46c964c694d21e80f/docs/mediatek-tv/findings.md#L110-L136)含裁剪区域、引擎、输出格式和目标缓冲，[原型测试](https://github.com/PatrikTheDev/HyperionCapture/blob/055e515b55af24aa6b00d9f46c964c694d21e80f/docs/mediatek-tv/prototype-results.md#L37-L69)还显示重复的单次捕获与连续流并不等价。可找 `vendor.mediatek.hardware.capture.ICapture/default`。不要把旧内核枚举的顺序硬套到另一代 HAL 的 `capPoint`，也不要把 `hwEngine` 当成 HDMI 口号。仓库的 [probe.py](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/probe.py) 会筛选服务和库名，[index_device.py](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/index_device.py)着重 APK/JAR。若只有后者的报告，很容易漏掉厂商原生服务、图形 HAL 和内核模块。

### 2.2　真正找到的两个颜色键线索

**【源码 · GOP】** 旧驱动有 `mtk_drm_capability_GOP0_TransColor`，还给其他 GOP 注册同类字段。它来自[设备树 capability 位](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L2126-L2177)，可由[对应 show 函数](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L351-L364)读出。更关键的是[同名 store 直接返回 count](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L604-L609)，写成功也不会打开透明色。[底层函数](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/gop/drv/drvGOP.c#L870-L898)确实把使能传给硬件层，而[找到的初始化调用](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/gop/api/mapiGOP.c#L1451-L1456)传的是 FALSE。它是后续查找图形面键控的线索，尚缺可控的键值、比较域、开关调用者和本机支持。完全不能把该字段解释成 HDMI 视频面已经支持源色键。

**【源码 · G2D】** 证据更完整。[UAPI 结构](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/include/uapi/linux/mtk-v4l2-g2d.h#L290-L309)区分 SRC、DST 和比较模式。[包装层](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/mtk-g2d-utp-wrapper.c#L488-L505)可调用源键，[图形 API](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/utp/apiGFX.c#L223-L244)保存两端颜色，[命令提交](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/utp/mapiGFX.c#L1481-L1487)把这两个字段送进转换函数，[转换层](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/utp/mapiGFX.c#L921-L944)分别转换上下限，[GE 驱动](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/utp/drvGE.c#L529-L570)将比较方式和两端值交给硬件。真正有趣的细节在包装层 495–496 行。**colorS 和 colorE 都取了 range.color_s**。在这条代码路径上，请求 0–8 实际可能只剩下 0–0。精确黑恰好是最适合先测的条件。该问题只在此版本源码中确认。

**【推演】** 如果有授权的 B 缓冲，先在离屏目标上清为 RGBA 全零，再对 B 做源键 BitBlt，令命中者不写目标，未命中者写入原色和不透明 alpha。验证源 alpha 若为 0 或未定义时的行为，验证整幅清屏或旧脏区清除。最后把目标作为预乘透明面显示。不要直接把 B 覆盖到 A 的帧缓冲。若 GE 无法产生正确 alpha，换成只处理 B 的 GPU 着色器。纯黑、1、8、9、16、饱和蓝、上一帧留下的白线、红蓝互换能分别定位范围、透明、通道顺序和陈旧像素问题。先在源 RGB 域生成遮罩，避免有限范围或 YUV 舍入抹掉码值 1。

**【源码 · 10 位链路的断点】** [SRCCAP 输出](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk-srccap-memout/mtk_srccap_memout.c#L2219-L2233)有 ARGB2101010，[GOP 输入](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L162-L177)经[包装层](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop_wrapper.c#L84-L99)可到[底层 A2RGB10 格式](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/gop/drv/drvGOP.c#L1378-L1389)。中间的 [G2D 格式转换](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/mtk-g2d-utp-wrapper.c#L94-L121)却没有对应 10 位分支，未知值会报错并返回 ARGB8888。[源、目的缓冲](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-g2d/mtk-g2d-utp-wrapper.c#L340-L357)和颜色键都用这个转换。**两端支持 10 位，不能据此把 10 位缓冲直接交给这版 G2D。** 否则可能连通道边界都解释错。B 只有 SDR 文字时先给它单独做 8 位图形，不要主动降 A 的视频位深。若 B 必须 10 位，优先验证支持该布局的 GPU 或新版引擎。A2 仅四档 alpha，足够二值选择，平滑字体边缘要另测。

**【源码与推演】** 旧 [GOP 格式转换](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L108-L139)含 ARGB1555。只要二值透明和少量颜色的轮廓可试 16 位图形面，满幅线性单次扫描读量按 4K160 算约 2.65 GB/s，可省去 RGBA8888 的一半。每色仅 5 位，码值 1 和精细颜色无法原样保留。严格路径用足位深，另验 HDR。当前没有证据表明 32U 的 Android 合成器允许应用指定这个格式或此 GOP。

### 2.3　4K120 成功后仍要补测 144 和 160

**【源码】** [图形旁路判定](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L2502-L2556)对 primary、4K 缓冲、特定 OP 目的路径、`VSyncRate == PANEL_120HZ` 有专门的 `HighWayPath` 分支，并对 GOP0 选择旁路。代码使用等号。[GOP_DUAL_FOR_ONE_LAYER](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L40-L43)又通过[设备树解析](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L3222-L3240)进入 [GOP_Dual](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L556-L569)，字面含义就是一层可能需要两个图形单元。**这些都是旧版条件，不构成 Redmi 的 120 Hz 硬上限。**

**【源码 · 还应看输出路径】** [panel_out_model](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1379-L1384)可读出原始枚举。[GOP 初始化](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L3939-L3951)在 VG_BLENDED 分支用视频面板的 info 及 OP 路径，另一分支取独立的 gfx_info，目标为 VG_SEPARATE。若本机走后一类，先查图形端的有效区与时序，别从视频面板 4K 推出图形也为 4K。[TGEN 输出配置](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L3481-L3495)根据 cop_format 可选择 A8RGB10、ARGB8888 抖动或取整。[底层旁路开关](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/gop/drv/drvGOP.c#L1754-L1785)在使能时会把两个混合器标志置为 false，并选择 A8RGB10。它给了一条新判据。如果改刷新率后线条还在但近黑或渐变行为变了，检查图形输出格式与旁路是否同时变化。这里的图形旁路不能替代 A 的视频低延迟证明。

**【推演】** 固定同一 A 接口和色深，在 120、144、160 分别加入四种负载。先是准星，然后是局部小图层、全屏透明 4K 缓冲，最后是同一缓冲内的运动图形。比较可见性、源裁剪、合成类型、A 的读写间距和光学响应。若小图平稳而大图异常，下一步用紧包围框的局部图层。全屏 99% 透明依然可能扫描整幅。GOP 数量也不能当作还有多少空闲平面。

**【脑洞】** 可以把少数完全实心的 B 矩形切成多个不带黑底的裁剪窗，共享同一 B 帧。先用两个对齐的大色块检验。旧实现[会把显示起点向上对齐、宽度向下对齐](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L908-L916)，[对齐量取自设备树](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L3474-L3550)，而且多窗有[全屏外部窗口的特殊处理](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/video_display/mtk_tv_drm_video_display.c#L699-L713)。一像素竖线可能错位或消失。窗口数量、图层排序、能否共用源、读写间距都是阻断条件。只把它当几何诊断，复杂文字改走一个透明图形面。

<a id="firmware"></a>

## 3　把型号、固件线索和可用图层一一对上

### 3.1　谁真的能拿来做旁证

| 证据 | 值得带回 32U 的信息 | 证据边界 |
|---|---|---|
| 【规格】[MediaTek Pentonic 800 单页资料](https://www.mediatek.com/hubfs/MediaTek%20Pentonic%20800%20Infographic%200524.pdf) 第 1 页 | 除了最高四个高速音视频输入，明确列了 DP 1.4a、HDMI 2.1b FRL 48 Gbps。面板一侧还列 VB1、eDP 和集成 TCON | 原生 DP 是合理候选，无须预设外置 DP 转 HDMI 桥。资料没有把四口承诺为四路并行，也没给 32U 的封装、复用或板级接线。不可直接把 Pentonic 800 全部能力套在 MT9655 上 |
| 【厂商源码发布】[海信 MT9655 TVS/HJ U9.5 型号表](https://github.com/opensource-hisense/-SmartTV-Series9/blob/71bd50dd28484a8f16983dc21874c355de9e5c2a/README.md#L23-L25) | 这里有日本 55/65/75/85U8S 和 43–85Z890S，提供了查找同平台整机说明书的具体型号 | 这次查到的 [kernel 目录](https://github.com/opensource-hisense/-SmartTV-Series9/tree/71bd50dd28484a8f16983dc21874c355de9e5c2a/OpensourceSoftware/part2/kernel) 主要是 Makefile 与开源信息，未取得能核实并发路径的显示实现。海信的产品归类不等于各款 PCB、系统或授权相同 |
| 【同芯产品说明】[海信日本 U8S 双画面脚注](https://www.hisense.co.jp/tv/u8s/d5.php) 与 [REGZA 的左右画面逐项表](https://www.regza.com/craftmanship/special/spt) | U8S 列的是广播搭配广播、AirPlay 或 HDMI。REGZA 左侧列 HDMI 1–4，右侧列广播、流媒体和投屏。即使 [Z890S 功能页](https://www.regza.com/tv/lineup/z890s/features/comfortable) 明确四口各支持 48 Gbit/s，也须单独看双画面表 | 这是比“支持分屏”更有价值的负证据。两套公开组合都没有给出双外部线口同时显示。仍可能是应用、解码资源、市场或授权策略 |
| 【交叉资料】[9655GTV AM 手册，Multi-View 段](https://content.syndigo.com/asset/6f4f94c0-0308-4eec-b89d-a5771a457f6d/original.pdf#page=23) | Game 四画面示例涉及多个设备投屏。Sports 可组合 HDMI 和投屏 | 手册文件名也不足以单独证明某一台电视的芯片。不能把投屏流算作另一路物理 HDMI 接收 |
| 【论坛】[TCL V8-0015T11-LF1V506 讨论](https://www.znds.com/archiver/tid-1275666.html) | 记录版本与 HDMI 相关调整，可作为搜索版本串 | 没有两条独立时序的并发证据，不能据此推测能刷到小米或该版本打开了双输入 |

**【32U 记录】** [一位用户的接线记录](https://post.smzdm.com/p/a70glrwo/)称 DP 接 PC 时 OSD 显示 3840×2160 160 Hz、FreeSync 和 HDR，另述 Mac 的 USB-C 画面。只支持单路配置的先验判断。[Redmi TV Home](https://github.com/AdamSuperTramp/redmi-tv-home/blob/b424fd397a20610f896216f5212fe42db8a2b06a/README.md#L3-L11) 依据 HW10 断开事件隐藏 USB-C 入口，把未知保留为未知。[XHFlow 回归](https://github.com/XHFO/XHFlow/blob/88665d9953cb7e00faa4d5005881e73ecc383122/docs/VALIDATION.md#L37-L51)在 USB-C 前台有真实待机再恢复记录，播放器仍为 `ExternalSourceActivity`。说明有机会让原厂应用继续持有 A，让另一个组件处理小数据。后台取色存活尚未证明前台透明图层能存活。

**【同系记录】** [MonitorBar 27U 用户](https://github.com/Binaryify/MonitorBar/issues/6)的接线、DVI 名称和切换后探测离线现象提示，EDID 缓存和软件身份都不够，需记录源端实际掉线和恢复的时间。[另一位 27U 2026 用户](https://github.com/YiHoooong/Mimonitor_Toolbox/issues/34)在 HDMI 4K160 HDR 唤醒后观察到画面预设、背光与锐度一起变动。给 32U 加一条控制变量，待机恢复后在 0、30、60、120 秒抄一遍场景、HDR 与游戏模式。否则有可能把预设自动切回误认成开启 B 的代价。

**证据缺口。** 没找到可将丝印、PCB 正反面和 32U 2026 具体板号闭合的清晰拆机，亦没有取得本型号同版本可核验的完整 OTA、运行中的设备树或显示厂商模块。低清图里出现一颗 BGA 或“同款主控”标题不计入电路证据。可用资料到手后，以板号、面板 ID、build fingerprint、内核版本、厂商模块版本和文件散列共同归档，再拿下述符号查调用者。

### 3.2　先让原厂播放器自己做实验

**【同系源码】** 小米资料里有比多窗设置更接近目标的三处入口。

- [原始产品 XML](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/magisk/src/4kui_switch/original/mitv.config_product.xml#L294-L299)把 `support_port_usb_c` 与 `support_pm2_monitor` 都列在 platformid 1523、1524、1525。[原 4K 配置](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/magisk/src/4kui_switch/original/mitv.config_product.xml#L208-L211)只有 1069，[工具所附的更改版](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/magisk/src/4kui_switch/system/etc/mitv.config_product.xml#L208-L211)增加 1380，值是 `partial`。因此照搬这个开关并没有说明能让这三个显示器平台获得 4K UI。先核实本机平台号，不能用机型昵称替代。
- [游戏菜单模块](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/xposed/src/game-menu/src/com/beekeeper/gamemenu/HookEntry.java#L61-L101)提到 `ExternalSourceActivity.onChanged(int)`、`MonitorUtils.isSupportPm2Monitor`，以及创建和更新帧率、计时、秒表层的 `createFragment / updateFragment / removeFpsFragment`。[准星字段](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/xposed/src/game-menu/src/com/beekeeper/gamemenu/GameTab.java#L41)和[选项](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/xposed/src/game-menu/src/com/beekeeper/gamemenu/GameTab.java#L475-L492)指向 `front_sight_index` 的关与五种图案。这里的[准星广播](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/xposed/src/game-menu/src/com/beekeeper/gamemenu/HookEntry.java#L27-L30)由模块定义，不能当作原厂开放 API。这是第三方项目对厂商类的引用，仍要核对本机相应 APK 的实现。
- [信号角标模块](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/xposed/src/signal-info-badge/src/com/beekeeper/signalinfobadge/HookEntry.java#L59-L92)记录 `HDMISourceInfoView.setData(int,String,String)`、`mHdmiSourceInfoView`、`infoShow` 及 `hideHdmiInfoView`。这是一个有文本、定时消失的原厂参照物。先用遥控器自然调出，观察出现、消失和准星切换前后的图层与帧响应。

**【推演】** 准星、计数器、信号角标分别代表静态图像、周期文字、普通控件。若准星出现但 SurfaceFlinger 一直没有新层，先检查是否重绘到原窗口、独立厂商图形面或采样时机有误。若原厂文本层能上 4K，再比较自绘子层是否也有相同待遇。准星本身不提供一张任意可写的 4K 纹理。

**【源码 · 另一个观察点】** [mtk_drm_query_GOP_CRC](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L471-L485)与[底层读取函数](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/gop/drv/drvGOP.c#L1742-L1746)提示可用图形输出校验值做相关性测试。先核对本机实现及读取副作用。固定 A 只变原厂准星，再固定准星只变 A。若校验值只跟准星变化，值得把它当图形路径的旁证。若全为 0，要注意上层把变量初始置 0 而没有检查调用结果。相邻的 [GOP_enable、GOP_fence 读取函数](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L529-L539)在旧版本直接返回零字节。不能由空输出推出没有图层或同步。附带探针未主动读取这些项。

**【同系记录】** [CastPiP 的注释和实现](https://github.com/Packeting1/MiTV-Beekeeper-Tools/blob/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/xposed/src/cast-pip/src/com/beekeeper/castpip/HookEntry.java#L26-L58)显示外部源的生命周期与音频切换互相牵连。[FloatWin 的 PiP 装饰层记录](https://github.com/debby97cheer/FloatWin-GPro27U/blob/295432ab585dd289012c185d63ecaed0e77ce298/docs/PRINCIPLE.md#L35-L41)和[独立 Surface 与重建黑屏记录](https://github.com/debby97cheer/FloatWin-GPro27U/blob/295432ab585dd289012c185d63ecaed0e77ce298/docs/PRINCIPLE.md#L61-L74)给出另一种失败模式。遇到透明窗黑框先区分 SystemUI 背景、应用窗口、独立视频 Surface 三层。KVM 热键不得重建播放器，否则即使 HID 没掉线也会出现黑屏。

### 3.3　海信一次成功、TCL 一次失败，正好组成一个试验

**【异机记录】** [海信 GX27 诊断原帖](https://github.com/pengchujin/aerial-tv/issues/1461)同时出现 `ro.product.device=MT9655`、`ro.board.platform=mt5877`、`ro.hardware=mt9952`，因此标为近平台旁证。它在 1080p 系统界面下另有 `vendor.display-size=3840x2160`。用户对本机 services.jar 的分析显示 `set4KUIEnabled` 需要 `SET_SCREEN_COMPATIBILITY`，还有特定包名处理。[1.95 复测](https://github.com/pengchujin/aerial-tv/issues/1461#issuecomment-6815206312)报告 3840×2160 的 SurfaceView、MStar HWC 的 `4K=Y`、视觉变清晰，同时滚动有掉帧。这里测的是桌面，没覆盖外部视频同时运行的情形。

**【异机反例】** [TCL Q10L 的层表](https://github.com/pengchujin/aerial-tv/issues/607#issuecomment-6467148266)里，自绘 3840×2160 子层的 Source Crop 是 4K，Disp Frame 只有 1920×1080，合成类型 CLIENT。原厂桌面是 DEVICE，目标 3840×2160。[后续另一位参与者](https://github.com/pengchujin/aerial-tv/issues/607#issuecomment-6598079711)给出 `TclWindowManager.isUhdActivity / updateUhdActivityList` 对窗口配置的影响，密度从 320 到 640，并有 0.5 的窗口缩放。[后续说明](https://github.com/pengchujin/aerial-tv/issues/607#issuecomment-6599397009)明确普通应用调用有隐藏 API 限制。**孤立的 0.5 不能判死刑，孤立的 4K 缓冲也不能判成功。** 这些类名只用来定位各自平台的策略。

**【可直接验证的原型】** 参考 [Aerial 的 UhdCanvas](https://github.com/pengchujin/aerial-tv/blob/f19ea9b3ca45e5525542731b488a5b04e1aab330/app/src/main/java/app/orchard/tv/ui/components/UhdCanvas.kt#L127-L163)，在自有窗口内把透明 SurfaceView 放在媒体层上方，配置 TRANSLUCENT，按物理目标设固定缓冲尺寸。用设置了 `isOpaque=false` 的 HardwareRenderer 与 RenderNode 在目标像素坐标重绘文字。先做 512×128 的小块，再做 3840×2160 全幅，绝不先把文字栅格化为 1080p 再放大。`setZOrderMediaOverlay` 管理同窗 Surface 相对顺序，跨进程覆盖原厂播放器需要单独验证窗口授权与层级。

**【备选 · 有真实字幕辅助需要时】** [Android 14 AOSP 实现](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-14.0.0_r1/core/java/android/accessibilityservice/AccessibilityService.java#L3441-L3478)提供 `AccessibilityService.attachAccessibilityOverlayToDisplay`，通过 SurfaceControlViewHost 挂一个显示级辅助层。只在用户主动启用的字幕或无障碍场景试验，不申请读取窗口内容或过滤按键。该 API 不提供 B 画面访问，也不保证层级和保活。[32U 的服务恢复记录](https://github.com/XHFO/XHFlow/blob/88665d9953cb7e00faa4d5005881e73ecc383122/docs/VALIDATION.md#L55-L62)及[普通悬浮窗测试](https://github.com/vyouweiyou/ViceHUD-TV/blob/f8b5a6ee670130ed6ef78b8c985c41b432c35c26/docs/DEVICE_REPORT.md#L25-L40)都提示要把权限、存活、覆盖和实际刷新分开记。普通 HUD 首选合法的应用图层，若厂商持续清理就转主机侧。

**验收一层图形需要四类结果。**

1. 对比 `adb shell dumpsys SurfaceFlinger` 中目标层身份、buffer、source crop、display frame、HWC 合成类型和可见的厂商 4K 标志。[AOSP 的 HWC 说明](https://source.android.com/docs/core/graphics/hwc)解释 CLIENT 和 DEVICE 的分工。DEVICE 单独不能保证逐像素送显。
2. 让 B 画连续一像素黑白梳齿、相位平移一像素的彩线、四角偏移标记。A 在相邻位置画同款原生图，上屏近摄比较。系统截图可能缺视频面，也可能处于缩放之前。
3. A 扫描、图形提交、B 数据分别放帧号。B 若只更新 60 次/秒，理想固定 160 Hz 屏上同一状态会保持约 3、3、2 个周期，起始相位可轮换。均匀重复与卡顿分开统计。B 的变动不应拖着 A 的标记一起跳帧。
4. [32U 背光研究中的等面积样例](https://github.com/Korhii/MI-HDR-Control/blob/4d9d82332ef9e2bfbeb4be1a8d509ba45f9e2a90/docs/RESEARCH.zh-CN.md#L112-L120)使用 80×90 的逻辑格和 1152 个采样块。它说明分布会改变局部控光请求，不能据此反推实际灯珠一一对应。固定暗灰 A，叠加等面积的集中白块与分散细线，测透明区域内外的同一灰阶。若像素遮罩正确却有光晕，再降 HUD 峰值亮度、收拢常驻文字、比较分区背光开关。透明像素保留数字值与人眼看到的亮度不变是两个条件。

<a id="hud"></a>

## 4　绕开第二路视频的吞吐，先实测要传多少 B

**【本次离线】** [仓库原图样与阈值](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/native_check.py#L13-L49)有一个容易忽略的规格差。它的阈值是 `max(R,G,B)>8`，这会吃掉很暗的非黑像素。本次以“只有纯黑透明”做更严格的试验，并保留旧口径做对照。如果最终仍选 8 作容差，记为独立模式。

### 4.1　同一批 4K 帧，两种压力图和一个反例

本次用 NumPy 重建仓库 B 的九次覆盖操作，对照原矩形定义核对了 160 帧。遍历同色、连续、非黑的横段，把 x、宽度和颜色相同且相邻行的段竖向合并。每帧有 8 字节序号与记录数，每个矩形有四个 16 位坐标或尺寸和 3 字节 RGB，共 11 字节。每帧都从透明底重建，独立解码，不依赖上一帧。额外压缩也逐帧独立。

| 输入与编码 | 每帧字节范围 | 160 帧字节总数 | 按每秒 160 次折算的净载荷 |
|---|---:|---:|---:|
| 仓库 B，逐行横段 | 23,823–25,154 | 3,995,226 | 31.962 Mbit/s |
| 仓库 B，合并矩形 | **118–140** | **20,783** | **0.166 Mbit/s** |
| 仓库 B，合并再 zlib 1 | 90–108 | 15,896 | 0.127 Mbit/s |
| 24 个七段数字和半径 300 的移动灰阶圆环，合并矩形 | 51,004–51,334 | 8,188,459 | 65.508 Mbit/s |
| 同一组数字与圆环，合并再 zlib 1 | 19,647–19,932 | 3,165,801 | 25.326 Mbit/s |

- 仓库 B 的 **1,327,104,000 个像素**回环，原阈值保留 8,187,914 个，严格非黑保留 8,188,227 个，多 313 个。严格编码再还原 RGB，逐像素不一致为 **0**。解码后的 0 隐含透明，其余隐含不透明。附带脚本还核对另一组 160 帧和压缩解压一致性。
- 反例更有意义。在第 0 帧均匀无放回抽取全屏 1% 的位置，只把其中纯黑的 82,435 点改成蓝色码值 1。**这单帧**立刻变成 889,336 字节，zlib 1 后仍有 317,901 字节。它们按严格规则都是有效内容，无法指望压缩器自动丢掉。
- 这是合成画面的编码大小。没有测 160 fps 的编码速度、网卡、显示器、真实字体、端到端延迟或 Android 解码。无损只覆盖定义的 RGB8 测试域。使用 Python 3.12.16、NumPy 2.3.5、zlib 运行时报告 1.4。压缩字节数可能随库版本略变。

**【推演】** 对仓库图样，连未压缩的完整状态都能装入一个常规以太网 MTU 内的数据报。丢一个包就错过一次刷新，下一次完整快照自然修复。对连续变灰的圆环，传圆心、半径、线宽、颜色和覆盖规则更划算。对任意软件的位图才需要传像素。用真实 B 的帧对比这些结果前，不要把 0.166 Mbit/s 当成项目带宽预算。

### 4.2　可执行的分流设计

| 你能改变什么 | 在 B 端取什么 | 交给哪里 | 首要失败判据 |
|---|---|---|---|
| 能改 B 文字或轮廓程序 | 场景快照。字形、基线、路径、指针、颜色和时标。固定字体版本或预发字形图集 | 先给 Android 原厂 A 上的透明层，或给 A 的合成器 | 两端字体、坐标约定、抗锯齿不同会破坏像素一致性 |
| 能在 B 上运行捕获助手 | 对自有窗口直接取渲染结果。否则用 [Desktop Duplication](https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/desktop-dup-api) 的移动区、脏区和独立指针元数据 | 只在 B 的 GPU 扫过变化块，再传块快照。接收端保留图集 | 先处理移动再处理脏区，旧位置要清空。指针若已入图不能画两次。被遮挡、保护表面、HDR 格式变化单测 |
| B 只能输出一条视频 | 只给 B 接采集器。A 仍直连。B 的 1080p60 原型可用独立小主机接收、提取、转发 | 先测 A 或旁路小主机，再看屏内 USB 主机是否可用 | [AOSP 外接相机](https://source.android.com/docs/core/camera/external-usb-cameras)需要 USB 主机、相应内核与 provider 配置。Android 14 本身没有承诺可用。YUY2 1080p60 有效载荷约 1.991 Gbit/s，USB 2.0 无法原样通过。压缩、4:2:2 及范围变换可能改变细线与纯黑 |
| 两台都只能出线，必须保留 A 直连 | 第 2 节的屏内副路或光学合束 | 屏内图形层或眼前第二光路 | 如果屏内没有并发接收和授权取帧，外置数字混合必须插入 A 路。要明确放弃哪项约束 |

**传输细节。** 完整小包带会话代次、帧号、B 时间戳、画布与有效期。接收器取最新完整包，跳过迟到包，断流后清除陈旧 HUD。大图分块时独立编号，有界缓存和周期完整刷新，旧内容不要跟着丢包永久残留。指针、按键目标状态与大块图分队列。输入切换由实体控制器决定，图形层只显示确认结果。用有线局域网比较中位与尾延迟，时钟未校准时避免两机时间戳直接相减。脚本只实现本地编解码试验，实际传输还要有来源验证、尺寸限制和超时。

### 4.3　A 可以装接收器时，如何验证主机侧叠加

1. **快测精确黑。** Windows 下试一个小的分层窗口，使用 [SetLayeredWindowAttributes](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setlayeredwindowattributes) 的 `LWA_COLORKEY` 指定纯黑。用 [WS_EX_TRANSPARENT 的分层窗口命中规则](https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features)让整层鼠标穿透，配合 NOACTIVATE 防抢焦点。仅用不透明彩线做第一轮。此方案验证 Windows 自有窗口里的黑色键，与 32U 的视频面能力无关。
2. **换成可保留覆盖率的路径。** 独立原型用 [CreateSwapChainForComposition](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_2/nf-dxgi1_2-idxgifactory2-createswapchainforcomposition) 与 DirectComposition，采用预乘透明度、小尺寸纹理和有限队列。优先从 B 直接发真 alpha。窗口交互穿透单独做回归。先做 SDR，再为 HDR 选统一线性合成域和可控文字白点。真黑字可见且有透明底只能靠独立遮罩，黑色键本身无法区分两者。
3. **查实际退化。** [CheckHardwareCompositionSupport](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_6/nf-dxgi1_6-idxgioutput6-checkhardwarecompositionsupport)只作预判。按 [微软 Flip 模型说明](https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/for-best-performance--use-dxgi-flip-model)，出现上层窗口时，桌面合成器可能使用多平面叠加 MPO、反向合成或恢复桌面合成。用 [PresentMon](https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md)看 **A 的主应用** 在无层、静态层、运动层的 PresentMode、显示间隔和丢帧，特别是 Independent Flip、Hardware Composed 跟 Composed Flip 的变化。结合光学证据判定。独占全屏不显示、VRR 失效、画面降位深、HDR 被压或尾延迟恶化，都要退回屏内路径。不要往游戏进程里植入图层。
4. **低开销的特别情形。** 如果 A 是自有渲染器，可以在最终输出前画一次 HUD，省掉跨窗口合成变量。做一条前后计时查询，再比实际呈现和负载。该解法改变 A 的应用，不能宣称对任意主机透明。

### 4.4　只有黑背景，能恢复真正的透明度吗

**【数学限制】** 一个 0.25 灰的像素可能是完全不透明的深灰，也可能是覆盖率 25% 的白色。单张黑底结果只能知道预乘颜色，不能唯一还原透明度。精确抠黑会保留暗边，阈值会切掉暗边。两者都不等于正确的抗锯齿。

**【脑洞 · 双底色标定】** 若 B 能画两遍却只能输出视频，把同一时刻同一内容分别画到黑底和白底，左右并排或打包进两个对应区域。在线性域归一到 0–1 后，有 `P = C黑`、`α = 1 − (C白 − C黑)`，合成结果为 `P + (1 − α) × A`。三通道差值应一致，可用差异检测压缩、色偏或错位。若能直接输出遮罩，另一区域直接放灰度 alpha 更简单。代价是额外采样面积，整幅左右并排会降低横向分辨率。优先只传有字区域。色调映射、色度子采样、截断、不同步和子像素字体都可能破坏反演。不要把两张先后到达的运动图当作同一时刻。

<a id="hid"></a>

## 5　键鼠的破局点在于两边始终在线

### 5.1　先用一个常被漏掉的接法定拓扑

**【本型号公开资料】** [PRAD 接口清单](https://www.prad.de/xiaomi-neues-4k-dual-hz-display-mit-qd-mini-led/)和 [Notebookcheck](https://www.notebookcheck.net/Xiaomi-releases-new-Mini-LED-gaming-monitor-with-USB-hub.1273327.0.html)列出一只 90 W USB-C 和两只 USB-A，未列第二个常规 PC 上行口。[评测](https://post.smzdm.com/p/al329mp8/)描述 C 线接 PC 后可扩展两个 USB 口。[另一篇转述](https://post.smzdm.com/p/arzd0xzq/)说 HDMI 下 Hub 不工作，但没有交代一根独立的 USB 上行是否仍接着。公开证据目前只支持把 C 当作一个候选上行口。

**【规格】** [VESA 对 DP Alt Mode 的说明](https://vesa.org/featured-articles/vesa-brings-displayport-to-new-usb-type-c-connector/)明确四条高速通道都给 DP 时，仍可使用独立引脚上的 USB 2.0。所以看到高速 USB 设备降成 480 Mbit/s 时，先问键鼠是否仍在线。PD 充电方向、DP 视频源、USB 数据主从是三个不同状态。

**【鉴别实验】** 用一只容易识别的普通有线键盘，分别试两个 A 口。三端同时记 USB 树。用已知可用的合规数据线和正常主机口，不用普通 A 对 A 线、不并联两主机供电。下面的 A、B 指电脑。

| 视频与 USB 布置 | 最有价值的阳性结果 | 还缺什么 |
|---|---|---|
| 原厂桌面，C 口空置 | Android 枚举到外设，知道本地有主机路径 | 哪个物理 A 口属于它，两个口是否同一 Hub |
| A 的 HDMI 或 DP 全屏，**C 口接 B 的仅 USB 数据连接，无 DP 视频** | B 获得键盘且 A 画面不动，说明数据归属至少可以与当前视频分离 | 阴性先核实线有数据、主机角色和供电协商，再测完整 C 线 |
| 同一 B 换成完整 DP Alt Mode，A 仍在前台，然后只切视频到 C 再回 A | 比较 B 的 USB 父端口、Hub、速度、移除/到达事件与 Android 归属，查是否必须选中 C | 一个键盘本身往往只有低速或全速，另用一只已知高速设备测链路 |
| A、B 交换 USB 主机角色，保持其余变量。再单独做待机与唤醒 | 区分固件策略与电脑兼容性。若 Hub 与设备都掉了，记录恢复时间 | 固定 C 上行仍然只连一台电脑。两台轮流成功不等于同时在线 |

**【推演】** 如果第一、三行显示键盘在 Android 和一台 PC 之间迁移，得到的是“本机 ↔ 一台 PC”的能力。若第二行成立，可让 B 永久持有扩展口，A 画面不变。只有另找到独立上行或板上有主动模拟多主机设备，才可能单靠屏幕完成两台 PC 的无重枚举切换。把这个条件当作板级排查的停止点。

### 5.2　拿到拆机图后，先认哪种芯片

下列型号是**功能参照件**，未在 32U 上辨认出其中任何一颗。沿连接器、差分对、Hub 上游与 SoC 的去向判断，不仅凭芯片附近有 USB 字样。

| 丝印对应的功能类别 | 可解释什么 | 仍然无法证明什么 |
|---|---|---|
| [TI HD3SS460](https://www.ti.com/lit/ds/symlink/hd3ss460.pdf) 一类 DP Alt Mode MUX | 翻转、DP 与 USB 高速通道分配 | 不能说明 USB 2.0 的 D+/D− 切到哪台主机，不能说明有两个 DP 接收器 |
| [TI TMUXHS221](https://www.ti.com/product/TMUXHS221) 一类 USB 2.0 无源开关 | 可把一组差分线接到两条路径之一 | 各端究竟是 SoC、C 上行还是维修接口须另查。开关本身不会向两台电脑长期模拟 HID |
| [Microchip USB7006 的 FlexConnect](https://ww1.microchip.com/downloads/aemDocuments/documents/UNG/ProductDocuments/DataSheets/00003715A.pdf#page=34) 一类有端口角色切换的 Hub | 一个下游口有机会改成上游 | 角色迁移和双主机各保留独立 HID 端点仍然不同 |
| [Synaptics VMM7100](https://connect.synaptics.com/synaptics-vmm7100) 一类主动 DP→HDMI 转换器 | 可以解释为什么系统逻辑叫 DP 而 SoC 侧可能走 HDMI | 不能在无板照时据此认定存在桥。即使有桥还要查其输出是否与外部 HDMI 共用接收端 |

**【反例】** [MiKVM 项目](https://github.com/Reeeabc/MiKVM/blob/eb1c2d8ec46b31d5e8e4a14ef6414921b6f3aa1c/README.md#L7-L10)覆盖 Windows 与 Android TV 的软件控制，不足以回答 PC A 与 PC B 的物理 USB 拓扑。[27U 2026 的 Aerial 实测](https://github.com/pengchujin/aerial-tv/issues/115)在启用过滤服务时，蓝牙遥控方向键 DOWN 约 1–6 ms，UP 到过滤回调约 337–458 ms。此数仅针对该固件、遥控器和回调路径，绝不能外推为 USB 鼠标延迟。它给了一个理由，让按住切换时的松手事件始终在硬件本地处理。

### 5.3　能直接开工的双端 HID 方案

**【源码】** [DeskHop 的原理](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/README.md#L28-L49)是两个电脑端同时保持 USB 设备连接，物理输入只路由到选中端。[两块 Pico 间有隔离 UART](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/README.md#L133-L141)。默认使用绝对坐标跨屏。重叠的 A、B 根本没有一条自然的屏幕边界，游戏又常要原始相对位移，故下面四处比演示视频重要。

1. [游戏模式输出相对位移](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/mouse.c#L333-L349)，并且[禁止撞边切换](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/mouse.c#L268-L282)。[独立切换热键处理器](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/handlers.c#L18-L26)只检查 `switch_lock`。先试游戏模式加显式切换，别把独立锁也打开。仍需验证组合键匹配、固件版本和实际鼠标报告。
2. [本地鼠标报告直接排队，另一侧走 UART](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/mouse.c#L148-L156)，[键盘也分本地与远端](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/keyboard.c#L265-L285)。**让物理鼠标接面向 A 的那块板**，确认枚举后分别测 A 本地和 A 跨板。若只能一边各接一件，优先让鼠标少走一跳。若考虑同板 Hub，先查该版 USB Host 兼容性。
3. [切换端](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/handlers.c#L398-L407)和[接收端](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/handlers.c#L190-L197)均有释放键盘的路径，但 [release_all_keys 的实现](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/keyboard.c#L190-L197)清除键盘状态，并将空键盘报告入队。仅凭这段看不到鼠标按钮和消费控制键全部归零的保证。按住鼠标拖动、侧键、Ctrl、媒体键分别切走，确认两台主机收到正确的释放。
4. [主循环 2000 Hz](https://github.com/hrvach/deskhop/blob/7c1e7b2171849115a1e2062cd810a8de6c370083/src/main.c#L25-L33)是检查队列的频率。[两个 HID 中断端点]{dhusb_descriptors:197-216}的 bInterval 都为 1。[RP2040 全速 USB](https://pip-assets.raspberrypi.com/categories/814-rp2040/documents/RP-008371-DS-3-rp2040-datasheet.pdf#page=13)与[微软轮询间隔表](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/usbspec/ns-usbspec-_usb_endpoint_descriptor)合看，每端点的服务间隔是 **1 ms**。这不保证每次都有新报告，更无法保持 4/8 kHz 鼠标原生报告节奏。

**两种备用代码。** [Screen Hopper](https://github.com/jfedor2/screen-hopper/blob/bd3d083af9ff261fc5f34259a58137e64cb199c2/README.md#L35-L43)允许把两屏布局留缝并限制在屏内，配合按键切换，适合纯办公重叠桌面。它[内部跟踪并输出绝对坐标](https://github.com/jfedor2/screen-hopper/blob/bd3d083af9ff261fc5f34259a58137e64cb199c2/README.md#L11-L19)。[hidswitch](https://github.com/marwatk/hidswitch/blob/efd5c053ae9e2ca42987689b2572e57b77d3eb60/README.md#L3-L13)是一个主控加每台主机各一块 ESP32-S3 的例子，适合作为第三个目标也要常在线时的结构参照。两者都需要独立测延迟和特殊键兼容性。

**【推演 · 建议原型】** 第一版实体按钮选 A/B，双色 LED 直接由控制器确认。第二版才加“按住侧键临时控制 B”。控制器本地消耗触发键，记录仍按住的旧键，切换前向旧端发键盘、修饰键、所有鼠标按钮、消费控制的中性报告，等待传输完成后再放行新端。USB 完成回执只能说明传输完成，不能代表应用已处理。切换代次变更后清除旧队列，仍按住的旧键等待物理释放，显式选择取消临时回切。旧端睡眠或链路断开要超时暂停，恢复先发中性报告。断开整个 B 画面网络也应能立刻回 A。不要把两边同时广播作为故障恢复。

<a id="high-rate"></a>

### 5.4　如果 A 有 4–8 kHz 鼠标

**【优先保真】** 让鼠标原接收器继续直插 A。如果 A 的应用与操作系统允许独占转发，B 接管时使用单独的软件共享，无需让 A 的每次移动经过代理。必须验证 A 在 B 控制期间确实收不到原始输入，尤其是游戏使用 Raw Input 时。无法保证就禁用这一模式。纯 USB 切换器可保留原设备协议，代价是断开、重新枚举与恢复状态。两边都常在线、原装协议全兼容且零新增延迟，不能同时靠一个无源开关获得。

**【脑洞 · 高速双板】** [Teensy 4.1](https://www.pjrc.com/store/teensy41.html)同时有高速 Host 与 Device 能力。让面向 A 的板持有鼠标并本地出报告，另一块面向 B，中间用有隔离和队列控制的低时延通信。这里有三个可在画板前排除的坑。

- [Host 调度代码](https://github.com/PaulStoffregen/USBHost_t36/blob/0463fc1f6591c0d303698d7454f6a130cf84dd67/ehci.cpp#L1119-L1128)处理高速微帧。[USB_HID 配置](https://github.com/PaulStoffregen/cores/blob/27adf000f85619481a47233bb977b64ac41f71d8/teensy4/usb_desc.h#L240-L269)的 MOUSE_INTERVAL 是 1，[USB_SERIAL_HID](https://github.com/PaulStoffregen/cores/blob/27adf000f85619481a47233bb977b64ac41f71d8/teensy4/usb_desc.h#L280-L315)则是 2，确实被写入[高速中断端点](https://github.com/PaulStoffregen/cores/blob/27adf000f85619481a47233bb977b64ac41f71d8/teensy4/usb_desc.c#L1204-L1209)。按高速公式分别是 **125 µs 与 250 µs**。仅仅为了打印调试日志换配置，就可能把端点的理论服务机会从每秒 8000 降到 4000。
- [默认 usb_mouse_move](https://github.com/PaulStoffregen/cores/blob/27adf000f85619481a47233bb977b64ac41f71d8/teensy4/usb_mouse.c#L174-L190)使用有符号 8 位，−128 还会变成 −127。快速甩动、合并报告或短时积压很容易截断位移。要让输入解析、内部队列、HID 描述符和输出报告全程支持所需位宽，并检查按钮、横滚轮和复合接收器。只提高服务频率无法补回丢失的计数。
- 使用真实高速鼠标与接收器，记录输入报告、桥出队、两端 USB 完成和应用收到的时间。对比直连、本地转发、跨板转发的计数和、空洞、P50/P95/P99 与最差值。Windows 的 [Raw Input](https://learn.microsoft.com/en-us/windows/win32/inputdev/about-raw-input)可批量读取，用户态收到一批消息的时间不能当成总线每个微帧的时间。最后用真实按键到屏上变化作闭环。尚无本项目 8 kHz 实物数据。

<a id="links"></a>

## 6　不牺牲 A 的排障顺序与两条非常规路线

### 6.1　先把故障边界压到一处

**【实验设计】** 第一次只求找到能同时活的路径，可以两边低规格。此后把 A 固定回已证实的最佳 4K160，任何低规格组合都只算定位实验。B 从低往上走，记录每一步的实际信号，尤其是换模式期间的黑屏、链路重训、色度、位深、压缩、视频窗口大小、参考源、OSD 更新和 B 新帧。先固定 SDR，随后分别增加 HDR、VRR，最后再测组合。

| 对照 | 关键观察 | 可以提出的假设 |
|---|---|---|
| A 160，B 仅接线 → B 1080p60 RGB8 被选作副路 | 第二步才有异常，还是一插线 A 就掉 | 前者偏向会话或资源申请，后者先排热插拔、端口复用、电源和自动切源 |
| B 1080p60 → 4K60 RGB8 → 同分辨率 RGB10，A 不变 | 确认 B 的 TMDS / FRL、色度与 DSC 有无变化 | 只在实测链路模式转换点失败，优先查高速接收资源。位深、色域和内存流量也会变化，还要做反向对照 |
| B 同一种输入时序，仅调副采集区域、帧率或可见窗口 | B 仍稳定锁定，撤窗后内存里是否还有 B 的新帧 | 区分接收前端、采集出口、缩放器和展示窗口。减少区域不一定减少接收端负载 |
| B 继续到 120、144、160，每一档先单路再并发 | 单路能否开，第二路是否使第一路重训、失锁、换压缩或重复帧 | 若只在两路都证实需要 DSC 时失败，共享解压资源值得查。若 A 降采样后才成功，这轮不能记为满血 |
| A 固定 160 与 A 可变帧间隔交替，B 维持稳定节拍 | A 进入 VRR 时 B 的帧龄是否规律变化，谁在等待谁 | 允许丢弃迟到的 B，绝不为了每一帧 B 都出现而阻塞 A。若业务又要求 B 每帧必现，则要另列同步要求 |

**【源端补证】** 仓库 [host_timing.py](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/host_timing.py)已能查 Windows 活跃时序。NVIDIA 的 [NV_DISPLAY_PORT_INFO_V1](https://docs.nvidia.com/nvapi/struct___n_v___d_i_s_p_l_a_y___p_o_r_t___i_n_f_o___v1.html)另列 curLinkRate、curLaneCount、colorFormat 和 bpc，单凭这些字段不能直接读出 DSC 状态。若有可用的 AMD Linux 对照机，内核可查 [dsc_clock_en](https://github.com/torvalds/linux/blob/a79543c10b2022bbe6bc557a4c2f945f3b959e9e/drivers/gpu/drm/amd/display/amdgpu_dm/amdgpu_dm_debugfs.c#L1539-L1585)、[dsc_slice_width](https://github.com/torvalds/linux/blob/a79543c10b2022bbe6bc557a4c2f945f3b959e9e/drivers/gpu/drm/amd/display/amdgpu_dm/amdgpu_dm_debugfs.c#L1709-L1755)、[dsc_bits_per_pixel](https://github.com/torvalds/linux/blob/a79543c10b2022bbe6bc557a4c2f945f3b959e9e/drivers/gpu/drm/amd/display/amdgpu_dm/amdgpu_dm_debugfs.c#L2047-L2089)。仅使用当前权限可读的项目，保留原始值和驱动版本。换主机、换系统后的协商只代表那次连接。Windows 下不清楚的状态留空。EDID 允许和当前启用分列。

**【高分辨率时间测量】** 仓库现有高速录像仍可用。若追踪约 1 ms 以下的 HID 差异或几毫秒的相位变化，改用同一计时器接收物理触发与光电传感器。屏幕上中下三个位置同步翻转，做两个方向的灰阶阶跃。对比同一位置相对基线的时间差，并拟合响应时间随纵坐标的变化。整条曲线平移更像排队或同步相位变化，斜率变化更像扫描方式改变，局部单点变化先排控光和响应时间。固定曝光、背光、测点和阈值。把相机或光电测量误差与测试间波动一起报出来。

### 6.2　脑洞一，FPGA 只做单路像素加一张字模表

**【已有构件】** [NeTV2 基本工程](https://github.com/bunnie/netv2-fpga-basic-overlay)有基于色键的叠加参考。[AMD PG351](https://docs.amd.com/r/en-US/pg351-v-hdmi-rxss1/Features?contentId=5noQR0UW1mR~J0ZD5ZeuJw)列出四通道各 12 Gb/s 的 FRL 及 4/8 PPC 的 AXI4-Stream 能力。但它的[RGB 与 4:4:4 测试表](https://docs.amd.com/r/en-US/pg351-v-hdmi-rxss1/Tested-Video-Resolutions-for-FRL-Mode-RGB-YCbCr444)在 3840×2160 列到 120 Hz，没给 160 的实测。[DSC 章节](https://docs.amd.com/r/en-US/pg351-v-hdmi-rxss1/DSC-Pass-Through)明确压缩数据和 PPS 输出给外部解码器。另一个常被高估的 [Video Mixer 色键选项](https://docs.amd.com/r/6.0-English/pg243-v-mix/Logo-Layer-Settings?contentId=BVXEvGX4GanquTfnT42GsQ)在 Logo 层，不能据此认定任意第二路 UHD 视频可键控。

**【设计】** 仅在愿意让 A 穿过有源硬件时考虑。自有无保护信号，A 给出时钟与扫描节奏，B 走独立小数据通道更新字模、行段表、颜色和双缓冲指针。行首预取相应行段，按像素覆盖，不等待 B 的垂直同步。在安全边界切换只属于 B 的表，A 不做整帧回写。先试固定无压缩低分辨率，比较每一级延迟。

- 二值全屏掩模为 1,036,800 字节。每秒 160 次线性读取约 165.888 MB/s。若只有十几段，按行存起止坐标还能再减。切勿把它当作整个视频通路的带宽。
- 8 像素/周期处理 4K160，有效像素算术下限 165.888 MHz，4 像素/周期则 331.776 MHz。消隐、背压、跨时钟域、协议、收发两端、时序收敛与 VRR 变化都另算。切换时审查 EDID、HDR 元数据和输入输出时序。
- **止损条件。** 若 A 依赖 DSC，而手里只有 DSC 透传，常规像素混合器拿不到 A 的像素。要另配解码和足够带宽的输出，必要时重新压缩。若 A 必须保持物理直连，整条串联方案直接退出。没有看到符合本目标的成品实测。

### 6.3　脑洞二，第二张黑底屏做真正的光学 HUD

**【物理依据】** [Stanford 等的光学透视研究](https://web.stanford.edu/~brookek/uploads/singleslm-paper.pdf)解释常规合束器把两路光相加，难以做互相遮挡。这正适合“发光文字，黑底消失”的窄场景。

**【设计】** A 原线直连。B 接一块小自发光屏，放在视线下方，以前表面半反镜形成虚像，B 绘制端做镜像与几何校准。先只做屏幕上沿的一条文字带，让虚像和 A 面板尽量共面，用两个观察位置检验视差，最后才考虑全幅。键鼠仍走第 5 节。A 不多一帧数字处理，B 的刷新和延迟由自己的屏决定。

**【硬限制】** 可近似写成 `观察亮度 = T × A + R × B + 杂散光`。A 会损失透射亮度，B 的黑位、环境光、玻璃双影、偏振、头动视差都会影响观感。它不能在白色 A 上画出遮住背景的黑线，也不能保证全幅逐像素对齐。只有“加亮就够、不能碰 A 软件与电路、允许占桌面”时才值得做。需要严格选择像素就淘汰。

<a id="plan"></a>

## 7　落地次序与附带工具

### 7.1　先取哪些读数

| 问题 | 做法 | 何时换方向 |
|---|---|---|
| A 可以承受一层运动文字吗 | 第 1 节 F0/F1/F2/F3，保留原厂、托管两种单路基线。看 A 的独立新帧、输入到亮屏、色度与 VRR | 原厂 OSD 正常但自绘层消失，先查宿主和策略。自绘层可见但太慢，则试小图层或 A 端本地合成 |
| 失败的原因是引入 B，还是缩小 A | F4 与 F5，加准星时用相同的输入与图层大小 | 只缩 A 就变慢，把 split 从延迟验收中移出。只有第二窗口导致退化，改查 F6 |
| 严格双线还有没有必要继续 | 低刷也要拿到两路独立、持续变化的证据，确认主副分配，找 B 独立出口或真实视频键控 | 只有切换、末帧或混合后采集，暂缓做全屏色键。等出现新调用方或并发证据再恢复 |
| B 需要 160 Hz 的到底是什么 | 将文字、指针及运动轮廓分开测帧龄。文字按变化提交，快速运动部分优先在本地生成 | 若 B 的指针才是瓶颈，可单独走低时延坐标通道。视觉预测只能作提示，实际点击仍用 B 已确认坐标 |
| 键鼠能否无缝切走再切回 | 先验证 USB 归属，再测双板相对移动、显式切换、按住切换和断流恢复 | 发现误投、旧端卡键、原始位移截断就停用临时接管。高回报率不达标则保留 A 的原接收器 |

**量化对照。** 建议每轮保存同一行字段，`构建号 / 接线 / 待机恢复或冷启动 / 固件预设 / A与B实际时序及色深 / 压缩证据 / A几何 / B采集点 / 参考面与锁定 / rwdiff与保护值 / 透明图层缓冲与目标区域 / 两路新帧、最长帧龄与丢号 / A延迟差P50、P95及测量精度 / USB归属、速率、重枚举、误投`。零值、未暴露、无权限、未做实验分别填。若只证实了“4K160 的 A 加 60 Hz 的 B”，就按这个组合报告。

<a id="run"></a>

### 7.2　离线复现与上机命令

在仓库根目录执行。示例使用 Windows CMD。脚本入口为 [hud_sparse_bench.py](../../tools/dual_input/hud_sparse_bench.py) 和 [merak_delta.py](../../tools/dual_input/merak_delta.py)。编码实验依赖 NumPy，差分探针仅用 Python 3.8+ 标准库。先执行自测。`--frames` 是生成帧数，`--hz` 只用于带宽折算。

~~~text
python -B tools/dual_input/hud_sparse_bench.py --frames 160 --hz 160
python -B tools/dual_input/merak_delta.py self-test
~~~

**【本次离线】** 160 帧实验完整重跑，输出一致。差分脚本通过内置测试和模拟 adb 的独立进程试验，覆盖部分目录缺失、十六进制窗口、权限拒绝、USB 路径和角色、拒绝覆盖文件及变化检测。没有连接真机。

**上机用法。** 沿用[仓库现有授权连接](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/docs/dual-input/field-guide.md)的 5037 端口，Windows CMD 里的 `%TV%` 须已设为本次授权的设备选择符。以下在原厂 A、原厂 A 加准星、关闭准星恢复原画面三个状态分别执行。中间只用遥控器更改这一项，等菜单和信号角标消失。不支持准星时可用其他稳定覆盖项替代。每次使用新文件名。

~~~bat
if not exist dual-local mkdir dual-local
python -B tools/dual_input/merak_delta.py snap --serial "%TV%" --samples 3 dual-local/F0.json
python -B tools/dual_input/merak_delta.py snap --serial "%TV%" --samples 3 dual-local/F1.json
python -B tools/dual_input/merak_delta.py snap --serial "%TV%" --samples 3 dual-local/F0-return.json
python -B tools/dual_input/merak_delta.py diff dual-local/F0.json dual-local/F1.json
python -B tools/dual_input/merak_delta.py diff dual-local/F0.json dual-local/F0-return.json
~~~

- 与仓库的 [probe.py](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/probe.py#L11-L25)、[usb_probe.py](https://github.com/Xinan8694/Monitor/blob/c521e2ef2ed707a0879297bbc0357580d9774bfd/tools/dual_input/usb_probe.py)分工。保留原脚本的 HDMI_INFO、系统会话和 HID 归属。本脚本补充 [KMS 窗口表](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_kms.c#L1311-L1358)、[GOP 能力](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/gpu/drm/mediatek/MTK_TV/merak/mtk_tv_drm_gop.c#L792-L812)、[采集端映射与格式](https://github.com/TCLOpenSource/mt9653/blob/85db067ea371bb87753370ab99ced1e1f8ced3d8/drivers/media/platform/mtk-srccap/merak/mtk_srccap.c#L5299-L5355)、Android 所见 USB 端口树、速率与 Type-C 数据及电源角色。USB 每个快照取一次，切换前后要分开保存。Windows 两台电脑的视角仍需同时记录。
- 指令只列目录、读取选定属性。没有自动连接、安装、寄存器写入、输入注入、录屏或记录按键。旧驱动的白名单不构成新固件无副作用保证，未知机型不宜批量扩读。没有完整厂商源码，先对照当前固件可见的目录和命名。
- 仅搜索 `/sys/devices/platform/` 下 1–4 层的 `mtk_dbg`，还要求存在可识别的显示或采集标记。设备树变化、节点迁移、SELinux 或驱动裁剪都可能使分组为空。此时看 errors，不能推论硬件没有能力。同名但格式不符时以 raw 为准，reference_hex 只按参考版解析。
- `diff` 比较各节点见到的不同原始值，保留两轮错误。它不作时序对齐或帧间推断。一次快照的文件为依次读取，不能由此推断同时状态。分享快照前检查设备路径、VID/PID 和厂商原文等信息。

### 7.3　最后的取舍

**严格双线研究**最值得争取的下一份证据，是 A 仍为单个全屏视频窗口时，确实能取到独立更新的 B 数据。第二份是这时 A 的光学响应仍与直连基线相符。缺少前者，色键演示没有输入。缺少后者，双画面也不符合体验目标。

**体验原型**可以现在开工。先让 B 发送小快照，在可控的接收端画字，单独做双常在线 HID。屏幕到手后，把同一套快照分别送往屏内小图层与 A 端接收器，按实际清晰度、A 的延迟和 B 的帧龄决胜。严格目标和这条可用路径分别验收。
