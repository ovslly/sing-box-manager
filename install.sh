#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 && -d /run/systemd/system ]] || { echo '需要 Ubuntu LTS 或 Debian 和 root 权限，systemd 必须运行'; exit 1; }
. /etc/os-release
case "$ID:$VERSION_ID" in
    ubuntu:20.04|ubuntu:22.04|ubuntu:24.04|ubuntu:26.04|debian:12|debian:13) ;;
    *) echo '仅面向 Ubuntu 20.04 / 22.04 / 24.04 / 26.04 LTS 及 Debian 12 / 13'; exit 1;;
esac
echo "系统 $PRETTY_NAME，CPU $(uname -m)"
if [[ -x /opt/sbm/sing-box && -f /opt/sbm/manager.py && -x /usr/local/bin/sbm && -d /etc/sbm ]]; then
    echo '检测到原版 SBM。只更新管理菜单，保留节点、证书、核心和服务状态。'
    if [[ ${1:-} != --update-menu ]]; then
        [[ -t 0 ]] || { echo '更新菜单请使用 --update-menu'; exit 1; }
        read -rp '确认更新菜单？[y/N] ' reply
        [[ $reply == y || $reply == Y ]] || exit 0
    fi
    (
        exec 9>>/etc/sbm/.lock
        flock -n 9 || { echo '请先退出其他窗口中的 sbm'; exit 1; }
        for file in profilegen.py diagnose.py; do
            cmp -s "$file" "/opt/sbm/$file" || { echo "本机 $file 与当前版本不一致，已停止";exit 1; }
        done
        tmp=$(mktemp -d /opt/sbm/.menu.XXXXXXXX)
        trap 'rm -rf -- "$tmp"' EXIT
        install -m644 manager.py "$tmp/manager.py"
        /usr/bin/python3 -I -m py_compile "$tmp/manager.py"
        if ! cmp -s "$tmp/manager.py" /opt/sbm/manager.py; then
            cp -p /opt/sbm/manager.py "$tmp/previous"
            mv -f "$tmp/previous" /opt/sbm/manager.py.previous
            mv -f "$tmp/manager.py" /opt/sbm/manager.py
        fi
    )
    echo '菜单已更新。运行 sudo sbm 即可打开。'
    if [[ -t 0 && ${1:-} != --no-menu ]]; then exec /usr/local/bin/sbm; fi
    exit 0
fi
[[ ${1:-} != --update-menu ]] || { echo '未找到完整的 SBM 安装，请先检查原安装。';exit 1; }
if [[ -r /proc/sys/net/ipv6/conf/all/disable_ipv6 ]] && [[ $(cat /proc/sys/net/ipv6/conf/all/disable_ipv6) == 1 ]]; then
    echo '当前系统关闭了 IPv6，本版要求双栈监听，已停止。'; exit 1
fi
case "$(uname -m)" in
 x86_64) arch=amd64; digest=4ee312005becc6cdb9315508f42238d2908eac62cde895d2000aa278ec7feeec ;;
 aarch64|arm64) arch=arm64; digest=ec4d676f4f92b6f75065eb9b8e5ea9a3f4181d0624ba1517b5bebd4409bf4182 ;;
 *) echo '不支持该架构'; exit 1;;
esac
version=1.14.11
root=/opt/sbm
unit=/etc/systemd/system/sbm.service
for f in manager.py profilegen.py diagnose.py bbr.sh sbm.service; do test -s "$f"; done
if [[ -e $root || -e $unit || -e /usr/local/bin/sbm || -e /etc/sbm ]] || getent passwd sbm >/dev/null || getent group sbm >/dev/null || systemctl cat sbm.service >/dev/null 2>&1; then
    echo '检测到同名账户、文件或服务，已停止覆盖。已安装请运行 sbm。'
    exit 1
fi
if [[ -d /etc/v2ray-agent || -d /etc/sing-box ]] || systemctl is-active --quiet xray.service sing-box.service; then
    echo '检测到已有代理服务。保留原服务，请使用独立的空白测试机。'
    exit 1
fi
apt-get update
if ! apt-cache show python3-qrcode >/dev/null 2>&1; then
    echo '缺少 python3-qrcode，请检查 Ubuntu 软件源是否启用了 universe。'; exit 1
fi
apt-get install -y --no-install-recommends ca-certificates curl python3 python3-cryptography python3-qrcode iproute2 kmod procps util-linux
python3 -c 'import sys,cryptography,qrcode;sys.exit(sys.version_info<(3,8))'
install -d -m 755 /opt
tmp=$(mktemp -d /opt/.sbm.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
name="sing-box-$version-linux-$arch"
curl --proto '=https' --proto-redir '=https' --fail --location --retry 2 --max-time 180 -o "$tmp/core.tgz" "https://github.com/SagerNet/sing-box/releases/download/v$version/$name.tar.gz"
echo "$digest  $tmp/core.tgz" | sha256sum -c -
tar -xzf "$tmp/core.tgz" -C "$tmp" "$name/sing-box"
install -m755 "$tmp/$name/sing-box" "$tmp/sing-box"
"$tmp/sing-box" version
install -m644 manager.py profilegen.py diagnose.py bbr.sh "$tmp/"
python3 -m py_compile "$tmp/"*.py
bash -n "$tmp/bbr.sh"
install -d -m755 "$root" /usr/local/bin
install -m755 "$tmp/sing-box" "$root/"
install -m644 "$tmp/"*.py "$tmp/bbr.sh" "$root/"
useradd --system --user-group --no-create-home --home-dir /var/lib/sbm --shell /usr/sbin/nologin sbm
install -d -o root -g sbm -m750 /etc/sbm
install -m644 sbm.service "$unit"
systemd-analyze verify "$unit"
printf '%s\n' '#!/bin/sh' 'cd /opt/sbm && exec /usr/bin/python3 -E -s /opt/sbm/manager.py "$@"' >/usr/local/bin/sbm
chmod 755 /usr/local/bin/sbm
systemctl daemon-reload
echo 'SBM 已安装。运行 sbm 选择单个协议。未修改防火墙与内核参数。'
if [[ -t 0 && "$*" != "--no-menu" ]]; then /usr/local/bin/sbm; fi
