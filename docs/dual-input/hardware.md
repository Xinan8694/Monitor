# 机型、接线与证据

[当前进度](README.md) · [驱动线索](deep-dive.md) · [实机手册](field-guide.md)

## 先确认设备

目标为 Redmi G Pro 32U 2026（P32UEA-RGP）。[32U 诊断记录](https://github.com/pengchujin/aerial-tv/issues/1949)报告 MiTV-MFFU1、beekeeper、hardware mt9655、ro.board.platform=mt5877、Android 14、OS3.0.120.0.UFFMAMN。27U 也复用部分标识。新记录需附尺寸、完整固件号和内核版本。

| 插口 | 小米播放器 input 候选 | Android 直通 ID 后缀 | 输入服务 |
|---|---:|---|---|
| DP · A | 29 | HW9 | DpInputService |
| HDMI 1 · B | 23 | HW5 | HDMIInputService |
| HDMI 2 · 交叉验证 | 24 | HW6 | HDMIInputService |
| USB-C | 30 | HW10 | DpInputService |

以本机枚举和单线测试校准。播放器编号、TIF ID、厂商 source_id、内核 Port 属于不同层。不要按固定偏移换算。`SRCCAP_SUB` 是内部采集点，无法直接对应某个插口。

## 现有证据能说明什么

| 范围 | 观察 | 证据边界 |
|---|---|---|
| 同型号 · [HDMI 1 复测](https://github.com/pengchujin/aerial-tv/issues/1949#issuecomment-7620856136) | Windows 有画面时 HW5 为 0，关机唤醒后为 1，源 23 的稳定消息相应变化 | 仅依据评论，未核到原始附件。只覆盖单路 |
| 同型号 · [ViceHUD](https://github.com/vyouweiyou/ViceHUD-TV/blob/f8b5a6ee670130ed6ef78b8c985c41b432c35c26/docs/DEVICE_REPORT.md#L42-L70) | 电脑和 PS5 分接两口，分别通过 TvView 和透明字幕测试 | 没有展示两个外部源同时更新 |
| 同型号 · [XHFlow](https://github.com/XHFO/XHFlow/blob/88665d9953cb7e00faa4d5005881e73ecc383122/docs/VALIDATION.md#L44-L51) | USB-C 原厂播放时后台能恢复取色 | [取色调用](https://github.com/XHFO/XHFlow/blob/88665d9953cb7e00faa4d5005881e73ecc383122/app/src/net/xhfo/tvwled/ColorClient.java#L44-L57)传入坐标，未见指定另一物理口 |
| 同系列 · [27U DP 日志](https://github.com/pengchujin/aerial-tv/issues/62) | 源 29 经 HW9 调用 `startMainVideo(main, source_id = 9)` | 单路也使用 multiview 名称。未展示副路启动 |
| 同系列 · [旧版 27U](https://github.com/asdfgh5889/redmi-monitor-controller/blob/ee312873cb2059d4a13e9318005821cdf280ac7d/README.md#L212-L218) | PiP 实验影响主画面，作者已移除该功能 | 无具体退化指标，未测 F6 |
| 异机 · [SharpCapture](https://github.com/08Robfin/SharpCapture/blob/01906325162dfa0947507370ee855617f9ce3fed/app.py#L168-L174) | 指定 HDMI 与切换电视前台分开控制 | [实测记录](https://github.com/08Robfin/SharpCapture/blob/01906325162dfa0947507370ee855617f9ce3fed/agents/HANDOFF.md#L202-L213)未证明另一口一直在显示 |
| 异机 · [TCL](https://github.com/PatrikTheDev/HyperionCapture/blob/055e515b55af24aa6b00d9f46c964c694d21e80f/docs/mediatek-tv/findings.md#L269-L275) | 菜单在前台时源采集超时，输出采集可含 OSD | [自动回退](https://github.com/PatrikTheDev/HyperionCapture/blob/055e515b55af24aa6b00d9f46c964c694d21e80f/crates/mtk-capture/src/android.rs#L606-L632)可能把整屏当成副路，必须记录真实点位 |

## 什么新材料值得查

- 同版设备树或板图能否把 DP 和 HDMI 追到两个同时工作的接收路径。共享解压器只有在两路均需 DSC、只能服务一流且没有其他路径时才足以否定目标模式。
- 同版厂商驱动或服务能否给 B 单独分配资源。检查无 Surface 时是否停流，以及采集请求能否维持接收。
- 同型号录像与日志能否对齐 A 的显示、B 的独立内容和实际视频面数量。记录来源、固件、接线、现象及未能确认的部分。

旧资料按需查阅 [型号与固件](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#firmware)、[历史中间件](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/hardware.md#L39-L52)、[带宽与时钟估算](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/hardware.md#L74-L79)。
