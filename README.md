# y900-pacman

Lenovo Y900 13"（TB522FU / SM8750）**专用** Arch Linux ARM64 软件源。

> **正式设备软件源已启动 / Official device repository is live:** 首个正式快照 [`y900-device-2027.01.02`](https://github.com/KIDult2226/y900-pacman/releases/tag/y900-device-2027.01.02) 已发布为 `latest`，包含 18 个 Y900 设备包，发布 `y900-device.db`、`y900-device.files` 及全部包签名；`SHA256SUMS` 与 `snapshot-manifest.json` 同样附有 `.sig`。
>
> **从已安装系统迁移 / Migrating an installed system:** 阅读 [中英双语迁移指南 MIGRATION.md](MIGRATION.md)（includes complete English section）。迁移工具、双语指南和两个仓库公钥随通用仓库最新快照发布；先核对下方公钥指纹，再按指南建立信任并运行 `dux-repo-migrate.py plan`。不要关闭签名校验或加入 `TrustAll`。
>
> 后续快照由 `.github/workflows/publish-snapshot.yml` 依据固定 `snapshot-sources.json` 构建并签名：`gh workflow run publish-snapshot.yml -R KIDult2226/y900-pacman -f release_tag=<tag>`。

## 范围

仅分发依赖 Y900 硬件或板级补丁的包：

- 设备策略、电源管理、Plymouth、调度器、相机/ISP、音频/Dolby、NPU、视频硬解、充电、Gaze 与 Lenovo 专用插件。
- 当前包含板级补丁的 DroidLoom 完整组合（base、runtime、image、GUI、microG、superdrag 等）。
- 专用包依赖的通用桌面/应用包来自 [`KIDult2226/dux-kidult226-pacman`](https://github.com/KIDult2226/dux-kidult226-pacman)；普通非 Y900 设备不应启用本仓库。

## 包清单

见 [`catalog/packages.tsv`](catalog/packages.tsv)（当前含 29 个基线候选）。候选包含待审核/待构建项，不等于已发布。内核与 boot 分区刷写继续通过现有受控更新路径处理；不会因 pacman 普通升级自动写 `boot_a` 或 vbmeta。

## 目标 pacman 配置（尚未启用）

Y900 需要同时启用通用仓库的 `[dux-aarch64]`（由 `dux-kidult226-pacman` 提供）和本仓库的设备源 `[y900-device]`：

```ini
[y900-device]
SigLevel = PackageRequired DatabaseRequired TrustedOnly
Include = /etc/pacman.d/y900-device.mirrors
```

`/etc/pacman.d/y900-device.mirrors` 的目标内容（占位，待迁移包发布后启用）：

```ini
Server = https://github.com/KIDult2226/y900-pacman/releases/latest/download
```

本仓库的 GitHub Release 只发布 `y900-device.db`、`.files`、签名及 ARM64/any 包。设备库不得放入公共通用仓库；普通设备也不能把本仓库配置为备用源。

## 签名公钥

- 主密钥指纹：`FA4AD3B58D3840EC887B830A17631ED838728863`
- UID：`KIDult226 <kidult226@gmail.com>`（Ed25519，至 2036-12-29 UTC）
- 公钥文件：[`keys/y900-pacman.asc`](keys/y900-pacman.asc)
- 独立核对说明：[主仓库签名方案](https://github.com/KIDult2226/Y900-13-TB522FU-Linux-Mainline/blob/main/docs/pacman/SIGNING.md)

GitHub Actions 仅配置签名子密钥（Secret `Y900_PACMAN_SIGNING_KEY` / `Y900_PACMAN_SIGNING_PASSPHRASE`）；主私钥、恢复备份、撤销证书和口令保存在维护者 NAS 离线目录。`.github/workflows/sign-release.yml` 可对已有候选 Release 资产签名并上传 `.sig` 与 `signature-manifest.json`。

## 迁移与约束

- 迁移工具将先核对本机安装包，再切换源；不会重新刷机、清除数据或自动降级。
- 首次升级与内核刷写分别确认；`IgnorePkg` 和用户配置在明确验证前保留。
- 发布前必须校验数据库、签名、文件归属、许可证和隐私；镜像原样复制，不重跑 `repo-add`。
