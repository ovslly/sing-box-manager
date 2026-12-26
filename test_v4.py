"""Regression tests for 0.4. No public endpoints or real node credentials."""
import json, os, tempfile, unittest, sys, socket, subprocess
from pathlib import Path
from unittest.mock import patch
from test_menu import m,p
import operations as ops

class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        self.out=self.d/"export"
        self.exe=os.environ["SING_BOX"]
        fixture=patch.multiple(m,CURRENT=self.d,BIN=self.exe,android_strategy=lambda:"ipv4_only",
            state=lambda:p.migrate_state(json.loads((self.d/"state.json").read_bytes())))
        fixture.start()
        self.addCleanup(fixture.stop)
        m.generate(self.d,p.create("vless","192.0.2.2",51000,"example.org",self.exe),self.exe)

    def test_reject_stale_port_all_paths(self):
        file=self.out/"android.json"
        c=json.loads(file.read_bytes())
        c["outbounds"][0]["server_port"]=51001
        m.dump(file,c)
        old=file.read_bytes()
        with patch.object(sys.stdin,"isatty",return_value=True),patch.object(sys.stdout,"isatty",return_value=True),patch.object(m,"send_zmodem") as send:
            for fn in (lambda:m.dispatch("19"),lambda:m.checked_payload(False),lambda:m.refresh_android("lite"),m.desktop_file):
                with self.subTest(fn=fn),self.assertRaisesRegex(ValueError,"server_port"):fn()
            send.assert_not_called()
        self.assertEqual(old,file.read_bytes())

    def test_corrupt_state(self):
        with self.assertRaises(ValueError):p.migrate_state(dict(kind="vless",port=443))
        st=m.state()
        st["public"]="A"*43
        with self.assertRaises(ValueError):p.migrate_state(st)

    def test_two_profiles(self):
        for mode in ("compat","standard","lite"):
            m.refresh_android(mode)
            lite=json.loads((self.out/"android-lite.json").read_bytes())
            standard=json.loads((self.out/"android-standard.json").read_bytes())
            self.assertNotIn("rule_set",json.dumps(lite))
            self.assertEqual(len(standard["route"]["rule_set"]),4)
            self.assertEqual(lite["outbounds"],standard["outbounds"])
            for cfg in (lite,standard):
                self.assertIn("com.google.android.youtube",json.dumps(cfg))
                self.assertEqual(cfg["route"]["final"],"proxy")
        with patch.object(m,"send_zmodem",return_value=True) as send,patch.object(sys.stdin,"isatty",return_value=True),patch.object(sys.stdout,"isatty",return_value=True):
            m.desktop_file(variant="lite")
            send.assert_called_once_with(self.out/"android-lite.json")

    def test_no_restart(self):
        server=self.d/"service/server.json"
        before=server.read_bytes()
        client=(self.out/"android.json").read_bytes()
        with patch.object(m,"enable",side_effect=AssertionError),patch.object(m,"generate",side_effect=AssertionError):
            m.set_remote("https://example.org/test.json")
            self.assertEqual((self.out/"android.json").read_bytes(),client)
            self.assertIn("import-remote-profile",(self.out/"remote.txt").read_text())
            m.set_remote("")
            self.assertFalse((self.out/"remote.txt").exists())
            self.assertNotIn("import-remote-profile",(self.out/"scan.html").read_text(encoding="utf8"))
            m.toggle_mode()
            for name in ("android","desktop","apple"):
                self.assertNotIn("rule_set",json.loads((self.out/(name+".json")).read_bytes())["route"])
            m.toggle_mode()
            self.assertTrue(m.state()["split"])
        self.assertEqual(server.read_bytes(),before)

    def test_keep_custom_route(self):
        f=self.out/"android.json"
        cfg=json.loads(f.read_bytes())
        cfg["route"]["auto_detect_interface"]=False
        m.dump(f,cfg)
        before=f.read_bytes()
        with self.assertRaises(ValueError):m.refresh_android("standard")
        self.assertEqual(before,f.read_bytes())

    def test_remote_interruption(self):
        files=[self.out/"scan.html",self.d/"state.json"]
        before=[f.read_bytes() for f in files]
        real=os.replace
        def interrupt(a,b):
            if b==self.d/"state.json" and not getattr(interrupt,"failed",False):
                interrupt.failed=True
                raise OSError("interrupt")
            real(a,b)
        with patch.object(os,"replace",side_effect=interrupt),self.assertRaises(OSError):
            m.set_remote("https://example.org/test.json")
        self.assertFalse((self.out/"remote.txt").exists())
        self.assertEqual(before,[f.read_bytes() for f in files])

    def test_legacy_refresh(self):
        f=self.out/"android.json"
        cfg=json.loads(f.read_bytes())
        rule=next(r for r in cfg["route"]["rules"] if "package_name" in r)
        rule["package_name"]=[a for a in rule["package_name"] if a!="com.google.android.youtube"]
        m.dump(f,cfg)
        for name in ("android-standard.json","android-lite.json"):(self.out/name).unlink(missing_ok=True)
        m.refresh_android()
        self.assertIn("com.google.android.youtube",f.read_text())
        self.assertTrue((self.out/"android-lite.json").exists())

    def test_udp_paths(self):
        with patch.object(m.diagnose,"probe",return_value=True) as probe:
            m.node_probe()
            probe.assert_called_once_with(self.out/"android.json",self.exe)

    def test_no_cache(self):
        node=json.loads((self.out/"android.json").read_bytes())["outbounds"][0]
        with socket.socket() as unused:
            unused.bind(("127.0.0.1",0))
            node.update(server="127.0.0.1",server_port=unused.getsockname()[1])
            for mode in ("standard","lite"):
                cfg=p.client(node,"android",profile=mode)
                cfg["inbounds"]=[]
                for rs in cfg["route"].get("rule_set",[]):rs["url"]="https://127.0.0.1:4443/test.srs"
                path=self.d/"offline.json"
                m.dump(path,cfg)
                m.check(path)
                proc=subprocess.Popen([self.exe,"run","-c",str(path)],cwd=self.d,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
                try:
                    if mode=="standard":
                        output=proc.communicate(timeout=12)[0]
                        self.assertIn(b"initial rule-set",output)
                        self.assertNotEqual(proc.returncode,0)
                    else:
                        with self.assertRaises(subprocess.TimeoutExpired):proc.communicate(timeout=1)
                finally:
                    if proc.poll() is None:proc.terminate()
                    proc.communicate(timeout=5)

class LifecycleTests(unittest.TestCase):
    def test_interrupted_switch(self):
        with tempfile.TemporaryDirectory() as td,patch.object(m,"HISTORY",Path(td)),patch.object(m,"CURRENT",Path(td)/"current"),patch.object(m,"swap") as swap,patch.object(m,"run") as run:
            old=Path(td)/"old"
            old.mkdir()
            m.begin_switch(old,True,True)
            m.recover_switch()
            swap.assert_called_once_with("current",old)
            run.assert_any_call("systemctl","restart","sbm.service",timeout=35)
            m.recover_switch()
            self.assertEqual(swap.call_count,1)

    def test_expired_certificate(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            st=p.create("hysteria2","192.0.2.5",51234,"example.org","unused")
            p.certificate(d,st)
            self.assertGreaterEqual(p.certificate_days(d,st),363)
            with self.assertRaises(ValueError):p.certificate_days(d,dict(st,sni="other.example"))

    def test_resume_and_history_guards(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            versions=root/"versions"
            versions.mkdir()
            current=versions/"current-node"
            current.mkdir()
            old=versions/"old-node"
            old.mkdir()
            (old/"state.json").write_text("{}")
            with patch.object(m,"HISTORY",versions),patch.object(m,"CURRENT",current),patch.object(m,"ROOT",root),patch.object(m.os,"chmod",wraps=os.chmod) as mode:
                m.protect_history()
                self.assertIn(old,[a.args[0] for a in mode.call_args_list])
                self.assertNotIn(current,[a.args[0] for a in mode.call_args_list])
            with patch.object(ops,"BASE",root):
                (versions/".switch-pending").touch()
                with self.assertRaisesRegex(ValueError,"切换"):ops.check_pending()

    def test_arm_matrix(self):
        workflow=(Path(__file__).parent/".github/workflows/ubuntu.yml").read_text()
        self.assertIn("ubuntu-24.04-arm",workflow)
        self.assertIn("push:",workflow)
