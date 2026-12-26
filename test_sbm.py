import base64, gzip, json, os, struct, subprocess, tempfile, unittest, zlib
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, unquote
import profilegen as p

def decode(frames):
    pieces={}
    for s in reversed(frames):
        raw=base64.b64decode(s,validate=True)
        degree,i,k,size,crc=struct.unpack("<5I", raw[:20])
        assert degree==1 and i<k
        pieces[i]=raw[20:]
    data=zlib.decompress(b''.join(pieces[i] for i in range(k))[:size])
    assert zlib.crc32(data)^k==crc and data[:2]==b'\3\1'
    b=iter(gzip.decompress(data[2:]))
    def read():
        n=shift=0
        while True:
            x=next(b)
            n|=(x&127)<<shift
            if x<128: break
            shift+=7
        return bytes(next(b) for _ in range(n)).decode()
    name=read()
    assert bytes(next(b) for _ in range(4))==bytes(4)
    return name,json.loads(read())

class Tests(unittest.TestCase):
    def test_android_socket_protection(self):
        for split in (True, False):
            for platform in ("android", "desktop", "apple"):
                with self.subTest(platform=platform, split=split):
                    cfg=p.client({"tag":"proxy"},platform,split)
                    route=cfg["route"]
                    self.assertEqual(route.get("auto_detect_interface"), None if platform=="apple" else True)
                    self.assertEqual("rule_set" in route,split)
                    self.assertEqual(route["final"],"proxy")
                    if platform=="android":
                        self.assertNotIn("strict_route",cfg["inbounds"][0])
                        self.assertNotIn("stack",cfg["inbounds"][0])
                    if platform=="desktop":
                        self.assertTrue(cfg["inbounds"][0]["strict_route"])
                    if platform=="android" and split:
                        self.assertTrue(any("org.telegram.messenger" in r.get("package_name",[])
                                            and r["outbound"]=="proxy" for r in route["rules"]))

    def test_android_routes(self):
        for strategy in ("prefer_ipv4","ipv4_only"):
            cfg=p.client({"tag":"proxy"},"android",strategy=strategy)
            self.assertEqual(cfg["dns"]["strategy"],strategy)
            rules=cfg["route"]["rules"]
            index=next(i for i,r in enumerate(rules) if r.get("action")=="resolve")
            self.assertEqual(rules[index]["strategy"],strategy)
            self.assertIn("geosite-cn",rules[index-1]["rule_set"])
            self.assertIn("geoip-cn",rules[index+1]["rule_set"])
            self.assertIn("org.telegram.messenger",next(r["package_name"] for r in rules[:index] if "package_name" in r))
            for rs in cfg["route"]["rule_set"]:
                if rs["tag"]!="geoip-telegram":self.assertIn("/SagerNet/",rs["url"])
            self.assertEqual(cfg["inbounds"][0]["address"],["172.19.0.1/30","fdfe:dcba:9876::1/126"])
    def test_qrs(self):
        config={"text":os.urandom(3000).hex()}
        f=p.frames("测试",config)
        self.assertEqual(decode(f+f[:2]),("测试",config))
        with self.assertRaises(Exception): decode(f[:-1])

    def test_remote(self):
        u="https://example.org/s/a?token=abc%2B&v=1"
        self.assertEqual(parse_qs(urlsplit(p.remote(u,"个人")).query)["url"],[u])
        with self.assertRaises(ValueError): p.remote("http://example.org","bad")

    def test_nodes(self):
        for proto in p.TYPES:
            with self.subTest(proto=proto):
                self.check_node(proto)
    def check_node(self,proto):
        exe=os.environ.get("SING_BOX","sing-box")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            st=p.create(proto,"192.0.2.20",443,"example.org",exe)
            if proto!="vless":
                p.certificate(d,st)
            srv,node=p.render(st,d)
            self.assertEqual(len(srv['inbounds']),1)
            self.assertEqual(node['type'],proto)
            public=dict(st)
            if proto in ('tuic','anytls'):
                with self.assertRaises(ValueError):p.link(st)
                public.pop('pin')
            other=p.render(public,d)[1]
            self.assertTrue(p.verify(public,p.link(public),other))
            with self.assertRaises(ValueError): p.verify(public,p.link(public).replace(':443?',':444?'),other)
            docs=[srv]
            for platform in ("android","desktop","apple"):
                for split in (True,False):
                    c=p.client(node,platform,split)
                    self.assertEqual(decode(p.frames(proto,c))[1],c)
                    self.assertNotIn('private_key',json.dumps(c))
                    self.assertNotIn('download_detour',json.dumps(c))
                    self.assertEqual(c['route']['final'],'proxy')
                    docs.append(c)
            for cfg in docs:
                path=d/"config.json"
                path.write_text(json.dumps(cfg),encoding="utf8")
                subprocess.run([exe,"check","-c",str(path)],check=True,timeout=15,cwd=d)

if __name__=="__main__": unittest.main()
