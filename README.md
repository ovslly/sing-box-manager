# sing-box-manager 0.1.5 · Ubuntu 个人测试版

一次启用一个协议、一个个人账户，选择新协议会生成新凭据并替换当前版本。使用官方 sing-box v1.14.11。首选空白 Ubuntu 24.04 LTS，另提供 20.04 兼容测试，支持 22.04、26.04 LTS 和 Debian 12/13，amd64 或 arm64，要求 systemd、Python 3.8+、支持 IPv6 双栈监听。0.1.1 已在 Ubuntu 20.04 做过回环测试。0.1.5 新菜单仍需实机验收。不要直接覆盖在用的八合一服务。

## 一键安装或更新菜单

在装有 Git 的 Ubuntu VPS 上退出旧菜单，再执行以下命令。公开仓库无需 GitHub 账号或令牌。

```bash
d=$(mktemp -d) && git clone --depth 1 https://github.com/ovslly/sing-box-manager.git "$d" && sudo bash "$d/install.sh"
```

首次安装后选择 1 进入无域名 REALITY。已有节点只想更新菜单时，按提示确认菜单更新即可，无需重新创建节点。请勿将密钥、节点链接、二维码或导出配置上传到公开仓库。

在源码目录下，仅安装程序可用 sudo bash install.sh --no-menu。以后用 sudo sbm 打开菜单。安装脚本检查冲突并用预置 SHA256 校验官方核心。脚本会安装必要的 Ubuntu 软件包，使用 /opt/sbm、/etc/sbm 和单独的低权限 sbm.service，默认不调整防火墙、不自动改内核参数。若软件源缺 python3-qrcode，请先确认 Ubuntu universe 可用。安装中断时先检查残留，脚本不会覆盖同名服务。

已装 0.1.1 至 0.1.4 时，退出旧菜单后在新版源码目录运行 `sudo bash install.sh --update-menu`。仅更新 manager.py，备份到 /opt/sbm/manager.py.previous，保留原节点和核心，不重启服务。若旧版依赖有改动，脚本将拒绝更新。直接运行 `sudo bash install.sh` 会检测已安装的 SBM，询问是否更新管理菜单。

## 终端菜单

在 FinalShell 交互终端运行 `sudo sbm`。按数字选协议，核对后输入 y。只更新菜单不会生成新节点，重新安装节点会更换凭据。
快速模式默认 443、国内直连、海外走 VPS。会请求 api.ipify.org，失败改用 ipv4.icanhazip.com 获取出口 IPv4。这些服务可以看到出口 IP。NAT、端口转发或多网卡场景须核对云控制台入站地址，地址不符请取消并选 21。无法检测时可手填。菜单 21 可手动填写地址、端口及证书参数，管道输入保留旧版交互顺序。


## 官方安卓客户端扫码

已有节点时，更新菜单后退出到命令行，执行 `sudo sbm qr`。也可选 **20 → 1**。放大 SSH 窗口，关闭背景图片或透明效果，使用等宽字体。打开支持 QRS 的官方安卓客户端内置扫码器，对准同一位置等待收齐多帧。导入完成后在终端按回车结束。二维码包含节点凭据，请勿录屏、公开或上传。

- 1（默认）直接从当前 android.json 生成离线多帧码，保留分流，无需域名或 HTTPS 托管。0.1.5 降低每帧密度，黑白居中显示，数据帧之后轮播相邻数据块的异或补帧。手机显示的是解出的数据块比例，不必扫齐每个补帧。更新后请关闭旧扫描界面再重新扫描。
- 2 只用于已自行托管的远程配置。旧版 20 → 1 提示“未设置远程配置”时，请先更新菜单，再使用新版选项 1。
- 3 是供其他兼容客户端使用的通用节点码。官方安卓的普通单码入口要求 sing-box://import-remote-profile，不能直接扫 vless://。
- 4 或 `sudo sbm qr-file` 会在 VPS 的 /tmp 下创建仅文件所有者可读写的随机命名 SVG。建议从日常 SFTP 登录账户执行 sudo 命令，文件会归该用户所有。若直接登录 root 执行，文件归 root。按输出路径用 SFTP 下载到电脑，用浏览器打开，关闭终端扫码界面，重新进入手机扫码器，确保整个静态码和白边都入镜。配置较大时请用 JSON 导入。SVG 包含完整凭据，使用后删除电脑和服务器上的副本。
- 0 返回。若二维码变形可下载 scan.html 到电脑打开并选 Android QRS。若客户端只支持远程链接或持续提示 URL 无效，请把 /etc/sbm/current/export/android.json 安全传到手机，按本地文件导入。不要将配置放在公开仓库。

## 直接复制节点链接

在交互终端启用节点后，支持通用链接的协议会直接显示一整行分享链接。已安装的节点无需重新创建。更新菜单后，选 5 或运行以下命令：

```bash
sudo sbm link
```

旧版本也可以运行 `sudo cat /etc/sbm/current/export/node.txt; echo`。链接含有登录凭据，注意终端回滚记录和会话录制。自动化安装不会自动打印链接。安卓使用国内直连规则时，请导入完整配置。

## 节点和扫码

1. 菜单 1 一键无域名 REALITY（VLESS + Vision，TCP）。不需要自有域名、DNS 解析或申请证书。脚本在本机对 www.microsoft.com、www.apple.com 和 www.cloudflare.com 测试 TLS 1.3、证书、h2 和主页响应，按三次握手中位耗时优选。握手目标与 VPS 连接地址不同。若全部不合格，会停止并保留旧节点。菜单 21 可手动指定候选，菜单 8 可更换已有目标。
2. 菜单 2 选择 HY2，3 为 TUIC，均用 UDP。菜单 4 为 AnyTLS，使用 TCP。快速安装自动生成自签证书。菜单 21 支持已有受信证书链和无口令私钥，要求精确域名 SAN。留空则生成 365 天自签证书，官方 JSON 内嵌信任证书。系统不会自动续签，菜单 10 在到期前更换，更换自签证书需重新导入。请自行在云安全组和 UFW 仅放行所选端口对应的协议，保留 SSH 访问。不要重用已被占用的端口。
3. 服务启用后，用 SFTP 下载 /etc/sbm/current/export/scan.html 到自己的电脑并离线打开。用官方 Android 客户端内置扫描器对准循环播放的 QRS，等待收齐各帧。无网络托管要求。QRS 依据 Android 仓库的解码实现生成，仍须实机验证。旧客户端不识别时直接导入 android.json。电脑和 Apple 端分别使用 desktop.json、apple.json，先保留旧配置。移动端首次使用国内分流需要在线拉取规则。
4. node.txt 和通用节点码供兼容该 URI 的程序使用。原生链接不携带分流。自签 HY2 使用 pinSHA256，目标客户端必须正确执行指纹校验。TUIC 和 AnyTLS 自签证书缺少统一可验证的分享字段，因此仅输出完整配置；需通用链接请选择受信证书。未开启 insecure。
5. 普通 sing-box:// 远程码只在绑定实际可用的 HTTPS 地址后生成。先把该版本的 android.json 放在你自己控制、带独立高熵访问凭证的 HTTPS 地址，禁用目录列表和地址日志。用菜单 11 绑定、12 校验、20 → 2 显示终端码。未实现托管服务或自动上传。每次变更后同步文件并再次校验，撤销链接要在托管端完成。不要把配置放入 GitHub。
6. 如果普通用户无法访问 root 导出目录，请通过受控的管理员通道取回需要的单个文件，不要开放整个目录。scan.html、所有二维码、备份和订阅地址都按密码保管。

## 分流和实际诊断

菜单 9 切换国内直连或全局（局域网保留直连），切换后重新导入。默认规则按私有地址、Android 通信应用、Telegram 域名/IP、中国大陆域名/IP、其余代理执行。DNS 使用国内 223.5.5.5 和经节点访问的 1.1.1.1。远程规则来自 MetaCubeX/meta-rules-dat，启用缓存。Android 包名识别受发行渠道与授权影响。若首次下载失败，先用全局配置排查。所有协议均用当前节点，无第二条隐式线路。

- VPS 菜单 13 测本机直出至 stun.l.google.com UDP 19302。测试仅发送 3 个绑定请求，不记录公网地址。
- 若要验证经过节点的传输，请在另一台电脑关闭已有 VPN，准备 Python、curl 和官方核心，运行 python diagnose.py --profile android.json --core /absolute/path/to/sing-box 。此测试临时创建仅回环监听的 HTTP 与 UDP 入口，访问 gstatic 和 Google STUN。它验证节点本身，绕过手机分流。公网测试会向上述服务发包，单个服务超时不能证明全部 UDP 被封。
- HTTPS 正常且 STUN 失败时优先比较 VPS 直出结果。两者均正常时查看手机 sing-box 日志是否命中 proxy。保持同一服务器、网络、联系人，测试接听、拨出、双向声音、30 分钟连续通话，再切换 Wi-Fi 和蜂窝重测。验证国内出口和海外出口，记录匿名结果，不回传个人配置。
- 菜单 16 可选系统级 BBR 与 FQ，影响整机。默认队列设置不会强制改写在线网卡，需检查实际 tc 输出。QUIC 采用协议自身默认拥塞控制。

## 管理、备份和回退

配置及凭据放在 /etc/sbm/versions，当前指针为 current。切换前逐一执行官方配置检查，服务启动检查失败尝试回滚。菜单 15 回退到上一份节点设置（旧账号会恢复，记得同步客户端）。历史版本会保留，保护 root 权限。17 停用、18 启动、19 校验。

在源码目录中运行 sudo bash maintenance.sh backup 创建 root 专用备份。使用受信新版源码时，sudo bash maintenance.sh update 版本号 官方Linux发行包SHA256 更新管理程序与核心，版本号不带 v，校验值从 SagerNet/sing-box 官方 Release 获取。此操作不改 systemd unit。sudo bash maintenance.sh revert 撤销上次程序更新。sudo bash maintenance.sh uninstall 需输入 REMOVE，保留配置、账户及备份，先恢复 BBR。异机备份还原和故障注入仍需验证。

## 复验与范围

GitHub Actions 选择 Ubuntu smoke tests → Run workflow，在临时 Ubuntu 22.04/24.04 机器上验证安装、端口切换、回滚及停止。工作流不读取你的 VPS 密钥，也不会自动向 VPS 部署。运行前检查脚本。26.04 未纳入自动矩阵。

本地将 SING_BOX 设为官方核心绝对路径，依次运行 test_menu.py、test_sbm.py、test_qr.py、test_transport.py、test_release.py。测试依赖 cryptography、qrcode、numpy、zxing-cpp。仅 test_transport.py 使用回环模拟服务端，临时去掉私网拒绝规则并替换握手目标。测试夹具使用保留地址。来源及待验收项见 docs。

本版未提供多账号、自动地区库、远程配置托管、证书自动续签或自定义分流编辑器。未验证外部客户端 URI 支持、Apple 实机或真实运营商通话。

## 系统兼容性

Ubuntu 20.04 使用系统自带 Python 3.8 和 python3-cryptography 2.8，需启用 universe。安装前确认系统仍在接收安全维护。暂未完成该版本实机安装验收。
