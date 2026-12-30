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
