import unittest,sys,types,os,subprocess,shutil,json,tempfile,contextlib
from pathlib import Path
from unittest.mock import patch
if os.name=="nt":
    sys.modules.setdefault("fcntl",types.ModuleType("fcntl"))
    sys.modules.setdefault("grp",types.ModuleType("grp"))
import manager as m
import profilegen as p
from test_operations import Maintenance
from test_menu import Menu
from test_v3 import VersionTests, RecoveryTests, MatrixTests
from test_v4 import ExportTests, LifecycleTests
class Release(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"),"Linux PTYs")
    def test_zmodem_roundtrip(self):
        # Use real pseudo terminals with a clean receiver and synthetic data only.
        import pty,select,tty,time
        with tempfile.TemporaryDirectory() as td,contextlib.ExitStack() as stack:
            work=Path(td)
            tools=Path("/usr/bin")
            if not all((tools/x).is_file() for x in ("rz","sz")):
                if os.environ.get("GITHUB_ACTIONS")!="true":
                    self.skipTest("optional lrzsz package unavailable")
                # No host installation. Use the runner's configured Ubuntu package index.
                subprocess.run(["apt-get","download","lrzsz"],cwd=work,timeout=60,check=True)
                deb,=work.glob("lrzsz*.deb")
                subprocess.run(["dpkg-deb","-x",deb,work],timeout=15,check=True)
                tools=work/"usr/bin"
            recv=work/"received"
            recv.mkdir()
            src=work/"sbm-sfa-demo.json"
            src.write_bytes(b'{"test":"'+b'0123456789'*600+b'"}\n')
            def endpoint(argv,cwd):
                master,slave=pty.openpty()
                stack.callback(os.close,master)
                stack.callback(os.close,slave)
                tty.setraw(slave)
                proc=stack.enter_context(subprocess.Popen(argv,stdin=slave,stdout=slave,cwd=cwd))
                stack.callback(proc.kill)
                return master,proc
            sender_code="""import sys,subprocess,termios
from pathlib import Path
import manager as m
def run(program,*args,**kw):
    assert program=='/usr/bin/sz'
    subprocess.run([sys.argv[1],*args],check=True,**kw)
m.run=run
before=termios.tcgetattr(0)
m.transmit_sz(Path(sys.argv[2]))
assert termios.tcgetattr(0)==before
"""
            tx,sender=endpoint([sys.executable,"-c",sender_code,tools/"sz",src],Path(__file__).resolve().parent)
            # A terminal consumes the sender's start request before launching rz.
            # Starting both independently can send two conflicting initial replies.
            intro=b""
            while b"\n" not in intro and b"\x8a" not in intro:
                self.assertTrue(select.select([tx],[],[],5)[0],"No ZMODEM request")
                intro+=os.read(tx,4096)
                self.assertLess(len(intro),256)
            self.assertIn(b"**\x18B00",intro)
            rx,receiver=endpoint([tools/"rz","-b","-q","-t","20"],recv)
            end=time.monotonic()+50
            received=recv/src.name
            while sender.poll() is None or receiver.poll() is None:
                if time.monotonic()>=end:
                    self.fail(f"ZMODEM timeout: sz={sender.poll()} rz={receiver.poll()} "
                              f"complete={received.exists() and received.read_bytes()==src.read_bytes()}")
                for fd in select.select([rx,tx],[],[],0.1)[0]:
                    data=os.read(fd,4096)
                    dest=tx if fd==rx else rx
                    while data:data=data[os.write(dest,data):]
            self.assertEqual((sender.returncode,receiver.returncode),(0,0))
            self.assertEqual((recv/src.name).read_bytes(),src.read_bytes())

    def test_bootstrap(self):
        import tarfile
        base=Path(__file__).resolve().parent
        script=base/"sb.sh"
        self.assertIn("bash <(curl -fsSL https://raw.githubusercontent.com/ovslly/sing-box-manager/main/sb.sh)",
                      (base/"README.md").read_text(encoding="utf8"))
        if os.name!="posix" or not shutil.which("bash"):
            self.skipTest("requires Bash and GNU tar")
        subprocess.run(["bash","-n",str(script)],check=True)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            src=root/"source"
            src.mkdir()
            for name in ("manager.py","profilegen.py","diagnose.py","operations.py","maintenance.sh","bbr.sh","sbm.service"):
                (src/name).write_text("fixture")
            (src/"install.sh").write_text('read -r reply\nprintf "%s|%s|%s" "$0" "$*" "$reply" > "$RESULT"\nexit "$RC"\n')
            # First verify the published inventory, then substitute test-package hashes.
            import hashlib,re
            raw=script.read_text(encoding="utf8")
            hashes=re.findall(r"^([a-f0-9]{64})  ([a-z0-9.]+)$",raw,re.M)
            self.assertEqual(len(hashes),8)
            for digest,name in hashes:
                self.assertEqual(hashlib.sha256((base/name).read_bytes()).hexdigest(),digest)
                raw=raw.replace(digest,hashlib.sha256((src/name).read_bytes()).hexdigest())
            script=root/"bootstrap.sh"
            script.write_text(raw,encoding="utf8")
            with tarfile.open(root/"pkg.tar.gz","w:gz") as t:
                t.add(src,arcname="sing-box-manager-main")
            for name,body in {
                "curl":'while [[ $# -gt 0 ]];do if [[ $1 == -o ]];then cp "$PKG" "$2";exit $?;fi;shift;done;exit 1',
                "sudo":'[[ $1 == -- ]] || exit 1; shift; exec "$@"'
            }.items():
                tool=root/name
                tool.write_text("#!/bin/bash\n"+body+"\n")
                tool.chmod(0o755)
            env=dict(os.environ,PATH=td+":"+os.environ["PATH"],PKG=str(root/"pkg.tar.gz"),RESULT=str(root/"result"))
            for arg in ("","--update-menu","--update-android","--resume","--no-menu","--invalid"):
                rc=7 if arg=="--resume" else 0
                output=root/"result"
                output.unlink(missing_ok=True)
                result=subprocess.run(["bash","-c",'bash <(cat "$1") "$2"',"test",str(script),arg]
                                      if arg else ["bash","-c",'bash <(cat "$1")',"test",str(script)],
                                      env=dict(env,RC=str(rc)),input="menu\n",text=True,timeout=10)
                if arg=="--invalid":
                    self.assertEqual(result.returncode,2)
                    self.assertFalse(output.exists())
                    continue
                self.assertEqual(result.returncode,rc)
                path,option,reply=output.read_text().split("|")
                self.assertEqual((option,reply),(arg,"menu"))
                self.assertFalse(Path(path).parent.parent.exists())

            output.unlink(missing_ok=True)
            (src/"manager.py").write_text("tampered")
            with tarfile.open(root/"pkg.tar.gz","w:gz") as t:
                t.add(src,arcname="sing-box-manager-main")
            result=subprocess.run(["bash",script],env=dict(env,RC="0"),input="menu\n",text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse(output.exists())

    def test_sb_entry(self):
        base=Path(__file__).resolve().parent
        installer=(base/"install.sh").read_text(encoding="utf8")
        self.assertIn("ln -sT /usr/local/bin/sbm /usr/local/bin/sb",installer)
        self.assertIn("command -v sb",installer)
        self.assertIn("os.readlink(ALIAS)==str(CMD)",(base/"operations.py").read_text(encoding="utf8"))
        if os.name=="nt" or not shutil.which("bash"):
            return
        for file in ("install.sh","maintenance.sh","bbr.sh"):
            subprocess.run(["bash","-n",str(base/file)],check=True)
        func="install_sb() {"+installer.split("install_sb() {",1)[1].split("\n}",1)[0]+"\n}"
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            (root/"sbm").touch(mode=0o755)
            cmd=func.replace("/usr/local/bin",td)+"\ninstall_sb"
            env=dict(os.environ,PATH=td+":/usr/bin:/bin")
            for name in ("ln","readlink"):
                (root/name).symlink_to(shutil.which(name))
            env["PATH"]=td
            for _ in range(2):
                subprocess.run(["/bin/bash","-ec",cmd],env=env,check=True)
                self.assertTrue((root/"sb").samefile(root/"sbm"))
            (root/"sb").unlink()
            (root/"sb").write_text("other program")
            (root/"sb").chmod(0o755)
            subprocess.run(["/bin/bash","-ec",cmd],env=env,check=True)
            self.assertEqual((root/"sb").read_text(),"other program")

    def test_refresh_android(self):
        from test_sbm import decode
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)
            exe=os.environ.get("SING_BOX","sing-box")
            st=p.create("vless","192.0.2.10",443,"example.org",exe)
            st["url"]="https://example.org/test.json"
            m.generate(d,st,exe)
            st=json.loads((d/"state.json").read_bytes())
            out=d/"export"
            cfg=json.loads((out/"android.json").read_text())
            cfg=p.client(cfg["outbounds"][0],"android",legacy=True)
            cfg["route"].pop("auto_detect_interface",None)
            cfg["inbounds"][0]["strict_route"]=True
            cfg["log"]["level"]="warn"
            m.dump(out/"android.json",cfg)
            (out/"scan.html").write_text("old")
            before={f:f.read_bytes() for f in d.rglob("*") if f.is_file()}
            with patch.object(m,"CURRENT",d),patch.object(m,"state",return_value=st),patch.object(m,"BIN",exe),patch.object(m,"android_strategy",return_value="prefer_ipv4"):
                with patch.object(m,"check",side_effect=ValueError("bad profile")):
                    with self.assertRaisesRegex(ValueError,"bad profile"):
                        m.refresh_android()
                self.assertTrue(all(f.read_bytes()==v for f,v in before.items()))
                m.refresh_android()
                m.refresh_android()
            cfg=p.client(cfg["outbounds"][0],"android",strategy="prefer_ipv4")
            cfg["log"]["level"]="warn"
            self.assertEqual(json.loads((out/"android.json").read_text()),cfg)
            self.assertEqual(decode([m.static_frame("SBM-vless",cfg)])[1],cfg)
            html=(out/"scan.html").read_text(encoding="utf8")
            self.assertIn("Android QRS",html)
            self.assertIn((out/"node.txt").read_text(),html.replace("&amp;","&"))
            self.assertIn((out/"remote.txt").read_text(),html.replace("&amp;","&"))
            for f,v in before.items():
                if f.name in ("android.json","scan.html",*m.VARIANTS):
                    self.assertEqual((d/(f.name+".previous")).read_bytes(),v)
                else:
                    self.assertEqual(f.read_bytes(),v)

    def test_ipv4_profile(self):
        from test_sbm import decode
        exe=os.environ.get("SING_BOX","sing-box")
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            (root/"export").mkdir()
            src=root/"export/android.json"
            for kind in p.TYPES:
                st=p.create(kind,"192.0.2.10",443,"example.org",exe)
                if kind!="vless":
                    p.certificate(root,st)
                node=p.render(st,root)[1]
                for split in (True,False):
                    with self.subTest(kind=kind,split=split),patch.object(m,"CURRENT",root),patch.object(m,"state",return_value=st),patch.object(m,"BIN",exe):
                        original=p.client(node,"android",split)
                        original["log"]["level"]="warn"
                        m.dump(src,original)
                        before=src.read_bytes()
                        with patch.object(m,"validate_export"):name,cfg=m.checked_payload("ipv4")
                        self.assertEqual(name,"SBM-IPv4-"+kind)
                        expected=json.loads(before)
                        expected["dns"]["strategy"]="ipv4_only"
                        for rule in expected["route"]["rules"]:
                            if rule.get("action")=="resolve":rule["strategy"]="ipv4_only"
                        expected["inbounds"][0]["address"]=["172.19.0.1/30"]
                        self.assertEqual(cfg,expected)
                        self.assertEqual(decode(p.frames(name,cfg)),(name,cfg))
                        if kind=="vless":
                            self.assertEqual(decode([m.static_frame(name,cfg)]),(name,cfg))
                        self.assertEqual(src.read_bytes(),before)
                        self.assertEqual(m.android_payload(),("SBM-"+kind,original))

    def test_ipv4_menu(self):
        for choice,func in (("7","android_qrs"),("8","qr_file")):
            with patch.object(m,"state",return_value={"kind":"vless"}),patch("builtins.input",return_value=choice),patch.object(m,func) as show:
                m.qr_menu()
                show.assert_called_once_with("ipv4")

    def test_ipv4_rejects_incompatible_export(self):
        with tempfile.TemporaryDirectory() as t,patch.object(m,"CURRENT",Path(t)),patch.object(m,"state",return_value={"kind":"vless"}):
            (Path(t)/"export").mkdir()
            src=Path(t)/"export/android.json"
            for changed in ("route","dns","address"):
                cfg=p.client({"type":"vless","tag":"proxy"},"android")
                if changed=="address":
                    cfg["inbounds"][0]["address"]=["fdfe:dcba:9876::1/126"]
                else:
                    del cfg[changed]
                m.dump(src,cfg)
                with self.assertRaises(ValueError):
                    m.android_payload("ipv4")
                self.assertEqual(json.loads(src.read_bytes()),cfg)

    def test_bundle(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)
            exe=os.environ.get("SING_BOX","sing-box")
            st=p.create("hysteria2","192.0.2.10",8443,"example.org",exe)
            st["url"]="https://example.org/test.json"
            (d/"service").mkdir()
            p.certificate(d/"service",st)
            m.generate(d,st,exe)
            out=d/"export"
            self.assertEqual(len(list(out.iterdir())),8)
            self.assertTrue((out/"remote.txt").read_text().startswith("sing-box://"))
            for f in out.iterdir():
                self.assertNotIn(b"PRIVATE KEY",f.read_bytes())
            self.assertTrue((out/"node.txt").read_text().startswith("hysteria2://"))
    def test_rollback_logic(self):
        from unittest.mock import MagicMock,call
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            a=root/"first";b=root/"second"
            a.mkdir();b.mkdir()
            current=MagicMock()
            current.is_symlink.return_value=True
            current.resolve.return_value=a
            with patch.object(m,"CURRENT",current),patch.object(m,"HISTORY",root),patch.object(m,"service_ready"),patch.object(m,"swap") as swap,patch.object(m.subprocess,"run",return_value=types.SimpleNamespace(returncode=0)),patch.object(m,"run",side_effect=[RuntimeError("failed"),None]) as run:
                with self.assertRaises(RuntimeError):m.enable(b)
                self.assertEqual(swap.call_args_list,[call("current",b),call("current",a)])
                run.assert_called_with("systemctl","start","sbm.service")
    def test_rollback(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            a=root/"first";b=root/"second"
            a.mkdir();b.mkdir()
            now=root/"current"
            try:now.symlink_to(a,target_is_directory=True)
            except OSError:self.skipTest("OS cannot create link")
            with patch.object(m,"CURRENT",now),patch.object(m,"ROOT",root),patch.object(m,"HISTORY",root),patch.object(m,"service_ready"),patch.object(m.subprocess,"run",return_value=types.SimpleNamespace(returncode=0)),patch.object(m,"run",side_effect=[RuntimeError("failed"),None]):
                with self.assertRaises(RuntimeError):m.enable(b)
                self.assertEqual(now.resolve(),a)
if __name__=="__main__":unittest.main()
