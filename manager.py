#!/usr/bin/python3
"""Personal Linux manager. Refreshing client exports leaves the service untouched."""
from pathlib import Path
import secrets, errno, ipaddress, re, fcntl, grp, json, os, shutil, socket, subprocess, sys, tempfile, time
from urllib.parse import urlsplit
import profilegen as p
import diagnose

ROOT=Path("/etc/sbm")
HERE=Path(__file__).resolve().parent
BIN=HERE/"sing-box"
CURRENT=ROOT/"current"
HISTORY=ROOT/"versions"
CLI="sb" if os.path.realpath(shutil.which("sb") or "/usr/local/bin/sb")=="/usr/local/bin/sbm" else "sbm"

def run(*args,**kw):
    return subprocess.run(list(map(str,args)),check=True,**kw)

def dump(f,data):
    f.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")

def check(f):
    run(BIN,"check","-c",f,timeout=25)

_cache={}
def cached(key,fn):
    now=time.monotonic()
    if key not in _cache or now>=_cache[key][0]:
        value=fn()
        _cache[key]=(now+(90 if value else 10),value)
    return _cache[key][1]

def cached_ip():
    return cached("ip",detect_ip)

def android_strategy():
    return cached(("v6",os.getenv("SB_V6")),_strategy)

def _strategy():
    """Probe actual IPv6 HTTPS egress, independently of the listener."""
    forced=os.environ.get("SB_V6","")
    p.valid(forced in ("","0","1"),"SB_V6 只支持 0 或 1")
    if forced:return "prefer_ipv4" if forced=="1" else "ipv4_only"
    for url in ("https://api64.ipify.org","https://ipv6.icanhazip.com"):
        try:
            data=subprocess.check_output(["curl","-q","-6","-fsS","--noproxy","*","--max-time","3",
                "--max-filesize","128",url],text=True,timeout=5,stderr=subprocess.DEVNULL)
            ip=ipaddress.IPv6Address(data.strip())
            if ip.is_global and not ip.is_multicast:return "prefer_ipv4"
        except (OSError,ValueError,subprocess.SubprocessError):
            continue
    return "ipv4_only"

def generate(d,st,core=BIN):
    srv=d/"service"
    out=d/"export"
    srv.mkdir(exist_ok=True)
    out.mkdir()
    st=p.migrate_state(st)
    st["template_version"]=p.TEMPLATE
    st.setdefault("listen",listen_address())
    dump(d/"state.json",st)
    server,node=p.render(st,srv)
    dump(srv/"server.json",server)
    run(core,"check","-c",srv/"server.json",timeout=25)
    for platform in ("android","desktop","apple"):
        cfg=p.client(node,platform,st["split"],profile=st["profile"],strategy=android_strategy() if platform=="android" else "prefer_ipv4")
        if platform=="android":print("安卓地址策略",cfg["dns"]["strategy"])
        dump(out/(platform+".json"),cfg)
        run(core,"check","-c",out/(platform+".json"),timeout=25)
    if "pin" not in st or st["kind"]=="hysteria2":
        u=p.link(st)
        p.verify(st,u,node)
        (out/"node.txt").write_text(u,encoding="utf8")
    else:
        print("该自签节点只导出完整配置，通用分享请使用受信证书。")
    if st.get("url"):
        link=p.remote(st["url"],"SBM-"+st["kind"])
        (out/"remote.txt").write_text(link,encoding="utf8")
    android=json.loads((out/"android.json").read_text(encoding="utf8"))
    for name,cfg in variants(node,android["dns"]["strategy"]).items():
        dump(out/name,cfg)
        run(core,"check","-c",out/name,timeout=25)
    write_scan(out/"scan.html",out,st,android)
    p.validate_node(d,st,EXPORTS)

VARIANTS=("android-standard.json","android-lite.json")
EXPORTS=("android.json","desktop.json","apple.json")+VARIANTS

def variants(node,strategy):
    return {name:p.client(node,"android",True,profile=mode,strategy=strategy)
            for name,mode in zip(VARIANTS,("standard","lite"))}

def write_scan(path,out,st,android):
    codes={"Android QRS":p.frames("SBM-"+st["kind"],android)}
    for name,title in (("node.txt","通用节点（非官方安卓扫码）"),("remote.txt","官方远程配置")):
        if name=="remote.txt" and st.get("url"):
            codes[title]=[p.remote(st["url"],"SBM-"+st["kind"])]
        elif name=="node.txt" and (out/name).is_file():
            codes[title]=[(out/name).read_text(encoding="utf8").strip()]
    path.write_text(p.qrhtml(codes),encoding="utf8")

def target_file(d,name):
    p.valid(name in (*EXPORTS,"scan.html","state.json","remote.txt"),"未知导出文件")
    return d/name if name=="state.json" else d/"export"/name

def recover_refresh(d):
    pending=d/".refresh-pending"
    if not pending.exists():return
    manifest=pending/"manifest"
    names=json.loads(manifest.read_bytes()) if manifest.exists() else ["android.json","scan.html","state.json"]
    for name in names:
        target=target_file(d,name)
        if (pending/(name+".absent")).exists():
            target.unlink(missing_ok=True)
            continue
        with tempfile.TemporaryDirectory(dir=d) as td:
            tmp=Path(td)/name
            shutil.copyfile(pending/name,tmp)
            os.replace(tmp,target)
    with tempfile.TemporaryDirectory(dir=d) as td:pending.rename(Path(td)/"restored")
    print("已恢复上次中断前的客户端文件。")

def publish(d,st,docs,*,remote_change=False):
    """One recoverable change for the affected exports only. State goes last."""
    import operations
    out=d/"export"
    pending=d/".refresh-pending"
    with tempfile.TemporaryDirectory(dir=d) as td:
        tmp=Path(td)
        old=tmp/"old"
        old.mkdir()
        names=list(docs)
        for name,doc in docs.items():
            dump(tmp/name,doc)
            check_client(tmp/name)
        if remote_change:
            names.append("remote.txt")
            if st.get("url"):
                (tmp/"remote.txt").write_text(p.remote(st["url"],"SBM-"+st["kind"]),encoding="utf8")
        android=docs.get("android.json") or json.loads((out/"android.json").read_bytes())
        write_scan(tmp/"scan.html",out,st,android)
        dump(tmp/"state.json",st)
        names.extend(["scan.html","state.json"])
        for name in names:
            target=target_file(d,name)
            if target.exists():
                shutil.copyfile(target,old/name)
                shutil.copyfile(target,tmp/(name+".previous"))
                os.replace(tmp/(name+".previous"),d/(name+".previous"))
            else:(old/(name+".absent")).touch()
        dump(old/"manifest",names)
        old.rename(pending)
        operations.sync_dir(d)
        try:
            for name in names:
                target=target_file(d,name)
                if (tmp/name).exists():os.replace(tmp/name,target)
                else:target.unlink(missing_ok=True)
            operations.sync_dir(out)
            operations.sync_dir(d)
            pending.rename(old)
        except BaseException:
            recover_refresh(d)
            raise

def check_client(path):
    cfg=json.loads(path.read_bytes())
    if any("download_detour" in r for r in cfg.get("route",{}).get("rule_set",[])):
        # A future VPS core may have removed the legacy mobile-only field.
        version=subprocess.check_output([BIN,"version"],text=True,timeout=10).splitlines()[0]
        match=re.search(r"version (\d+)\.(\d+)",version)
        if match and tuple(map(int,match.groups()))>=(1,16):
            print(path.name,"兼容 1.13 模板，当前 VPS 核心已不适用，仅核对节点。")
            return
    check(path)

def validate_export(name="android.json"):
    st=state()
    p.validate_node(CURRENT,st,(name,))
    check_client(CURRENT/"export"/name)
    return st

def set_remote(url):
    st=validate_export()
    if url:p.remote(url,"SBM")
    st["url"]=url
    publish(CURRENT,st,{},remote_change=True)
    print("已更新远程地址，服务和安卓 JSON 未改变。原托管地址需自行撤销。")

def toggle_mode():
    st=state()
    node=p.validate_node(CURRENT,st,EXPORTS[:3])
    docs={}
    for platform in ("desktop","apple"):
        name=platform+".json"
        cfg=json.loads((CURRENT/"export"/name).read_bytes())
        old=p.client(node,platform,st["split"])
        p.valid(cfg==old,name+" 有自定义设置，已停止切换")
        docs[name]=p.client(node,platform,not st["split"])
    refresh_android(toggle=True,extra=docs)
    print("当前主配置", "全局代理" if st["split"] else "国内直连，海外走节点")

def select_profile():
    st=state()
    print("回车保留",p.PROFILES[st["profile"]],"| 0 返回")
    for i,label in enumerate(p.PROFILES.values(),1):print(f"{i}. {label}")
    print("轻量版不下载规则，仅内置 .cn 和常见国内域名。全局模式下仅保存模板选择。")
    key=input("选择安卓模板 > ").strip()
    if key=="0":return
    p.valid(key in ("","1","2","3","4"),"无效选项")
    refresh_android(list(p.PROFILES)[int(key)-1] if key else None)

def refresh_android(profile=None,*,toggle=False,extra=None):
    """Run under the manager lock. Keep custom rules and credentials intact."""
    st=p.migrate_state(state())
    choice=profile or st["profile"]
    p.validate_node(CURRENT,st)
    out=CURRENT/"export"
    cfg=json.loads((out/"android.json").read_text(encoding="utf8"))
    route=cfg.get("route")
    p.valid(isinstance(route,dict) and any(i.get("type")=="tun" for i in cfg.get("inbounds",[])),
            "未找到安卓 TUN 路由，保留原配置")
    nodes=[o for o in cfg.get("outbounds",[]) if o.get("tag")=="proxy" and o.get("type")==st["kind"]]
    p.valid(len(nodes)==1,"节点不匹配，未刷新")
    split=st.get("split",True)
    strategy=android_strategy()
    updated=p.client(nodes[0],"android",not split if toggle else split,strategy=strategy,profile=choice)
    # Match shipped routing blocks before replacing them. Preserve unrelated fields.
    old=p.client(nodes[0],"android",split,legacy=True)
    known=[old]+[p.client(nodes[0],"android",split,strategy=s,profile=mode)
                 for mode in p.PROFILES for s in ("ipv4_only","prefer_ipv4")]
    # Recognize only the exact previous package list. Explicit custom values are protected.
    route.setdefault("auto_detect_interface",True)
    import copy
    previous=copy.deepcopy(known)
    for item in previous:
        for rule in item["route"]["rules"]:
            if "package_name" in rule:rule["package_name"]=list(p.APPS)
    known+=previous
    p.valid(any(route==c["route"] and cfg.get("dns")==c["dns"] and cfg.get("http_clients")==c.get("http_clients") for c in known),
            "检测到自定义路由或 DNS，已保留原文件，请先对照自定义设置")
    st.update(profile=choice,template_version=p.TEMPLATE,split=not split if toggle else split)
    if "http_clients" in updated:cfg["http_clients"]=updated["http_clients"]
    else:cfg.pop("http_clients",None)
    cfg["dns"]=updated["dns"]
    cfg["route"]=updated["route"]
    for inbound in cfg["inbounds"]:
        if inbound.get("type")=="tun":inbound.pop("strict_route",None)
    docs={"android.json":cfg,**variants(nodes[0],strategy),**(extra or {})}
    for name in VARIANTS:
        if (out/name).exists():
            existing=json.loads((out/name).read_bytes())
            valid_old=any(existing==variants(nodes[0],s)[name] for s in ("ipv4_only","prefer_ipv4"))
            p.valid(valid_old,name+" 已被修改，请备份后移走再刷新")
    if st!=json.loads((CURRENT/"state.json").read_bytes()) or any(
            not (out/name).is_file() or doc!=json.loads((out/name).read_bytes()) for name,doc in docs.items()):
        publish(CURRENT,st,docs)
    else:
        for name in docs:check_client(out/name)
    print("模板",p.PROFILES[choice])
    print("安卓配置已校验，地址策略",strategy,"。保留节点，未重启服务。")
    print(f"请重新导入并选中新配置。运行 sudo {CLI} qr 扫码，或 sudo {CLI} qr-file 导出新静态码。")
    if st.get("url"):
        print("远程用户请先同步新版 android.json 到原托管地址，再用菜单 12 校验。")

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

def protect_history():
    # Root can still reactivate a protected version through service_ready().
    current=CURRENT.resolve()
    for d in HISTORY.iterdir():
        if d.is_symlink() or not d.is_dir() or d==current or not (d/"state.json").is_file():continue
        os.chmod(d,0o700)

def begin_switch(old,active,enabled):
    import operations
    journal=HISTORY/".switch-pending"
    p.valid(not journal.exists(),"节点切换未恢复")
    with tempfile.NamedTemporaryFile("w",dir=HISTORY,delete=False) as f:
        json.dump(dict(old=old.name if old else None,active=active,enabled=enabled),f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,journal)
    operations.sync_dir(HISTORY)

def recover_switch():
    journal=HISTORY/".switch-pending"
    if not journal.exists():return
    info=json.loads(journal.read_bytes())
    if info["old"]:
        d=HISTORY/info["old"]
        p.valid(d.parent==HISTORY and d.name not in (".","..") and d.is_dir() and not d.is_symlink(),"回退目录无效")
        swap("current",d)
    else:CURRENT.unlink(missing_ok=True)
    if info["active"] and info["old"]:
        run("systemctl","restart","sbm.service",timeout=35)
    else:run("systemctl","stop","sbm.service",timeout=35)
    if not info["enabled"]:run("systemctl","disable","sbm.service")
    journal.unlink()
    print("已恢复上次切换前的节点。")

def enable(d):
    p.valid(d.is_dir() and d.parent==HISTORY,"无可用版本")
    service_ready(d)
    old=CURRENT.resolve() if CURRENT.is_symlink() else None
    active=subprocess.run(["systemctl","is-active","--quiet","sbm.service"]).returncode==0
    enabled=subprocess.run(["systemctl","is-enabled","--quiet","sbm.service"]).returncode==0
    begin_switch(old,active,enabled)
    try:
        swap("current",d)
        run("systemctl","restart","sbm.service",timeout=35)
        time.sleep(2)
        run("systemctl","is-active","--quiet","sbm.service")
        if (d/"service/server.json").exists():
            import operations
            operations.listener_ready()
        run("systemctl","enable","sbm.service")
    except BaseException:
        subprocess.run(["systemctl","stop","sbm.service"])
        if old:
            swap("current",old)
            if active:run("systemctl","start","sbm.service")
        else:CURRENT.unlink(missing_ok=True)
        (HISTORY/".switch-pending").unlink()
        raise
    (HISTORY/".switch-pending").unlink()
    if old and old!=d:swap("previous",old)
    protect_history()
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
    print(f"SSH 自动扫码  sudo {CLI} qr  或菜单 20（二维码含凭据）")
    print(f"小窗口可用 sudo {CLI} qr-anim 切换多帧轮播")
    print("导入文件",out/"android.json")
    if (out/"android-lite.json").is_file():print("首次启动规则超时可选轻量版，执行 sudo",CLI,"file lite")
    print(f"FinalShell 直传  sudo {CLI} file  或菜单 23")
    print("离线扫码",out/"scan.html")
    print("如需浏览器备用方案，可用 SFTP 下载 scan.html。")
    if (out/"remote.txt").is_file():
        print(f"已设置远程配置，运行 sudo {CLI} qr-more 选 2 可校验并显示远程码。")
    print(f"再次查看：sudo {CLI} link  或菜单 5")

def state():
    p.valid(CURRENT.is_symlink(),"还没有安装节点")
    return p.migrate_state(json.loads((CURRENT/"state.json").read_text(encoding="utf8")))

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
    return subprocess.check_output(["curl","-q","-6" if "ipv6." in url else "-4","-fsS","--noproxy","*",
        "--max-time","4","--max-filesize","128",url],text=True,timeout=6,
        stderr=subprocess.DEVNULL).strip()

def detect_ip():
    import ipaddress
    for url in ("https://api.ipify.org","https://ipv4.icanhazip.com","https://ipv6.icanhazip.com"):
        try:
            ip=ipaddress.ip_address(lookup_ip(url))
            if ip.version==6 and not v6_available():continue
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

def v6_available():
    try:
        flag=Path("/proc/sys/net/ipv6/conf/all/disable_ipv6")
        if flag.is_file() and flag.read_text().strip()=="1":return False
        with socket.socket(socket.AF_INET6,socket.SOCK_STREAM) as s:
            s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,0)
            s.bind(("::",0))
        return True
    except OSError:return False

def listen_address():
    return "::" if v6_available() else "0.0.0.0"

def probe_port(kind,port):
    typ=socket.SOCK_DGRAM if kind in ("tuic","hysteria2") else socket.SOCK_STREAM
    addr=listen_address()
    with socket.socket(socket.AF_INET6 if addr=="::" else socket.AF_INET,typ) as s:
        if addr=="::":s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,0)
        s.bind((addr,port))

def random_port(kind):
    for _ in range(128):
        port=20000+secrets.randbelow(40001)
        try:
            probe_port(kind,port)
            return port
        except OSError as exc:
            if exc.errno!=errno.EADDRINUSE:raise
    raise ValueError("未找到空闲高位端口，请用菜单 21 指定端口")

def defaults(kind):
    print("正在检测公网出口地址…")
    addr=cached_ip()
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
    return addr,random_port(kind),sni,True

def setup(kind=None,change=None,manual=False):
    previous=state() if CURRENT.is_symlink() else {}
    if kind:
        if previous:
            print("当前协议",previous["kind"],"。新版本将替换当前节点，旧客户端可能失效。")
            p.valid(input("输入 REPLACE 继续 > ")=="REPLACE","已取消")
        if manual:
            addr=address()
            port=askport(random_port(kind))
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
        elif change=="mode":return toggle_mode()
        elif change=="reset":
            p.valid(input("旧凭据将失效。输入 RESET > ")=="RESET","已取消")
            st.update(p.create(kind,st["addr"],st["port"],st["sni"],BIN))
        elif change=="url":
            from getpass import getpass
            return set_remote(getpass("已自行托管 android.json 的 HTTPS 地址，留空关闭 > ").strip())
        elif change=="cert":p.valid(kind!="vless","REALITY 不需要自有证书")
        else:raise ValueError("未知操作")
    st["listen"]=listen_address()
    p.valid(st["listen"]=="::" or ":" not in st["addr"],"系统未启用 IPv6，无法使用该 IPv6 地址")
    udp=kind in ("tuic","hysteria2")
    if st["port"]!=previous.get("port") or udp!=(previous.get("kind") in ("tuic","hysteria2")):
        try:probe_port(kind,st["port"])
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
    url=validate_export().get("url")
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
    print(paint(f"\n sing-box 管理脚本    v{p.VERSION}","1;36"))
    if BIN.is_file():
        try:
            version=subprocess.check_output([str(BIN),"version"],text=True,timeout=5).splitlines()[0]
            print(" 内核",version)
        except (OSError,subprocess.SubprocessError,IndexError):print(" 内核版本读取失败")
    if CURRENT.is_symlink():
        st=state()
        active=subprocess.run(["systemctl","is-active","--quiet","sbm.service"]).returncode==0
        print(" 安卓",p.PROFILES[st["profile"]],"模板",st["template_version"],"状态格式",st["schema_version"],"监听",st.get("listen","::"))
        print(" 状态",paint("运行中","32") if active else paint("未运行","31"),
              LABELS[st["kind"]],st["port"],"国内直连" if st["split"] else "全局")
    else:
        print(" 状态  尚未配置节点")
    groups=[
        ("安装节点 · 随机端口 20000–60000",[(1,"一键无域名 REALITY · VLESS + Vision"),(2,"一键 Hysteria2 · HY2"),(3,"一键 TUIC"),(4,"一键 AnyTLS")]),
        ("节点管理",[(5,"查看节点链接与配置文件"),(6,"修改端口"),(7,"重置凭据"),(8,"更换 REALITY 握手目标"),(9,"切换国内直连 / 全局"),(10,"更换 TLS 证书")]),
        ("远程配置",[(11,"设置或取消远程配置地址"),(12,"校验远程配置")]),
        ("服务与诊断",[(13,"检测直出或节点 UDP / HTTPS"),(14,"服务状态与日志"),(15,"回滚上一个节点"),(16,"BBR + FQ 管理"),(17,"停用服务"),(18,"启动服务"),(19,"校验本地配置")]),
        ("官方安卓 sing-box 与自定义安装",[(20,"安卓直接扫码（自动适配窗口，A + 回车更多）"),(21,"自定义安装 · 地址、端口、证书"),(22,"选择 / 刷新安卓模板（保留节点，不重启）"),(23,"FinalShell 直传 JSON · 当前 / 标准 / 轻量（推荐）")]),
        ("版本与维护",[(24,"备份程序和配置"),(25,"从 GitHub 更新管理脚本"),(26,"升级官方核心（版本与 SHA256）"),(27,"回退上次程序或核心升级"),(28,"卸载 SBM（保留配置和备份）"),(0,"退出")])]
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

def static_frame(name,cfg,chunk=1726):
    import base64,struct
    # QR version 40-M fits 2331 bytes including base64 and the QRS header.
    frames=p.frames(name,cfg,chunk=chunk)
    p.valid(len(frames)==1,f"配置超出静态码容量，请使用 sudo {CLI} qr 或导入 android.json。")
    raw=base64.b64decode(frames[0])
    size=struct.unpack_from("<I",raw,12)[0]
    return base64.b64encode(raw[:20+size]).decode("ascii")

def android_payload(diagnostic=False):
    st=state()
    cfg=json.loads((CURRENT/"export/android.json").read_text(encoding="utf8"))
    if not diagnostic:
        return "SBM-"+st["kind"],cfg
    nodes=[o for o in cfg.get("outbounds",[]) if o.get("tag")=="proxy" and o.get("type")==st["kind"]]
    p.valid(len(nodes)==1,"无法识别当前节点，未导出测试码")
    if diagnostic=="ipv4":
        # Work on the freshly parsed export. Keep custom rules, DNS servers and credentials.
        import ipaddress
        route=cfg.get("route")
        dns=cfg.get("dns")
        p.valid(isinstance(route,dict) and route.get("auto_detect_interface") is True,
                "请先通过菜单 22 刷新安卓出口保护，再生成 IPv4 码")
        p.valid(isinstance(dns,dict),"当前安卓配置缺少 DNS，未生成 IPv4 码")
        tunnels=[i for i in cfg.get("inbounds",[]) if i.get("type")=="tun"]
        p.valid(len(tunnels)==1,"需要单个安卓 TUN 入站")
        addresses=tunnels[0].get("address",[])
        if isinstance(addresses,str):
            addresses=[addresses]
        p.valid(isinstance(addresses,list) and all(isinstance(a,str) for a in addresses),"TUN 地址格式错误")
        ipv4=[a for a in addresses if ipaddress.ip_interface(a).version==4]
        p.valid(ipv4,"TUN 缺少 IPv4 地址，未生成测试码")
        tunnels[0]["address"]=ipv4
        dns["strategy"]="ipv4_only"
        for rule in route.get("rules",[]):
            if rule.get("action")=="resolve":rule["strategy"]="ipv4_only"
        return "SBM-IPv4-"+st["kind"],cfg
    p.valid(diagnostic is True,"未知测试类型")
    test=p.client(nodes[0],"android",split=False,strategy=cfg.get("dns",{}).get("strategy","prefer_ipv4"))
    return "SBM-TEST-"+st["kind"],test

def checked_payload(diagnostic):
    validate_export()
    name,cfg=android_payload(diagnostic)
    if diagnostic:
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"test.json"
            dump(path,cfg)
            check(path)
        if diagnostic=="ipv4":
            print("IPv4 测试保留当前节点和分流。扫码后另存，测完切回原配置。")
        else:
            print("仅供排查：TEST 不下载分流规则，国内公网流量也会走节点。测完请切回原配置。")
    return name,cfg

def track_export(path,fd):
    info=os.fstat(fd)
    dump(ROOT/".temp-export",dict(path=str(path),dev=info.st_dev,ino=info.st_ino))

def clean_export():
    ticket=ROOT/".temp-export"
    if not ticket.exists():return
    info=json.loads(ticket.read_bytes())
    path=Path(info["path"])
    p.valid(re.fullmatch(r"/tmp/sbm-(?:sfa-[a-z0-9_-]+\.json|android-[a-z0-9_-]+\.svg)",str(path)),
            "临时导出路径异常，停止清理")
    try:
        stat=path.lstat()
        if (stat.st_dev,stat.st_ino)==(info["dev"],info["ino"]) and not path.is_symlink():
            path.unlink(missing_ok=True)
    except FileNotFoundError:pass
    ticket.unlink(missing_ok=True)

def qr_file(diagnostic=False):
    name,cfg=checked_payload(diagnostic)
    value=static_frame(name,cfg)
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
            if sys.stdin.isatty() and sys.stdout.isatty():track_export(filename,fd)
            out.write(svg)
            out.flush()
            if "SUDO_UID" in os.environ:
                os.fchown(out.fileno(),int(os.environ["SUDO_UID"]),-1)
    except BaseException:
        Path(filename).unlink(missing_ok=True)
        raise
    print("完整配置静态码（含密钥，请勿分享）")
    print(filename)
    print("用 SFTP 下载到电脑，浏览器打开并缩放至完整显示。扫码后删除电脑副本。")
    if sys.stdin.isatty() and sys.stdout.isatty():
        import select
        print("下载后按回车删除服务器副本，最多等待 10 分钟。",flush=True)
        try:
            if select.select([sys.stdin],[],[],600)[0]:sys.stdin.readline()
        finally:clean_export()
    else:print("非交互导出，请自行删除服务器文件。")

def terminal_frames(name,cfg,cols,rows):
    for chunk in (400,300,220,160,110,84,66,42,24,16,8):
        if chunk>84 and (rows<=40 or cols<78):continue
        values=p.frames(name,cfg,chunk=chunk)
        side=len(p.matrix("a"*(len(values[0])+8)))
        if side<cols and (side+1)//2+2<=rows:
            return values
    raise ValueError(f"窗口太小，请放大 FinalShell 或使用菜单 23 直传 JSON。")

def static_grids(name,cfg):
    """Prefer normal ECC. Fall back to QR-L only if it saves terminal space."""
    import qrcode
    # Max 2953 bytes at version 40-L, including the base64 QRS header.
    try:
        value=static_frame(name,cfg,chunk=2194)
    except ValueError:
        return []
    grids=[]
    if len(value)<=2331:
        grids.append(p.matrix(value))
    small=qrcode.QRCode(border=4,error_correction=qrcode.constants.ERROR_CORRECT_L)
    small.add_data(value,optimize=0)
    grid=small.get_matrix()
    if not grids or len(grid)<len(grids[0]):
        grids.append(grid)
    return grids

def terminal_static(name,cfg,*,auto=False):
    """Return False to use smaller frames, or a to open the QR options."""
    import select
    grids=static_grids(name,cfg)
    def fits(g,cols,rows):return len(g)<cols and (len(g)+1)//2+2<=rows
    if auto and not any(fits(g,*shutil.get_terminal_size()) for g in grids):
        return False
    previous=None
    print("\033[?1049h\033[?25l",end="",flush=True)
    try:
        while True:
            cols,rows=shutil.get_terminal_size()
            if previous!=(cols,rows):
                previous=cols,rows
                grid=next((g for g in grids if fits(g,cols,rows)),None)
                if grid:
                    lines=qr_lines(grid)
                    left=" "*((cols-len(grid))//2)
                    white="\033[30;107;38;2;0;0;0;48;2;255;255;255m"
                    body="\r\n".join(left+white+line+"\033[0m" for line in lines)
                    title=f"SSH  {name}  |  回车退出  |  M 多帧  A 更多"
                    # Leave the bottom row blank and the input cursor above the code.
                    if cols<80:title="SSH Enter:exit M:multi A:more"
                    screen=title+"\r\n"+body+"\033[H"
                else:
                    if auto:return False
                    if grids:
                        n=len(grids[-1])
                        screen=(f"当前 {cols} 列 × {rows} 行，静态码需要至少 {n+1} 列 × {(n+1)//2+2} 行。\r\n"
                                "请最大化终端窗口或缩小字号，调整后自动显示。")
                    else:
                        screen="完整配置超出单张二维码容量。"
                    screen+="\r\nM + 回车切换多帧，直接回车退出。"
                print("\033[2J\033[H"+screen,end="",flush=True)
            if select.select([sys.stdin],[],[],0.4)[0]:
                key=sys.stdin.readline().strip().lower()
                return "a" if key=="a" else key!="m"
    finally:
        print("\033[0m\033[?25h\033[?1049l",end="",flush=True)

def android_qrs(diagnostic=False,*,animated=False,auto=False):
    import select
    p.valid(sys.stdin.isatty() and sys.stdout.isatty() and os.getenv("TERM")!="dumb",
            f"请在交互终端运行 sudo {CLI} qr，或使用菜单 5 的 scan.html。")
    name,cfg=checked_payload(diagnostic)
    print("正在生成安卓配置码，请用官方 sing-box 扫码。",flush=True)
    if not animated:
        result=terminal_static(name,cfg,auto=auto)
        if result=="a":return "a"
        if result:return
    cols,rows=shutil.get_terminal_size()
    values=terminal_frames(name,cfg,cols,rows)
    needed=len(values)
    width=len(p.matrix("a"*(len(values[0])+8)))
    values+=repair_frames(values)
    seconds=round(len(values)*0.85)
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
            if diagnostic=="ipv4":kind="IPv4 "+kind
            elif diagnostic:kind="TEST 全局 "+kind
            title=f"{kind} {i+1}/{len(values)}  回车退出  A 更多"
            if cols>=75:title+=f"  约 {seconds}s/轮 · 菜单23可直传"
            if cols<55:title=f"{i+1}/{len(values)} Enter:exit A:more"
            print("\033[H"+title+"\033[K\n"+cache[i],end="",flush=True)
            if select.select([sys.stdin],[],[],0.85)[0]:
                if sys.stdin.readline().strip().lower()=="a":return "a"
                break
            i=(i+1)%len(values)
    finally:
        print("\033[0m\033[?25h\033[?1049l",end="",flush=True)

def auto_qr():
    if android_qrs(auto=True)=="a":qr_menu()

def qr_menu():
    st=state()
    print("1. 安卓 sing-box 静态码（直接在 SSH 扫码，推荐）")
    print("2. 官方远程码（需已托管 HTTPS 配置）")
    print("3. 通用节点码（不适用于官方安卓扫码）")
    print("4. 导出安卓静态二维码（用电脑浏览器打开）")
    print("5. 安卓 TEST 扫码（无远程规则，国内公网也走节点）")
    print("6. 导出 TEST 静态码（仅用于排查）")
    print("7. 安卓 IPv4 测试扫码（保留当前分流）")
    print("8. 导出 IPv4 测试静态码（保留当前分流）")
    print("9. 安卓多帧轮播（窗口较小时使用）")
    choice=input("请选择 [回车选 1，0 返回] > ").strip()
    if choice=="0":return
    if choice in ("","1"):
        android_qrs()
        return
    if choice=="9":
        android_qrs(animated=True)
        return
    if choice=="4":
        qr_file()
        return
    if choice in ("7","8"):
        (android_qrs if choice=="7" else qr_file)("ipv4")
        return
    if choice in ("5","6"):
        (android_qrs if choice=="5" else qr_file)(diagnostic=True)
        return
    p.valid(choice in ("2","3"),"无效选项")
    if choice=="2":
        p.valid(st.get("url"),f"没有绑定 HTTPS 配置。安卓导入请选择 1，或运行 sudo {CLI} qr。")
        audit_url()
    if choice=="3":validate_export()
    f=CURRENT/"export"/("remote.txt" if choice=="2" else "node.txt")
    p.valid(f.exists(),"缺少此链接，请选择 1 导入完整配置。")
    import qrcode
    qr=qrcode.QRCode()
    qr.add_data(f.read_text(encoding="utf8"))
    qr.print_ascii(invert=True)

def scp_command(user,host,port,path):
    p.valid(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.-]*",user) and 1<=port<=65535,"SSH 用户名或端口无效")
    host=p.host(host)
    if ":" in host:host="["+host+"]"
    p.valid(re.fullmatch(r"/tmp/sbm-sfa-[a-zA-Z0-9_-]+\.json",path.as_posix()),"文件名无效")
    return (f"scp -P {port} '{user}@{host}:{path.as_posix()}' "
            f"(Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) '{path.name}')")

def ensure_sz():
    if os.access("/usr/bin/sz",os.X_OK):
        return True
    answer=input("FinalShell 直传需要 lrzsz。回车安装，输入 n 使用手动下载 > ").strip().lower()
    if answer not in ("","y","yes"):
        return False
    run("/usr/bin/apt-get","install","-y","--no-install-recommends","lrzsz",
        env=dict(os.environ,DEBIAN_FRONTEND="noninteractive"),timeout=120)
    return os.access("/usr/bin/sz",os.X_OK)

def transmit_sz(path):
    import termios
    fd=sys.stdin.fileno()
    saved=termios.tcgetattr(fd)
    try:
        # Keep ZMODEM on the SSH PTY. Never send an absolute server path.
        run("/usr/bin/sz","-b","-e",path.name,cwd=str(path.parent),timeout=45)
    finally:
        termios.tcsetattr(fd,termios.TCSANOW,saved)

def send_zmodem(src):
    print("准备通过当前 SSH 会话发送安卓 JSON。文件含凭据，请勿分享。",flush=True)
    try:
        if not ensure_sz():
            return False
        # No SFTP access is needed here. Only expose a user-readable copy on fallback.
        with tempfile.TemporaryDirectory(prefix="sbm-send-") as d:
            label=src.stem.replace("android","").strip("-")
            path=Path(d)/("sbm-sfa-"+(label+"-" if label else "")+secrets.token_hex(4)+".json")
            with path.open("xb") as f:
                path.chmod(0o600)
                f.write(src.read_bytes())
            print("请在 FinalShell 接收",path.name,"，等待最多 45 秒。",flush=True)
            transmit_sz(path)
            print("发送结束，请在 FinalShell 下载记录或本机 fsdownload 目录查找",path.name)
            print(f"如果没有收到，运行 sudo {CLI} scp 手动下载。导入后删除电脑副本。")
            return True
    except (OSError,subprocess.SubprocessError) as exc:
        print("直传未完成，改用手动下载。",exc)
        return False

def desktop_file(*,manual=False,variant="current"):
    p.valid(sys.stdin.isatty() and sys.stdout.isatty(),"请在交互 SSH 终端中运行")
    names={"current":"android.json","standard":VARIANTS[0],"lite":VARIANTS[1]}
    p.valid(variant in names,"可选 current、standard 或 lite")
    st=validate_export(names[variant])
    src=CURRENT/"export"/names[variant]
    if not manual and send_zmodem(src):
        return
    manual_file(src,st)

def manual_file(src,st):
    import pwd,select
    print("手动下载模式。在 FinalShell 下方文件面板打开 /tmp，刷新后右键下载临时文件。")
    owner=int(os.environ.get("SUDO_UID",os.getuid()))
    user=pwd.getpwuid(owner).pw_name
    fields=os.environ.get("SSH_CONNECTION","").split()
    port=int(fields[3]) if len(fields)==4 and fields[3].isdigit() else 22
    if len(fields)!=4:
        print("当前环境未提供 SSH 端口，下载命令按 22 生成，请与 FinalShell 核对。")
    host=st["addr"]
    if len(fields)==4:
        try:
            server=ipaddress.ip_address(fields[2])
            if server.is_global:host=str(server)
        except ValueError:pass
    fd,name=tempfile.mkstemp(prefix="sbm-sfa-",suffix=".json",dir="/tmp")
    path=Path(name)
    try:
        with os.fdopen(fd,"wb") as fp:
            track_export(path,fd)
            fp.write(src.read_bytes())
            fp.flush()
            os.fchown(fp.fileno(),owner,-1)
        print("FinalShell 文件面板可直接下载这个临时文件",path)
        print("或在电脑 PowerShell 执行以下命令，请先核对 SSH 用户、主机和端口")
        print(scp_command(user,host,port,path))
        print("文件含凭据。下载完成按回车删除临时副本，最长等待 10 分钟。",flush=True)
        if select.select([sys.stdin],[],[],600)[0]:sys.stdin.readline()
    finally:
        clean_export()
    print("临时副本已清理。手机用官方客户端从文件导入，导入后删除电脑副本。")

MAINTENANCE={"24":"backup","25":"update","26":"core","27":"revert","28":"uninstall"}

def maintenance(action,*args):
    # exec releases the non-inheritable menu lock. The maintenance process locks again.
    os.execv("/usr/bin/python3",["python3","-I",str(HERE/"operations.py"),action,*args])

def node_probe():
    validate_export()
    print("从 VPS 经当前节点测试 HTTPS 与 UDP。云 NAT 不支持回环时可能失败，不能替代手机通话测试。")
    return diagnose.probe(CURRENT/"export/android.json",BIN)

def choose_file():
    print("1. 当前配置（回车）  2. 标准分流  3. 轻量分流（免下载规则）  0. 返回")
    key=input("选择下载文件 > ").strip()
    if key=="0":return
    p.valid(key in ("","1","2","3"),"无效选项")
    desktop_file(variant={"2":"standard","3":"lite"}.get(key,"current"))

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
    elif key=="13":
        key=input("1. VPS 直出 UDP（回车）  2. 经节点 HTTPS + UDP  0. 返回 > ").strip()
        if key=="2":node_probe()
        elif key in ("","1"):diagnose.probe(None,None)
        else:p.valid(key=="0","无效选项")
    elif key=="14":
        subprocess.run(["systemctl","is-active","sbm.service"])
        run("journalctl","-u","sbm.service","-n","30","--no-pager")
    elif key=="15":enable((ROOT/"previous").resolve())
    elif key=="16":run("bash",HERE/"bbr.sh")
    elif key=="17":run("systemctl","disable","--now","sbm.service")
    elif key=="18":
        import operations
        state()
        check(CURRENT/"service/server.json")
        run("systemctl","enable","--now","sbm.service")
        time.sleep(2)
        operations.listener_ready()
    elif key=="19":
        st=state()
        p.validate_node(CURRENT,st,EXPORTS)
        check(CURRENT/"service/server.json")
        for name in EXPORTS:check_client(CURRENT/"export"/name)
        if st["kind"]!="vless":print("证书剩余天数",p.certificate_days(CURRENT/"service",st))
        print("节点一致性检查通过。未测试公网可达性。")
    elif key=="20":auto_qr()
    elif key=="22":select_profile() if sys.stdin.isatty() else refresh_android()
    elif key=="23":choose_file()
    elif key in MAINTENANCE:maintenance(MAINTENANCE[key])
    else:p.valid(key=="0","无效菜单项")

def main():
    if sys.argv[1:] in (["help"],["--help"],["-h"]):
        print(f"sudo {CLI}                  打开菜单")
        print(f"sudo {CLI} qr               自动显示单张或多帧配置码")
        print(f"sudo {CLI} qr-more          更多二维码选项（含强制单张）")
        print(f"sudo {CLI} qr-anim          小窗口多帧轮播")
        print(f"sudo {CLI} qr-file          另存静态码为 SVG 文件")
        print(f"sudo {CLI} qr-test | qr-test-file   临时全局测试，无远程规则")
        print(f"sudo {CLI} qr4 | qr4-file   安卓 IPv4 测试，保留当前分流")
        print(f"sudo {CLI} refresh-android [standard|compat|preview|lite]  刷新安卓配置，保留原节点")
        print(f"sudo {CLI} file [lite|standard]   FinalShell 直传安卓 JSON")
        print(f"sudo {CLI} probe             经节点检测 HTTPS 与 UDP")
        print(f"sudo {CLI} scp              手动下载指引（SFTP / SCP）")
        print(f"sudo {CLI} backup | update | core | revert | uninstall")
        print(f"sudo {CLI} check            校验当前服务端和客户端配置")
        print(f"sudo {CLI} link             查看节点链接（含凭据）")
        return
    p.valid(os.geteuid()==0,"请以 root 运行")
    os.umask(0o077)
    HISTORY.mkdir(parents=True,exist_ok=True)
    lock=(ROOT/".lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    import operations,signal
    if operations.recover():
        print("请重新运行管理命令。")
        return
    def disconnect(sig,frame):raise SystemExit(128+sig)
    for sig in (signal.SIGHUP,signal.SIGTERM):signal.signal(sig,disconnect)
    recover_switch()
    clean_export()
    if CURRENT.is_symlink():
        recover_refresh(CURRENT)
        protect_history()
    if sys.argv[1:]:
        if len(sys.argv)==3 and sys.argv[1] in ("file","sz","scp"):
            desktop_file(variant=sys.argv[2],manual=sys.argv[1]=="scp")
            return
        if sys.argv[1:]==["probe"]:
            p.valid(node_probe(),"节点探测未全部通过")
            return
        if len(sys.argv)==3 and sys.argv[1]=="refresh-android":
            refresh_android(sys.argv[2])
            return
        if sys.argv[1] in MAINTENANCE.values():
            maintenance(*sys.argv[1:])
            return
        commands={"file":desktop_file,"sz":desktop_file,"scp":lambda:desktop_file(manual=True),"refresh-android":refresh_android,"check":lambda:dispatch("19"),"link":show_links,
                  "qr":auto_qr,"qr-more":qr_menu,"qr-anim":lambda:android_qrs(animated=True),
                  "qr-file":qr_file,"qr-test":lambda:android_qrs(True),
                  "qr-test-file":lambda:qr_file(True),
                  "qr4":lambda:android_qrs("ipv4"),"qr4-file":lambda:qr_file("ipv4")}
        p.valid(len(sys.argv)==2 and sys.argv[1] in commands,f"无效命令，请运行 {CLI} help")
        commands[sys.argv[1]]()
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
