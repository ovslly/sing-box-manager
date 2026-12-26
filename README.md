# sing-box-manager 0.3.0 · Ubuntu 个人测试版

使用官方 sing-box 1.14.11，优先支持官方 Android 客户端（SFA）。一次只启用一个协议和一个账户。VLESS + REALITY、Hysteria2、TUIC、AnyTLS 分开安装。选择新协议会更换凭据。已有节点升级请使用下面的刷新命令，保留当前节点和端口。

## v0.3.0 升级说明

已安装用户先退出旧菜单，运行下方命令。保留原节点、端口、凭据、核心和正在使用的手机配置。阶段校验会启动仅监听本机回环地址的临时测试实例。

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/ovslly/sing-box-manager/main/sb.sh) --update-menu
```

选择 **22** 更换安卓模板，然后用 **23** 直接下载 JSON 或 **20** 扫码，在手机导入并选中新配置。建议保留旧配置直到新配置验证通过。只更新管理程序不会自动重写手机配置。

| 选项 | 命令 | 适用情况 |
| --- | --- | --- |
| 1 标准 | `sudo sb refresh-android standard` | 1.14 起。完整国内分流，使用显式 HTTP 客户端。新节点默认 |
| 2 兼容 | `sudo sb refresh-android compat` | 1.13.x。旧版分流只用 download_detour，避免导入未知字段 |
| 3 测试 | `sudo sb refresh-android preview` | 1.15 测试版。与标准版共用已验证字段，独立记录选择 |
| 4 轻量 | `sudo sb refresh-android lite` | 1.13 起。不依赖远程规则，适合首次启动下载超时 |

轻量版保留局域网直连、通信应用走节点、.cn 及部分常用国内域名直连。未命中的公网地址和仅有 IP 的国内连接可能走节点。没有完整中国 IP 库，不做广告拦截。全局模式下选择模板只保存偏好，菜单 9 切回分流后才使用。旧模板 1.13 的下载方式已被上游弃用，不用于新客户端。模板选择只影响安卓，其他平台仍以现代内核为目标。

状态格式与程序版本分别管理。旧节点读取时在内存补齐格式，刷新或生成节点后写入 schema_version、template_version 和 profile。未知格式停止写入。仅更改预先识别的路由和 DNS，手工设置请单独备份。

## 一键安装

在 Ubuntu 的 Bash 终端执行。普通用户会自动调用 `sudo`，请勿在命令最前面另加 `sudo`。

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/ovslly/sing-box-manager/main/sb.sh)
```

首次运行完成安装后进入菜单。已经安装时会询问是否更新管理程序，保留当前节点和端口。退出后，root 输入 `sb`，普通用户输入 `sudo sb`。需要同时刷新安卓导出时使用下方的 `--update-android` 命令。

入口固定本版源码提交，解压到临时目录校验 8 个程序文件的 SHA256 后调用安装器。固定版本请将安装链接中的 main 替换成 v0.3.0 或该版本发布提交的完整 SHA。入口脚本本身仍需信任 GitHub 仓库，校验不等于发布者签名。压缩包下载失败且已安装 Git 时自动改用浅克隆。脚本退出后清理临时目录。保留配置卸载后，可在同一命令末尾加 `--resume` 恢复安装。

## 本版变化

- 新节点随机分配 20000–60000 的空闲端口。菜单从 1 到 28 顺序排列，0 退出。原有编号不变。
- 已有节点需要启用新版安卓模板时，执行下方「已安装 SBM，更新安卓配置」命令，再用 `sudo sb file` 下载 JSON，或用 `sudo sb qr` 从 SSH 直接扫码。
- 若另一套脚本已占用 `sb`，全程用 `sudo sbm`。本脚本不接管其他工具的服务或配置，不需要同时安装两套程序。

## FinalShell 直接下载

选择 **23**，或执行 `sudo sb sz`。首次缺少 `lrzsz` 时按回车安装，输入 n 可改为手动下载。脚本通过当前 SSH 会话发送 `sbm-sfa-随机值.json`，请在 FinalShell 的下载记录中查看实际保存位置，通常在本机桌面的 `fsdownload` 文件夹。无需填写 SSH 端口或启动 HTTP 服务。官方安卓客户端选择从本地文件导入。

终端须支持 ZMODEM。如 45 秒内未完成，脚本会改为显示手动下载路径。若终端提示发送结束但本机找不到文件，运行 `sudo sb scp`。JSON 含节点凭据，避免保存到同步目录，导入后删除不需要的副本。

## SSH 直接扫码

已有节点时，执行 `sudo sb qr` 或选择 **20**。窗口足够时在 FinalShell 里显示一张静止的完整配置码，小窗口自动切换为多帧码，用官方安卓 sing-box 内置扫码器导入。无需浏览器、下载、域名或开放新端口。若 `sb` 已被其他脚本占用，使用 `sudo sbm qr`。

旧版本退出菜单后执行下面的命令，只更新管理程序，保留现有节点、原配置和服务状态。更新后在菜单选 20。

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/ovslly/sing-box-manager/main/sb.sh) --update-menu
```

扫码完成后按回车退出。想固定使用单张码时，运行 `sudo sb qr-more` 选 1，最大化窗口并缩小字号，脚本会自动检测所需大小。自动扫码界面输入 `a` 再按回车也能打开更多选项。二维码含凭据，请避免录屏、截屏和会话记录。

## 安卓偶发离线，保留原配置做对照

再次出现离线提示时，先记录时间并导出故障日志。保持同一 Wi-Fi、同一节点和同一应用，按以下顺序测试。

1. 用原配置重连一次。若已恢复，无法据此判定 IPv6 有问题。
2. 若仍失败，运行 `sudo sb qr4`，用官方安卓客户端扫码，另存并选中 `SBM-IPv4-协议名`，重试同一页面。终端扫码不方便时可用 `sudo sb qr4-file` 导出私密 SVG，扫码后删除副本。
3. 切回原配置复测。只有原配置反复失败、IPv4 配置反复成功，才优先排查 IPv6 路径。两份都失败时，在同一网络用其他客户端对照，并保留各次日志。

IPv4 码从当前 `android.json` 副本生成，设置 [DNS 策略](https://sing-box.sagernet.org/zh-Hans/docs/configuration/dns/) 为 `ipv4_only`，仅保留 [TUN](https://sing-box.sagernet.org/zh-Hans/docs/configuration/inbound/tun/) 的 IPv4 地址。保留原有分流模式、规则集、DNS 服务器、UDP、节点和凭据。扫码前会用已安装的核心校验。原文件和服务端保持不变。此模式可能影响仅支持 IPv6 的目标，不改变 VPS 出口配置，也不保证能解决应用离线。

## 已安装 SBM，更新安卓配置

退出旧菜单，在 Ubuntu 终端执行以下命令。使用公开仓库，无需手动克隆或填写令牌。

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/ovslly/sing-box-manager/main/sb.sh) --update-android
```

支持 0.1.4–0.1.8 原版和带安装清单的 0.2.x / 0.3.x。先核对安装文件，备份再升级。原节点、端口、系统服务和核心保持不变。刷新只迁移已识别的安卓分流模板，保留全局或分流选择以及原节点参数。检测到手工更改的路由或 DNS 时停止刷新。实际变更前把原 `android.json` 和 `scan.html` 保存为 `/etc/sbm/current/` 下的同名 `.previous` 文件。旧文件保留至下一次刷新发生变更。

**已导入手机的本地配置不会自动改变。** 请运行 `sudo sb qr` 重新扫码，或运行 `sudo sb qr-file` 获取新的静态码，导入后选中新配置。远程配置用户还需同步托管文件。保留旧配置直到验证通过。菜单 15 会回退整个节点，切回历史节点后若是旧导出，可用菜单 22 再刷新。

## 手动下载备用方式

`sudo sb scp` 从当前导出生成仅 SSH 用户可读写的临时 JSON。保持终端打开，在 FinalShell 的文件面板下载屏幕显示的 /tmp 路径，或复制生成的 scp 命令到本机 PowerShell。请核对 SSH 用户、主机和 SSH 端口，尤其在 NAT、跳板机或 sudo 登录环境下。导入手机时选本地文件。下载完成后按回车清理临时副本，等待上限 10 分钟。会话异常中断后请检查副本并及时删除。桌面若有云同步，请改到私有目录。

## 常用命令

root 输入 `sb`，普通用户输入 `sudo sb`。旧命令 `sbm` 保留。若已有其他同名命令，安装脚本会提示并保留它，此时将下表里的 `sb` 换成 `sbm`。

| 命令 | 菜单 | 用途 |
| --- | --- | --- |
| `sb help` | — | 查看命令 |
| `sudo sb qr` | 20 | 自动选择单张或多帧，导入当前安卓完整配置 |
| `sudo sb qr-more` | 20 → A | 更多二维码选项，选 1 强制单张 |
| `sudo sb qr-anim` | 20 → A → 9 | 小窗口备用多帧码 |
| `sudo sb qr-file` | 20 → A → 4 | 导出一张本地 SVG，供电脑浏览器打开 |
| `sudo sb qr4` | 20 → A → 7 | 安卓 IPv4 测试码，保留当前分流 |
| `sudo sb qr4-file` | 20 → A → 8 | 导出 IPv4 测试静态码 |
| `sudo sb qr-test` | 20 → A → 5 | 临时全局测试码，不下载远程规则 |
| `sudo sb qr-test-file` | 20 → A → 6 | 临时全局测试静态码 |
| `sudo sb refresh-android` | 22 | 更新当前安卓导出，复用原节点 |
| `sudo sb link` | 5 | 显示通用分享链接和文件位置，含敏感凭据 |
| `sudo sb check` | 19 | 校验服务端和本地客户端配置 |
| `sudo sb file` 或 `sudo sb sz` | 23 | FinalShell 直传安卓 JSON |
| `sudo sb scp` | 直传失败时 | 显示 Windows 桌面下载命令和 SFTP 路径 |
| `sudo sb backup` | 24 | 备份程序和节点 |
| `sudo sb update` | 25 | 从 GitHub 更新管理脚本 |
| `sudo sb core` | 26 | 按版本和 SHA256 更新核心 |
| `sudo sb revert` | 27 | 回退上一次程序或核心升级 |
| `sudo sb uninstall` | 28 | 备份并卸载，保留节点配置 |

如果启动卡在下载规则，使用 TEST 码另存一份配置。它使用同一个节点，不改正式导出和服务器。**测试期间国内公网流量也走节点**，测完切回正式配置。扫码无需托管，但测试上网仍需节点可用。详见[客户端审查与排障](docs/CLIENT-AUDIT.md)。

## 新机安装条件

建议使用空白 Ubuntu 24.04 LTS，amd64 或 arm64，要求 systemd 和 Python 3.8+。双栈监听不可用时回退到 IPv4。避免在已有八合一或其他代理服务的机器上直接覆盖安装。

首次安装后选 1 进入无域名 REALITY。源码目录内运行 `sudo bash install.sh --no-menu` 只安装程序。安装器校验官方核心的 SHA256，建立低权限 sbm.service，默认不调整防火墙和内核参数。仅需更新管理程序时用 `sudo bash install.sh --update-menu`，程序备份在 `/var/backups/sbm/` 下，原安卓导出需另用菜单 22 刷新。

## 终端菜单

在 FinalShell 交互终端运行 `sudo sb`。按数字选协议，核对后输入 y。只更新菜单不会生成新节点，重新安装节点会更换凭据。
快速安装默认国内直连、海外走 VPS。新节点随机选取 20000–60000 的端口，按协议实际绑定 TCP 或 UDP 检查占用。自定义安装也提供随机默认值，菜单 6 可改为指定端口。只在安全组和系统防火墙放行最终显示的单个端口及对应协议，勿开放整个范围。会请求 api.ipify.org，失败改用 ipv4.icanhazip.com 获取出口 IPv4。这些服务可以看到出口 IP。NAT、端口转发或多网卡场景须核对云控制台入站地址，地址不符请取消并选 21。无法检测时可手填。菜单 21 可手动填写地址、端口及证书参数，管道输入保留旧版交互顺序。


## 官方安卓客户端扫码

以下数字为 `sudo sb qr-more` 中的选项。使用等宽字体，关闭透明效果和背景图。扫描时让整个二维码和白边入镜。扫码器若已在收集另一组多帧码，请退出扫描界面再打开。

- 1（默认）将当前 `android.json` 压缩为单帧 QRS，直接显示在终端，保留原分流。按窗口大小选择标准纠错或更紧凑的编码。需要的行列数由配置实际大小决定。5 和 7 也使用相同的显示方式。
- 9 或 `sudo sb qr-anim` 直接轮播多帧。单码放不下、终端字体过小或手机难以识别密集码时可使用。
- 2 只用于已自行托管的远程配置。旧版 20 → 1 提示“未设置远程配置”时，请先更新菜单，再使用新版选项 1。
- 3 是供其他兼容客户端使用的通用节点码。官方安卓的普通单码入口要求 sing-box://import-remote-profile，不能直接扫 vless://。
- 4 或 `sudo sb qr-file` 会在 VPS 的 /tmp 下创建仅文件所有者可读写的随机命名 SVG。建议从日常 SFTP 登录账户执行 sudo 命令，文件会归该用户所有。若直接登录 root 执行，文件归 root。按输出路径用 SFTP 下载到电脑，用浏览器打开，关闭终端扫码界面，重新进入手机扫码器，确保整个静态码和白边都入镜。配置较大时请用 JSON 导入。SVG 包含完整凭据，使用后删除电脑和服务器上的副本。
- 0 返回。若二维码变形可下载 scan.html 到电脑打开并选 Android QRS。若客户端只支持远程链接或持续提示 URL 无效，请把 /etc/sbm/current/export/android.json 安全传到手机，按本地文件导入。不要将配置放在公开仓库。

## 直接复制节点链接

在交互终端启用节点后，支持通用链接的协议会直接显示一整行分享链接。已安装的节点无需重新创建。更新菜单后，选 5，或使用下方命令。

```bash
sudo sb link
```

旧版本也可以运行 `sudo cat /etc/sbm/current/export/node.txt; echo`。链接含有登录凭据，注意终端回滚记录和会话录制。自动化安装不会自动打印链接。安卓使用国内直连规则时，请导入完整配置。

## 节点和扫码

1. 菜单 1 一键无域名 REALITY（VLESS + Vision，TCP）。不需要自有域名、DNS 解析或申请证书。脚本在本机对 www.microsoft.com、www.apple.com 和 www.cloudflare.com 测试 TLS 1.3、证书、h2 和主页响应，按三次握手中位耗时优选。握手目标与 VPS 连接地址不同。若全部不合格，会停止并保留旧节点。菜单 21 可手动指定候选，菜单 8 可更换已有目标。
2. 菜单 2 选择 HY2，3 为 TUIC，均用 UDP。菜单 4 为 AnyTLS，使用 TCP。快速安装自动生成自签证书。菜单 21 支持已有受信证书链和无口令私钥，要求精确域名 SAN。留空则生成 365 天自签证书，官方 JSON 内嵌信任证书。系统不会自动续签，菜单 10 在到期前更换，更换自签证书需重新导入。请自行在云安全组和 UFW 仅放行所选端口对应的协议，保留 SSH 访问。不要重用已被占用的端口。
3. 服务启用后用 `sudo sb qr` 扫码。客户端不支持 QRS 时可安全传输 `android.json` 到手机本地导入。电脑和 Apple 端分别使用 `desktop.json`、`apple.json`。首次使用国内分流时仍需联网拉取规则。
4. node.txt 和通用节点码供兼容该 URI 的程序使用。原生链接不携带分流。自签 HY2 使用 pinSHA256，目标客户端必须正确执行指纹校验。TUIC 和 AnyTLS 自签证书缺少统一可验证的分享字段，因此仅输出完整配置；需通用链接请选择受信证书。未开启 insecure。
5. 普通 sing-box:// 远程码只在绑定实际可用的 HTTPS 地址后生成。先把该版本的 android.json 放在你自己控制、带独立高熵访问凭证的 HTTPS 地址，禁用目录列表和地址日志。用菜单 11 绑定、12 校验、20 → A → 2 显示终端码。未实现托管服务或自动上传。每次变更后同步文件并再次校验，撤销链接要在托管端完成。不要把配置放入 GitHub。
6. 如果普通用户无法访问 root 导出目录，请通过受控的管理员通道取回需要的单个文件，不要开放整个目录。scan.html、所有二维码、备份和订阅地址都按密码保管。

## 分流和实际诊断

菜单 9 切换分流与全局，局域网保留直连。安卓分流依次处理私网、通信应用、Telegram、国内域名，随后对仍需解析的域名执行 resolve，再按国内 IP 直连，其余走代理。保留 UDP 和 XUDP。中国大陆域名和 IP、Telegram 域名使用 SagerNet 规则，Telegram IP 沿用 MetaCubeX。规则集经节点下载，使用本地缓存。若首次拉取失败可用 20 → A → 5 隔离规则问题。

安卓导出检测 VPS 的 IPv6 HTTPS 出口，先访问 api64.ipify.org，失败再试 ipv6.icanhazip.com。服务方可看到出口地址。检测到 IPv6 出口使用 `prefer_ipv4`，否则使用 `ipv4_only`。该策略同时用于 DNS 和路由解析。双栈 TUN 保留，测试码 20 → A → 7 才会移除 TUN 的 IPv6 地址。国内 DoH 用 223.5.5.5，远端 DoH 使用代理访问 1.1.1.1。可用 `sudo SB_V6=0 sbm refresh-android` 或 `sudo SB_V6=1 sbm refresh-android` 对本次导出指定策略。此设置不改变系统网络或 VPS 监听。

- VPS 菜单 13 测本机直出至 stun.l.google.com UDP 19302。测试仅发送 3 个绑定请求，不记录公网地址。
- 若要验证经过节点的传输，请在另一台电脑关闭已有 VPN，准备 Python、curl 和官方核心，运行 python diagnose.py --profile android.json --core /absolute/path/to/sing-box 。此测试临时创建仅回环监听的 HTTP 与 UDP 入口，访问 gstatic 和 Google STUN。它验证节点本身，绕过手机分流。公网测试会向上述服务发包，单个服务超时不能证明全部 UDP 被封。
- HTTPS 正常且 STUN 失败时优先比较 VPS 直出结果。两者均正常时查看手机 sing-box 日志是否命中 proxy。保持同一服务器、网络、联系人，测试接听、拨出、双向声音、30 分钟连续通话，再切换 Wi-Fi 和蜂窝重测。验证国内出口和海外出口，记录匿名结果，不回传个人配置。
- 菜单 16 可选系统级 BBR 与 FQ，影响整机。默认队列设置不会强制改写在线网卡，需检查实际 tc 输出。QUIC 采用协议自身默认拥塞控制。

## 管理、备份和回退

- 自动更新前验证已有配置和新生成模板，四种协议用临时节点本机回环测试 TCP 和 UDP。升级后检查运行服务的进程、端口与传输协议，不代表外网、运营商路径或手机应用实测通过。
- 升级事务记录保存在 /var/backups/sbm/.pending。异常时优先恢复已校验的旧程序。被强制中断后，再次执行管理命令或新版安装器时尝试恢复，完成后重新运行原命令。未安装开机恢复守护程序。若管理入口本身损坏，请使用已验证的安装器恢复，保留备份。
- 只轮换本版新建的 auto- 自动归档，保留最近 5 份及上次程序回退点。手动备份、卸载备份、旧版归档和历史节点不自动删除，注意磁盘空间。
- 交互式 SVG 和手动下载 JSON 最长等待 10 分钟。常规退出时清理，异常中断后下次进入管理程序检查文件身份再清理。命令行非交互导出的 SVG 请自行删除。
- 地址探测成功后在同一菜单进程缓存约 90 秒。公网地址优先 IPv4，失败时尝试 IPv6。只在创建节点或刷新时使用，不会修改系统网络设置。


配置及凭据放在 /etc/sbm/versions，当前指针为 current。切换前逐一执行官方配置检查，服务启动检查失败尝试回滚。菜单 15 回退到上一份节点设置（旧账号会恢复，记得同步客户端）。历史版本会保留，保护 root 权限。17 停用、18 启动、19 校验。

- 24 将当前配置、所有节点、程序、服务单元和启动命令备份到 `/var/backups/sbm/`。压缩包含完整凭据，只有 root 应能访问。另行保留或删除旧备份。
- 25 拉取 `ovslly/sing-box-manager` 的 main，显示提交，输入 UPDATE 后校验、备份、替换管理程序。不会自动改安卓导出。需要新模板时再选 22。管理程序升级不迁移 systemd 单元。
- 26 需要 [SagerNet 官方 Release](https://github.com/SagerNet/sing-box/releases) 的稳定版本号和本机架构 Linux tar.gz 的 SHA256。支持 `sudo sbm core 版本号 SHA256`。先校验压缩包、核心及当前节点配置。运行中的服务会在切换核心时重启，失败时尝试恢复。停用状态保持不变。
- 27 输入 REVERT 切回上次保存的程序和核心，保留节点配置。回退到 0.1.x 后可在新版仓库运行 `sudo bash install.sh --update-menu`。节点回滚仍使用 15。
- 28 输入 REMOVE 前可回车取消。先用菜单 16 恢复本工具调整的 BBR。备份后停用并移除 sbm.service、管理程序和本工具创建的 sb 软链接。保留 /etc/sbm、系统账户、备份和依赖。云安全组和防火墙规则需按实际使用情况管理。若要恢复，在新版仓库运行 `sudo bash install.sh --resume`，使用随安装器固定的核心，核对配置后选 18 启动。

## 复验与范围

GitHub Actions 选择 Ubuntu smoke tests → Run workflow，在临时 Ubuntu 22.04/24.04 机器上验证安装、端口切换、回滚及停止。自动校验 1.13.12、1.14.11、1.15.0-beta.5 的安卓目标模板。工作流不读取你的 VPS 密钥，也不会自动向 VPS 部署。运行前检查脚本。26.04 未纳入自动矩阵。

本地将 SING_BOX 设为官方核心绝对路径，依次运行 test_menu.py、test_sbm.py、test_qr.py、test_transport.py、test_release.py。测试依赖 cryptography、qrcode、numpy、zxing-cpp。仅 test_transport.py 使用回环模拟服务端，临时去掉私网拒绝规则并替换握手目标。测试夹具使用保留地址。来源及待验收项见 docs。

本版未提供多账号、自动地区库、远程配置托管、证书自动续签或自定义分流编辑器。未验证外部客户端 URI 支持、Apple 实机或真实运营商通话。

## 系统兼容性

Ubuntu 20.04 使用系统自带 Python 3.8 和 python3-cryptography 2.8，需启用 universe。安装前确认系统仍在接收安全维护。暂未完成该版本实机安装验收。
