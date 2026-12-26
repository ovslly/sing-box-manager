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
install_sb() {
    if [[ -L /usr/local/bin/sb && $(readlink /usr/local/bin/sb) == /usr/local/bin/sbm ]]; then
        echo '管理命令：sb（普通用户执行 sudo sb）'
    elif command -v sb >/dev/null 2>&1 || [[ -e /usr/local/bin/sb || -L /usr/local/bin/sb ]]; then
        echo '已有其他 sb 命令，未覆盖。请继续使用 sudo sbm。'
    else
        ln -sT /usr/local/bin/sbm /usr/local/bin/sb
        echo '管理命令：sb（普通用户执行 sudo sb）'
    fi
}
if [[ -x /opt/sbm/sing-box && -f /opt/sbm/manager.py && -x /usr/local/bin/sbm && -d /etc/sbm ]]; then
    [[ ${1:-} != --resume ]] || { echo '已安装，无需恢复';exit 1; }
    echo '检测到原版 SBM。更新管理菜单和配置生成器，保留节点、证书、核心和服务状态。'
    if [[ ${1:-} != --update-menu && ${1:-} != --update-android ]]; then
        [[ -t 0 ]] || { echo '更新菜单请使用 --update-menu'; exit 1; }
        read -rp '确认更新菜单？[y/N] ' reply
        [[ $reply == y || $reply == Y ]] || exit 0
    fi
    /usr/bin/python3 -I ./operations.py migrate
    install_sb
    if [[ ${1:-} == --update-android ]]; then exec /usr/local/bin/sbm refresh-android; fi
    echo '菜单已更新。已有节点可通过菜单 22 刷新安卓配置。'
    if [[ -t 0 && ${1:-} != --no-menu ]]; then exec /usr/local/bin/sbm; fi
    exit 0
fi
[[ ${1:-} != --update-menu && ${1:-} != --update-android ]] || { echo '未找到完整的 SBM 安装，请先检查原安装。';exit 1; }
case "$(uname -m)" in
 x86_64) arch=amd64; digest=4ee312005becc6cdb9315508f42238d2908eac62cde895d2000aa278ec7feeec ;;
 aarch64|arm64) arch=arm64; digest=ec4d676f4f92b6f75065eb9b8e5ea9a3f4181d0624ba1517b5bebd4409bf4182 ;;
 *) echo '不支持该架构'; exit 1;;
esac
version=1.14.11
root=/opt/sbm
unit=/etc/systemd/system/sbm.service
for f in manager.py profilegen.py diagnose.py operations.py maintenance.sh bbr.sh sbm.service; do test -s "$f"; done
resume=0
if [[ ${1:-} == --resume ]]; then
    [[ -d /etc/sbm && ! -L /etc/sbm && -f /etc/sbm/.retained && $(stat -c %u /etc/sbm) == 0 && $(cat /etc/sbm/.retained) == SBM ]] || { echo '未找到本脚本保留的安装记录'; exit 1; }
    [[ $(getent passwd sbm | cut -d: -f6-7) == /var/lib/sbm:/usr/sbin/nologin ]] && getent group sbm >/dev/null || { echo 'sbm 账户异常';exit 1; }
    resume=1
elif [[ -e /etc/sbm || -L /etc/sbm ]] || getent passwd sbm >/dev/null || getent group sbm >/dev/null; then
    echo '已有配置或同名账户。若上次用本脚本卸载，请使用 --resume。'
    exit 1
fi
if [[ -e $root || -L $root || -e $unit || -L $unit || -e /usr/local/bin/sbm || -L /usr/local/bin/sbm ]] || systemctl cat sbm.service >/dev/null 2>&1; then
    echo '检测到同名程序或服务，停止覆盖。'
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
apt-get install -y --no-install-recommends ca-certificates curl git python3 python3-cryptography python3-qrcode iproute2 kmod procps util-linux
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
install -m644 manager.py profilegen.py diagnose.py operations.py maintenance.sh bbr.sh "$tmp/"
python3 -m py_compile "$tmp/"*.py
bash -n "$tmp/bbr.sh"
if (( resume )) && [[ -L /etc/sbm/current ]]; then
    if [[ -f /etc/sbm/.retained-core && $(sha256sum "$tmp/sing-box" | cut -d' ' -f1) != "$(cat /etc/sbm/.retained-core)" ]]; then
        echo "保留节点曾使用不同核心。恢复使用 $version，核验成功后仍需手动启动。"
    fi
    "$tmp/sing-box" check -c /etc/sbm/current/service/server.json
    /usr/bin/python3 -EsB "$tmp/diagnose.py" --core "$tmp/sing-box" --preflight /etc/sbm/current/state.json
fi
install -d -m755 "$root" /usr/local/bin
install -m755 "$tmp/sing-box" "$root/"
install -m644 "$tmp/"*.py "$tmp/"*.sh "$root/"
if (( ! resume )); then
useradd --system --user-group --no-create-home --home-dir /var/lib/sbm --shell /usr/sbin/nologin sbm
install -d -o root -g sbm -m750 /etc/sbm
fi
install -m644 sbm.service "$unit"
systemd-analyze verify "$unit"
printf '%s\n' '#!/bin/sh' 'cd /opt/sbm && exec /usr/bin/python3 -E -s /opt/sbm/manager.py "$@"' >/usr/local/bin/sbm
chmod 755 /usr/local/bin/sbm
/usr/bin/python3 -I "$root/operations.py" record
if (( resume )); then
    rm -f -- /etc/sbm/.retained /etc/sbm/.retained-core
    echo '恢复完成。请核对后使用菜单 18 启动原节点。'
fi
systemctl daemon-reload
install_sb
echo 'SBM 已安装。请在菜单选择单个协议。未修改防火墙与内核参数。'
if [[ -t 0 && "$*" != "--no-menu" ]]; then /usr/local/bin/sbm; fi
