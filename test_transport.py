"""Local, disposable traffic test. No external targets, no TUN or system changes."""
from pathlib import Path
import os, socket, json, ssl, subprocess, threading, time, tempfile, secrets, sys
import profilegen as p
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
                    else:conn.sendall(conn.recv(4096))
        except OSError:continue

def check(kind,d,core):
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
                assert tcp.recv(1000)==msg
            print(kind,"TCP OK",flush=True)
            with socket.socket(socket.AF_INET,UDP) as udp:
                udp.settimeout(5)
                for n in (36,160,640,1100):
                    msg=secrets.token_bytes(n)
                    udp.sendto(msg,(HOST,ports["udp"]))
                    assert udp.recv(2048)==msg
            print(kind,"UDP 4/4 OK",flush=True)
        finally:
            for proc in reversed(procs):
                proc.terminate()
                proc.wait(timeout=4)

if __name__=="__main__":
    bad=[]
    for k in sys.argv[1:] or p.TYPES:
        with tempfile.TemporaryDirectory() as tmp:
            try:check(k,Path(tmp),os.environ.get("SING_BOX","sing-box"))
            except Exception as e:
                print(k,type(e).__name__,str(e)[:95],flush=True)
                bad.append(k)
    raise SystemExit(bool(bad))
