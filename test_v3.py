import json, os, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from test_menu import m,p
import operations as ops
import test_operations

class VersionTests(unittest.TestCase):
    def test_schema(self):
        old=dict(p.create("vless","192.0.2.4",52101,"example.org",os.environ["SING_BOX"]),custom=1)
        st=p.migrate_state(old)
        self.assertEqual(st["schema_version"],1)
        self.assertEqual(st["profile"],"standard")
        self.assertEqual(p.migrate_state(st),st)
        self.assertTrue(old.items()<=st.items())
        self.assertNotIn("schema_version",old)
        for value in (-1,2,"1",True):
            with self.assertRaises(ValueError):p.migrate_state(dict(old,schema_version=value))
    def test_profiles(self):
        from test_sbm import decode
        for k in p.TYPES:
            node={"type":k,"tag":"proxy"}
            for mode in ("standard","compat","preview","lite"):
                cfg=p.client(node,"android",profile=mode)
                self.assertEqual(cfg["route"]["final"],"proxy")
                self.assertEqual(cfg["route"]["default_domain_resolver"],"localdns")
                self.assertEqual(decode(p.frames("test",cfg))[1],cfg)
                if mode=="lite":
                    self.assertNotIn("rule_set",json.dumps(cfg))
                    self.assertIn("cn",cfg["dns"]["rules"][0]["domain_suffix"])
                    self.assertIn("org.telegram.messenger",json.dumps(cfg))
                elif mode=="compat":
                    self.assertNotIn("http_client",json.dumps(cfg))
                    self.assertTrue(all(r["download_detour"]=="proxy" for r in cfg["route"]["rule_set"]))
                else:self.assertEqual(cfg["route"]["default_http_client"],"rs")
        with self.assertRaises(ValueError):p.client({},"android",profile="future")
    def test_listen(self):
        with patch.object(m,"v6_available",return_value=False):
            self.assertEqual(m.listen_address(),"0.0.0.0")
            m.probe_port("vless",0)
        with patch.object(m,"v6_available",return_value=True):
            self.assertEqual(m.listen_address(),"::")
    def test_cache(self):
        m._cache.clear()
        with patch.object(m,"lookup_ip",return_value="8.8.8.8") as api,patch.object(m.time,"monotonic",side_effect=[0,2,125]):
            for _ in range(3):self.assertEqual(m.cached_ip(),"8.8.8.8")
            self.assertEqual(api.call_count,2)
        m._cache.clear()
    def test_prune(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(ops,"BACK",Path(tmp)):
            for i in range(8):
                (ops.BACK/f"auto-20261210-00000{i}-abcdefgh.tar.gz").touch()
            manual=ops.BACK/"sbm-saved.tar.gz"
            manual.touch()
            ops.prune()
            self.assertTrue(manual.exists())
            self.assertEqual(len(list(ops.BACK.glob("auto-*"))),5)
    def test_interrupted_refresh(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            out=d/"export"
            out.mkdir()
            old=d/".refresh-pending"
            old.mkdir()
            for target in (out/"android.json",out/"scan.html",d/"state.json"):
                target.write_bytes(b"partial")
                (old/target.name).write_bytes(b"safe")
            m.recover_refresh(d)
            self.assertFalse(old.exists())
            self.assertTrue(all(x.read_bytes()==b"safe" for x in (out/"android.json",out/"scan.html",d/"state.json")))
    @unittest.skipUnless(os.name=="posix","Linux temporary files")
    def test_orphan(self):
        with tempfile.TemporaryDirectory() as td,patch.object(m,"ROOT",Path(td)):
            with tempfile.NamedTemporaryFile(dir="/tmp",prefix="sbm-sfa-",suffix=".json",delete=False) as f:
                m.track_export(f.name,f.fileno())
            path=Path(f.name)
            self.addCleanup(path.unlink,missing_ok=True)
            m.clean_export()
            self.assertFalse(path.exists())
    def test_migrate_and_switch(self):
        exe=os.environ.get("SING_BOX","sing-box")
        with tempfile.TemporaryDirectory() as td,patch.object(m,"CURRENT",Path(td)),patch.object(m,"BIN",exe),patch.object(m,"android_strategy",return_value="prefer_ipv4"):
            root=Path(td)
            st=p.create("vless","192.0.2.21",41101,"example.org",exe)
            m.generate(root,st,exe)
            m.dump(root/"state.json",st)
            with patch.object(m,"state",side_effect=lambda:p.migrate_state(json.loads((root/"state.json").read_bytes()))):
                before=(root/"service/server.json").read_bytes()
                for mode in ("compat","lite","preview","standard"):
                    m.refresh_android(mode)
                    cfg=json.loads((root/"export/android.json").read_bytes())
                    self.assertEqual(cfg["outbounds"][0]["uuid"],st["uuid"])
                    self.assertEqual(json.loads((root/"state.json").read_bytes())["profile"],mode)
                    self.assertEqual("rule_set" in cfg["route"],mode!="lite")
                self.assertEqual((root/"service/server.json").read_bytes(),before)

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        test_operations.Maintenance.setUp(self)
    def test_interrupt(self):
        import shutil
        save=ops.BACK/"program-abcdefgh"
        shutil.copytree(ops.APP,save)
        ops.begin_upgrade(save,False)
        (ops.APP/"manager.py").write_bytes(b"partial")
        self.assertTrue(ops.recover())
        self.assertFalse(ops.recover())
        ops.check_install()
    def test_corrupt_listener(self):
        d=ops.BASE/"current/service"
        d.mkdir(parents=True)
        (d/"server.json").write_text('{"inbounds":[{"type":"tuic","listen_port":53031}]}')
        with patch.object(ops.subprocess,"check_output",side_effect=["17","pid=171,","17","pid=17,"]):
            with self.assertRaises(ValueError):ops.listener_ready()
            ops.listener_ready()
    def test_tamper(self):
        import shutil
        save=ops.BACK/"program-abcdefgh"
        shutil.copytree(ops.APP,save)
        ops.begin_upgrade(save,False)
        (save/ops.CORE).write_bytes(b"modified")
        with self.assertRaises(ValueError):ops.recover()
        self.assertEqual((ops.APP/ops.CORE).read_bytes(),b"mock core")

class MatrixTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS")=="true","disposable Linux CI")
    def test_installed_preflight(self):
        with tempfile.TemporaryDirectory() as td,patch.object(ops,"BASE",Path(td)):
            ops.verify(Path(os.environ["SING_BOX"]))

    def test_client_engines(self):
        import hashlib,tarfile,urllib.request
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td)
            engines={"1.14.11":Path(os.environ["SING_BOX"]).resolve()}
            for version,digest in [
                ("1.13.12","1540533adb3df24f5ad5f14b5c7ca3dbc2401b10a1c1eb278fcadcada47ec6c4"),
                ("1.15.0-beta.5","7dc15f82b55ee52898286873e67fa8b32247a5f4de872ab4f7ab0cab79c54d90")]:
                exe=Path("../work",version+".exe").resolve()
                if os.environ.get("GITHUB_ACTIONS")=="true":
                    import platform
                    arch="arm64" if platform.machine() in ("aarch64","arm64") else "amd64"
                    if arch=="arm64":
                        digest={"1.13.12":"1ffa3b48ad6fa98f9fd810482e39bdd5b6157782ef11ce37d67bdcfd9338547a","1.15.0-beta.5":"ed4b3a3d05c237f0e2a9ac280839b740df0a778cfb7b37568660d30147c5ad4d"}[version]
                    name="sing-box-"+version+"-linux-"+arch
                    pkg=tmp/(version+".tar.gz")
                    url=f"https://github.com/SagerNet/sing-box/releases/download/v{version}/{name}.tar.gz"
                    subprocess.run(["curl","-q","--proto","=https","-fsSL","--retry","2","-o",pkg,url],timeout=120,check=True)
                    self.assertEqual(hashlib.sha256(pkg.read_bytes()).hexdigest(),digest)
                    exe=tmp/version
                    with tarfile.open(pkg) as tar:
                        exe.write_bytes(tar.extractfile(name+"/sing-box").read())
                    exe.chmod(0o700)
                if exe.exists():engines[version]=exe
            for version,exe in engines.items():
                target={"1.13.12":"compat","1.14.11":"standard","1.15.0-beta.5":"preview"}[version]
                p.validate_templates(exe,(target,"lite"),server=False)
                print("Android check OK",version,target,"lite",flush=True)
