# LicheeRV Nano 开发概览

## 已实现的核心功能

- LED 默认按 1 Hz 定时闪烁，启用内核 timer LED 触发器。
- USB RNDIS 板端地址固定为 `192.168.2.9`，支持读取 SD 启动分区的
  `rndis.ipv4_address` 标记文件。
- RNDIS host/device MAC 固定为 `02:fc:a0:a5:c5:40` / `02:fc:a0:a5:c5:41`，
  避免每次上电改变主机 USB 网卡接口名。
- 板端默认网关 `192.168.2.100`、DNS `223.5.5.5` / `1.1.1.1` 固化到启动脚本，
  不再依赖板端手工设置。
- 扩大 rootfs 分区，支持无 root 权限打包 SD 镜像。
- rootfs 自动扩容加入失败保护：分区扩容失败则停止，不再无条件后台扩文件系统；
  成功路径同步执行并同步数据。模拟调用和镜像内容检查通过；用户确认新固件启动正常，
  蓝灯 1 Hz 闪烁、RNDIS SSH 可用，实际扩容结果尚未单独检查。
- Ubuntu 22.04 Docker 构建环境已可用，支持增量构建、持久化 ccache 和源码来源清单；
  工具链路径及容器内 GLib 子进程兼容问题已修复。

## 尚未完成的计划

现有记录未发现用户明确提出但尚未开发的新增功能，不推测或新增功能需求。
11 月 8 日固件的启动、蓝灯 1 Hz 闪烁和 RNDIS SSH 已由用户确认。
剩余待办属于验证：其他外设、实际分区扩容结果及板端经主机访问公网。
旧开发机的 USB 网络配置不会随 SDK 自动迁移，不自动恢复 NAT 或修改主机网络。
当前固件要求主机 RNDIS 地址为 `192.168.2.100/24`；需要主机转发出网时，
主机 NAT 规则也需对应 `192.168.2.0/24`，本次未修改主机配置。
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
- 容器依赖定义见 [build-environment.Dockerfile](build-environment.Dockerfile)。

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
- 当前镜像的构建和验证记录分别为 `development/build-2026-11-08-resizefs-guard.log`
  和 `development/image-verification-2026-11-08-resizefs-guard.log`，
  分区内容、rootfs 几何、IP/MAC 标记、启动脚本及权限、ext4 一致性检查通过。
  仅重建 rootfs 和 SD 镜像，复用已验证的内核及引导文件。
  用户已确认实板启动成功、蓝灯 1 Hz 闪烁、RNDIS SSH 可用；其余验收不据此推定通过。
- 只读校验：`sha256sum -c install/soc_sg2002_licheervnano_sd/development/firmware-2026-11-08-resizefs-guard.SHA256SUMS`。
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