# 离线复验记录

2026-12-27 · 未连接显示器。原有 [CSV](sample-data.csv) 复算结果 A 为 160、120、60、1，B 四组均为 60。以下是新增试验。

## 运行方式

从仓库根目录运行。Python 测试使用标准库，native_check 需要 NumPy，录像回归使用 Node.js 和 FFmpeg。测试目录在 GitHub 源码 ZIP 中由原有 export-ignore 排除，运行回归时使用 Git 检出。

~~~sh
python -B -m unittest discover -s tests
python -B tools/dual_input/native_check.py
node tests/test_pattern.cjs
python -B tools/dual_input/firmware.py app/MtkDirectTool.jar
~~~

| 试验 | 本次结果 | 证据边界 |
|---|---|---|
| Python | 原有 79 项，加 14 项，共 93 项通过 | Windows 结构体、模拟 adb、EDID、DEX、光学算法。没有运行真实 Win32 或设备链路 |
| RGB8 合成 | 160 对原生 3840×2160。逐点核对 1,327,104,000 像素，取 A 1,318,916,086，取 B 8,187,914，错误 0 | 用矩形位置和预标注透明性构建独立预期值，对照 max(R,G,B) ≤ 8 的结果。没有缩放，没有计时。阈值会吞掉暗前景 |
| 测试卡与录像 | 调用网页实际绘码函数，以模拟 Canvas 取两条灰度色码。生成 960 帧 FFV1，模拟 480 次/秒。A 160 次/秒并跨回绕，人为破坏一帧，解出 319 次变化，1 帧无效。B 前一秒 120 次/秒，随后冻结，解出 119 次变化，最长连续相同 484 个样本 | 不把首帧计作变化，不跨无效帧计数。覆盖所有 14 位帧号与两种角色。未实测浏览器全屏、显示扫描或相机滚动快门 |
| Android | [GitHub Actions 记录](https://github.com/Xinan8694/Monitor/actions/runs/52089433758)中，10,000 组回调时间线通过，SDK 34 构建成功，APK v2、v3 签名通过 | 本地另以轻量 Android 模拟接口检查 Activity 选择、排除子输入、调谐和退出流程。尚未安装到本机，回调重合不代表画面更新 |

自行构建可用 JDK 17、Android SDK Platform 34 和 Build Tools 34.0.0，设置 ANDROID_HOME 后运行 `python tools/dual_input/android/build.py`。out 目录内密钥仅供本地测试。仓库内 APK 对应 [bade0e5](https://github.com/Xinan8694/Monitor/commit/bade0e5e6a57739f96c2a40b5ba407fc71d27b56)，与后续构建产物分开维护。

## EDID 与旧中间件交叉验证

[36 个样本及 SHA-256](edid-samples.csv)来自[固定版本](https://github.com/Packeting1/MiTV-Beekeeper-Tools/tree/41135ec9af90c5408901a24de5b85b8e7d93ba44/modules/magisk/src/_shared/edid)，选择 s0、s1、s1024、s1025 各自的 DP、HDMI1、HDMI2 与 Standard、Enhanced、DualMode 三种文件。全部校验通过且为 XMI27B3、60×34 cm。它们是系列参考，不能代替 32U 的 EDID。未写入任何 EDID。

- 12 份 Enhanced 样本的第二个扩展块均含 3840×2160 标称 160 和 144 Hz。8 份 HDMI Enhanced 样本使用 HF-EEODB 将扩展数从 1 覆盖到 2，最大 FRL 代码 6，声明 DSC 1.2，DSC 最大切片数代码 5。截取前 256 字节会漏掉高刷条目。
- 其余 24 份未从 Type X 解出这一对 4K 时序。脚本只覆盖目标编码，空白表示没有匹配字段。DP 的 DSC 能力和实际协商另查。两份 EDID 相同也不能推导并发。
- 用 `python tools/dual_input/edid.py 文件名.bin` 复核。参考 v4l-utils 的 [CTA](https://github.com/gjasny/v4l-utils/blob/95ad25f6a77a0a6650f5f657ac2c5046efcd04a0/utils/edid-decode/parse-cta-block.cpp#L2672-L2685) 与 [DisplayID Type X](https://github.com/gjasny/v4l-utils/blob/95ad25f6a77a0a6650f5f657ac2c5046efcd04a0/utils/edid-decode/parse-displayid-block.cpp#L1541-L1612)。

[历史 JAR](https://github.com/chencong1254/oceanus/blob/92ec2d6e5a94159dae1ce7f1183dcc93dd85c7df/jar-project/SkyworthMtkTvInput_N/app/libs/com.mediatek.twoworlds.tv.jar) 的 SHA-256 为 `318d891cbbb822ed6b095be2768dc1714d99cc048b0241b65fdc263041190985`。将副本命名为 tv.jar，以下命令只读取字节码。不要安装或替换系统框架。

~~~sh
python tools/dual_input/firmware.py tv.jar
javap -classpath tv.jar -p -constants -c com.mediatek.twoworlds.tv.MtkTvInputSourceBase
javap -classpath tv.jar -p -constants -c com.mediatek.twoworlds.tv.MtkTvMultiViewBase
javap -classpath tv.jar -p -constants com.mediatek.twoworlds.tv.common.MtkTvConfigTypeBase
~~~

[硬件分析](hardware.md)列出这些方法的限制。[实机手册](field-guide.md)说明如何做同版本交叉验证。
