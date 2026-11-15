# GC2093 图像识别：SG2002 板载 TPU 可行性报告

日期：2026-11-15。范围：只读实板检查、当前 SDK 检查和官方资料调研；**没有实现识别程序，没有安装 AI 运行库、下载模型或执行推理**。

## 结论

可以沿 **GC2093 → ISP → VPSS 硬件预处理 → SG2002 TPU → 识别结果** 路线开展开发，不需要在 CPU 上运行 OpenCV DNN、ONNX Runtime 或 PyTorch。

本板已经有 TPU 设备、加载的内核模块及绑定的驱动；但在检查的常见安装位置没有找到配套 TPU 用户态运行库或 `.cvimodel`。因此当前状态是“硬件/驱动基础具备，用户态模型部署尚待补齐”，**不是已经跑通 AI**。不能根据标称 1 TOPS 推导某个模型的实际 FPS，也不能现在承诺识别与 1080p30 录像同时满速。

建议先用官方 MobileNetV2 小型分类模型证明真实 TPU 前向，再根据用途选择小型目标检测模型。部署优先复用现有 native 相机进程的帧与生命周期，不能另外启动会重新初始化 VI/VPSS 的完整摄像头 sample。

## “不能用 CPU”的执行边界

本方案不接受以下替代：

- CPU 执行网络前向，或者 TPU 失败后静默切换 CPU。
- 用 OpenCV/NumPy 在板端做整幅图像 resize、颜色转换、归一化，再笼统宣称全硬件。
- 使用 PC/板端 CMODEL 仿真，或者远端服务器推理，冒充板载 TPU。

CPU 必然仍负责 Linux、HTTP、线程调度、驱动调用和少量结果传输。“网络前向跑 TPU”不等于“整个应用不消耗 CPU”。

还要单独区分检测框解码、NMS、分类 Top-K：很多官方 sample 把它们放在 CPU 上，它们不是卷积网络前向，但也不能隐瞒。**如果要求从预处理到最后类别/框选择的数学运算全部不能用 CPU，就必须把相应后处理也编译到 TPU，并证明该模型/算子组合受支持；做不到则标注不满足，不能默认放宽要求。** 本次没有验证这项更严格条件。

## 1. 本板实际检查结果

检查时，已经完成并运行的是硬件 H.264 + JPEG Web 相机；没有启动 AI 任务。

| 项目 | 证据/结果 | 能说明什么 |
| --- | --- | --- |
| 板卡标称能力 | Sipeed 文档：SG2002，256 MB DDR3，1 TOPS INT8，支持 BF16 [1] | 规格，不是实测吞吐 |
| TPU 设备 | `/dev/cvi-tpu0`，字符设备，root 可访问 | 设备接口已建立 |
| 内核模块 | `/proc/modules` 中有 `soph_tpu` | TPU 驱动已加载 |
| 实际驱动绑定 | `c100000.tpu` → `/sys/bus/platform/drivers/cvi-tpu` | 平台设备已绑定 |
| 设备树 | `/sys/firmware/devicetree/base/tpu/compatible` 为 `cvitek,tpu` | 与当前驱动匹配 |
| 性能接口 | `/proc/tpu/usage_profiling` 存在，当前为 disabled | 后续可观察 TPU 活动，本次没有启用 |
| 中断基线 | `/proc/interrupts` 的 `cvi-tpu-tdma` 为 0 | 当前没有借用相机任务声称已执行 AI |
| Linux 内存 | `MemTotal=130868 kB`，约 127.8 MiB，无 swap；一次快照 `MemAvailable` 约 50 MiB | 不能按整颗 DDR 256 MB 分配应用内存 |
| ION 预留区 | DT `/reserved-memory/ion/size=0x06900000`，105 MiB | DMA 内存是另一个受限预算 |
| 相机 ION 占用 | 在线时 `num_of_alloc_bytes=42835968`，约 40.85 MiB | 名义余约 64.15 MiB；还需留 JPEG 峰值、对齐和碎片余量 |
| 用户态 AI 软件 | 检查 `/lib`、`/usr/lib`、`/mnt/system`、`/opt`，未发现匹配的 cviruntime/cvikernel/cvimath/TDL 库和模型 | 不代表任何未知目录/静态程序绝对不存在，但当前相机部署没有可复用的已验证 AI 包 |

Sipeed 还特别说明：PCB 70405 内测版只保证 NPU 在 0.5 TOPS 下工作，1 TOPS 不保证稳定 [1]。本次没有确认本块板的 PCB 版本，也没有修改 TPU 频率，不能把标称峰值当作当前可用性能。

SDK 工作区基线为 `738e86375`，另有当前相机未提交改动。可复核的本地依据：

- `osdrv/interdrv/v2/tpu/common/cvi_tpu_interface.c:56`：TPU 字符设备名称；`:218..254`：性能统计读写；`:1227`：创建统计入口。
- `osdrv/interdrv/v2/include/common/uapi/linux/cvi_tpu_ioctl.h:76..90`：DMA 提交、等待及缓存维护 ioctl。
- `build/boards/sg200x/sg2002_licheervnano_sd/sg2002_licheervnano_sd_defconfig:1..9`：SG2002、RISC-V、musl 工具链。
- `middleware/v2/sample/sensor_test/sensor_test.c:368..377`：现有 VPSS group 0、device 0、channel 0、用户帧队列深度 2。
- `osdrv/interdrv/v2/include/common/uapi/linux/cvi_comm_vpss.h:48..95`：硬件 normalize、颜色格式、尺寸、宽高比和队列属性。

## 2. 软件栈选择与版本约束

### 最小验证：TPU Runtime

官方 CV18xx 指南提供 MobileNetV2 分类、BF16、融合预处理等 sample，并列出 `cv181x_musl_riscv64_rvv` 运行包 [3]。Milk-V 的 SG200X TPU SDK 也公开了对应运行库与头文件 [4]，可以作为同芯片系列的参考，但**不是已经验证能无条件替换本板软件的安装包**。

应使用匹配 SG2002/CV181X 路线、RISC-V C906、musl、相应 RVV/ABI 的运行包。不要混用 ARM/A53、glibc、CV180x/CV183x 或 BM1684X 的预编译文件。还要匹配编译器输出的模型格式版本、TPU runtime 和驱动；“都是 `.cvimodel`”不构成兼容保证。

该 Runtime 头文件中已核实的接口包括 [4]：

- `CVI_NN_RegisterModel`、`CVI_NN_GetModelVersion`、`CVI_NN_GetModelTarget`。
- `CVI_NN_GetInputOutputTensors`，检查 shape、fmt、qscale、zero_point、pixel_format、aligned 等信息。
- `CVI_NN_SetTensorPhysicalAddr`、`CVI_NN_SetTensorWithAlignedFrames`，作为 DMA 输入对接候选。
- `CVI_NN_Forward`，以及异步的 `CVI_NN_ForwardAsync` / `CVI_NN_ForwardWait`。
- `CVI_NN_CleanupModel`。

本次只核实了接口定义，没有编译/调用它们。不能仅凭存在物理地址接口，就保证现有 NV21 buffer 可直接零拷贝送入任何模型。

### 后续功能封装：TDL SDK

Sophgo 官方 TDL SDK 提供检测、分类、识别等封装；其当前文档列出 CV181X/CV180X 与 CMODEL 等不同后端 [5]。CV181X 构建指南使用 `sophpi` 的 `sg200x-evb` 分支，并不是让本板照抄 BM1688 或 CMODEL 示例。

优点是预后处理、模型封装和视频输入有现成参考。风险是新 TDL 与当前 BSP/MMF ABI 不一定匹配，依赖和内存也可能较大。建议先用最小 Runtime 验证，再决定是否引入对应版本 TDL，而不是先升级整套已工作的相机 SDK。

运行库放隔离目录并锁定版本/哈希；不要为跑 sample 覆盖系统 `/lib`、替换现有 MMF `.so` 或卸载相机相关内核模块。官方分类 sample 中的图片解码/CPU 预处理也不能直接当成最终实时硬件采集方案。

## 3. 模型和转换流程

| 阶段 | 首选候选 | 目的与限制 |
| --- | --- | --- |
| 验证硬件前向 | MobileNetV2，batch 1，常见输入 224×224，优先 INT8 | 官方指南有对应参考；具体 tensor 仍以实际模型为准 |
| 单路实时检测 | 小型 YOLOv5n / YOLOv8n，先评估 320×320 | 候选方向，不保证任意 ONNX 导出可编译、没有 CPU 算子或达到特定 FPS |
| 人脸等专用功能 | 与版本匹配的 TDL 小型模型 | 先确定实际识别需求，不一次堆叠多模型 |

模型转换在主机的隔离容器完成，不在板端安装 PyTorch/完整训练环境。流程为：

1. 固定训练模型、导出版本、输入尺寸、RGB/BGR、归一化、letterbox 和输出头定义。
2. `model_transform` 转 MLIR，使用真实参考输入检查转换前后输出。
3. `run_calibration` 做代表性数据校准；官方 CV18xx 指南建议按情况准备约 100～1000 张 [3]。
4. `model_deploy` 生成 CV181X 目标的 INT8 对称量化 `.cvimodel`，核对准确率、算子放置和峰值内存。
5. 把模型、标签、预处理规范、版本和哈希作为一组交付，再在板上验证。

所查阅指南版本使用 `model_deploy --processor cv181x` 这一类目标参数；较旧工具可能使用 `model_deploy.py --chip cv181x`。应固定与 Runtime 相匹配的工具版本，按其 `--help` 使用，不能拼接不同年代命令。指南示例的 `cv183x` 不能原样照搬到本板。

**CV18xx 专用指南说明支持 BF16 和 INT8 对称量化 [3]；不能把 TPU-MLIR 首页针对其他芯片的所有量化格式都套过来。** BF16 如果用于硬件上的精度对照，也仍需审核算子和内存，不是转 CPU 的理由。

未来校准数据应包含 GC2093 在实际镜头、光照、曝光、降噪参数下的图像，并与最终预处理一致。当前环境极暗，自动曝光 ISO 已超过十万，测试图主要是放大的噪声；这些帧不适合作为有效的目标识别准确率或正常场景校准依据。不要上传用户图像到第三方服务。

### 特别注意：编译成功不等于全 TPU

在核实的 TPU-MLIR 提交 `81dc2a32acdfd5b9ed7f8461267d079d520db862` 中，CV18xx 的 `Gather` lowering 会在其支持的分支生成 `tpu::GenericCpuOp` [6]。这证明必须审查具体图，不能靠 INT8、芯片目标名或文件后缀推断没有 CPU 工作。

本项目应把“网络里出现 CPU 子图/GenericCpu”作为不通过条件：检查最终 MLIR、模型子图信息及 Runtime 执行日志，改模型/导出方式或明确拒绝启动。不能假设存在某个统一的 `--no-cpu-fallback` 参数，也不能只搜索一处字符串就当成完整的算子放置审计。

## 4. 接入当前相机，保持录像主链路

建议的数据流：

```text
GC2093 RAW10 → 硬件 ISP → VPSS 0/0，1080p NV21
                           ├→ H.264 VENC 0 → 当前预览/录像
                           ├→ JPEG VENC 1  → 按需拍照
                           └→ 受控取帧 → 已验证的独立硬件 VPSS 缩放/颜色转换分支
                                        → 模型输入 DMA buffer
                                        → TPU 前向
                                        → 带源 PTS 的结果 → Web 叠加/显示
```

这里的 AI VPSS 分支是**待验证设计，不是已打通的硬件路由**。本轮 JPEG 调试中，在当前 group 0/device 0 直接启用 channel 1 曾返回 `0xc0068003`。不能因此认定芯片完全没有多输出能力，也不能在报告中直接写“开个第二通道就行”。

优先验证独立 offline group/device 的 `SendFrame → GetChnFrame` 硬件缩放方案，或者供应商明确支持的多路组合。具体 group/device/channel、输入绑定方式和 online/offline 模式都需实板确认；失败时不得偷偷换 CPU resize。

当前 SDK 的 `SAMPLE_COMM_VPSS_Init` 在创建 group 后，如果后续设置 channel 失败，会直接返回而不销毁已创建 group（`sample_common_vpss.c:26..46`）。先前实验也遇到过空 group 遗留。未来初始化必须按已完成阶段回滚，不能让失败的 AI 分支占住相机资源。

实现时应遵守：

- **不重启主链路**：AI 线程共享既有 MMF 生命周期，不再次执行全局 `SYS_Init/Exit`、销毁 VB pools 或重建 VI；不能把官方完整视频 demo 与当前 Web 相机同时启动。
- **不抢帧/泄漏引用**：现有 JPEG 使用 VPSS 用户队列。集中管理取帧与引用/所有权，确认 SDK 引用计数语义；复制 `VIDEO_FRAME_INFO_S` 结构体不是复制一份独立图像。AI 忙时不长期占用 1080p 源帧，拍照优先。
- **只保留最新任务**：先以 2～5 Hz 的调度目标验证，队列深度 1，繁忙时丢弃旧 AI 任务而非堆积视频。此频率是起步配置建议，不是已测出的 TPU 吞吐。
- **硬件预处理**：VPSS 完成 resize、颜色转换、保持宽高比/补边。mean/scale/量化由明确的一处硬件路径承担；不要 VPSS normalize 和融合预处理重复执行。
- **先正确再零拷贝**：对齐、stride、平面顺序、tensor 类型、量化参数和生命周期全部一致才绑定物理地址；必要的硬件 DMA 搬运可以接受，不能拿不匹配的地址强行绑定。存在 CPU 读写 DMA 内存时按 SDK 做缓存维护。
- **结果独立传输**：用单独受限 IPC/状态接口传类别、置信度、框和源 PTS，不能往当前 `GC29` H.264 stdout 帧协议混入文本。Web 显示结果年龄，过期则隐藏/标过期，不把旧识别结果冒充当前帧。
- **默认只叠加 UI**：不为画框解码并重新编码视频；若以后要求框烧录进录像，再单独评估硬件 RGN/OSD。

未对齐的理论输入大小为：224×224 RGB INT8 约 147 KiB；320×320 约 300 KiB；640×640 约 1.17 MiB。**这不是模型总内存**：权重、激活、workspace、输出、对齐和双缓冲往往更关键。模型文件几 MB 也不能证明能在现有 Linux/ION 双重预算里安全运行。

当前相机已证明可同时保持 1080p 约 29.99 fps 录像和硬件拍照，但没有 TPU 负载下的 DDR/带宽/内存测量。AI 应首先让路于录像取流、照片请求和预览实时性；没有证据支持“再加一个模型也自然是 30fps”。

## 5. 如何证明真正使用了 TPU

验收需要多种证据同时成立：

| 证据 | 要验证的内容 |
| --- | --- |
| 静态模型审计 | 目标/版本正确，完整网络图没有 CPU 子图，不只有部分卷积跑 TPU |
| 实际设备访问 | 推理进程确实打开 `/dev/cvi-tpu0`，提交 DMA 并等待硬件完成；UAPI 有 `CVITPU_SUBMIT_DMABUF` / `CVITPU_WAIT_DMABUF` |
| 硬件活动 | 对照空闲基线，中断/Runtime profiler/TPU 使用率出现与推理对应的活动 |
| 明确失败 | 测试夹具拒绝 AI 进程访问 TPU 时应报不可用，而不是继续产生 CPU 推理结果；不要为此卸载全板驱动 |
| 联合负载 | 推理时仍检查视频帧数、PTS 间隔、预览时延、拍照耗时、Linux RSS/MemAvailable 和 ION 峰值 |

以下是**将来验收时**可用的驱动统计命令，本次只读取了状态，没有启用：

```sh
cat /proc/tpu/usage_profiling
grep cvi-tpu-tdma /proc/interrupts
echo 1 > /proc/tpu/usage_profiling
# 运行已经审核、已部署的硬件模型测试，再采集上述统计
echo 0 > /proc/tpu/usage_profiling
```

低 CPU 占用不是硬件证明；打开设备、ION 占用增加或一个非零使用率也都不能单独证明“整个网络无 CPU 子图”。高 CPU 占用则需区分调度/拷贝、错误的 CPU 图像预处理和真正的 CPU 网络算子。

## 6. 后续实施顺序与验收门槛

1. 确认 PCB 版本、选择匹配本 BSP 的 CV181X/musl Runtime、编译工具链和模型转换版本；隔离安装，记录哈希。
2. 在有意义的光照下，用官方小型分类模型做单张图硬件前向，保留算子审计、TPU 设备调用和硬件统计；sample 的 CPU 预处理不算最终方案通过。
3. 独立验证 NV21 → 模型输入的硬件 VPSS 路由、几何/颜色/量化一致性与失败回滚，不破坏当前 0/0 输出。
4. 把最新帧推理作为可关闭的 native 工作线程接入，先不做画框/多模型，实测延迟、峰值内存和错误恢复。
5. 再做实际类别/检测任务、Web 结果显示和准确率测试；如果 NMS/Top-K 仍在 CPU，就明确标注尚未满足严格的全硬件后处理要求。

联合验收至少覆盖：1080p 录像约 30fps 且无新增 >50ms PTS 间隔、真实预览延迟分布不持续积压、边录边拍耗时分布、模型输出准确率、完整算子放置、AI 超时/内存不足时相机继续工作、反复启停无 VB/ION 泄漏。先做短测，再做不少于半小时的联合负载测试；这些均是后续工作，**本次未执行**。

目前最关键的未知项不是“芯片有没有 AI”，而是：匹配的用户态部署包、严格无 CPU 子图的具体模型、可用的硬件预处理分支，以及与当前相机同跑时的峰值资源/性能。

## 参考资料

以下官方/板卡厂商资料于本次调研读取；第三方 SG200X SDK 仅作为同系列实现参考，未作为已验证的本板二进制。

1. [Sipeed LicheeRV Nano 规格与内测版 NPU 限制](https://wiki.sipeed.com/hardware/zh/lichee/RV_Nano/1_intro.html)。
2. [Sipeed 开发指南：MMF、TPU、TDL 官方资料入口](https://wiki.sipeed.com/hardware/zh/lichee/RV_Nano/6_develop_mainline.html)。
3. [Sophgo TPU-MLIR CV18xx 专用指南，固定提交](https://github.com/sophgo/tpu-mlir/blob/81dc2a32acdfd5b9ed7f8461267d079d520db862/docs/quick_start/source_zh/Appx.02_cv18xx_guide.rst)：INT8 对称/BF16、模型转换和 Runtime sample/包名。
4. [Milk-V SG200X TPU SDK](https://github.com/milkv-duo/tpu-sdk-sg200x)、[C Runtime 头文件](https://github.com/milkv-duo/tpu-sdk-sg200x/blob/main/include/cviruntime.h)、[库列表](https://github.com/milkv-duo/tpu-sdk-sg200x/tree/main/lib)。
5. [Sophgo TDL SDK](https://github.com/sophgo/tdl_sdk)、[各平台构建指南](https://github.com/sophgo/tdl_sdk/blob/master/docs/getting_started/build.md)。注意 CMODEL 与实际 CV181X 硬件后端不同。
6. [CV18xx Gather lowering，固定提交](https://github.com/sophgo/tpu-mlir/blob/81dc2a32acdfd5b9ed7f8461267d079d520db862/lib/Conversion/TopToTpu/CV18xx/Gather.cpp)：存在生成 `GenericCpuOp` 的分支，说明必须审计具体模型。

JPEG 已完成的实测和限制见 [GC2093 验证记录](gc2093-validation.md#hardware-jpeg-snapshots-2026-11-15)。本报告不把相机/驱动检查等同于 AI 实现或 AI 性能验收。
