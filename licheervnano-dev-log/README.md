# LicheeRV Nano 开发概览

本目录仅存放 Markdown 开发过程与验收记录，不存放代码、配置、构建脚本或归档包。
屏幕、LVGL、视频播放、相机及 Web 应用统一位于
[`demo/licheervnano/`](../demo/licheervnano/README.md)；底层驱动和启动配置保留在 SDK 原有目录。

## 已实现的核心功能

- LED 默认按 1 Hz 定时闪烁，启用内核 timer LED 触发器。
- USB RNDIS 板端地址固定为 `192.168.2.9`，支持读取 SD 启动分区的
  `rndis.ipv4_address` 标记文件。
- RNDIS host/device MAC 固定为 `02:fc:a0:a5:c5:40` / `02:fc:a0:a5:c5:41`，
  避免每次上电改变主机 USB 网卡接口名。
- 板端默认网关及 DNS `192.168.2.100` 固化到启动脚本，
  不再依赖板端手工设置。
- 扩大 rootfs 分区，支持无 root 权限打包 SD 镜像。
- rootfs 自动扩容加入失败保护：分区扩容失败则停止，不再无条件后台扩文件系统；
  成功路径同步执行并同步数据。模拟调用和镜像内容检查通过；用户确认新固件启动正常，
  蓝灯 1 Hz 闪烁、RNDIS SSH 可用，实际扩容结果尚未单独检查。
- Ubuntu 22.04 Docker 构建环境已可用，支持增量构建、持久化 ccache 和源码来源清单；
  工具链路径及容器内 GLib 子进程兼容问题已修复。
- DECXIN GC2093 的硬件 ISP → VPSS → H.264 录制已在当前实板验证：
  1920×1080，60 秒 1801 帧，实测约 29.99fps，整段解码无错误。
  已修复 VI DMA 启停泄漏，连续 10 次录制后 ION 占用均回到 0。
  使用 `VI_OFFLINE_VPSS_ONLINE` 中间缓冲链路，无需 OpenCV 去马赛克；
  板端手动入口和限制见 [GC2093 验证说明](gc2093-validation.md)。
  已增加曝光/增益诊断及退出恢复的关闭锐化、固定低增益对照模式：
  原噪声场景实测约 39 倍增益；固定明亮场景关闭锐化可减少颗粒，仍保持 29.99fps。
  默认录像参数不变，固定低增益并非自动画质优化，明亮场景可能过曝。
  `control` 录像模式支持另一 SSH 终端实时调整曝光、三路增益、前后锐化和亮度降噪，
  使用 `gc2093-ctl.sh` 查询/修改/恢复；20 秒边调边录实测 601 帧、29.99fps。
  参数只作用于本次录制，正常退出恢复，不保存为新默认值。
  板端 Web 控制台支持 1080p 硬件码流实时预览、全屏、ISP 滑块、MP4 录像、
  JPEG 拍照/原尺寸预览，以及选择删除的文件列表。
  右侧曝光/增益/锐化/降噪松开即生效：曝光精确到 1μs，增益步进为 1/1024 倍，
  不经过三位小数舍入；右侧运行统计上方的帧率/延迟使用固定宽度数字，
  运行统计下方依次是最后一次操作结果、录像/抓拍照片按钮；两按钮分别居中于横向 1/3、2/3。
  桌面设置区与左侧整个显示面板的下边沿对齐，而非图像下边沿；不再提供刷新网页按钮。
  录像启停共用一个切换按钮，刷新网页不会停止板端录像；存储路径与剩余容量放在文件列表。
  新文件名为 `YYYYMMDD-hhmmss.jpg` / `YYYYMMDD-hhmmss.mp4`，使用北京时间，
  同秒冲突拒绝覆盖；旧 JPEG/H.264 文件仍可下载、预览照片及选择删除。
  录像独立实时 copy-only 封装 MP4，无音频、无重编码，也不在停止后生成双份视频。
  启动 `python3 -u /opt/gc2093-test/gc2093-web.py`，打开启动时打印的带令牌链接；
  直接运行默认 USB 地址 `192.168.2.9:8080`，仅供可信本地网络。
  2026-11-22 已融合板端新版后台/前台预览恢复及 Chrome `play()` 等待修复；
  逐帧预览增加 `skip_trailer`，不为无限实时流积累结束索引。
  相机测试包包含 `gc2093-web-start` 和 `S99gc2093-web` 开机入口：
  监听所有本机 IPv4 的 8080，无需等待公司 NCM；家庭 `192.168.2.9:8080` 和
  公司 `10.253.38.1:8080` 均可访问，允许转发 Host `10.20.60.73:8080`，
  保留板端显式 `--no-auth` 设置；此模式任何可连入者都可操作，只用于可信网络。
  未安装相机启动程序的镜像跳过自启，不影响纯屏幕镜像。
  HTTP 先启动，相机初始化失败仍保留网页和文件管理，提示“相机未连接或不可用”并显示错误，
  禁用 ISP/抓拍/开始录像；相机接好后需重启 Web 服务，不支持带电插拔自动重连。
  打包可通过 `SSH_AUTHORIZED_KEYS_FILE=/path/to/authorized_keys` 显式注入本机公钥，
  `/root/.ssh` 权限 0700、公钥文件 0600；不将个人密钥写入 Git，未指定时保持基础镜像设置。
  本地时区使用 `Asia/Shanghai`（UTC+8），NTP 仍按 UTC 校时；
  构建默认配置、测试镜像打包和镜像审计保持一致，旧基础镜像打包时也更新时区。
  DHCP 运行时文件继续由 USB 网络脚本生成。
  实测浏览器边预览/调参/拍照边录制仍约 29.99fps。预览已改为逐帧 fMP4、
  小缓冲追帧和 TCP_NODELAY：SDK 帧时间戳→预计显示的软件估算中位数约 182ms，
  边录边拍约 203ms，尚未做光学端到端实测。页面仅显示延迟估算，测量语义保留在悬停说明中。
  JPEG 已改为 VPSS 新鲜帧 → 硬件 JPEG 编码器，不再软件解码视频或软件编码照片。
  自动曝光、前后锐化关闭、硬件 YNR=64 的极暗场实测：边录边拍 8 张，
  HTTP 保存完成 0.32～0.43 秒，录像 29.99fps、无 >50ms 帧间隔，
  预览延迟估算中位数约 172ms、P95 约 198ms。
  录像写卡和 fsync 已独立为有界后台线程，慢卡只停止录像并报警，不持相机锁。
  新界面/MP4 正式服务验收：352 帧完整解码、29.991fps，边录边拍三张 0.28～0.86 秒，
  停止并完成 MP4 保存约 0.31 秒；预览软件估算中位数约 176ms、P95 约 210ms。
  鼠标拖动期间轮询不覆盖，松开提交；键盘增益微调、手机首屏播放、全屏与 1:1 预览均已验证。
  上述 ISP 参数是可恢复的当前会话设置，不写入 tuning bin；过强降噪会损失细节。
  SDK 默认极暗场会把 ISO 推至十万以上，噪声让实际码率超过 8Mbps 目标，
  拍照保存曾达 1.44 秒，预览也可能积压，不能保证所有光照/SD 卡都小于一秒。
  板载 AI 仅完成[硬件识别方案调研](gc2093-hardware-ai-recognition.md)：
  TPU 设备/驱动已就绪，但运行库、具体模型及与相机并行的推理仍待验证，未实现识别功能。
  主机 RAW/ISP、录像控制、硬件 JPEG、Web/MP4 四组回归的原始结果见
  [gc2093-host-regression.md](gc2093-host-regression.md)；实板数据及限制见 GC2093 验证说明。
  11 月 22 日板端改动融合的 26 项回归见
  [gc2093-board-integration.md](gc2093-board-integration.md)，覆盖后台播放恢复、转发访问及自启门控。
  11 月 22 日重新生成 `2026-11-22-auo620-gc2093-web-offline-test.img`，
  已加入本机可用的 SSH 公钥、家庭/公司监听和相机离线网页；镜像及 `.img.sha256` 位于
  `install/soc_sg2002_licheervnano_sd/images/`，不将镜像或个人公钥提交 Git。
  [镜像验收记录](gc2093-image-validation.md)：31 项主机 Web 回归通过，
  27 个镜像文件精确回读、30 个 RISC-V 运行库/程序依赖核验，SSH 0700/0600、FIP、
  USB、ext4、分区及保留的兼容内核均通过。板端运行文件/依赖与新镜像一致，
  提取镜像 Web 代码验证离线网页；边录像边抓拍实测 119 帧、29.9902fps，
  JPEG 总耗时 0.14 秒，MP4/JPEG 完整解码通过，测试媒体已删除。
  可复用检查入口为 `check-gc2093-image.py IMAGE --base BASE --authorized-keys PUBLIC_KEYS`。
  使用 Ubuntu 22.04 构建容器及 SDK 的 e2fsprogs；容器审计用户需有 passwd 条目，
  打包还需只读挂载外部 LCD 参考文件和公钥输入，不挂载私钥。
  新镜像尚未刷卡验证开机，也未新增屏幕实测。NTP 配置/程序一致且 daemon 在运行，
  但家用主机 `192.168.2.100:53` 拒绝 DNS 查询，板端时间仍为 1970，联网同步未通过；
  本次未修改共享主机的 DNS/NAT 配置。
  后续该镜像已刷卡并全量回读校验一致，用户确认启动。
  上位机已启用独立 DNS 转发服务 `host/ubuntu/licheervnano-dns.service`，
  仅监听 `192.168.2.100:53`，转发给现有 `systemd-resolved` 的 `127.0.0.53`，
  不改网卡名称、路由、NAT 或其他 dnsmasq 实例。安装后板端解析 `pool.ntp.org` 成功，
  时间从 1970 自动校正到当前日期；首次复查 NTP 同步标志尚未锁定，不将校时等同于稳定同步。
  安装入口（在上位机 SDK 根目录执行）：

  ```sh
  sudo install -o root -g root -m 0644 host/ubuntu/licheervnano-dns.service /etc/systemd/system/licheervnano-dns.service
  sudo systemctl daemon-reload
  sudo systemctl enable --now licheervnano-dns.service
  ```

  已修复页面初始化时轮询与预览并发刷新引起的 `null.connected` 报错：
  轮询使用本次请求返回的状态快照，不读取尚未初始化的全局状态。
  HTML 已更新到板子并核对 HTTP 回读一致，无需重启相机。
  当前 SD 卡仍是上述旧产物；板端网页修复、UTC+8 和驱动更新已单独持久化。
  AUO620 实板测试已由用户确认完整彩条、红/绿/蓝及修复后的黑色，结束后背光熄灭。
  已修复启动 PWM10 与 GPIO 接管冲突、背光极性和自定义黑色图案寄存器；
  屏幕测试显式接管时序及已核对的背光引脚，默认加载不改变启动背光复用。
  SDK 原 BTA 超时误报成功已修复，屏幕 ID 仍读不到，不能用旧的非零数据确认型号。
  VPSS 更新曾经用户允许短暂停止相机服务，随后恢复约 30fps；未改变相机 RESET/MCLK。
  本次运行模块已更新到板端，打包入口同步加入新 VPSS。
  原始结果摘要见 [AUO620 实板验收记录](auo620-board-validation.md)。
  重新编译 U-Boot、内核/设备树、VPSS/MIPI 和屏幕程序后，已生成
  `2026-11-22-auo620-gc2093-validated.img`，位于上述 `images/` 目录。
  **此文件已发现 SD 启动格式错误，不要再刷写**：错误注入了 SDK 顶层
  `boot.sd` 的 CIMG 封装文件，而非 `rawimages/boot.sd` 原始 FIT。
  字节回读一致并不等于 U-Boot 可启动；此前验收未覆盖新镜像冷启动。
  相机组合打包现在回读验证并注入重编的 `boot.sd` 与 `fip.bin`，不再复用旧内核，
  设备树背光 active-high、网页启动修复和 UTC+8 均包含在新镜像。
  34 项 Web/打包回归通过；31 个文件和 30 个运行程序/库的板端哈希与镜像一致。
  用户再次确认完整彩条、红绿蓝黑和背光熄灭；并行录像 142 帧、29.991fps，
  硬件 JPEG 0.369 秒，MP4/JPEG 完整解码通过，测试媒体已删除。
  新驱动已在板端持久化，相机参数恢复、帧间隔异常为 0；
  本轮未刷卡，因此新 `boot.sd`/FIP 尚未进行整卡冷启动验收，ID/BTA 仍未通过。
  详细结果及镜像 SHA256 见 [屏幕/相机组合镜像验收](auo620-gc2093-image-validation.md)。
  随后生成修复镜像 `2026-11-22-auo620-gc2093-bootfix.img`：
  SD 的 `boot.sd` 改为原始 FIT，打包增加 FIT 头校验及 CIMG 拒绝回归。
  34 项回归与镜像审计通过；用户自行刷写后已确认启动、相机正常。
  SSH 实测新内核 `#7`（2026-11-22 编译）运行，约 29.997fps、gaps 0，
  相机外部时钟/RESET 保护均为 Y；此次冷启动后的屏幕目视验收仍待手动执行。

## 应用开发：驱动自启与手动 LVGL

当前板端和 SDK 启动脚本已同步：相机 VI/VPSS/VO 保持原有自启；
存在 AUO620 测试包时，`S00kmod` 自动加载 MIPI TX，
使用 `test_takeover=1 backlight_active=1`。`S04backlight` 不再抢回 PWM10，
背光初始关闭，由显示应用初始化屏幕并打开。没有自动启动屏幕测试或 LVGL。
经允许重启一次后，实测两组驱动已自动加载，显示设备节点存在，
背光为 0，相机约 29.990fps、gaps 0，外部时钟/RESET 保护均为 Y。

板端手动执行：

```sh
/opt/lvgl-demo/lvgl-demo
# 或运行 30 秒后退出
/opt/lvgl-demo/lvgl-demo --seconds 30
```

当前程序已替换为 LVGL 8.3.11 官方 `lv_demo_benchmark`，旧自制界面已移除。
自动测试矩形、阴影、文本、图像变换和透明混合等场景，完成后保留 Weighted FPS
结果表，终端也输出官方结果。完整测试请不带 `--seconds` 执行；
限时参数只用于短测，可能在结果生成前退出。无触摸输入，不显示相机画面。
官方 FPS 是渲染耗时统计，不等同于屏幕实际送帧率；并行相机会影响测试负载。
Ctrl-C 退出会关闭显示和背光。
屏幕测试与 LVGL 均不再要求 `--hardware-checked`；该参数只表示人工确认，
并非硬件检测，保留旧命令兼容。首次连接仍需核对接线和供电。
程序与 `sample_dsi` 共用显示锁，不能同时运行。私有 VB 池不重设相机的全局池。
LVGL 自行配对调用 `CVI_VB_Init/Exit`，持有独立的 VB 初始化引用，
相机停止后也可单独运行；退出不会释放仍由相机持有的 VB 引用。
已交叉编译为静态 RISC-V 程序，完成真实 LVGL 主机渲染及启动脚本回归。
之前自制界面的首次实屏执行暴露了 SDK VO 多进程打开缺陷：只有首个文件被设置
`private_data`，相机已打开 VO 时，LVGL 的 mmap 因空上下文卡在内核，
并持续占用显示锁。已改为每次打开均设置文件上下文，保留首开硬件初始化，
并对无效映射上下文返回错误；新模块已持久部署，经允许强制重启后生效。
同时修正显示缓冲数量为驱动要求的最少 3 个，并增加初始化进度输出。
旧界面经用户授权实屏运行 10 秒，提交 126 帧并正常退出，用户确认画面正常、有动画。
VO 双文件打开/映射及镜像替换回归通过；显示路径现在不依赖停掉相机。
随后修复 LVGL 退出后色条被黑色窗口遮罩覆盖的问题：色条测试显式启用
VO 层以清除遮罩，结束后关闭该层，失败清理也保留。
已验证 LVGL → 色条 → LVGL 切换，用户确认 30 秒完整色条正常；
相机保持约 29.992fps、gaps 0，无需重启或重载驱动。
相机 Web 服务继续自启；自行开发直接占用 VI/VPSS 的相机程序前，应先停止
`/etc/init.d/S99gc2093-web stop`，避免重复占用相机。

LVGL 渲染适配保存在 `demo/licheervnano/lvgl-demo/main.c`，共享的
VO/MIPI、显示锁、独立 VB 引用与退出清理位于 `demo/licheervnano/auo620-display.c/.h`。
配置与构建入口为 LVGL 目录的 `lv_conf.h`、`Makefile`；背光共用
`middleware/v2/component/panel/sg200x/auo620_backlight.h`。
计时适配为同目录的 `lv_port_tick.c/.h`：`LV_TICK_CUSTOM` 直接读取
`CLOCK_MONOTONIC`，在渲染和同步送帧期间也持续前进，不再在主循环手动加 tick。
此前 9000/10000/11000 和综合 8869 FPS 是旧适配把耗时测成 0 ms 后的假值，
不能作为性能结果。回归增加了真实延迟 flush 内部耗时检测；
模拟时钟的整套场景测试仅验证场景/资源/结果表，不用于性能评分。
官方 benchmark 和资源直接编译自固定版本的上游缓存，未修改其场景代码。
SDK 构建容器内执行
`bash demo/licheervnano/build-lvgl-demo.sh`，产物位于
`install/soc_sg2002_licheervnano_sd/development/lvgl-demo/`。
官方源码下载固定 SHA256，并随程序附带 MIT 许可证 `LVGL-LICENCE.txt`；
缓存与二进制不提交 Git。`package-auo620-test.sh` 现在默认同时包含屏幕测试、
GC2093 相机/Web demo 和官方 LVGL benchmark；后者位于 `/opt/lvgl-demo/`，
不加入自启。仅在明确需要精简包时用 `GC2093_CAMERA_TEST=0` 或 `LVGL_DEMO=0`。
板端 33 个持久脚本、相机/屏幕程序、模块及网络配置已与 SDK 精确核对一致。
新官方界面完成全部场景与结果表的主机渲染回归及实板测试。
包含计时和独立 VB 初始化修复的最新镜像为
`install/soc_sg2002_licheervnano_sd/images/2026-11-22-auo620-gc2093-lvgl-final.img`，
默认加载相机/屏幕驱动，屏幕和 LVGL 仍由用户手动执行；此次不刷卡，
新镜像刷写后的冷启动仍需用户验收。
旧 `2026-11-22-auo620-gc2093-lvgl-benchmark.img` 的性能计时错误；
`tickfix.img` 修复计时，但漏了 LVGL 自身的 VB 初始化，停相机后不能独立运行。
应使用新的 `lvgl-final.img`。
该镜像已完成 35 个文件回读匹配、30 个运行依赖核验、原始 FIT/FIP、
ext4 和分区审计；SHA256 及验证范围见
[镜像验收记录](auo620-gc2093-image-validation.md)，旁边提供 `.img.sha256`。

## 视频播放：静音循环与开机自启

板端已安装 `/opt/auo620-player/` 和可执行的 `S98auo620-video` 开机入口，
读取 `/etc/auo620-video.conf` 的 `VIDEO_FILE`，默认 `/root/bizhi.mp4`。
文件存在时自动静音循环播放；文件缺失时明确提示跳过，不影响相机自启。
手动停止只影响本次运行，下次开机仍自动播放：

```sh
/etc/init.d/S98auo620-video stop
/etc/init.d/S98auo620-video start
/etc/init.d/S98auo620-video status
```

视频、LVGL 和屏幕测试共用显示锁，运行后两者前须先停止视频服务。
当前支持原生 720×1280、1～60 FPS 恒定帧率 H.264 MP4；
仅解封装压缩流，不做软件解码、缩放或转码，解封装后上限 32 MiB、单包上限 4 MiB。
其他格式会显式报错。视频文件不包含在 SDK 或镜像中，刷卡后需自行复制。

`auo620-player.py` 负责 MP4 解封装、循环及子进程管理；
`auo620-video.c` 使用硬件 VDEC → VPSS → VO，不做 CPU 整帧复制。
VPSS 将 YUV 转为 RGB 平面后送屏，避免 MIPI 启用时关闭 VO 色彩转换导致粉紫色。
相机使用 group 0/device 0 的 ISP 输入，视频使用 group 1/device 1 的内存输入；
兼容的双路模式保持不变，仅在没有 VPSS group 时调整不兼容模式，
拒绝覆盖其他应用已存在的 group，停止时仅释放自身资源。
播放器立即关闭 `SYS_Init` 顺带打开但不用的 VI 句柄，使相机停止时能完成
最后一次 VI 关闭与清理，随后可在视频持续播放时重新启动相机。
实板播放保持约 24 FPS，用户确认修复后颜色正常；相机并行及两种启动顺序分别验证。
SDK 构建容器内执行 `bash demo/licheervnano/build-auo620-video.sh`，
产物位于 `install/soc_sg2002_licheervnano_sd/development/auo620-player/`。
打包默认加入播放器和自启入口，`AUO620_VIDEO=0` 可关闭；
镜像审计支持 `--require-video`。上述旧 `lvgl-final.img` 尚不含播放器，
本次没有重新生成镜像或重启，冷启动自启仍待重启验收。

## 尚未完成的计划

GC2093 满帧率录像已完成 10/60 秒验证；小时级稳定性、不同 SD 卡吞吐、
专用 ISP 画质调校仍未验证。手动 CLI 保存无音频 H.264 裸流；Web 在板端直接封装 MP4。
11 月 8 日固件的启动、蓝灯 1 Hz 闪烁和 RNDIS SSH 已由用户确认。
剩余待办属于验证：其他外设、实际分区扩容结果及板端经主机访问公网。
旧开发机的 USB 网络配置不会随 SDK 自动迁移，不自动恢复 NAT 或修改主机网络。
当前固件要求主机 RNDIS 地址为 `192.168.2.100/24`；需要主机转发出网时，
主机 NAT 规则也需对应 `192.168.2.0/24`，本次未修改 NAT；DNS 服务安装见上文。
完整全新断网重建也尚未验证，但不作为当前构建验收前提。

## AI 开发操作摘要

| 日期 | 操作与结果 |
| --- | --- |
| 2026-09-28 | 旧开发机配置固定 RNDIS 接口、IPv4 转发及 NAT 服务；修改 LED、板端 IP、启动分区标记和 rootfs 大小，构建并刷卡。验证主板互通、重启自动连接及板端访问公网。 |
| 2026-09-29 | 将固定 MAC、默认路由和 DNS 固化到 SDK。旧机最新已刷镜像为 `2026-09-29-09-56-d4003f.img`；旧记录中的 9 月 28 日镜像为历史版本。 |
| 2026-10-18 | 导出并验证迁移补丁、新增文件和主机网络备份；SDK 功能改动后来已纳入 `19037f208`，无需重复应用旧补丁。 |
| 2026-10-18 | 在 plain-home 复用工具链，建立 Ubuntu 22.04 Docker 环境；验证身份、字符集、三套 GCC 和最小交叉编译。禁网组件构建成功，首次完整构建因源码缓存仅 118/374 而失败。 |
| 2026-10-18 | 用户允许联网后，将缓存补齐至 374/374。QtBase 上游归档哈希变化，改从 Buildroot 镜像取得符合原始哈希的版本，未更改配方或绕过校验。 |
| 2026-10-18 | 为 Buildroot source 和正式构建补传外部工具链路径；GLib 在 `close_range` 返回 EPERM 时使用现有 fdwalk 回退，未放宽容器隔离。相关构建和两种 spawn 路径、描述符关闭测试通过。 |
| 2026-10-18 | 完整 `build_all` 和 SD 镜像打包完成；只读验证分区、ext4 一致性、RNDIS 标记及启动脚本内容和权限。未刷卡，未进行新固件实板验收。 |
| 2026-10-25 | 从 Mac Remote-SSH 切换到 plain-home 本地 VS Code，路径和构建环境不变；仅记录交接，未重建或复制聊天数据库。 |
| 2026-11-08 | 核对分支、HEAD、未提交改动、镜像 ID 和工具链提交；禁网短暂容器检查通过，实测 Ubuntu 22.04.5、UID/GID 1000:1000、UTF-8、musl GCC 10.2.0。未编译、刷卡或改动主机网络。 |
| 2026-11-08 | 按用户要求合并四份历史记录为本文；后续计划通过 Git 管理，开发过程写入提交说明，不再逐次追加日期日志。 |

## 当前环境与构建入口

- SDK：`/home/plain/project/LicheeRV-Nano-Build`，分支 `nano-rndis-persistent`。
- 文档整合前 HEAD：`9ca63df1f0349cc55024cf2754c48428ad3ffff2`。
- 宿主机 Ubuntu 20.04 x86_64；构建容器 Ubuntu 22.04.5。
- 镜像：`licheervnano-build-ubuntu:22.04`，ID：
  `sha256:47bc79c025ecfd7f08d49b6a2614f0193bcc9d8af97e25be2123a6bcc846be1f`。
- 独立 `host-tools` 仓库：https://github.com/sophgo/host-tools.git ，提交
  `103c66f126fa98fcaa8b54f37fa06f6b293fd074`；GCC 10.2.0。
- 板型 `sg2002_licheervnano_sd`，SDK `musl_riscv64`。
- 容器依赖定义见 [build-environment.Dockerfile](../demo/licheervnano/build-environment.Dockerfile)。

交互入口：

```sh
cd /home/plain/project/LicheeRV-Nano-Build
bash host/ubuntu/dev.sh
source build/cvisetup.sh
defconfig sg2002_licheervnano_sd
```

完整增量构建，在宿主机执行：

```sh
bash host/ubuntu/dev.sh -c '
  export MAKEFLAGS="NPROC=4 BR2_JLEVEL=4 BR2_WGET=wget\ -4\ --timeout=30\ --tries=2\ --no-verbose BR2_CCACHE_DIR=$PWD/buildroot/output/ccache"
  source build/cvisetup.sh && defconfig sg2002_licheervnano_sd && build_all
'
```

启动脚本按宿主 UID/GID 运行，仅挂载 SDK，使用临时 HOME，清空代理并禁止自动拉取镜像；
默认联网，`LICHEERVNANO_OFFLINE=1` 可禁网。不要删除 `buildroot/dl/`，
不要复制含旧绝对路径的输出目录；同一 Buildroot 输出目录只能有一个实际编译进程。
单独调用 Buildroot source/构建时也需传入 `BR2_TOOLCHAIN_EXTERNAL_PATH="$CROSS_COMPILE_PATH"`。

## 固件与复现证据

- 当前固件：[2026-11-08-06-23-a84002.img](../install/soc_sg2002_licheervnano_sd/images/2026-11-08-06-23-a84002.img)，
  大小 `1694499328` 字节；文件名使用容器 UTC 时间。
- SHA256：`30ab726fad684eaca5e0b65123d881b53c493299fdd3a85e82b26bae53bb6497`。
  镜像基于 `a840020b4` 和工作区修改构建，文件名中的提交号不代表干净工作区。
- 前一版 `2026-11-08-04-44-a84002.img` 仍保留，SHA256：
  `cf889f3f7524243c370309d0b5667249c6893d3b732376efa5c9a41714ec7e05`。
- 旧固件 `2026-10-18-08-36-9ca63d.img` 仍保留，SHA256：
  `9fc062719b4e49d08278429dcbc16633818066a223a4ac0402486240bd3b1f3e`。
- 启动分区 FAT32 16 MiB，rootfs ext4 1600 MiB；启动脚本为
  `S08usbdev`、`S30gadget_nic`、`S31rndis_internet`，权限 `0755`。
- 构建、下载、GLib 测试、镜像验证日志及来源/依赖清单见
  [development/](../install/soc_sg2002_licheervnano_sd/development/)，该目录被 Git 忽略。
- 11 月 8 日的构建日志、验证日志和校验清单归档在
  [development/2026-11-08/](../install/soc_sg2002_licheervnano_sd/development/2026-11-08/)，
  不作为当前编译输入；仍被构建依赖的共享材料才放入 `development/common/`。
- 当前镜像的构建和验证记录分别为 `development/2026-11-08/build-2026-11-08-resizefs-guard.log`
  和 `development/2026-11-08/image-verification-2026-11-08-resizefs-guard.log`，
  分区内容、rootfs 几何、IP/MAC 标记、启动脚本及权限、ext4 一致性检查通过。
  仅重建 rootfs 和 SD 镜像，复用已验证的内核及引导文件。
  用户已确认实板启动成功、蓝灯 1 Hz 闪烁、RNDIS SSH 可用；其余验收不据此推定通过。
- 在 SDK 根目录执行只读校验：`sha256sum -c install/soc_sg2002_licheervnano_sd/development/2026-11-08/firmware-2026-11-08-resizefs-guard.SHA256SUMS`。
  ext4 检查使用 Buildroot 的 e2fsck 1.47.0；容器自带 1.46.5 不支持 `orphan_file`。
- QtBase 原始正确 SHA256：
  `5622a9053154af9a353b8e8be217104c6af068b5b5aba8b07ef4fea2dc79fded`，
  来源 https://sources.buildroot.net/qt5base/ 。根目录副本约 55.1 MiB，保留但不提交；
  正式缓存位于 `buildroot/dl/qt5base/`。
- 构建基础系统来自 Ubuntu 官方 Base 22.04.5，而非 Docker Hub 官方容器镜像：
  https://cdimage.ubuntu.com/ubuntu-base/releases/22.04/release/ ，SHA256：
  `242cd8898b33ea806ef5f13b1076ed7c76f9f989d18384452f7166692438ff1a`。
- 旧机迁移材料：`/home/plain/ai_log/licheervnano-reproduce-2026-10-18/`；
  本机早期离线材料：`/home/plain/project/licheervnano-offline/`，其端到端离线恢复未验证。
  这些历史归档不能替代当前 Git 状态、下载缓存或固件证据。

## 后续 Git 管理约定

- 功能与待办直接维护本文，并随相关实现提交；AI 操作过程、问题原因、解决办法和验证结果
  写入 Git 提交说明，通过 `git log` 查看，不再另建或追加开发过程日志。
- 未完成或失败的验证在提交说明中明确标注，不将构建通过等同于实板验收。
- 只在用户授权时提交；保留其他工作区改动，不擅自重置、切换分支或提交大型归档。
- 系统依赖在 Docker 内处理，不擅自刷卡、恢复 NAT、修改 NetworkManager、主机代理或网络。
- 必要的功能、构建修复和开发环境脚本纳入 Git；固件、缓存、构建日志和大型下载归档不提交。

## 实板验收与写卡要求

- 先前卡出现 rootfs 块数 `3885439` 超过分区容量 `409600` 块的错误，
  板子进入 initramfs USB 磁盘救援模式，没有 RNDIS 网卡；蓝灯触发器变为 `mmc0`。
- 用户提供的 dd 命令写入整盘且字节数正确，但写卡前分区卸载状态不确定。
  自动扩容脚本有无条件扩文件系统的风险，现已加入保护；尚不能认定唯一根因。
- 重新写卡须将 SD 卡插入读卡器，确认目标整盘、卸载全部分区，写入后同步数据，
  在首次启动前按镜像长度逐字节比对。禁止对仍挂载的卡或当前救援 USB 磁盘直接写入。
- 本机系统盘为 `/dev/sda`，绝不能作为写卡目标；读卡器设备名每次重新核对。
- 用户后续确认系统启动、蓝灯 1 Hz 闪烁和 RNDIS SSH 均正常。
  AI 未执行刷卡或卡上文件系统修复；实板结果由用户提供。