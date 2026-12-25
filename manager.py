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
        codes["通用节点（非官方安卓扫码）"]=[u]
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
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            show_links()
        except (OSError,ValueError):
            print("服务已启用，读取分享信息失败，请用菜单 5 检查。")

def show_links():
    state()
    out=CURRENT/"export"
    node=out/"node.txt"
    if node.is_file():
        section("节点链接")
        print("含登录凭据，请勿分享或截图。复制下一整行：")
        print(node.read_text(encoding="utf8").strip())
        print("通用链接不含分流规则。官方安卓请使用下方离线扫码。")
    else:
        print("当前节点没有通用链接，请用以下完整配置。")
    section("安卓完整配置")
    print("直接扫码：sudo sbm qr  或菜单 20 → 1（无需远程配置）")
    print("终端扫码卡住时：sudo sbm qr-file  导出静态二维码")
    print("导入文件",out/"android.json")
    print("离线扫码",out/"scan.html")
    print("用 SFTP 下载 scan.html 到电脑打开，再用手机扫码。")
    if (out/"remote.txt").is_file():
        print("已设置远程配置，菜单 20 → 2 可校验并显示远程码。")
    print("再次查看：sudo sbm link  或菜单 5")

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

LABELS={"vless":"VLESS + REALITY","hysteria2":"Hysteria2","tuic":"TUIC","anytls":"AnyTLS"}
TARGETS=("www.microsoft.com","www.apple.com","www.cloudflare.com")

def lookup_ip(url):
    return subprocess.check_output(["curl","-q","-4","-fsS","--noproxy","*",
        "--max-time","4","--max-filesize","128",url],text=True,timeout=6,
        stderr=subprocess.DEVNULL).strip()

def detect_ip():
    import ipaddress
    for url in ("https://api.ipify.org","https://ipv4.icanhazip.com"):
        try:
            ip=ipaddress.ip_address(lookup_ip(url))
            if ip.is_global and not ip.is_multicast and not ip.is_reserved:
                return str(ip)
        except (ValueError,OSError,subprocess.SubprocessError):
            continue

def address():
    while True:
        raw=input("手机连接的公网 IP 或已有域名（0 返回）> ").strip()
        p.valid(raw!="0","已返回")
        try:
            return p.host(raw)
        except ValueError:
            print("请填服务器地址，不要带 https:// 或端口。")

def defaults(kind):
    print("正在检测公网出口地址…")
    addr=detect_ip()
    if not addr:
        print("未能识别出口。可从云控制台复制公网 IP，无需购买域名。")
        addr=address()
    print("手机连接地址",addr,"（若与云控制台不符，请取消并选 21）")
    sni=addr
    if kind=="vless":
        print("自动选择 REALITY 握手目标，无需自有域名或证书。")
        print("候选",*TARGETS)
        rows=diagnose.rank(TARGETS)
        p.valid(rows,"候选均未通过，请检查 VPS 网络或用 21 指定候选。未启用节点。")
        sni=rows[0][2]
    return addr,443,sni,True

def setup(kind=None,change=None,manual=False):
    previous=state() if CURRENT.is_symlink() else {}
    if kind:
        if previous:
            print("当前协议",previous["kind"],"。新版本将替换当前节点，旧客户端可能失效。")
            p.valid(input("输入 REPLACE 继续 > ")=="REPLACE","已取消")
        if manual:
            addr=address()
            port=askport(443)
            sni=choose_host() if kind=="vless" else input("证书域名 [回车使用连接地址] > ").strip() or addr
            split=input("默认国内直连，输入 g 使用全局代理 > ")!="g"
        else:
            addr,port,sni,split=defaults(kind)
        st=p.create(kind,addr,port,sni,BIN)
        st["split"]=split
    else:
        p.valid(previous,"请先选择 1 至 4 建立节点")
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
            try:s.bind(("::",st["port"]))
            except OSError as exc:
                raise ValueError(f"无法监听端口 {st['port']}，请检查占用或选 21 自定义端口。") from exc
    d=Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"),dir=HISTORY))
    try:
        srv=d/"service";srv.mkdir()
        if kind!="vless":
            if change and change!="cert":
                for x in ("cert.pem","key.pem"):shutil.copyfile(CURRENT/"service"/x,srv/x)
            else:
                crt=input("已有受信 fullchain PEM 绝对路径，留空生成自签证书 > ").strip() if manual or change=="cert" else ""
                pair=None
                if crt:
                    key=input("私钥 PEM 绝对路径 > ").strip()
                    p.valid(all(Path(f).is_absolute() and Path(f).is_file() for f in (crt,key)),"文件无效")
                    pair=(crt,key)
                p.certificate(srv,st,pair)
        generate(d,st)
        section("确认节点")
        print("协议",LABELS[kind])
        print("连接地址",st["addr"],"  端口",st["port"],"UDP" if udp else "TCP")
        if kind=="vless":print("握手目标",st["sni"],"（无需解析到 VPS）")
        else:print("证书","自签，使用导出的完整配置" if "pin" in st else "已有证书")
        print("分流","国内直连，海外走 VPS" if st["split"] else "全局代理")
        print("请确认云安全组与系统防火墙允许上述端口。")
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

def paint(value,code):
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.getenv("TERM")!="dumb":
        return f"\033[{code}m{value}\033[0m"
    return value

def section(title):
    bar=paint("-"*14,"31")
    print(bar,paint(title,"1;36"),bar)

def menu():
    print(paint("\n sing-box 管理脚本    v0.1.5","1;36"))
    if CURRENT.is_symlink():
        st=state()
        active=subprocess.run(["systemctl","is-active","--quiet","sbm.service"]).returncode==0
        print(" 状态",paint("运行中","32") if active else paint("未运行","31"),
              LABELS[st["kind"]],st["port"],"国内直连" if st["split"] else "全局")
    else:
        print(" 状态  尚未配置节点")
    groups=[
        ("安装节点",[(1,"一键无域名 REALITY · VLESS + Vision"),(2,"一键 Hysteria2 · HY2"),(3,"一键 TUIC"),(4,"一键 AnyTLS"),(21,"自定义安装 · 地址、端口、域名、证书")]),
        ("节点管理",[(5,"查看节点链接与安卓配置"),(20,"安卓离线扫码 / 远程码 / 节点码"),(6,"修改端口"),(7,"重置凭据"),(8,"更换 REALITY 握手目标"),(9,"切换国内直连 / 全局"),(10,"更换 TLS 证书")]),
        ("订阅管理",[(11,"设置或取消远程配置地址"),(12,"校验远程配置")]),
        ("工具管理",[(13,"检测 VPS 的 UDP 连通性"),(16,"BBR + FQ 管理"),(19,"校验本地配置")]),
        ("服务管理",[(14,"服务状态与日志"),(15,"回滚上一个节点版本"),(17,"停用服务"),(18,"启动服务"),(0,"退出")])]
    for title,items in groups:
        section(title)
        for n,label in items:
            print(paint(f"{n:2}.","33"),label)
    print(paint("-"*38,"31"))

def qr_lines(grid):
    # A monospace cell is roughly twice as high as it is wide.
    rows=list(grid)+[[False]*len(grid)]
    return ["".join(" ▄▀█"[2*int(top)+int(bottom)] for top,bottom in zip(rows[i],rows[i+1]))
            for i in range(0,len(grid),2)]

def repair_frames(values):
    """Degree-two QRS blocks. A known neighbour can recover a missing block."""
    import base64,struct
    raw=[base64.b64decode(v) for v in values]
    result=[]
    for i in range(len(raw)-1):
        data=bytes(a^b for a,b in zip(raw[i][20:],raw[i+1][20:]))
        packet=struct.pack("<3I",2,i,i+1)+raw[i][8:20]+data
        result.append(base64.b64encode(packet).decode("ascii"))
    return result

def static_frame(name,cfg):
    import base64,struct
    # QR version 40-M fits 2331 bytes including base64 and the QRS header.
    frames=p.frames(name,cfg,chunk=1726)
    p.valid(len(frames)==1,"配置超出静态码容量，请使用 sudo sbm qr 或导入 android.json。")
    raw=base64.b64decode(frames[0])
    size=struct.unpack_from("<I",raw,12)[0]
    return base64.b64encode(raw[:20+size]).decode("ascii")

def qr_file():
    st=state()
    cfg=json.loads((CURRENT/"export/android.json").read_text(encoding="utf8"))
    value=static_frame("SBM-"+st["kind"],cfg)
    grid=p.matrix(value)
    size=len(grid)
    path="".join(f"M{x} {y}h1v1h-1z" for y,row in enumerate(grid) for x,v in enumerate(row) if v)
    svg=(f'<svg xmlns="http://www.w3.org/2000/svg" width="{size*6}" height="{size*6}" '
         f'viewBox="0 0 {size} {size}" shape-rendering="crispEdges">'
         '<rect width="100%" height="100%" fill="white"/>'
         f'<path fill="black" d="{path}"/></svg>')
    fd,filename=tempfile.mkstemp(prefix="sbm-android-",suffix=".svg",dir="/tmp")
    try:
        with os.fdopen(fd,"w",encoding="ascii") as out:
            out.write(svg)
            out.flush()
            if "SUDO_UID" in os.environ:
                os.fchown(out.fileno(),int(os.environ["SUDO_UID"]),-1)
    except BaseException:
        Path(filename).unlink(missing_ok=True)
        raise
    print("完整配置静态码（含密钥，请勿分享）")
    print(filename)
    print("用 SFTP 下载到电脑，浏览器打开并缩放至完整显示。扫码后删除两端副本。")

def terminal_frames(name,cfg,cols,rows):
    for chunk in (84,66,42,24,16):
        values=p.frames(name,cfg,chunk=chunk)
        side=len(p.matrix("a"*(len(values[0])+8)))
        if side<cols and (side+1)//2+2<=rows:
            return values
    raise ValueError("窗口太小，请放大 FinalShell 或使用 sudo sbm qr-file。")

def android_qrs():
    import select
    st=state()
    p.valid(sys.stdin.isatty() and sys.stdout.isatty() and os.getenv("TERM")!="dumb",
            "请在交互终端运行 sudo sbm qr，或使用菜单 5 的 scan.html。")
    cfg=json.loads((CURRENT/"export/android.json").read_text(encoding="utf8"))
    cols,rows=shutil.get_terminal_size()
    values=terminal_frames("SBM-"+st["kind"],cfg,cols,rows)
    needed=len(values)
    width=len(p.matrix("a"*(len(values[0])+8)))
    values+=repair_frames(values)
    cache={}
    i=0
    print("\033[?1049h\033[?25l\033[2J",end="",flush=True)
    try:
        while True:
            if shutil.get_terminal_size()!=(cols,rows):
                print("\033[0m",end="")
                raise ValueError("窗口大小已改变，请重新扫码。")
            if i not in cache:
                grid=p.matrix(values[i])
                lines=qr_lines(grid)
                # Keep the white margin and the centre fixed for repair frames too.
                left=" "*((cols-width)//2)
                height=(width+1)//2
                pad=(height-len(lines))//2
                lines=[""]*pad+lines+[""]*(height-pad-len(lines))
                cache[i]="\n".join(left+"\033[30;107;38;2;0;0;0;48;2;255;255;255m"+line.center(width)+"\033[0m" for line in lines)
            kind="数据" if i<needed else "补帧"
            print(f"\033[H{kind} {i+1}/{len(values)}  回车退出\033[K\n"+cache[i],end="",flush=True)
            if select.select([sys.stdin],[],[],0.85)[0]:
                sys.stdin.readline()
                break
            i=(i+1)%len(values)
    finally:
        print("\033[0m\033[?25h\033[?1049l",end="",flush=True)

def qr_menu():
    st=state()
    print("1. 安卓 sing-box 离线扫码（推荐，无需域名）")
    print("2. 官方远程码（需已托管 HTTPS 配置）")
    print("3. 通用节点码（不适用于官方安卓扫码）")
    print("4. 导出安卓静态二维码（用电脑浏览器打开）")
    choice=input("请选择 [回车选 1，0 返回] > ").strip()
    if choice=="0":return
    if choice in ("","1"):
        android_qrs()
        return
    if choice=="4":
        qr_file()
        return
    p.valid(choice in ("2","3"),"无效选项")
    if choice=="2":
        p.valid(st.get("url"),"没有绑定 HTTPS 配置。安卓导入请选择 1，或运行 sudo sbm qr。")
        audit_url()
    f=CURRENT/"export"/("remote.txt" if choice=="2" else "node.txt")
    p.valid(f.exists(),"缺少此链接，请选择 1 导入完整配置。")
    import qrcode
    qr=qrcode.QRCode()
    qr.add_data(f.read_text(encoding="utf8"))
    qr.print_ascii(invert=True)

def dispatch(key):
    if key in ("1","2","3","4"):setup(p.TYPES[int(key)-1])
    elif key=="21":
        item=input("1 REALITY   2 HY2   3 TUIC   4 AnyTLS   0 返回 > ").strip()
        if item=="0":return
        p.valid(item in ("1","2","3","4"),"无效协议")
        setup(p.TYPES[int(item)-1],manual=True)
    elif key=="5":
        show_links()
        print("全部导出文件")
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
    elif key=="20":qr_menu()
    else:p.valid(key=="0","无效菜单项")

def main():
    p.valid(os.geteuid()==0,"请以 root 运行")
    os.umask(0o077)
    HISTORY.mkdir(parents=True,exist_ok=True)
    lock=(ROOT/".lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if sys.argv[1:]==["qr-file"]:
        qr_file()
        return
    if sys.argv[1:]==["qr"]:
        android_qrs()
        return
    if sys.argv[1:]==["link"]:
        show_links()
        return
    interactive=sys.stdin.isatty()
    while True:
        menu()
        key=input("请选择 > ").strip()
        if key=="0":return
        try:
            # Retain the original input order for scripted installations.
            if not interactive and key in ("1","2","3","4"):
                setup(p.TYPES[int(key)-1],manual=True)
            else:
                dispatch(key)
        except (ValueError,OSError,subprocess.SubprocessError,KeyboardInterrupt) as exc:
            if not interactive:raise
            print(paint(str(exc) or "已取消","31"))
        if not interactive:return
        if input("回车返回主菜单，输入 0 退出 > ").strip()=="0":return

if __name__=="__main__":
    try:main()
    except (ValueError, OSError, subprocess.SubprocessError,EOFError,KeyboardInterrupt) as e:
        print("操作未完成",str(e),file=sys.stderr)
        sys.exit(1)
