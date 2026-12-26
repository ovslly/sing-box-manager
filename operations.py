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
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,APP/MANIFEST)

def snapshot(auto=False):
    BACK.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(not BACK.is_symlink(),"备份目录异常")
    BACK.chmod(0o700)
    fd,name=tempfile.mkstemp(prefix=time.strftime(("auto-" if auto else "sbm-")+"%Y%m%d-%H%M%S-"),suffix=".tar.gz",dir=BACK)
    os.close(fd)
    try:
        run("tar","-C","/","-czf",name,*[str(p).lstrip("/") for p in (BASE,APP,UNIT,CMD)])
        run("tar","-tzf",name,stdout=subprocess.DEVNULL)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    print("已备份，含历史凭据，仅限 root 读取",name,flush=True)
    return Path(name)

def prune():
    """Only prune snapshots created for automatic upgrades. Never manual backups."""
    files=[f for f in BACK.glob("auto-*.tar.gz") if regular(f) and
           re.fullmatch(r"auto-[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}\.tar\.gz",f.name)]
    for f in sorted(files,key=lambda f:f.stat().st_mtime_ns,reverse=True)[5:]:
        f.unlink()
    # Only retire previous, explicitly marked rollback sets, not arbitrary directories.
    prev=BACK/"previous-program"
    keep=prev.read_text().strip() if regular(prev) else ""
    for d in BACK.glob("program-*"):
        if d.is_symlink() or not d.is_dir() or d.name==keep or not regular(d/".managed"):continue
        if (d/".managed").read_bytes()!=b"SBM-0.3":continue
        for name in (*CODE,CORE,".managed"):
            if regular(d/name):(d/name).unlink()
        if not any(d.iterdir()):d.rmdir()

def sync_dir(d):
    if os.name!="posix":return
    fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

def begin_upgrade(save,active):
    journal=BACK/".pending"
    require(not journal.exists(),"存在未完成的升级")
    old=BACK/"previous-program"
    previous=old.read_text().strip() if regular(old) else ""
    hashes={name:checksum(save/name) for name in (*CODE,CORE)}
    for name in hashes:
        with (save/name).open("r+b") as f:os.fsync(f.fileno())
    sync_dir(save)
    with tempfile.NamedTemporaryFile("w",dir=BACK,delete=False) as f:
        json.dump(dict(folder=save.name,active=active,hashes=hashes,previous=previous),f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,journal)
    sync_dir(BACK)

def recover():
    journal=BACK/".pending"
    if not journal.exists():return False
    require(regular(journal) and not BACK.is_symlink(),"恢复记录异常")
    j=json.loads(journal.read_bytes())
    require(re.fullmatch(r"program-[a-zA-Z0-9_-]+",j["folder"]),"回退目录异常")
    save=BACK/j["folder"]
    require(save.is_dir() and not save.is_symlink() and APP.is_dir() and not APP.is_symlink(),"回退目录无效")
    for name in (*CODE,CORE):
        require(regular(save/name) and checksum(save/name)==j["hashes"].get(name),"原程序备份校验失败，请从完整归档恢复")
    for name in (*CODE,CORE):copy_atomic(save/name,APP/name)
    record()
    sync_dir(APP)
    if j["active"]:restart()
    prev=BACK/"previous-program"
    if j["previous"]:
        with tempfile.NamedTemporaryFile("w",dir=BACK,delete=False) as f:f.write(j["previous"]+"\n")
        os.replace(f.name,prev)
    else:prev.unlink(missing_ok=True)
    journal.unlink()
    sync_dir(BACK)
    print("已恢复未完成升级前的程序，节点和凭据未变。",file=sys.stderr)
    return True

def listener_ready():
    cfg=json.loads((BASE/"current/service/server.json").read_bytes())
    inbound=cfg["inbounds"][0]
    flag="-lunp" if inbound["type"] in ("hysteria2","tuic") else "-ltnp"
    pid=subprocess.check_output(["systemctl","show","-p","MainPID","--value","sbm.service"],
                                text=True,timeout=10).strip()
    require(pid.isdigit() and int(pid)>0,"无法确认服务进程")
    result=subprocess.check_output(["ss","-H",flag,"sport","=",str(inbound["listen_port"])],
                                   text=True,timeout=10)
    require("pid="+pid+"," in result,"服务进程没有监听配置端口")

def check_pending():
    require(not (BASE/"versions/.switch-pending").exists(),"节点切换中断，请先打开 sb 恢复")
    require(not (BASE/"current/.refresh-pending").exists(),"配置刷新中断，请先打开 sb 恢复")

def verify(core,program=None):
    run(core,"version",timeout=15)
    current=BASE/"current"
    if current.is_symlink() or current.exists():
        require(current.is_symlink() and current.resolve().parent==BASE/"versions","节点目录异常")
        require(regular(current/"state.json"),"原节点状态缺失，停止更新")
        run(core,"check","-c",current/"service/server.json",timeout=25)
        # Server upgrades must not depend on parsing obsolete mobile dialects.
        for name in ("android","desktop","apple"):
            path=current/"export"/(name+".json")
            require(regular(path) and isinstance(json.loads(path.read_bytes()),dict),"客户端文件异常 "+name)
    program=program or APP
    doctor=program/"diagnose.py"
    if regular(doctor) and b"def preflight(" in doctor.read_bytes():
        run("/usr/bin/python3","-EsB",doctor,"--core",core,"--preflight",current/"state.json")

def restart():
    run("systemctl","restart","sbm.service",timeout=40)
    time.sleep(3)
    run("systemctl","is-active","--quiet","sbm.service",timeout=12)
    listener_ready()

def copy_atomic(source,target):
    with tempfile.TemporaryDirectory(dir=target.parent) as d:
        temp=Path(d)/"next"
        shutil.copyfile(source,temp)
        temp.chmod(0o755 if target.name==CORE else 0o644)
        with temp.open("r+b") as f:os.fsync(f.fileno())
        os.replace(temp,target)

def upgrade(source,with_core=False,only_core=False):
    """Stage everything before publishing. Keep the old program for one-step undo."""
    check_pending()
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
        verify(stage/CORE if CORE in files else APP/CORE,APP if only_core else stage)
        active=CORE in changed and subprocess.run(["systemctl","is-active","--quiet","sbm.service"]).returncode==0
        snapshot(auto=True)
        save=Path(tempfile.mkdtemp(dir=BACK,prefix="program-"))
        for name in (*CODE,CORE):
            # Keep the new maintenance entry points when reverting to a legacy menu.
            old=APP/name if regular(APP/name) else stage/name
            copy_atomic(old,save/name)
        (save/".managed").write_bytes(b"SBM-0.3")
        previous=BACK/"previous-program"
        marker=BACK/(".previous-"+save.name)
        marker.write_text(save.name+"\n",encoding="ascii")
        begin_upgrade(save,active)
        try:
            for name in changed:copy_atomic(stage/name,APP/name)
            record()
            if active:restart()
            sync_dir(APP)
            os.replace(marker,previous)
            (BACK/".pending").unlink()
        except BaseException:
            marker.unlink(missing_ok=True)
            recover()
            raise
        sync_dir(BACK)
        try:prune()
        except OSError as exc:print("历史备份清理未完成",exc,file=sys.stderr)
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
    check_pending()
    check_install()
    require(not (BASE/"pre-bbr.conf").exists(),"请先用菜单 16 → 2 恢复 SBM 的 BBR 设置，再卸载")
    print("仅卸载 sbm.service 和管理程序。保留 /etc/sbm、sbm 账户、系统依赖和备份。")
    require(input("输入 REMOVE 确认卸载，直接回车取消 > ")=="REMOVE","已取消")
    snapshot()
    (BASE/".retained-core").write_text(checksum(APP/CORE)+"\n")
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
        if args!=["record"] and recover():
            print("请重新执行原操作。")
            if args==["migrate"]:raise ValueError("已恢复原程序，请重新更新")
            return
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
