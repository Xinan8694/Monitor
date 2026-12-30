# 机型、接线与证据

[当前进度](README.md) · [实机手册](field-guide.md)

## 先确认设备

目标为 Redmi G Pro 32U 2026（P32UEA-RGP）。[32U 诊断记录](https://github.com/pengchujin/aerial-tv/issues/1949)报告 MiTV-MFFU1、beekeeper、hardware mt9655、ro.board.platform=mt5877、Android 14、OS3.0.120.0.UFFMAMN。27U 也复用部分标识。新记录需附尺寸、完整固件号和内核版本。

| 插口 | 小米播放器 input 候选 | Android 直通 ID 后缀候选 | 输入服务 |
|---|---:|---|---|
| DP · A | 29 | HW9 | DpInputService |
| HDMI 1 · B | 23 | HW5 | HDMIInputService |
| HDMI 2 · 交叉验证 | 24 | HW6 | HDMIInputService |
| USB-C | 30 | HW10 | DpInputService |

以本机枚举和单线测试校准。播放器编号、TIF ID、厂商 source_id、内核 Port 属于不同层。不要按固定偏移换算。

## 同型号的公开记录

| 范围 | 观察 | 证据边界 |
|---|---|---|
| 同型号 · [HDMI 1 复测](https://github.com/pengchujin/aerial-tv/issues/1949#issuecomment-7620856136) | Windows 有画面时 HW5 为 0，关机唤醒后为 1，源 23 的稳定消息相应变化 | 仅依据评论，未核到原始附件。只覆盖单路 |
| 同型号 · [ViceHUD](https://github.com/vyouweiyou/ViceHUD-TV/blob/f8b5a6ee670130ed6ef78b8c985c41b432c35c26/docs/DEVICE_REPORT.md#L42-L70) | 电脑和 PS5 分接两口，分别通过 TvView 和透明字幕测试 | 没有展示两个外部源同时更新 |

## 跨机型线索与判读

| 范围 | 观察 | 实机核对 |
|---|---|---|
| 其他电视 · [日志一](https://github.com/imsks/Unbloat-Your-TV/blob/5cd93705be1368fc5ea72d6f063ed97077340b1a/reports/inventory/tv_input.txt#L106-L115) / [日志二](https://github.com/lucasvdh/codes.lucasvdh.philips-jointspace/blob/ffc4e4871ccc754e2c809fc79ebc34683975cfc3/tests/fixtures/dumpsys-tv-input-tpm171e.txt#L133-L144) | 同为 HDMI 1，日志一列出设备 5 和 16，日志二列出 5 和 15。[旧 MTK 服务](https://github.com/chencong1254/oceanus/blob/92ec2d6e5a94159dae1ce7f1183dcc93dd85c7df/jar-project/SkyworthMtkTvInput_N/app/src/main/java/com/mediatek/tvinput/hdmi/HDMIInputService.java#L517-L543)会为副路另选设备 | 对比单路、双窗、恢复时同一 `hdmi_port` 的绑定变化。同一端口有多个设备编号不能证明 32U 可并发 |
| 离线 · [EDID 解析](../../tools/dual_input/edid.py) | 相同能力字段从 HF-VSDB 换用 HF-SCDB 后，`hdmi_forum` 由 FRL 6、DSC 1.2 变为空列表。[Linux DRM](https://github.com/torvalds/linux/blob/v6.14/drivers/gpu/drm/drm_edid.c#L6414-L6425)兼容两种封装 | 空列表先核对 CTA 扩展标签 0x79 和缓存完整性。实际链路另查 HDMI_INFO |
| 离线 · [BT.709 量化](https://www.itu.int/dms_pubrec/itu-r/rec/bt/R-REC-BT.709-6-201506-I%21%21PDF-E.pdf#page=6) | 全范围 RGB8 按窄范围 8 位 Y′CbCr 4:4:4 四舍五入，[测试卡](../../tools/dual_input/B-black-key-4K.png) 01–04 均为 (16,128,128) | 若只在此转换后比较，已无法区分纯黑与这三种近黑。32U 的比较位置和内部精度待核实 |
