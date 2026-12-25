#!/usr/bin/env bash
set -euo pipefail
umask 077
backup=/etc/sbm/pre-bbr.conf
file=/etc/sysctl.d/90-sbm-bbr.conf
tcp=net.ipv4.tcp_congestion_control
queue=net.core.default_qdisc
status(){
    sysctl "$tcp" "$queue" net.ipv4.tcp_available_congestion_control net.core.rmem_max net.core.wmem_max
    tc qdisc show
}
status
echo '更改影响整台服务器的 TCP 与默认队列。不会替换现有网卡队列，重启后请再次核对。'
read -rp '1 启用 BBR + FQ / 2 恢复 / 回车结束 > ' choice
case "$choice" in
1)
    [[ ! -e $backup && ! -e $file ]] || { echo '已有备份或同名配置，拒绝覆盖';exit 1; }
    modprobe tcp_bbr 2>/dev/null || true
    modprobe sch_fq 2>/dev/null || true
    sysctl -n net.ipv4.tcp_available_congestion_control | grep -qw bbr || { echo '当前系统不支持 BBR';exit 1; }
    sysctl "$tcp" "$queue" > "$backup"
    rollback(){
        sysctl -p "$backup" && rm -f "$file" "$backup"
    }
    trap rollback ERR
    printf '%s = bbr\n%s = fq\n' "$tcp" "$queue" > "$file"
    sysctl -p "$file"
    [[ $(sysctl -n "$tcp") == bbr ]]
    [[ $(sysctl -n "$queue") == fq ]]
    trap - ERR
    ;;
2)
    [[ -s $backup && -f $file ]] || { echo '没有本工具生成的可恢复记录';exit 1; }
    sysctl -p "$backup"
    rm -f "$file" "$backup"
    ;;
*) exit 0;;
esac
status
