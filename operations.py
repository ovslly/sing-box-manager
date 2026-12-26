"""Maintenance of the dedicated /opt/sbm installation. Never manages another sing-box unit."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

APP=Path("/opt/sbm")
BASE=Path("/etc/sbm")
BACK=Path("/var/backups/sbm")
UNIT=Path("/etc/systemd/system/sbm.service")
CMD=Path("/usr/local/bin/sbm")
ALIAS=CMD.with_name("sb")
SOURCE=Path(__file__).resolve().parent
REPO="https://github.com/ovslly/sing-box-manager.git"
CODE=("profilegen.py","diagnose.py","bbr.sh","operations.py","maintenance.sh","manager.py")
CORE="sing-box"
MANIFEST=".sbm-manifest.json"
LEGACY={
    "manager.py": [
        "09f2f6b1340d006385adcefbdfd4d990b6c82a06",
        "ef030ecc9e20acee1f375349ac9fa022e880207d",
        "ed2be80f3783b6e9bf176e708f38b2c07babc722",
        "0e646d686785bcef6eeae1557410cc8b2ec92ebb",
        "698940288567731d77319cdd4d7d1e3277300500"
    ],
    "profilegen.py": [
        "d64c6083b459053c6e2c256afac77fcc1d4c1bd8",
        "bab0bb6c52640693c50f8b150a0391baa7361d04"
    ],
    "diagnose.py": [
        "49836f4a9852cab030d1398f130374bae91e17be"
    ],
    "bbr.sh": [
        "deae626ca4c89778d0bc8a30321a8d3a86acbb63"
    ]
}
WRAPPER='#!/bin/sh\ncd /opt/sbm && exec /usr/bin/python3 -E -s /opt/sbm/manager.py "$@"\n'

def require(condition,message):
    if not condition:raise ValueError(message)

def run(*args,**kw):
    return subprocess.run(list(map(str,args)),check=True,**kw)

def checksum(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def regular(f):
    return f.is_file() and not f.is_symlink()

def check_install():
    require(all(d.is_dir() and not d.is_symlink() for d in (APP,BASE)),"安装目录异常")
    require(regular(CMD) and CMD.read_text()==WRAPPER,"sbm 启动命令已被修改，停止操作")
    require(regular(UNIT) and "ExecStart=/opt/sbm/sing-box run -c /etc/sbm/current/service/server.json" in UNIT.read_text().splitlines(),"服务不属于 SBM")
    require(regular(APP/CORE),"核心缺失")
    if (APP/MANIFEST).exists():
        expected=json.loads((APP/MANIFEST).read_text())
        for name in (*CODE,CORE):
            require(regular(APP/name) and checksum(APP/name)==expected.get(name),f"{name} 与安装记录不同，已停止覆盖")
    else:
        # Git blob IDs identify shipped 0.1.4–0.1.8 files, not downloaded releases.
        for name,ids in LEGACY.items():
            require(regular(APP/name),"缺少旧版程序")
            data=(APP/name).read_bytes()
            oid=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
            require(oid in ids,f"旧版本 {name} 已被修改，已停止覆盖")
        require(not any((APP/n).exists() for n in ("operations.py","maintenance.sh")),"检测到未知维护文件")

def record():
    contents={name:checksum(APP/name) for name in (*CODE,CORE)}
    with tempfile.NamedTemporaryFile("w",dir=APP,delete=False) as f:
        json.dump(contents,f)
    os.replace(f.name,APP/MANIFEST)

def snapshot():
    BACK.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(not BACK.is_symlink(),"备份目录异常")
    BACK.chmod(0o700)
    fd,name=tempfile.mkstemp(prefix=time.strftime("sbm-%Y%m%d-%H%M%S-"),suffix=".tar.gz",dir=BACK)
    os.close(fd)
    try:
        run("tar","-C","/","-czf",name,*[str(p).lstrip("/") for p in (BASE,APP,UNIT,CMD)])
        run("tar","-tzf",name,stdout=subprocess.DEVNULL)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    print("已备份，含历史凭据，仅限 root 读取",name,flush=True)
    return Path(name)

def verify(core):
    run(core,"version",timeout=15)
    current=BASE/"current"
    if current.is_symlink() or current.exists():
        require(current.is_symlink() and current.resolve().parent==BASE/"versions","节点目录异常")
        for path in [current/"service/server.json",*sorted((current/"export").glob("*.json"))]:
            run(core,"check","-c",path,timeout=25)

def restart():
    run("systemctl","restart","sbm.service",timeout=40)
    time.sleep(3)
    run("systemctl","is-active","--quiet","sbm.service")

def copy_atomic(source,target):
    with tempfile.TemporaryDirectory(dir=target.parent) as d:
        temp=Path(d)/"next"
        shutil.copyfile(source,temp)
        temp.chmod(0o755 if target.name==CORE else 0o644)
        os.replace(temp,target)

def upgrade(source,with_core=False,only_core=False):
    """Stage everything before publishing. Keep the old program for one-step undo."""
    check_install()
    files=(CORE,) if only_core else CODE+((CORE,) if with_core else ())
    with tempfile.TemporaryDirectory(dir=APP.parent) as d:
        stage=Path(d)
        for name in files:
            require(regular(source/name),f"缺少程序文件 {name}")
            copy_atomic(source/name,stage/name)
        if not only_core:
            for file in stage.glob("*.sh"):run("bash","-n",file)
            run("/usr/bin/python3","-I","-m","py_compile",*stage.glob("*.py"))
            run("/usr/bin/python3","-EsB",stage/"manager.py","help",stdout=subprocess.DEVNULL)
        changed=[n for n in files if not (APP/n).exists() or checksum(stage/n)!=checksum(APP/n)]
        if not changed:
            print("已经是相同版本，保留上次回退点。")
            return
        verify(stage/CORE if CORE in files else APP/CORE)
        active=CORE in changed and subprocess.run(["systemctl","is-active","--quiet","sbm.service"]).returncode==0
        snapshot()
        save=Path(tempfile.mkdtemp(dir=BACK,prefix="program-"))
        for name in (*CODE,CORE):
            # Keep the new maintenance entry points when reverting to a legacy menu.
            old=APP/name if regular(APP/name) else stage/name
            copy_atomic(old,save/name)
        previous=BACK/"previous-program"
        marker=BACK/(".previous-"+save.name)
        marker.write_text(save.name+"\n",encoding="ascii")
        try:
            for name in changed:copy_atomic(stage/name,APP/name)
            record()
            if active:restart()
            os.replace(marker,previous)
        except BaseException:
            marker.unlink(missing_ok=True)
            for name in changed:copy_atomic(save/name,APP/name)
            record()
            if active:restart()
            print("未完成升级，已恢复原程序。",file=sys.stderr)
            raise
        print("更新完成。节点、端口和凭据未变。", "核心已重启。" if active else "未重启服务。")

def revert():
    source=BACK/"previous-program"
    require(regular(source),"无可用程序回退点")
    name=source.read_text(encoding="ascii").strip()
    require(re.fullmatch(r"program-[a-zA-Z0-9_-]+",name),"回退标记无效")
    source=BACK/name
    require(source.is_dir() and not source.is_symlink(),"回退文件缺失")
    require(input("输入 REVERT 回退到上一次程序版本，核心有变化时会重启运行中的服务 > ")=="REVERT","已取消")
    upgrade(source,with_core=True)

def core_update(args):
    if not args:
        args=[input("输入官方稳定版版本号（如 1.14.11）> ").strip(),input("输入对应 Linux 压缩包的官方 SHA256 > ").strip()]
    require(len(args)==2 and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",args[0]) and re.fullmatch(r"[a-fA-F0-9]{64}",args[1]),"需要稳定版版本号及官方压缩包 SHA256")
    arch={"x86_64":"amd64","aarch64":"arm64","arm64":"arm64"}.get(platform.machine())
    require(arch,"架构不支持")
    ver=args[0]
    name=f"sing-box-{ver}-linux-{arch}"
    with tempfile.TemporaryDirectory(dir=APP.parent) as d:
        d=Path(d)
        pkg=d/"pkg"
        run("curl","-q","--proto","=https","--proto-redir","=https","-fsSL","--max-time","180","-o",pkg,
            f"https://github.com/SagerNet/sing-box/releases/download/v{ver}/{name}.tar.gz")
        require(checksum(pkg)==args[1].lower(),"官方包校验失败，未安装")
        run("tar","-xzf",pkg,"-C",d,name+"/sing-box")
        upgrade(d/name,only_core=True)

def update_script():
    print("从",REPO,"读取 main。只更新管理脚本，不修改当前导出。")
    with tempfile.TemporaryDirectory() as d:
        src=Path(d)/"repo"
        run("git","clone","--quiet","--depth","1","--branch","main",REPO,src,timeout=120)
        run("git","-C",src,"log","-1","--format=%h %s")
        require(input("输入 UPDATE 安装上方版本 > ")=="UPDATE","已取消")
        upgrade(src)
        print("需要新版安卓模板时，执行 sudo sbm refresh-android 并重新导入。")

def uninstall():
    check_install()
    require(not (BASE/"pre-bbr.conf").exists(),"请先用菜单 16 → 2 恢复 SBM 的 BBR 设置，再卸载")
    print("仅卸载 sbm.service 和管理程序。保留 /etc/sbm、sbm 账户、系统依赖和备份。")
    require(input("输入 REMOVE 确认卸载，直接回车取消 > ")=="REMOVE","已取消")
    snapshot()
    run("systemctl","disable","--now","sbm.service")
    if ALIAS.is_symlink() and os.readlink(ALIAS)==str(CMD):
        ALIAS.unlink()
    CMD.unlink()
    UNIT.unlink()
    run("systemctl","daemon-reload")
    for name in (*CODE,CORE,MANIFEST,"manager.py.previous","profilegen.py.previous"):
        (APP/name).unlink(missing_ok=True)
    cache=APP/"__pycache__"
    if cache.is_dir() and not cache.is_symlink():
        for n in CODE:
            if n.endswith(".py"):
                for f in cache.glob(n[:-3]+".cpython-*.pyc"):f.unlink()
        if not any(cache.iterdir()):cache.rmdir()
    if not any(APP.iterdir()):APP.rmdir()
    (BASE/".retained").write_text("SBM\n")
    print("已卸载。需要恢复时在新版仓库运行 sudo bash install.sh --resume，核对配置后选 18 启动。")

def main(args):
    import fcntl
    require(os.geteuid()==0,"请使用 sudo")
    os.umask(0o077)
    require(BASE.is_dir() and not BASE.is_symlink(),"未找到 SBM 配置目录")
    with (BASE/".lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise ValueError("请先退出另一个 SBM 菜单") from None
        if args==["record"]:record()
        elif args==["migrate"]:upgrade(SOURCE)
        elif args==["backup"]:snapshot()
        elif args==["update"]:update_script()
        elif args and args[0] in ("core","update"):core_update(args[1:])
        elif args==["revert"]:revert()
        elif args==["uninstall"]:uninstall()
        else:raise ValueError("可用操作 backup / update / core VERSION SHA256 / revert / uninstall")

if __name__=="__main__":
    try:main(sys.argv[1:])
    except (ValueError,OSError,subprocess.SubprocessError,EOFError,KeyboardInterrupt) as exc:
        print("操作未完成",str(exc) or "已取消",file=sys.stderr)
        sys.exit(1)
