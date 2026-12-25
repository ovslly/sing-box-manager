# 0.1.0 测试边界

本次使用官方 sing-box 1.14.11 Windows amd64。下载 ZIP 已比对官方 Release SHA256。Linux 安装包按 GitHub Release 内 amd64 和 arm64 资产各自的 SHA256 固定。发布物只带脚本和测试，不分发核心二进制。

## 已有证据

- test_sbm.py 对 4 种协议执行 4 个服务端、24 个客户端配置检查。覆盖国内分流与全局两种模式、Android / 桌面 / Apple 三个输出目标。通过检查不代表每个图形客户端的运行体验。
- test_qr.py 生成图像并用 zxing-cpp 反向解码。QRS 重排、CRC 和内容比对，模拟配置共 19 帧。通用链接和远程码测试仅使用虚构参数。自签 TUIC、AnyTLS 的通用链接按预期阻止，在无自签标记的模拟数据上测试其 URI 语法。
- test_transport.py 使用真正的官方内核客户端和服务端，经回环 TCP 和 UDP 回显。四个协议均通过 96 字节 TCP 和 36、160、640、1100 字节 UDP 往返。REALITY 使用本地 TLS 测试目标，测试结束进程关闭时曾出现连接重置日志。该过程未使用 TUN，未接入真实 VPS。
- test_release.py 测试 HY2 导出包，检查不包含私钥文本。Windows 无创建目录符号链接权限，未在本机完成真实链接回滚。Linux 工作流提供服务操作检查。

## 待验收

在隔离的 Ubuntu 上运行 .github/workflows/ubuntu.yml 或参照其中命令执行。确认安装、systemd 账户可读性、服务重启、更新失败回滚、BBR 恢复、规则下载失败降级操作和备份还原。再用红米 K70 实测离线 QRS 和远程普通二维码。确认通用客户端支持目标 URI 参数。最后在 Wi-Fi 和蜂窝网络分别检查出口、UDP、接听、拨出、双向音频与连续通话。

## 依据

- https://github.com/SagerNet/sing-box/releases/tag/v1.14.11
- https://github.com/SagerNet/sing-box/blob/v1.14.11/experimental/libbox/profile_import.go
- https://github.com/SagerNet/sing-box-for-android/tree/HEAD/app/src/main/java/io/nekohasekai/sfa/qrs
- https://sing-box.sagernet.org/zh-Hans/docs/clients/general/
- https://sing-box.sagernet.org/zh-Hans/docs/deprecated/
- https://sing-box.sagernet.org/zh-Hans/docs/migration/
