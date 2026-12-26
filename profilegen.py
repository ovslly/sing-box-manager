"""Single node model shared by server, clients and QR export. Python 3.8+."""
import base64, datetime, gzip, hashlib, ipaddress, json, re, secrets, struct, subprocess, uuid, zlib
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlencode, parse_qs

TYPES=("vless","hysteria2","tuic","anytls")
FLOW="xtls-rprx-vision"
APPS=["org.telegram.messenger","org.telegram.messenger.web","org.thunderdog.challegram","com.whatsapp","com.whatsapp.w4b","com.discord","org.thoughtcrime.securesms","com.facebook.orca"]

def valid(ok,msg):
    if not ok: raise ValueError(msg)

VERSION="0.3.0"
SCHEMA=1
TEMPLATE=2
PROFILES={"standard":"标准 1.14+", "compat":"兼容 1.13", "preview":"测试 1.15", "lite":"轻量 1.13+"}
# A small built-in suffix list, not a replacement for a full mainland IP database.
LOCAL_SUFFIX=["cn","baidu.com","bdstatic.com","bilibili.com","hdslb.com","qq.com","qpic.cn",
              "weixin.com","wechat.com","taobao.com","tmall.com","alicdn.com","alipay.com",
              "jd.com","360buyimg.com","douyin.com","douyincdn.com","bytedance.com","byteimg.com",
              "toutiao.com","163.com","126.com","mi.com","xiaomi.com","meituan.com","amap.com",
              "zhihu.com","zhimg.com","weibo.com","sina.com.cn","aliyun.com","tencent.com",
              "xiaohongshu.com","xhscdn.com","pinduoduo.com","yangkeduo.com","kuaishou.com"]

def migrate_state(data):
    valid(isinstance(data,dict),"节点状态格式不正确，已停止写入")
    st=dict(data)
    version=st.get("schema_version",0)
    valid(type(version) is int and 0<=version<=SCHEMA,"未知状态版本，请先升级管理程序")
    if version==0:
        st.update(schema_version=1)
        st.setdefault("profile","standard")
        st.setdefault("split",True)
        st.setdefault("template_version",1)
    valid(st.get("kind") in TYPES and type(st.get("port")) is int and 1<=st["port"]<=65535,
          "节点协议或端口无效")
    valid(type(st.get("split")) is bool and st.get("profile") in PROFILES,"未知分流模式或模板")
    valid(type(st.get("template_version")) is int and 1<=st["template_version"]<=TEMPLATE,
          "无法读取该模板版本，保留原文件")
    return st

def host(s):
    try: return str(ipaddress.ip_address(s))
    except ValueError:
        s=s.encode("idna").decode().lower()
        valid(0<len(s)<=253 and "." in s and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in s.split(".")),"无效域名")
        return s

def create(kind,addr,port,sni,exe):
    valid(kind in TYPES and 1<=port<=65535,"协议或端口错误")
    st=dict(kind=kind,addr=host(addr),port=port,sni=host(sni))
    if kind in ('vless','tuic'): st['uuid']=str(uuid.uuid4())
    if kind=='vless':
        data=subprocess.check_output([exe,"generate","reality-keypair"],timeout=10,text=True)
        for name in ('private','public'):
            key=re.search(name+r'\s*key\s*:\s*([\w-]{43})',data,re.I)
            valid(key,"无法解析官方密钥输出")
            st[name]=key[1]
        st["sid"]=secrets.token_hex(8)
    else: st["password"]=secrets.token_urlsafe(24)
    return st

def certificate(d,st,existing=None):
    from cryptography.hazmat.backends import default_backend
    backend=default_backend()
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes,serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    now=datetime.datetime.now(datetime.timezone.utc)
    name=st['sni']
    if existing:
        crt,key=map(Path,existing)
        pem=crt.read_bytes()
        cert=x509.load_pem_x509_certificate(pem,backend)
        priv=ser.load_pem_private_key(key.read_bytes(),password=None,backend=backend)
        valid(cert.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo)==priv.public_key().public_bytes(ser.Encoding.DER,ser.PublicFormat.SubjectPublicKeyInfo),"证书和密钥不匹配")
        valid(name in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName),"证书 SAN 缺少精确域名")
        valid(cert.not_valid_before.replace(tzinfo=datetime.timezone.utc)<=now<cert.not_valid_after.replace(tzinfo=datetime.timezone.utc),"证书已过期或未生效")
        st.pop("pin",None)
    else:
        priv=ec.generate_private_key(ec.SECP256R1(),backend)
        subject=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"SBM local")])
        try: san=x509.IPAddress(ipaddress.ip_address(name))
        except ValueError: san=x509.DNSName(name)
        cert=(x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(priv.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-datetime.timedelta(minutes=10)).not_valid_after(now+datetime.timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName([san]),False).sign(priv,hashes.SHA256(),backend))
        pem=cert.public_bytes(ser.Encoding.PEM)
        st["pin"]=cert.fingerprint(hashes.SHA256()).hex()
    (d/"cert.pem").write_bytes(pem)
    (d/"key.pem").write_bytes(priv.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.PKCS8,ser.NoEncryption()))

def render(st,d):
    k=st['kind']
    user={x:st[x] for x in ('uuid','password') if x in st}
    server=dict(enabled=True)
    tls=dict(enabled=True,server_name=st['sni'])
    if k=='vless':
        user["flow"]=FLOW
        server.update(server_name=st["sni"],reality=dict(enabled=True,handshake=dict(server=st["sni"],server_port=443),private_key=st["private"],short_id=[st["sid"]]))
        tls.update(utls=dict(enabled=True,fingerprint="chrome"),reality=dict(enabled=True,public_key=st["public"],short_id=st["sid"]))
    else:
        server.update(certificate_path=str(d/"cert.pem"),key_path=str(d/"key.pem"))
        if "pin" in st:
            valid(hashlib.sha256(__import__('ssl').PEM_cert_to_DER_cert((d/"cert.pem").read_text())).hexdigest()==st['pin'],"证书指纹变化")
            tls["certificate"]=(d/"cert.pem").read_text().splitlines()
        if k in ("hysteria2","tuic"): tls["alpn"]=server["alpn"]=["h3"]
    inbound=dict(type=k,tag="in",listen=st.get("listen","::"),listen_port=st["port"],users=[dict(name="owner",**user)],tls=server)
    out=dict(type=k,tag="proxy",server=st["addr"],server_port=st["port"],tls=tls,**user)
    if k=="vless": out["packet_encoding"]="xudp"
    return dict(log=dict(level="warn"),inbounds=[inbound],outbounds=[dict(type="direct",tag="direct")],route=dict(rules=[dict(ip_is_private=True,action="reject")])),out

def client(node,platform,split=True,*,strategy='prefer_ipv4',legacy=False,profile='standard'):
    valid(profile in PROFILES,'未知安卓模板')
    tun=dict(type="tun",tag="vpn",address=["172.19.0.1/30","fdfe:dcba:9876::1/126"],auto_route=True)
    if platform=="desktop":tun["strict_route"]=True
    rules=[{"action":"sniff","timeout":"500ms"},{"port":53,"action":"hijack-dns"},{"protocol":"dns","action":"hijack-dns"},{"ip_is_private":True,"outbound":"direct"}]
    dns=dict(servers=[dict(type="https",tag="localdns",server="223.5.5.5"),dict(type="https",tag="remote",server="1.1.1.1",detour="proxy")],rules=[],final="remote",reverse_mapping=True)
    route=dict(rules=rules,final="proxy",default_domain_resolver="localdns")
    # SFA uses this dialer path to protect outbound sockets from its own VPN.
    if platform in ("desktop","android"):route["auto_detect_interface"]=True
    c=dict(log=dict(level="info"),inbounds=[tun],outbounds=[node,dict(type="direct",tag="direct")],dns=dns,route=route)
    if split:
        c["experimental"]={"cache_file":{"enabled":True}}
        c["http_clients"]=[dict(tag="rs",detour="proxy")]
        route["default_http_client"]="rs"
        route["rule_set"]=[dict(type="remote",tag=t+"-"+n,format="binary",http_client="rs",url=f"https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/sing/geo/{t}/{n}.srs",update_interval="1d") for t in ("geoip","geosite") for n in ("telegram","cn")]
        if platform=="android": rules.append(dict(package_name=APPS,outbound="proxy"))
        rules.extend([dict(rule_set=["geoip-telegram","geosite-telegram"],outbound="proxy"),dict(rule_set=["geosite-cn","geoip-cn"],outbound="direct")])
        dns['rules']=[dict(rule_set="geosite-telegram",server="remote"),dict(rule_set="geosite-cn",server="localdns")]
    if platform=="android" and not legacy:
        valid(strategy in ("ipv4_only","prefer_ipv4"),"不支持的地址策略")
        dns["strategy"]=strategy
        if split:
            for rs in route["rule_set"]:
                tag=rs["tag"]
                # sing-geoip has no Telegram set. Retain this one source.
                if tag!="geoip-telegram":
                    family=tag.split("-")[0]
                    rs["url"]=f"https://raw.githubusercontent.com/SagerNet/sing-{family}/rule-set/{tag}.srs"
            rules[-1:]=[
                dict(rule_set=["geosite-cn"],outbound="direct"),
                dict(action="resolve",server="remote",strategy=strategy),
                dict(rule_set=["geoip-cn"],outbound="direct")]
    if platform=="android" and split and profile in ("compat","lite"):
        c.pop("http_clients")
        route.pop("default_http_client")
        if profile=="compat":
            for rs in route["rule_set"]:
                rs.pop("http_client")
                rs["download_detour"]="proxy"
        else:
            route.pop("rule_set")
            route["rules"]=[r for r in rules if "rule_set" not in r and r.get("action")!="resolve"]
            route["rules"].append(dict(domain_suffix=LOCAL_SUFFIX,outbound="direct"))
            dns["rules"]=[dict(domain_suffix=LOCAL_SUFFIX,server="localdns")]
    return c

def validate_templates(core,profiles=None,server=True):
    """Check disposable renders using the candidate binary. No real credentials."""
    import tempfile
    core=str(Path(core).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        for kind in TYPES:
            st=create(kind,"192.0.2.21",51234,"example.org",core)
            if kind!="vless":certificate(d,st)
            srv,node=render(st,d)
            docs=[client(node,"android",profile=mode) for mode in (profiles or PROFILES)]
            if server:
                docs.extend([srv,client(node,"android",False),client(node,"desktop"),client(node,"apple")])
            for doc in docs:
                f=d/"candidate.json"
                f.write_text(json.dumps(doc),encoding="utf8")
                subprocess.run([core,"check","-c",str(f)],cwd=d,timeout=15,check=True)

def remote(url,name):
    u=urlsplit(url)
    valid(u.scheme=="https" and u.hostname and not u.username and not u.fragment,"需要有效 HTTPS 配置地址")
    return "sing-box://import-remote-profile?"+urlencode({"url":url})+"#"+quote(name,safe="")

def link(st):
    k=st["kind"]
    params={"sni":st["sni"]}
    if k=="vless":
        auth=st["uuid"]
        params.update(type="tcp",security="reality",encryption="none",flow=FLOW,pbk=st["public"],sid=st["sid"],fp="chrome")
    else:
        auth=quote(st["password"],safe="")
        if k=="tuic":auth=st["uuid"]+":"+auth
        if k in ("hysteria2","tuic"):params["alpn"]="h3"
        if "pin" in st:
            valid(k=="hysteria2","自签证书在该通用格式中无法可靠传递，请用 QRS、JSON 或可信证书")
            params["pinSHA256"]=st["pin"]
    a=st["addr"]
    return f"{k}://{auth}@"+("["+a+"]" if ":" in a else a)+":"+str(st["port"])+"?"+urlencode(params)+"#SBM-"+k

def verify(st,url,node):
    u=urlsplit(url)
    q=parse_qs(u.query,strict_parsing=True)
    def test(v):valid(v,"节点导出不一致，停止发布")
    test((u.scheme,u.hostname,u.port)==(node["type"],node["server"],node["server_port"]))
    test(q.get("sni")==[node["tls"]["server_name"]])
    if u.scheme=="vless":
        t=node["tls"]["reality"]
        test(u.username==node["uuid"] and q.get("pbk")==[t["public_key"]] and q.get("sid")==[t["short_id"]] and q.get("flow")==[node["flow"]])
    else:
        if u.scheme=="tuic":test(u.username==node["uuid"])
        test(unquote(u.password or u.username)==node["password"])
        if "pin" in st:test(q.get("pinSHA256")==[st["pin"]])
    test(url==link(st))
    return True

def frames(name,profile,chunk=260):
    def packed(t):
        b=t.encode()
        n=len(b)
        a=bytearray()
        while n>=128:
            a.append((n&127)|128)
            n>>=7
        return bytes(a)+bytes([n])+b
    source=b'\x03\x01'+gzip.compress(packed(name)+bytes(4)+packed(json.dumps(profile,ensure_ascii=False,separators=(',',':'))),mtime=0)
    compressed=zlib.compress(source)
    k=(len(compressed)+chunk-1)//chunk
    # Systematic degree-one packets. Each cycle contains every index once.
    return [base64.b64encode(struct.pack("<5I",1,i,k,len(compressed),zlib.crc32(source)^k)+compressed[i*chunk:(i+1)*chunk].ljust(chunk,b'\0')).decode() for i in range(k)]

def matrix(value):
    import qrcode
    qr=qrcode.QRCode(border=4,error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(value,optimize=0)
    return qr.get_matrix()

def qrhtml(payloads):
    import html
    chunks=['<!doctype html><html lang="zh"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\';style-src \'unsafe-inline\';script-src \'unsafe-inline\'"><title>SBM 私人配置</title><style>body{background:#10283a;color:#fff;font:16px system-ui;text-align:center;margin:auto;padding:20px}svg{width:min(88vw,66vh,580px);background:white;display:block;margin:16px auto}button{padding:10px;margin:6px;border-radius:6px}section:not(.active),svg[hidden]{display:none}code{overflow-wrap:anywhere}</style><h1>sing-box 私人配置</h1><p>请用另一台设备扫码。二维码含个人凭据，勿分享或截图上传。</p>']
    sections=[]
    for i,(title,vals) in enumerate(payloads.items()):
        chunks.append(f'<button onclick="show({i})">{html.escape(title)}</button>')
        sections.append('<section>')
        for value in vals:
            m=matrix(value)
            path=''.join(f'M{x} {y}h1v1h-1z' for y,row in enumerate(m) for x,c in enumerate(row) if c)
            sections.append(f'<svg hidden viewBox="0 0 {len(m)} {len(m)}" shape-rendering="crispEdges"><path d="{path}"/></svg>')
        if len(vals)==1:sections.append('<code>'+html.escape(vals[0])+'</code>')
        sections.append('</section>')
    return ''.join(chunks+sections)+"""<p id="n"></p><button onclick="pause=!pause">暂停 / 播放</button><button onclick="step()">下一帧</button>
<script>let a=[],i=0,pause=false;function step(){a.forEach((v,j)=>v.toggleAttribute('hidden',i!==j));document.querySelector('#n').textContent=(i+1)+' / '+a.length;i=(i+1)%a.length}function show(k){let s=document.querySelectorAll('section');s.forEach((v,j)=>v.classList.toggle('active',j===k));a=[...s[k].querySelectorAll('svg')];i=0;step()}show(0);setInterval(()=>{if(!pause)step()},320)</script></html>"""
