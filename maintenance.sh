#!/usr/bin/env bash
# Run from a trusted checkout with sudo. No network updates without an explicit version and SHA.
set -euo pipefail
umask 077
[[ $EUID == 0 && -x /opt/sbm/sing-box && -d /etc/sbm ]] || exit 1
cd -- "$(dirname -- "$0")"
exec 9>/etc/sbm/.lock
flock -n 9
app=/opt/sbm
base=/etc/sbm
backup=/var/backups/sbm
install -d -m700 "$backup"
snapshot(){
    local dest
    dest=$(mktemp "$backup/sbm-$(date +%Y%m%d)-XXXXXXXX.tar.gz")
    tar -C / -czf "$dest" etc/sbm opt/sbm etc/systemd/system/sbm.service usr/local/bin/sbm
    tar -tzf "$dest" >/dev/null
    echo "仅限 root，备份含所有历史凭据 $dest"
}
case "$1" in
 backup) snapshot ;;
 update|revert)
    tmp=$(mktemp -d /opt/.sbm-update.XXXXXXXX)
    trap 'rm -rf -- "$tmp"' EXIT
    files=(manager.py profilegen.py diagnose.py bbr.sh sing-box)
    if [[ $1 == update ]]; then
        [[ $# == 3 && $2 =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && $3 =~ ^[0-9a-f]{64}$ ]] || { echo '需要版本和官方 Linux 发行包 SHA256';exit 1; }
        case "$(uname -m)" in x86_64) a=amd64;; aarch64|arm64) a=arm64;; *) exit 1;; esac
        n="sing-box-$2-linux-$a"
        curl --proto '=https' --proto-redir '=https' -fsSL --max-time 180 -o "$tmp/pkg" "https://github.com/SagerNet/sing-box/releases/download/v$2/$n.tar.gz"
        echo "$3  $tmp/pkg" | sha256sum -c -
        tar -xzf "$tmp/pkg" -C "$tmp" "$n/sing-box"
        install -m755 "$tmp/$n/sing-box" "$tmp/sing-box"
        install -m644 manager.py profilegen.py diagnose.py bbr.sh "$tmp/"
    else
        for f in "${files[@]}"; do cp -p "$backup/previous/$f" "$tmp/$f"; done
    fi
    python3 -m py_compile "$tmp/"*.py
    bash -n "$tmp/bbr.sh"
    "$tmp/sing-box" version
    if [[ -e $base/current ]];then
        for cfg in "$base/current/service/server.json" "$base/current/export/"*.json;do "$tmp/sing-box" check -c "$cfg";done
    fi
    snapshot
    active=0
    if systemctl is-active --quiet sbm;then active=1;fi
    install -d -m700 "$backup/previous"
    for f in "${files[@]}";do cp -p "$app/$f" "$backup/previous/$f"; done
    revert(){
        trap - ERR
        for f in "${files[@]}";do cp -p "$backup/previous/$f" "$tmp/recover";mv -f "$tmp/recover" "$app/$f"; done
        if [[ $active == 1 ]];then systemctl restart sbm;fi
        echo '升级失败，已尝试恢复旧程序' >&2
        exit 1
    }
    trap revert ERR
    for f in "${files[@]}";do mv -f "$tmp/$f" "$app/$f";done
    if [[ $active == 1 ]];then systemctl restart sbm;sleep 3;systemctl is-active --quiet sbm;fi
    trap - ERR
    ;;
 uninstall)
    [[ ! -e $base/pre-bbr.conf ]] || { echo '请先用 sbm 菜单 16 恢复内核参数';exit 1; }
    read -rp '输入 REMOVE 停用并卸载本程序，保留设置和备份 > ' answer
    [[ "$answer" == REMOVE ]] || exit 1
    snapshot
    systemctl disable --now sbm.service
    if [[ -L /usr/local/bin/sb && $(readlink /usr/local/bin/sb) == /usr/local/bin/sbm ]]; then
        rm -f -- /usr/local/bin/sb
    fi
    rm -f /etc/systemd/system/sbm.service /usr/local/bin/sbm
    systemctl daemon-reload
    rm -f /opt/sbm/{manager.py,profilegen.py,diagnose.py,bbr.sh,sing-box}
    echo '已保留 /etc/sbm、sbm 系统账户与历史备份。重新安装前须手动核对残留。'
    ;;
 *)echo 'backup | update VERSION SHA256 | revert | uninstall';exit 2;;
esac
