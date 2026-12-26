#!/usr/bin/env bash
# One public entry point. Leave stdin attached to the SSH session for the menu.
set -euo pipefail
umask 077

main() {
    case "${1:-}" in
        -h|--help)
            echo 'bash sb.sh [--update-menu | --update-android | --resume | --no-menu]'
            return 0 ;;
        ''|--update-menu|--update-android|--resume|--no-menu) ;;
        *) echo '参数错误，请使用 --help' >&2; return 2 ;;
    esac
    if (( $# > 1 )); then echo '只接受一个安装选项' >&2; return 2; fi

    local -a elevate=()
    if (( EUID != 0 )); then
        command -v sudo >/dev/null || { echo '请用 root 运行，或先安装 sudo。' >&2; return 1; }
        elevate=(sudo --)
    fi
    local repo=ovslly/sing-box-manager
    local src archive f
    # Keep the directory name in scope for the EXIT trap, including installer failures.
    work=$(mktemp -d /tmp/sbm-install.XXXXXXXX)
    trap 'rm -rf -- "$work"' EXIT
    src="$work/source"
    archive="$work/source.tar.gz"
    mkdir "$src"
    echo "正在下载 $repo 的 main 分支…"
    if curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 2 --connect-timeout 10 --max-time 90 \
        "https://codeload.github.com/$repo/tar.gz/refs/heads/main" -o "$archive"; then
        tar -xzf "$archive" -C "$src" --strip-components=1 --no-same-owner --no-same-permissions
    elif command -v git >/dev/null; then
        echo '压缩包下载失败，改用 Git 下载同一仓库。' >&2
        GIT_TERMINAL_PROMPT=0 git clone --quiet --depth 1 --branch main "https://github.com/$repo.git" "$src"
    else
        echo '无法下载源码，请检查 GitHub 网络连接后重试。' >&2
        return 1
    fi
    for f in install.sh manager.py profilegen.py diagnose.py operations.py maintenance.sh bbr.sh sbm.service; do
        [[ -f "$src/$f" && ! -L "$src/$f" && -s "$src/$f" ]] || { echo "安装包文件异常 $f" >&2; return 1; }
    done
    bash -n "$src/install.sh"
    "${elevate[@]}" bash "$src/install.sh" "$@"
}

main "$@"
