# 官方客户端配置审查 · 0.1.6

## 审查范围

服务端固定 [v1.14.11](https://github.com/SagerNet/sing-box/releases/tag/v1.14.11)。以[该标签的文档目录](https://github.com/SagerNet/sing-box/tree/v1.14.11/docs)为基准，按路径检查 146 份 Markdown 主文档，排除重复语言版本。针对导出的字段，进一步对照[中文站](https://sing-box.sagernet.org/zh-Hans/docs/)、[更新日志](https://sing-box.sagernet.org/zh-Hans/docs/changelog/)、[废弃列表](https://sing-box.sagernet.org/zh-Hans/docs/deprecated/)、[迁移指南](https://sing-box.sagernet.org/zh-Hans/docs/migration/)和 [1.15.0-beta.5 配置结构](https://github.com/SagerNet/sing-box/blob/v1.15.0-beta.5/docs/schema.json)。文档检索覆盖整个稳定版目录。以下逐项核对只涉及脚本使用的功能。

| 范围 | 核查重点 | 结论 |
| --- | --- | --- |
| 安装、编译、容器 | Ubuntu 与官方发布物 | 使用官方 Linux amd64/arm64 归档，两项 SHA256 与对应 Release 对照一致。安装器自行管理目录和 systemd 单元，避免混用包管理器 |
| 图形客户端与手册 | SFA、本地文件、远程地址、应用识别、系统代理与 TUN | 本地 JSON 或 QRS 优先。远程码要求已托管的 HTTPS 配置。通用节点链接不包含分流 |
| DNS 与缓存 | 两个 HTTPS 解析器、规则匹配、反向映射 | 国内解析器直出，远端经当前代理。使用带 type 的服务器和显式域名解析器。未使用旧版 DNS 地址格式和 store_rdrc |
| 路由、入站与规则集 | 默认出口、局域网、应用、域名、IP、下载与缓存 | 显式 http_clients 和 http_client。未使用旧 download_detour、旧 geoip/geosite 字段或旧 TUN 地址字段。规则标签中的 geoip/geosite 只是名称 |
| 共享字段、证书与协议 | TLS、REALITY、拨号、UDP、QUIC | 分协议生成，未开启 insecure。自签配置内嵌信任证书，密钥保留在服务端。更换证书后重新导入 |
| 其他端点、服务、命名空间、NTP、实验项 | 是否被当前脚本依赖 | 未额外启用控制 API、入站转发器、第三方守护进程或其他端点。仅分流配置启用缓存文件 |

## 安卓出口与回环

[官方 TUN 手册](https://sing-box.sagernet.org/zh-Hans/docs/configuration/inbound/tun/)提示启用自动路由后需要避免出口回环。[路由页面](https://sing-box.sagernet.org/zh-Hans/docs/configuration/route/)的平台列表没有单列 Android。对照目标版本，核心把 Android 纳入 [IsLinux](https://github.com/SagerNet/sing-box/blob/v1.15.0-beta.5/constant/os.go#L23)，在[默认拨号器](https://github.com/SagerNet/sing-box/blob/v1.15.0-beta.5/common/dialer/default.go#L114-L136)选择网卡并通过 [ProtectFunc](https://github.com/SagerNet/sing-box/blob/v1.15.0-beta.5/route/network.go#L401) 调用平台接口。[对应 SFA 代码](https://github.com/SagerNet/sing-box-for-android/blob/dccb1e2af2421180e27ed0b2762055137e24314a/app/src/main/java/io/nekohasekai/sfa/bg/VPNService.kt#L52)调用 Android 的 protect(fd)。

- 安卓和桌面启用 `route.auto_detect_interface`。按[安卓功能表](https://sing-box.sagernet.org/zh-Hans/docs/clients/android/features/)与 [Apple 功能表](https://github.com/SagerNet/sing-box/blob/v1.14.11/docs/clients/apple/features.md)，只向桌面导出 strict_route。未固定 TUN stack。
- 不在路由里把 SFA 包名简单指定为 direct。若底层连接仍被 VPN 重新接管，转发到 direct 仍可能循环。也不强制排除整个应用或改系统 VPN 策略。
- 应用包名只用于 route.rules。Google Play 版本的包识别有权限限制。保留 Telegram 域名和 IP 规则，未知公网目标默认通过节点。国内 IP 和域名覆盖率依赖第三方规则的准确性。
- 正式分流配置首次无缓存时需要从 MetaCubeX 获取四份 SRS。规则通过当前节点下载。临时 TEST 配置不引用远程规则，保留同一节点、局域网直连和 DNS 劫持，其他公网流量走代理。它用于隔离变量，不能证明节点可达。

## 协议与客户端导入

| 协议 | VPS 入口 | 完整配置 | 通用链接限制 |
| --- | --- | --- | --- |
| VLESS + REALITY | TCP | Vision，保留 XUDP，未限定只走 TCP | 包含 SNI、公钥、short ID、flow。协议链接不携带路由 |
| Hysteria2 | UDP | QUIC，未固定客户端带宽 | 自签指纹需要目标客户端支持 |
| TUIC | UDP | UUID 与口令，使用协议默认 UDP 转发 | 自签时仅完整配置 |
| AnyTLS | TCP | 口令和 TLS 校验 | 自签时仅完整配置 |

[通用客户端规范](https://sing-box.sagernet.org/zh-Hans/docs/clients/general/)定义的 `sing-box://import-remote-profile` 需要可访问的 URL。离线码按 [SFA 扫描器](https://github.com/SagerNet/sing-box-for-android/blob/dccb1e2af2421180e27ed0b2762055137e24314a/app/src/main/java/io/nekohasekai/sfa/compose/screen/qrscan/QRScanViewModel.kt)、[QRS 解码器](https://github.com/SagerNet/sing-box-for-android/tree/dccb1e2af2421180e27ed0b2762055137e24314a/app/src/main/java/io/nekohasekai/sfa/qrs)和 [libbox 配置载荷](https://github.com/SagerNet/sing-box/blob/v1.15.0-beta.5/experimental/libbox/profile_import.go)实现。静态 SVG 为单帧 QRS，容量有限。扫码内容含凭据，全部在本机生成。

## 菜单与运维

- [233boy/sing-box](https://github.com/233boy/sing-box/tree/6082f1bf70ed4550a5fbd5c9fe147ba5228189d5) 的 install.sh、sing-box.sh、src/core.sh、help.sh、download.sh、systemd.sh 等提供了短命令、功能分组、变更前验证、链接与二维码分离的参考。新入口 sb 兼容原 sbm。遇到同名命令保留已有程序。下载继续校验证书和版本摘要，不调用外部二维码网页。
- [八合一](https://github.com/mack-a/v2ray-agent/blob/a32c6fc43be220de915a426daf1e0d6d99cdebca/install.sh) 提供无域名安装、节点管理、工具与服务分组的参考。保留一个活动节点，安装、更新菜单、刷新客户端分别处理。未引入 Xray、组合安装或第三方管理脚本。
- BBR 和 FQ 需显式选择，影响主机 TCP 和默认队列。HY2、TUIC 使用 QUIC 各自的拥塞控制。系统 BBR 不能代替 UDP 连通性检查。
- 提供程序和安卓导出备份，刷新时先通过官方核心校验，失败时保留原导出。远程内容由用户主动同步。历史节点回退后需要复核导出版本。

## 验收与排障

1. 更新后执行 `sudo sb check`，扫描新生成的正式码，确认手机选中新配置。旧本地码和已下载的 SVG 不会自动更新。
2. 若仍报规则加载超时，另扫 TEST 码。若只有正式配置失败，核查规则地址、缓存、DNS 和节点下载路径。两者均失败时，按同一时刻的手机日志和服务端日志核对 TCP、TLS 与 DNS。公网端口的无效握手计数不能直接归因给手机。
3. 正式配置分别在 Wi-Fi、移动数据检查国内与海外出口、有无客户端自身反复进入 TUN、上下行、Telegram 拨出接听及双向音频。切换到另一台服务器会同时改变线路，不能只凭通话恢复认定协议原因。
4. test_sbm.py 检查四种服务端和 24 种客户端组合。test_menu.py 和 test_release.py 覆盖扫码、刷新、旧配置保留和回退。test_qr.py 通过图像解码比对配置。test_transport.py 只测回环 TCP/UDP，未创建 Android VPN。配置字段核对、静态检查和回环通过，仍需手机和实际线路验证。
