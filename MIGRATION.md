# 从已安装系统迁移到 Dux / Y900 pacman 仓库 / Migrating an Installed System to the Dux / Y900 pacman Repositories

状态 / Status: **正式源已上线，迁移工具第一版已落地 / Official repositories are live; migration tool v1 is available**
适用 / Applies to: 已安装的 Arch Linux / 已刷机 Y900，仅切换软件源，不自动升级软件包 / Installed Arch Linux or flashed Y900; source switch only, no package upgrade

本文包含完整中文与 English 两部分。 / This document contains complete Chinese and English sections.

---

## 中文

### 0. 先选路径：新安装还是旧系统迁移

- **新安装（推荐）**：直接使用内置签名软件源的完整 rootfs（`y900-rootfs-20270102` 起）或重建后的基础 rootfs（`rootfs-base-20270102-pacman`）。镜像已预置 `[dux-aarch64]` 与 `[y900-device]`（`SigLevel = PackageRequired DatabaseRequired TrustedOnly`）、镜像文件和 `/etc/pacman.d/keys/` 公钥，不再启用旧 `[y900]`。完整 rootfs 在首次启动初始化本机 keyring 时导入并本地签名两把公钥；基础底包由 `y900-pacman-repos-firstboot.service` 完成同等初始化。首启完成并联网后直接执行 `sudo pacman -Sy` / `sudo pacman -Syu` 即可，无需再运行 `dux-repo-migrate.py`。安装步骤见 [FULL-ROOTFS.md](https://github.com/KIDult2226/Y900-13-TB522FU-Linux-Mainline/blob/main/docs/FULL-ROOTFS.md) 与 [REPRODUCE.md](https://github.com/KIDult2226/Y900-13-TB522FU-Linux-Mainline/blob/main/docs/REPRODUCE.md)。
- **已安装系统**：按下面第 1–9 节使用 `dux-repo-migrate.py` 完成一次迁移（`plan` → 信任公钥 → `apply` → `verify`），再单独执行 `pacman -Syu`。旧镜像 `y900-rootfs-20270101`、`rootfs-base-20270102`、`rootfs-base-20261230` 不含新签名源；可安装后按本指南迁移，或直接改用新 rootfs。新 rootfs 构建与校验通过后，这些旧的无 pacman 仓库 rootfs Release 会被移除。
- 无论哪条路径，都保持强制签名验证：不添加 `Optional TrustAll` / `Never`，不覆盖已发布 Release，不删除 `/var/lib/pacman/db.lck`，不使用 `--overwrite '*'`。

### 1. 先确认你会得到什么

迁移只改变 **pacman 从哪里查找未来的更新**，不会：

- 格式化数据、改账号或改桌面配置；
- 刷写 `boot_a` / `boot_b` 或修改内核分区；
- 自动升级已安装包、自动删除软件包或降级；
- 自动迁移 DroidLoom、Android 数据或私有 `[y900-local]` 源。

目标配置：

| 设备 | 目标源节 | 说明 |
|---|---|---|
| Y900 TB522FU（aarch64） | `[dux-aarch64]` + `[y900-device]` | 保留现有 `[y900-local]`；替换旧的 `[y900]` 节 |
| 其他 Arch Linux ARM aarch64 | `[dux-aarch64]` | 放在官方源之后 |
| Arch Linux x86_64 | `[dux-x86_64]` | 放在官方源之后 |

当前签名快照（截至 2027-01-02）：

- `KIDult2226/dux-kidult226-pacman` → `latest`（首个正式包快照为 `dux-snapshot-2027.01.02`；含迁移工具和双语文档的最新快照为 `dux-snapshot-2027.01.07`）。aarch64 与 x86_64 各有 8 个包：`dux-files-touch`、`dux-gallery`、`dux-plugin-virtualkeyboard`、`dux-plugin-zones`、`dux-qt-runtime-git`、`dux-shell-touch`、`niri-dux-touch`、`quickshell-git`。
- `KIDult2226/y900-pacman` → `latest`（`y900-device-2027.01.02`）。18 个设备包：`braun`、`denial-app-camera`、`dux-camera`、`dux-lenovo-extras`（any）、`gaze-y900`、`gaze-y900-camera-gui`、`power-profiles-daemon`、`scx-scheds-y900`、`tb522fu-camera-isp`、`tb522fu-desktop-policy`、`v4l2loopback-y900`、`wowtype-npu`、`y900-audio-firmware`、`y900-dolby-dap`、`y900-fd-3a`、`y900-ipe-3a`、`y900-plymouth-theme`、`y900-porting-services`。
- 具体版本以 Release 的 `snapshot-manifest.json` 和 pacman 索引为准；可在下载目录用 `pacman -Sl` 查询，不要凭旧文档写死版本。

> 安全提醒：本项目仓库只使用签名验证，使用 `SigLevel = PackageRequired DatabaseRequired TrustedOnly`，**禁止**为了迁移而加入 `Optional TrustAll`、`Never`、删除 `/var/lib/pacman/db.lck` 或使用 `--overwrite '*'`。

### 2. 准备工作

1. 接上电源，确认有可用备份和网络；关闭 CachyOS Package Installer、其他 pacman 前端、`pacman`/`yay` 等包管理进程。确认没有 `/var/lib/pacman/db.lck`。
2. 记录只读基线（在 Y900 上如需要同样命令）：

   ```sh
   uname -m
   cat /etc/tb522fu/board 2>/dev/null
   tr -d '\0' </proc/device-tree/compatible 2>/dev/null; echo
   pacman-conf --repo-list
   pacman-conf IgnorePkg
   pacman -Q dux-shell-touch dux-gallery niri-dux-touch y900-porting-services power-profiles-daemon 2>/dev/null || true
   ```
   （尚未安装上述包的机器会静默跳过，属于正常现象。）

3. 下载迁移资产。资产位于通用仓库最新 Release（需要 `dux-repo-migrate.py`、本文档、两个仓库的公钥和对应 `.sig`）：

   ```sh
   mkdir -p ~/dux-migration && cd ~/dux-migration
   base=https://github.com/KIDult2226/dux-kidult226-pacman/releases/latest/download
   for f in dux-repo-migrate.py MIGRATION.md dux-kidult226-pacman.asc y900-pacman.asc; do
     curl --proto '=https' -fsSLO "$base/$f"
     curl --proto '=https' -fsSLO "$base/$f.sig"
   done
   ```

4. 在独立 GNUPGHOME 中导入公钥并验证资产签名：

   ```sh
   export GNUPGHOME="$(mktemp -d)"
   chmod 700 "$GNUPGHOME"
   gpg --batch --import dux-kidult226-pacman.asc y900-pacman.asc
   gpg --show-keys --with-fingerprint dux-kidult226-pacman.asc y900-pacman.asc
   for f in dux-repo-migrate.py MIGRATION.md dux-kidult226-pacman.asc y900-pacman.asc; do
     gpg --batch --verify "$f.sig" "$f"
   done
   ```

   核对完整主密钥指纹（同时在主仓库 `docs/pacman/SIGNING.md` 公布）：

   | 仓库 | 主密钥指纹（手动核对） | 签名子密钥 |
   |---|---|---|
   | `dux-kidult226-pacman` | `9EF89E1A74CF61579F5C2D1A8A1D43BE97D62A27` | `D029A9F414DD1AEB120653E511A610F9D228AC2D` |
   | `y900-pacman` | `FA4AD3B58D3840EC887B830A17631ED838728863` | `90BECBA4E924D053C21C0F274C88154EE170427E` |

   指纹必须通过独立可信渠道（主仓库文档、源仓库 README 等）比对；**不要**只相信下载页上的公钥。校验失败就停止。

### 3. 建立新仓库的本地信任

`dux` 通用仓库总是需要；只有 Y900 TB522FU 需要 `y900-device`。在 root 权限下执行：

```sh
# 所有设备 / all systems
sudo pacman-key --add "$PWD/dux-kidult226-pacman.asc"
sudo pacman-key --lsign-key 9EF89E1A74CF61579F5C2D1A8A1D43BE97D62A27

# 仅 Y900 / Y900 only
sudo pacman-key --add "$PWD/y900-pacman.asc"
sudo pacman-key --lsign-key FA4AD3B58D3840EC887B830A17631ED838728863
```

工具不会自动导入或修改信任根；`plan` 会检查密钥是否已存在且受信。不要关闭签名验证。

### 4. 生成并检查迁移计划（只读）

不需要 root，先查看计划；它会检查：

- 架构与机型：Y900 / 通用 aarch64 / x86_64；
- `/etc/pacman.conf` 及包含文件中的旧 `[y900]`、`[y900-local]` 和目标源；
- 所需镜像文件和密钥信任状态；
- 将要修改的文件、配置快照与可用备份。

```sh
python3 dux-repo-migrate.py plan
```

查看输出中的目标仓库、`Plan digest`、`Planned changes` 和 `Key` 状态；如果提示密钥未受信，先完成第 3 步再重新执行 `plan`。计划有效期 1 小时；如果系统文件后来发生变化，`apply` 会拒绝陈旧计划并要求重新生成。计划 JSON 只含文件摘要和动作，不含原始 `pacman.conf` 内容。

### 5. 应用迁移（需要 root）

```sh
sudo python3 dux-repo-migrate.py apply --plan <上一步的 64 位计划摘要>
```

`apply` 会：

1. 再次核对计划有效性与当前配置/密钥状态，拒绝陈旧或被人为修改的计划；
2. 在 `/var/lib/dux-repo-migrate/backups/<备份编号>/` 创建权限受限的备份（原 `/etc/pacman.conf` 及将写入的镜像文件状态）；
3. 写入 `/etc/pacman.d/dux-aarch64.mirrors`、`/etc/pacman.d/dux-x86_64.mirrors` 或 `/etc/pacman.d/y900-device.mirrors`；
4. 修改 `/etc/pacman.conf`：
   - Y900：在原 `[y900]` 的位置替换为 `[dux-aarch64]` 与 `[y900-device]`（保证设备包优先于旧的同名官方包）；**保留 `[y900-local]` 原样不动**；
   - 其他架构：追加到文件末尾，放在官方源之后；
   - 写入内容带 `# BEGIN dux-repo-migrate` / `# END dux-repo-migrate` 标记，已有非工具管理的同名源节会拒绝修改；
5. 默认执行 `pacman -Sy --noconfirm` 刷新索引；若刷新失败会自动回滚配置。`--no-sync` 可跳过这一步，之后请自行运行 `sudo pacman -Sy`；
6. 打印 **Backup ID**，并明确提示已安装软件没有改变。

迁移工具不会执行 `pacman -Syu`，也不会修改已安装包。第一次升级是单独步骤。

### 6. 核对迁移结果

```sh
python3 dux-repo-migrate.py verify
pacman-conf --repo-list
pacman -Sl dux-aarch64      # aarch64 / Y900
pacman -Sl dux-x86_64       # 仅 x86_64 / x86_64 only
pacman -Sl y900-device      # 仅 Y900 / Y900 only
pacman -Si y900-device/tb522fu-desktop-policy   # 示例 / example
```

预期：

- Y900：源列表出现 `dux-aarch64` 与 `y900-device`，保留 `y900-local` 与官方源；不再有活动 `[y900]` 节；
- 其他 aarch64：只新增 `dux-aarch64`；
- x86_64：只新增 `dux-x86_64`；
- `verify` 显示配置正常、密钥受信、同步索引及 `.db.sig` 存在。

### 7. 第一次完整升级（另行确认）

换源完成后，**不要**直接执行 `pacman -Sy <pkg>` 安装单个新包。先查看待更新列表：

```sh
pacman -Qu
```

确认没有意外卸载、降级或替换（尤其是 `power-profiles-daemon`、桌面栈、DroidLoom、内核相关包），再按需执行完整升级：

```sh
sudo pacman -Syu
```

- 首次升级可能更新桌面栈、`dux-gallery` 等；升级前确保已有可恢复的系统备份；
- 内核和 boot 分区继续走原项目受控更新路径，本迁移不会修改它们；
- 包升级后恢复旧源配置不能降级已升级的二进制包，需要按对应快照的整组回退说明处理；
- 若出现 `.pacnew`，请人工合并，尤其是 `/etc/pacman.conf` 和桌面/登录/DroidLoom 配置。

### 8. 回退配置

```sh
sudo python3 dux-repo-migrate.py rollback --id <Backup ID>
```

- 只恢复 `apply` 前的 `/etc/pacman.conf` 和本工具写入的镜像文件；不会改动 `[y900-local]` 内容或包数据库；
- 若 `apply` 后文件被手工改过，默认拒绝覆盖；确认后可用 `--force`；
- 如果已经运行过 `pacman -Syu`，回退源配置不会降级包；请保留错误摘要并按发布说明恢复整组兼容包；
- 无法进入桌面时从 TTY/救援系统执行；不要删除 pacman 锁文件或强制覆盖系统文件。

### 9. 错误与限制

- **Key missing/untrusted**：完成第 3 步信任后重新 `plan`；不要改 `SigLevel = Never`；
- **Plan changed after plan**：配置或密钥在计划后变化；重新运行 `plan` 再 `apply`；
- **non-managed mirror file**：目标镜像文件不是本工具创建的；先备份并人工合并或移除，工具不会覆盖自定义文件；
- **pacman lock exists**：等待当前包管理操作结束；不要删除 `/var/lib/pacman/db.lck`；
- **目标源节已存在于管理块之外**：请人工检查 `/etc/pacman.conf` 和包含文件，工具不会猜测删除；
- 当前工具第一版只覆盖“切换软件源、备份和回退配置”，不包含自动化完整升级事务、包级回滚或 DroidLoom 数据迁移；这些继续按项目发布说明人工确认；
- 实机迁移前请先在目标设备上执行只读 `plan` 和 `verify`；已安装系统的升级验收、回退演练和异常日志仍需按发布流程记录。

---

## English

### 0. Choose your path: fresh install or existing system

- **Fresh installation (recommended)**: use the full rootfs with the signed repositories built in (`y900-rootfs-20270102` and later) or the rebuilt base rootfs (`rootfs-base-20270102-pacman`). The image ships `[dux-aarch64]` and `[y900-device]` (`SigLevel = PackageRequired DatabaseRequired TrustedOnly`), mirror files, and public keys under `/etc/pacman.d/keys/`; legacy `[y900]` is not enabled. The full rootfs imports and locally signs both public keys while initializing the per-machine keyring on first boot; the base rootfs performs the same initialization through `y900-pacman-repos-firstboot.service`. After first boot and network setup, run `sudo pacman -Sy` / `sudo pacman -Syu` directly; `dux-repo-migrate.py` is not needed. See [FULL-ROOTFS.md](https://github.com/KIDult2226/Y900-13-TB522FU-Linux-Mainline/blob/main/docs/FULL-ROOTFS.md) and [REPRODUCE.md](https://github.com/KIDult2226/Y900-13-TB522FU-Linux-Mainline/blob/main/docs/REPRODUCE.md).
- **Existing installed system**: follow sections 1–9 below with `dux-repo-migrate.py` (`plan` → trust keys → `apply` → `verify`), then run `pacman -Syu` separately. Old images `y900-rootfs-20270101`, `rootfs-base-20270102`, and `rootfs-base-20261230` do not include the new signed repositories; either migrate them with this guide after installation or switch to the new rootfs. These obsolete rootfs Releases without pacman repositories are removed after the replacement rootfs is built and verified.
- Both paths keep signature verification mandatory: never add `Optional TrustAll` / `Never`, never overwrite published Releases, never delete `/var/lib/pacman/db.lck`, and never use `--overwrite '*'`.

### 1. What this migration does

The migration changes only **where pacman looks for future updates**. It will not:

- format data, change accounts, or alter desktop settings;
- flash `boot_a` / `boot_b` or modify kernel partitions;
- upgrade installed packages automatically, remove packages, or downgrade;
- migrate DroidLoom, Android data, or the private `[y900-local]` repository.

Target configuration:

| Device | Repository sections | Notes |
|---|---|---|
| Y900 TB522FU (aarch64) | `[dux-aarch64]` + `[y900-device]` | Keeps `[y900-local]`; replaces the legacy `[y900]` section |
| Other Arch Linux ARM aarch64 | `[dux-aarch64]` | Placed after the official repositories |
| Arch Linux x86_64 | `[dux-x86_64]` | Placed after the official repositories |

Signed snapshots available as of 2027-01-02:

- `KIDult2226/dux-kidult226-pacman` → `latest` (first package snapshot: `dux-snapshot-2027.01.02`; the latest snapshot carrying the migration tool and bilingual guide is `dux-snapshot-2027.01.07`). Eight packages per native architecture for aarch64 and x86_64: `dux-files-touch`, `dux-gallery`, `dux-plugin-virtualkeyboard`, `dux-plugin-zones`, `dux-qt-runtime-git`, `dux-shell-touch`, `niri-dux-touch`, `quickshell-git`.
- `KIDult2226/y900-pacman` → `latest` (`y900-device-2027.01.02`). Eighteen device packages: `braun`, `denial-app-camera`, `dux-camera`, `dux-lenovo-extras` (any), `gaze-y900`, `gaze-y900-camera-gui`, `power-profiles-daemon`, `scx-scheds-y900`, `tb522fu-camera-isp`, `tb522fu-desktop-policy`, `v4l2loopback-y900`, `wowtype-npu`, `y900-audio-firmware`, `y900-dolby-dap`, `y900-fd-3a`, `y900-ipe-3a`, `y900-plymouth-theme`, `y900-porting-services`.
- Exact versions come from the Release `snapshot-manifest.json` and the pacman indexes; query them with `pacman -Sl` rather than hardcoding versions from old notes.

> Security: these repositories require signed metadata and packages with `SigLevel = PackageRequired DatabaseRequired TrustedOnly`. **Do not** use `Optional TrustAll` or `Never`, delete `/var/lib/pacman/db.lck`, or use `--overwrite '*'` to make migration pass.

### 2. Preparation

1. Connect power and confirm a usable backup and network. Close CachyOS Package Installer, other pacman front-ends, `pacman`/`yay`, and package processes. Verify `/var/lib/pacman/db.lck` is absent.
2. Record a read-only baseline:

   ```sh
   uname -m
   cat /etc/tb522fu/board 2>/dev/null
   tr -d '\0' </proc/device-tree/compatible 2>/dev/null; echo
   pacman-conf --repo-list
   pacman-conf IgnorePkg
   pacman -Q dux-shell-touch dux-gallery niri-dux-touch y900-porting-services power-profiles-daemon 2>/dev/null || true
   ```
   (Missing packages are expected on fresh systems that have not installed Dux/Y900 packages yet.)

3. Download migration assets from the general repository's latest Release (`dux-repo-migrate.py`, this guide, both public keys, and all `.sig` files):

   ```sh
   mkdir -p ~/dux-migration && cd ~/dux-migration
   base=https://github.com/KIDult2226/dux-kidult226-pacman/releases/latest/download
   for f in dux-repo-migrate.py MIGRATION.md dux-kidult226-pacman.asc y900-pacman.asc; do
     curl --proto '=https' -fsSLO "$base/$f"
     curl --proto '=https' -fsSLO "$base/$f.sig"
   done
   ```

4. Import the public keys into a temporary GNUPGHOME and verify every asset signature:

   ```sh
   export GNUPGHOME="$(mktemp -d)"
   chmod 700 "$GNUPGHOME"
   gpg --batch --import dux-kidult226-pacman.asc y900-pacman.asc
   gpg --show-keys --with-fingerprint dux-kidult226-pacman.asc y900-pacman.asc
   for f in dux-repo-migrate.py MIGRATION.md dux-kidult226-pacman.asc y900-pacman.asc; do
     gpg --batch --verify "$f.sig" "$f"
   done
   ```

   Compare the full primary fingerprints with the independent copy in the main repository (`docs/pacman/SIGNING.md`):

   | Repository | Primary fingerprint (verify manually) | Signing subkey |
   |---|---|---|
   | `dux-kidult226-pacman` | `9EF89E1A74CF61579F5C2D1A8A1D43BE97D62A27` | `D029A9F414DD1AEB120653E511A610F9D228AC2D` |
   | `y900-pacman` | `FA4AD3B58D3840EC887B830A17631ED838728863` | `90BECBA4E924D053C21C0F274C88154EE170427E` |

   Verify through an independent trusted channel (main repository docs, source repository READMEs), not only the download page. Stop if any verification fails.

### 3. Establish local trust for the new repositories

The Dux repository is always required; `y900-device` is required only on Y900 TB522FU. Run as root:

```sh
# All systems
sudo pacman-key --add "$PWD/dux-kidult226-pacman.asc"
sudo pacman-key --lsign-key 9EF89E1A74CF61579F5C2D1A8A1D43BE97D62A27

# Y900 only
sudo pacman-key --add "$PWD/y900-pacman.asc"
sudo pacman-key --lsign-key FA4AD3B58D3840EC887B830A17631ED838728863
```

The tool never imports keys or changes trust roots automatically. `plan` checks that the required keys are present and trusted.

### 4. Generate and review a migration plan (read-only)

No root is required. The plan checks:

- architecture and device class: Y900 / generic aarch64 / x86_64;
- `/etc/pacman.conf` and includes for legacy `[y900]`, `[y900-local]`, and target sections;
- mirror files and key trust status;
- files to be written, configuration snapshot, and backup availability.

```sh
python3 dux-repo-migrate.py plan
```

Review the target repositories, `Plan digest`, `Planned changes`, and `Key` status. If a required key is missing/untrusted, complete step 3 and rerun `plan`. A plan expires after one hour; if system files change afterward, `apply` refuses the stale plan. Plan JSON contains file digests and actions, never the raw `pacman.conf`.

### 5. Apply the migration (root required)

```sh
sudo python3 dux-repo-migrate.py apply --plan <64-character plan digest from plan>
```

`apply` does the following:

1. Rechecks plan validity and current config/key state, rejecting stale or modified plans.
2. Creates a restricted backup under `/var/lib/dux-repo-migrate/backups/<backup-id>/` containing the original `/etc/pacman.conf` and the state of any mirror files it writes.
3. Writes `/etc/pacman.d/dux-aarch64.mirrors`, `/etc/pacman.d/dux-x86_64.mirrors`, or `/etc/pacman.d/y900-device.mirrors`.
4. Updates `/etc/pacman.conf`:
   - On Y900, replaces the legacy `[y900]` block in place with `[dux-aarch64]` and `[y900-device]` (keeping device packages ahead of old same-name official packages); keeps `[y900-local]` untouched.
   - On other systems, appends a managed block after the official repositories.
   - The inserted block is marked `# BEGIN dux-repo-migrate` ... `# END dux-repo-migrate`; pre-existing target sections outside this management block cause the tool to refuse.
5. Runs `pacman -Sy --noconfirm` to refresh indexes by default; if refresh fails, configuration files are rolled back automatically. `--no-sync` skips this step for a later manual `sudo pacman -Sy`.
6. Prints the **Backup ID** and states that installed packages were not changed.

The tool does not run `pacman -Syu` and does not upgrade packages. The first full upgrade is a separate, deliberate step.

### 6. Verify the result

```sh
python3 dux-repo-migrate.py verify
pacman-conf --repo-list
pacman -Sl dux-aarch64      # aarch64 / Y900
pacman -Sl dux-x86_64       # x86_64 only
pacman -Sl y900-device      # Y900 only
pacman -Si y900-device/tb522fu-desktop-policy   # example
```

Expected:

- Y900: `dux-aarch64` and `y900-device` appear; `y900-local` and official repositories remain; no active `[y900]` section remains.
- Other aarch64: only `dux-aarch64` is added.
- x86_64: only `dux-x86_64` is added.
- `verify` reports healthy config, trusted keys, and the presence of sync indexes and `.db.sig` files.

### 7. First full upgrade (separate confirmation)

After switching sources, do **not** use `pacman -Sy <pkg>` to install a single package. Review available updates first:

```sh
pacman -Qu
```

Check for unexpected removals, downgrades, or replacements (especially `power-profiles-daemon`, the desktop stack, DroidLoom, and kernel-related packages), then run a full upgrade only when ready:

```sh
sudo pacman -Syu
```

- The first upgrade may update the desktop stack, `dux-gallery`, and similar packages; keep a verifiable system backup before upgrading.
- Kernel and boot-partition updates remain on the project's controlled update path; this migration does not touch them.
- Restoring old repository configuration does not downgrade packages already upgraded; follow the snapshot's full recovery instructions for package rollback.
- Merge `.pacnew` files manually, especially `/etc/pacman.conf` and desktop/login/DroidLoom configs.

### 8. Rollback configuration

```sh
sudo python3 dux-repo-migrate.py rollback --id <Backup ID>
```

- Restores only `/etc/pacman.conf` and mirror files written by the tool from before `apply`; it never changes `[y900-local]` content or package databases.
- If files were edited manually after `apply`, rollback refuses by default; use `--force` only after reviewing the difference.
- If `pacman -Syu` was already run, configuration rollback will not downgrade packages; retain the error summary and use the release recovery notes for the full compatible package set.
- If the desktop cannot start, use a TTY or rescue system; never delete package manager lock files or force-overwrite system files.

### 9. Errors and limitations

- **Key missing/untrusted**: complete trust setup in step 3 and rerun `plan`; do not use `SigLevel = Never`.
- **Changed after plan**: configuration or key state changed after planning; rerun `plan` and then `apply`.
- **non-managed mirror file**: the target mirror file was not created by this tool; back it up and merge manually. The tool never overwrites custom files.
- **pacman lock exists**: wait for the active package operation; never delete `/var/lib/pacman/db.lck`.
- **Target section outside the managed block**: inspect `/etc/pacman.conf` and includes manually; the tool will not guess or delete sections.
- Migration tool v1 covers source switching, backup, verification, and config rollback only. Automated full-upgrade transactions, package-level rollback, and DroidLoom data migration remain manual/separate; follow the release notes for those.
- Before a real device switch, run read-only `plan` and `verify` on the target system; record upgrade acceptance, rollback drills, and troubleshooting logs according to the release process.
