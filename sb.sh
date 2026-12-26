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
    local ref=bc5b57ce6216a4376f9b48639f50fbb16306195e
    # Keep the directory name in scope for the EXIT trap, including installer failures.
    work=$(mktemp -d /tmp/sbm-install.XXXXXXXX)
    trap 'rm -rf -- "$work"' EXIT
    src="$work/source"
    archive="$work/source.tar.gz"
    mkdir "$src"
    echo "正在下载 $repo v0.3.0 ($ref)…"
    if curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 2 --connect-timeout 10 --max-time 90 \
        "https://codeload.github.com/$repo/tar.gz/$ref" -o "$archive"; then
        tar -xzf "$archive" -C "$src" --strip-components=1 --no-same-owner --no-same-permissions
    elif command -v git >/dev/null; then
        echo '压缩包下载失败，改用 Git 下载同一仓库。' >&2
        git -C "$src" init --quiet
        GIT_TERMINAL_PROMPT=0 git -C "$src" fetch --quiet --depth 1 "https://github.com/$repo.git" "$ref"
        git -C "$src" checkout --quiet --detach FETCH_HEAD
    else
        echo '无法下载源码，请检查 GitHub 网络连接后重试。' >&2
        return 1
    fi
    for f in install.sh manager.py profilegen.py diagnose.py operations.py maintenance.sh bbr.sh sbm.service; do
        [[ -f "$src/$f" && ! -L "$src/$f" && -s "$src/$f" ]] || { echo "安装包文件异常 $f" >&2; return 1; }
    done
    (cd "$src" && sha256sum --check --strict - <<'SHA256'
b54d94af79bd715358cb23ffe95820ddcd23f88f4985c767e3706ebea34ae8cb  install.sh
3ad5c5ab6c1b5a6b6317c0586031ce3c06031e06ee0d6e6a355117213807a413  manager.py
e731da7ca6ff4243a69feda5adb93151a1790353847030efb5942a2922adf38e  profilegen.py
054dd77b40b0e26fdec4f3976286702fc25773837c7a1ac56dd46ef0ad01d2f6  diagnose.py
2e327f29d8b5a07912a5e7b26fce208a6133aeca63ccedc23ea015df0c7867c3  operations.py
3cbe15883406c4972b0c80c057cbaafd05fa7ac35d3521c30cf4c91bf0ee8381  maintenance.sh
6ecda847520a4d98b887d88d3a1da70a48b6c99a91b7366579ed8eb6602e4269  bbr.sh
81c301a3144901a8ba7da6823d8dc328aa5ce4dfc37c0e7ad82c873cea37116f  sbm.service
SHA256
    ) || { echo "程序文件校验失败，已取消安装。" >&2; return 1; }
    bash -n "$src/install.sh"
    "${elevate[@]}" bash "$src/install.sh" "$@"
}

main "$@"
