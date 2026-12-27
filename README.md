# Monitor · Redmi G Pro 32U 2026

根据 Windows HDR 状态自动调节分区控光。HDR 时设为高，SDR 时关闭。按 `Alt + ↑` / `Alt + ↓` 调节背光，每次 5 级。

## 快速启动

1. 在 Windows 10（1709+）或 Windows 11 上安装 Python 3.8+ 和 [ADB](https://developer.android.com/tools/releases/platform-tools)，将工具目录加入 `PATH`。
2. 电脑和显示器连接同一局域网，在显示器上开启 ADB 调试。
3. [下载并解压](https://github.com/Xinan8694/Monitor/archive/refs/heads/main.zip)，将 [app/hdrosd.py](app/hdrosd.py) 的 `MONITOR_IP` 改为显示器 IP。
4. 双击 `启动.vbs`，首次连接时在显示器上允许授权。

[使用指南](docs/windows.md) · [故障排查](docs/windows.md#故障排查)

## 研究进展

- **[双路 4K 160 Hz 透明叠加](docs/dual-input/README.md)**　黑底透明算法已离线验证，双路并发和屏内合成待实测。
- **[低延迟 KVM](docs/dual-input/kvm.md)**　已模拟键鼠独立切换，原生 USB 切换能力和延迟待实测。

[硬件调查](docs/dual-input/hardware.md) · [Merak 副路与键鼠深挖](docs/dual-input/deep-dive.md) · [实机手册](docs/dual-input/field-guide.md) · [延迟测试](docs/dual-input/latency.md)
