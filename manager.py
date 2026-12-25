#!/usr/bin/python3
"""Personal Linux manager. A generation is immutable except for explicit diagnostics."""
from pathlib import Path
import argparse, fcntl, grp, json, os, shutil, socket, subprocess, sys, tempfile, time
from urllib.parse import urlsplit
import profilegen as p
import diagnose

ROOT=Path("/etc/sbm")
HERE=Path(__file__).resolve().parent
BIN=HERE/"sing-box"
CURRENT=ROOT/"current"
HISTORY=ROOT/"versions"

def run(*args,**kw):
    return subprocess.run(list(map(str,args)),check=True,**kw)

def dump(f,data):
    f.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

def check(f):
    run(BIN,"check","-c",f,timeout=25)

def generate(d,st,core=BIN):
    srv=d/"service"
    out=d/"export"
    srv.mkdir(exist_ok=True)
    out.mkdir()
    dump(d/"state.json",st)
    server,node=p.render(st,srv)
    dump(srv/"server.json",server)
    run(core,"check","-c",srv/"server.json",timeout=25)
    for platform in ("android","desktop","apple"):
        cfg=p.client(node,platform,st.get("split",True))
        dump(out/(platform+".json"),cfg)
        run(core,"check","-c",out/(platform+".json"),timeout=25)
    android=json.loads((out/"android.json").read_text(encoding="utf8"))
    codes={"Android QRS":p.frames("SBM-"+st["kind"],android)}
    if "pin" not in st or st["kind"]=="hysteria2":
        u=p.link(st)
        p.verify(st,u,node)
        codes["通用节点"]=[u]
        (out/"node.txt").write_text(u,encoding="utf8")
    else:
        print("该自签节点只导出完整配置，通用分享请使用受信证书。")
    if st.get("url"):
        link=p.remote(st["url"],"SBM-"+st["kind"])
        codes["官方远程配置"]=[link]
        (out/"remote.txt").write_text(link,encoding="utf8")
    (out/"scan.html").write_text(p.qrhtml(codes),encoding="utf8")

def service_ready(d):
    gid=grp.getgrnam("sbm").gr_gid
    for f in (ROOT,HISTORY,d,d/"service"):
        os.chown(f,0,gid);f.chmod(0o750)
    for f in (d/"service").iterdir():
        os.chown(f,0,gid);f.chmod(0o640)
    run("runuser","-u","sbm","--",BIN,"check","-c",d/"service/server.json",cwd="/",timeout=25)

def swap(name,d):
    tmp=ROOT/(".new-"+name)
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(d,target_is_directory=True)
    os.replace(tmp,ROOT/name)

def enable(d):
    p.valid(d.is_dir() and d.parent==HISTORY,"无可用版本")
    service_ready(d)
    old=CURRENT.resolve() if CURRENT.is_symlink() else None
    active=subprocess.run(["systemctl","is-active","--quiet","sbm.service"]).returncode==0
    swap("current",d)
    try:
        run("systemctl","restart","sbm.service",timeout=35)
        time.sleep(2)
        run("systemctl","is-active","--quiet","sbm.service")
        run("systemctl","enable","sbm.service")
    except BaseException:
        subprocess.run(["systemctl","stop","sbm.service"])
        if old:
            swap("current",old)
            if active:run("systemctl","start","sbm.service")
        else:CURRENT.unlink()
        raise
    if old and old!=d:swap("previous",old)
    print("已启用",d.name,"。导出目录",CURRENT/"export")
    print("用 SFTP 下载 scan.html 到电脑，离线打开后扫码。")

def state():
    p.valid(CURRENT.is_symlink(),"还没有安装节点")
    return json.loads((CURRENT/"state.json").read_text(encoding="utf8"))

def askport(default):
    port=int(input(f"监听端口 [{default}] > ") or default)
    p.valid(1<=port<=65535,"无效端口")
    return port

def choose_host():
    candidates=input("输入 1–8 个候选域名，以空格分隔，使用本机网络测试 > ").split()
    result=diagnose.rank(candidates)
    p.valid(result,"没有合格目标，保留原配置")
    chosen=input("目标域名 [回车采用握手中位耗时最短项] > ").strip() or result[0][2]
    p.valid(chosen in [r[2] for r in result],"请选择已测试的域名")
    return chosen

def setup(kind=None,change=None):
    previous=state() if CURRENT.is_symlink() else {}
    if kind:
        if previous:
            print("当前协议",previous["kind"],"。新版本将替换当前节点，旧客户端可能失效。")
            p.valid(input("输入 REPLACE 继续 > ")=="REPLACE","已取消")
        addr=p.host(input("VPS 公网 IP 或可解析域名 > ").strip())
        port=askport(443)
        sni=choose_host() if kind=="vless" else input("TLS 域名 [回车使用服务器地址] > ").strip() or addr
        st=p.create(kind,addr,port,sni,BIN)
        st["split"]=input("默认国内直连，输入 g 使用全局代理 > ")!="g"
    else:
        st=previous.copy()
        kind=st["kind"]
        if change=="port":st["port"]=askport(st["port"])
        elif change=="target":
            p.valid(kind=="vless","仅适用 REALITY")
            st["sni"]=choose_host()
        elif change=="mode":st["split"]=not st["split"]
        elif change=="reset":
            p.valid(input("旧凭据将失效。输入 RESET > ")=="RESET","已取消")
            st.update(p.create(kind,st["addr"],st["port"],st["sni"],BIN))
        elif change=="url":
            from getpass import getpass
            st["url"]=getpass("已自行托管 android.json 的 HTTPS 地址，留空关闭 > ").strip()
            if st["url"]:p.remote(st["url"],"SBM")
        elif change=="cert":p.valid(kind!="vless","REALITY 不需要自有证书")
        else:raise ValueError("未知操作")
    udp=kind in ("tuic","hysteria2")
    if st["port"]!=previous.get("port") or udp!=(previous.get("kind") in ("tuic","hysteria2")):
        with socket.socket(socket.AF_INET6,socket.SOCK_DGRAM if udp else socket.SOCK_STREAM) as s:
            s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,0)
            s.bind(("::",st["port"]))
    d=Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"),dir=HISTORY))
    try:
        srv=d/"service";srv.mkdir()
        if kind!="vless":
            if change and change!="cert":
                for x in ("cert.pem","key.pem"):shutil.copyfile(CURRENT/"service"/x,srv/x)
            else:
                crt=input("已有受信 fullchain PEM 绝对路径，留空生成自签证书 > ").strip()
                pair=None
                if crt:
                    key=input("私钥 PEM 绝对路径 > ").strip()
                    p.valid(all(Path(f).is_absolute() and Path(f).is_file() for f in (crt,key)),"文件无效")
                    pair=(crt,key)
                p.certificate(srv,st,pair)
        generate(d,st)
        print(kind,st["port"],"UDP" if udp else "TCP","国内直连" if st["split"] else "全局")
        if st.get("url"):print("远程文件需要自行同步。重置凭据不会撤销原托管链接。")
        p.valid(input("输入 y 启用，其他键取消 > ").lower()=="y","已取消")
        enable(d)
    except BaseException:
        if CURRENT.resolve()!=d:shutil.rmtree(d)
        raise

def audit_url():
    import urllib.request
    url=state().get("url")
    p.valid(url,"未设置远程配置")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args): return None
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with opener.open(url,timeout=10) as r:content=json.loads(r.read(2097152))
    except Exception:raise ValueError("远程验证失败，请检查 HTTPS 托管") from None
    p.valid(content==json.loads((CURRENT/"export/android.json").read_text()),"远程与本地不一致，请先同步文件")
    print("远程内容与本地完全一致")

def main():
    p.valid(os.geteuid()==0,"请以 root 运行")
    os.umask(0o077)
    HISTORY.mkdir(parents=True,exist_ok=True)
    lock=(ROOT/".lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    print("SBM  |  每次仅启用一个协议")
    if CURRENT.is_symlink():
        st=state()
        print("当前",st["kind"],st["port"],"国内直连" if st["split"] else "全局")
    print(""" 1 VLESS REALITY Vision    2 Hysteria2     3 TUIC     4 AnyTLS
 5 查看导出文件             6 修改端口       7 重置凭据   8 目标优选
 9 切换国内直连 / 全局     10 更换证书      11 绑定或取消 HTTPS 地址
12 校验远程配置            13 VPS UDP 测试  14 服务与日志
15 回滚上一版              16 BBR + FQ     17 停用     18 启动
19 校验本地配置            20 显示二维码    0 退出""")
    key=input("选择 > ").strip()
    if key in ("1","2","3","4"):setup(p.TYPES[int(key)-1])
    elif key=="5":
        state()
        for f in sorted((CURRENT/"export").iterdir()):print(f)
    elif key in ("6","7","8","9","10","11"):setup(change=["port","reset","target","mode","cert","url"][int(key)-6])
    elif key=="12":audit_url()
    elif key=="13":diagnose.probe(None,None)
    elif key=="14":
        subprocess.run(["systemctl","is-active","sbm.service"])
        run("journalctl","-u","sbm.service","-n","30","--no-pager")
    elif key=="15":enable((ROOT/"previous").resolve())
    elif key=="16":run("bash",HERE/"bbr.sh")
    elif key=="17":run("systemctl","disable","--now","sbm.service")
    elif key=="18":state();run("systemctl","enable","--now","sbm.service")
    elif key=="19":
        state();check(CURRENT/"service/server.json")
        for f in (CURRENT/"export").glob("*.json"):check(f)
        print("内核检查通过")
    elif key=="20":
        import qrcode
        target="remote" if input("输入 1 显示官方远程码，2 显示通用节点码 > ")=="1" else "node"
        if target=="remote":audit_url()
        f=CURRENT/"export"/(target+".txt")
        p.valid(f.exists(),"无此链接。请使用 scan.html 离线扫码")
        qr=qrcode.QRCode();qr.add_data(f.read_text());qr.print_ascii(invert=True)
    else:p.valid(key=="0","无效菜单项")

if __name__=="__main__":
    try:main()
    except (ValueError, OSError, subprocess.SubprocessError,EOFError,KeyboardInterrupt) as e:
        print("操作未完成",str(e),file=sys.stderr)
        sys.exit(1)
