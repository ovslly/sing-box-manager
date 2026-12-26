"""Active checks. No packet capture and no user credentials in output."""
import argparse, ipaddress, json, os, socket, ssl, statistics, struct, subprocess, tempfile, time, urllib.request
from pathlib import Path
from profilegen import host, valid
import profilegen as p
import threading,secrets

def rank(domains):
    """Only probe hostnames explicitly selected by the operator."""
    rows=[]
    ctx=ssl.create_default_context()
    ctx.minimum_version=ssl.TLSVersion.TLSv1_3
    ctx.set_alpn_protocols(["h2"])
    for raw in list(dict.fromkeys(domains))[:8]:
        domain=host(raw)
        times=[]
        try:
            dest=socket.getaddrinfo(domain,443,type=socket.SOCK_STREAM)[0]
            valid(ipaddress.ip_address(dest[4][0]).is_global,"非公网目标")
            for _ in range(3):
                with socket.socket(*dest[:3]) as sock:
                    sock.settimeout(4)
                    start=time.monotonic()
                    sock.connect(dest[4])
                    with ctx.wrap_socket(sock,server_hostname=domain) as tls:
                        valid(tls.selected_alpn_protocol()=="h2","未协商 h2")
                        times.append(round(1000*(time.monotonic()-start)))
            code=subprocess.check_output(["curl","-sS","-o",os.devnull,"--max-time","6","--noproxy","*","-w","%{http_code}","https://"+domain+"/"],text=True,timeout=9)
            valid(code.startswith("2"),"主页非 2xx 或存在跳转")
            rows.append((statistics.median(times),max(times),domain))
        except (ValueError,OSError,subprocess.SubprocessError) as e:
            print(domain,"未通过",type(e).__name__)
    for med,peak,domain in sorted(rows):print(domain,"中位耗时",med,"ms，最高",peak,"ms")
    return sorted(rows)

def stun(dest):
    # RFC 8489 Binding request. Never log mapped addresses.
    ok=[]
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        s.connect(dest)
        for i in range(3):
            xid=os.urandom(12)
            try:
                start=time.monotonic()
                s.send(struct.pack("!HHI",1,0,0x2112a442)+xid)
                packet=s.recv(2048)
                if len(packet)>=20 and packet[:2]==b"\x01\x01" and packet[4:20]==b"\x21\x12\xa4\x42"+xid and len(packet)==20+int.from_bytes(packet[2:4],"big"):
                    ok.append(round(1000*(time.monotonic()-start)))
            except OSError: pass
    return ok

def probe(profile,core):
    upstream=("stun.l.google.com",19302)
    if not profile:
        result=stun(upstream)
        print("本机直出 STUN",len(result),"/3，往返毫秒",result)
        return bool(result)
    data=json.loads(Path(profile).read_text(encoding="utf8"))
    node=next(x for x in data["outbounds"] if x["tag"]=="proxy")
    valid(node["type"] in ("vless","hysteria2","tuic","anytls"),"节点类型错误")
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as udp,socket.socket() as tcp:
        udp.bind(("127.0.0.1",0)); tcp.bind(("127.0.0.1",0))
        endpoint=udp.getsockname()
        http=tcp.getsockname()[1]
    test=dict(log={"level":"error"},outbounds=[node],route={"final":"proxy","default_domain_resolver":"system"},
        dns={"servers":[{"type":"local","tag":"system"}]},
        inbounds=[dict(type="direct",listen=endpoint[0],listen_port=endpoint[1],network="udp",override_address=upstream[0],override_port=upstream[1]),
        dict(type="http",listen="127.0.0.1",listen_port=http)])
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/"probe.json"
        f.write_text(json.dumps(test),encoding="utf8")
        subprocess.run([core,"check","-c",str(f)],check=True,timeout=10)
        proc=subprocess.Popen([core,"run","-c",str(f)],cwd=td,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            time.sleep(1.2)
            valid(proc.poll() is None,"测试实例启动失败")
            ret=subprocess.run(["curl","--noproxy","","--proxy","http://127.0.0.1:"+str(http),"-fsS","--max-time","12","-o",os.devnull,"https://www.gstatic.com/generate_204"],stderr=subprocess.DEVNULL)
            result=stun(endpoint)
            print("节点 HTTPS",ret.returncode==0,"节点 STUN",len(result),"/3，往返毫秒",result)
            return bool(result) and ret.returncode==0
        finally:
            proc.terminate()
            try: proc.wait(timeout=4)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()

# Disposable, private fixtures shared by pre-upgrade checks and CI.
HOST="127.0.0.1"
TCP,UDP=socket.SOCK_STREAM,socket.SOCK_DGRAM

def sock(kind):
    s=socket.socket(socket.AF_INET,kind)
    s.bind((HOST,0))
    if kind==TCP:s.listen(8)
    return s

def port(kind):
    with sock(kind) as s:return s.getsockname()[1]

def serve(s,kind,ctx=None):
    s.settimeout(.5)
    while s.fileno()>=0:
        try:
            if kind==UDP:
                buf,peer=s.recvfrom(4096)
                s.sendto(buf,peer)
            else:
                conn,_=s.accept()
                with conn:
                    conn.settimeout(2)
                    if ctx:
                        with ctx.wrap_socket(conn,server_side=True) as tls:
                            tls.recv(1024)
                    else:
                        while True:
                            chunk=conn.recv(4096)
                            if not chunk:break
                            conn.sendall(chunk)
        except OSError:continue

def loopback(kind,d,core):
    k=UDP if kind in ("tuic","hysteria2") else TCP
    st=p.create(kind,HOST,port(k),"example.org",core)
    p.certificate(d,st)
    srv,node=p.render(st,d)
    # Local fixture only: replace the non-public destination guard and handshake host.
    srv.pop("route")
    inp=srv["inbounds"][0]
    inp["listen"]=HOST
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(d/"cert.pem",d/"key.pem")
    ctx.set_alpn_protocols(["h2"])
    with sock(TCP) as ts,sock(UDP) as us,sock(TCP) as hs:
        if kind=="vless":inp["tls"]["reality"]["handshake"]=dict(server=HOST,server_port=hs.getsockname()[1])
        for s,typ,context in [(ts,TCP,None),(us,UDP,None),(hs,TCP,ctx)]:
            threading.Thread(target=serve,args=(s,typ,context),daemon=True).start()
        ports={"tcp":port(TCP),"udp":port(UDP)}
        client=dict(inbounds=[dict(type="direct",tag=net,listen=HOST,listen_port=ports[net],network=net,override_address=HOST,override_port=s.getsockname()[1]) for net,s in [("tcp",ts),("udp",us)]],outbounds=[node],route=dict(final="proxy"))
        procs=[]
        try:
            for label,config in [("srv",srv),("cli",client)]:
                config["log"]={"level":"warn"}
                f=d/(label+".json")
                f.write_text(json.dumps(config))
                procs.append(subprocess.Popen([core,"run","-c",str(f)],cwd=d,stdout=subprocess.DEVNULL))
                time.sleep(.65)
                if procs[-1].poll()!=None:raise RuntimeError("core startup")
            with socket.create_connection((HOST,ports["tcp"]),timeout=6) as tcp:
                msg=secrets.token_bytes(96)
                tcp.sendall(msg)
                reply=bytearray()
                while len(reply)<len(msg):
                    chunk=tcp.recv(len(msg)-len(reply))
                    if not chunk:break
                    reply.extend(chunk)
                valid(reply==msg,"TCP 回环校验失败")
            print(kind,"TCP OK",flush=True)
            with socket.socket(socket.AF_INET,UDP) as udp:
                udp.settimeout(5)
                for n in (36,160,640,1100):
                    msg=secrets.token_bytes(n)
                    udp.sendto(msg,(HOST,ports["udp"]))
                    valid(udp.recv(2048)==msg,"UDP 回环校验失败")
            print(kind,"UDP 4/4 OK",flush=True)
        finally:
            for proc in reversed(procs):
                proc.terminate()
                try:proc.wait(timeout=4)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()


def preflight(core,state_file):
    core=str(Path(core).resolve())
    if state_file and Path(state_file).exists():
        st=p.migrate_state(json.loads(Path(state_file).read_bytes()))
        d=Path(state_file).parent
        p.validate_node(d,st,("android.json","desktop.json","apple.json"))
    p.validate_templates(core,("standard","preview","lite"))
    for kind in p.TYPES:
        with tempfile.TemporaryDirectory() as d:loopback(kind,Path(d),core)

if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("--profile")
    args.add_argument("--core",default="sing-box")
    args.add_argument("--rank",nargs="+")
    args.add_argument("--preflight",metavar="STATE")
    opt=args.parse_args()
    if opt.preflight:
        preflight(opt.core,opt.preflight)
        raise SystemExit(0)
    if opt.rank:raise SystemExit(not rank(opt.rank))
    raise SystemExit(not probe(opt.profile,opt.core))
