# 键鼠切换研究（已搁置）

这项研究独立于[双输入融合](README.md)。验证视频接收与采集时无需测试 USB 切换。

| 已有资料 | 用途 |
|---|---|
| [路由模拟](../../tools/dual_input/kvm.py)与[测试](../../tests/test_kvm.py) | 验证目标选择、按键释放和切换时序，未控制真实设备 |
| [USB 探针](../../tools/dual_input/usb_probe.py) | 只读检查输入设备与 USB 类别，不读取键鼠事件 |
| [原控制规则与接线步骤](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/kvm.md) | 需要恢复键鼠研究时再查阅 |
| [USB 拓扑与硬件备选](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#hid) · [高报告率](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#high-rate) · [切换延迟](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/latency.md) | 保留旧版分析和试验方法 |

仅在研究键鼠时给 [merak_delta.py](../../tools/dual_input/merak_delta.py) 的 `snap` 加 `--usb`。比较两次 USB 采样时两份快照都要包含 USB 数据。原资料中的主机操作只适用于独立的键鼠试验。
