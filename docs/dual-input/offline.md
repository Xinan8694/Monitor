# 离线结果索引

[返回双输入进度](README.md) · [旧版复现步骤和依赖](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/offline.md)

这些结果来自合成数据或静态文件。没有测量目标显示器的双路并发、实际吞吐或时延。只有改动相应实现或复查历史结果时才需要重跑。

| 已完成的检查 | 结果和限制 |
|---|---|
| [精确抠黑与前景编码](hud-sparse-results.json) | 原生 4K 测试图 160 帧往返无误。严格保留非黑比旧阈值 8 多保留 313 个像素。压缩率与图形复杂度有关 |
| [早期阈值测试](pixel-results.txt) | 旧阈值用于历史对照，会丢失近黑色，不能作为最终验收标准 |
| [输入回调](callback-results.txt)与[模拟帧率](sample-data.csv) | 就绪回调无法排除画面冻结。模拟计数验证方法，不代表面板更新率 |
| [EDID 样本](edid-samples.csv) | 36 份均为 XMI27B3。不能代替 32U 的 EDID 或本机实际协商 |
| [诊断 APK 构建](https://github.com/Xinan8694/Monitor/actions/runs/52089433758) | SDK 34 构建及回调时序检查，不包含实机双输入测试 |

从 Git 检出目录运行回归。NumPy 用于编码用例，录像测试需安装 Node.js、FFmpeg 和 ffprobe。源码 ZIP 不含 tests。

~~~sh
python -B -m unittest discover -s tests
node tests/test_pattern.cjs
~~~

[历史实验明细](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/README.md) · [稀疏图形的压力样本与反例](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/deep-dive.md#hud) · [旧中间件与 EDID 交叉验证](https://github.com/Xinan8694/Monitor/blob/403b867a6e419b4de4ce9513a1320051889e6990/docs/dual-input/offline.md#L47-L64)
