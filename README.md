# Monitor · Redmi G Pro 32U 2026

项目包含两个独立部分。下方是 Windows 控光工具。双输入研究请看[双路 4K 160 Hz 计划（普通模式优先）](docs/dual-input/README.md)和[首轮实机清单](docs/dual-input/field-guide.md)。主机 A 无需安装控光工具。

## Windows 控光

根据 Windows HDR 状态自动调节分区控光。HDR 时设为高，SDR 时关闭。按 `Alt + ↑` / `Alt + ↓` 调节背光，每次 5 级。

### 快速启动

1. 在 Windows 10（1709+）或 Windows 11 上安装 Python 3.8+ 和 [ADB](https://developer.android.com/tools/releases/platform-tools)，将工具目录加入 `PATH`。
2. 电脑和显示器连接同一局域网，在显示器上开启 ADB 调试。
3. [下载并解压](https://github.com/Xinan8694/Monitor/archive/refs/heads/main.zip)，将 [app/hdrosd.py](app/hdrosd.py) 的 `MONITOR_IP` 改为显示器 IP。
4. 双击 `启动.vbs`，首次连接时在显示器上允许授权。

[使用指南](docs/windows.md) · [故障排查](docs/windows.md#故障排查)
