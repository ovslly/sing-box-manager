import unittest,sys,types,os,subprocess,shutil,json,tempfile,contextlib
from pathlib import Path
from unittest.mock import patch
if os.name=="nt":
    sys.modules.setdefault("fcntl",types.ModuleType("fcntl"))
    sys.modules.setdefault("grp",types.ModuleType("grp"))
import manager as m
import profilegen as p

class Menu(unittest.TestCase):
    def setUp(self):m._cache.clear()
    def test_private_not_selected(self):
        with patch.object(m,"lookup_ip",side_effect=["10.1.0.7","8.8.8.8"]):
            self.assertEqual(m.detect_ip(),"8.8.8.8")
    def test_offline(self):
        with patch.object(m,"lookup_ip",side_effect=OSError):
            self.assertIsNone(m.detect_ip())
    def test_quick(self):
        for kind in ("hysteria2","tuic","anytls"):
            with patch.object(m,"random_port",return_value=32001),patch.object(m,"detect_ip",return_value="8.8.8.8"),patch("builtins.input",side_effect=AssertionError):
                self.assertEqual(m.defaults(kind),("8.8.8.8",32001,"8.8.8.8",True))
    def test_reality(self):
        with patch.object(m,"detect_ip",return_value="8.8.8.8"),patch.object(m,"random_port",return_value=34999),patch.object(m.diagnose,"rank",return_value=[(20,22,"example.org")]),patch("builtins.input",side_effect=AssertionError):
            self.assertEqual(m.defaults("vless"),("8.8.8.8",34999,"example.org",True))
    def test_manual(self):
        with patch.object(m,"detect_ip",return_value=None),patch("builtins.input",side_effect=["","node.example.org"]):
            self.assertEqual(m.defaults("tuic")[0],"node.example.org")
    def test_no_candidate(self):
        with patch.object(m,"detect_ip",return_value="8.8.8.8"),patch.object(m.diagnose,"rank",return_value=[]):
            with self.assertRaises(ValueError):m.defaults("vless")
    def test_port_retry(self):
        import errno
        for kind in p.TYPES:
            with patch.object(m.secrets,"randbelow",side_effect=[0,40000]),patch.object(m,"probe_port",side_effect=[OSError(errno.EADDRINUSE,"busy"),None]) as probe:
                self.assertEqual(m.random_port(kind),60000)
                self.assertEqual([a.args for a in probe.call_args_list],[(kind,20000),(kind,60000)])
        with patch.object(m,"probe_port",side_effect=OSError(errno.EADDRINUSE,"busy")):
            with self.assertRaises(ValueError):m.random_port("tuic")

    def test_strategy(self):
        with patch.object(m.subprocess,"check_output",return_value="2001:4860:4860::8888"):
            self.assertEqual(m.android_strategy(),"prefer_ipv4")
        m._cache.clear()  # simulate expiry before probing a different network
        with patch.object(m.subprocess,"check_output",side_effect=OSError):
            self.assertEqual(m.android_strategy(),"ipv4_only")
        with patch.dict(os.environ,SB_V6="0"):
            self.assertEqual(m.android_strategy(),"ipv4_only")

    def test_download(self):
        s=m.scp_command("ubuntu","2001:db8::1",2222,Path("/tmp/sbm-sfa-abcd.json"))
        self.assertIn("ubuntu@[2001:db8::1]:/tmp/sbm-sfa-abcd.json",s)
        self.assertIn("DesktopDirectory",s)
        self.assertIn("-P 2222",s)
        with self.assertRaises(ValueError):m.scp_command("a;id","example.org",22,Path("/tmp/a.json"))

    def test_layout(self):
        import io,re
        with patch.object(m,"CURRENT",Path("missing-node")),contextlib.redirect_stdout(io.StringIO()) as out:
            m.menu()
        lines=out.getvalue().splitlines()
        self.assertEqual(list(int(a.group(1)) for l in lines if (a:=re.match(r'^ *(\d+)\.',l))),list(range(1,29))+[0])
        self.assertTrue(any("官方安卓" in l for l in lines))
        self.assertTrue(any("一键无域名 REALITY" in l for l in lines))
    def test_one_confirmation(self):
        for kind in p.TYPES:
            with tempfile.TemporaryDirectory() as t,patch.object(m,"CURRENT",Path(t)/"current"),patch.object(m,"HISTORY",Path(t)),patch.object(m,"defaults",return_value=("8.8.8.8",443,"example.org",True)),patch.object(m.socket,"socket"),patch.object(p,"create",return_value=dict(kind=kind,addr="8.8.8.8",port=443,sni="example.org")),patch.object(p,"certificate"),patch.object(m,"generate"),patch.object(m,"enable") as enabled,patch("builtins.input",side_effect=["y"]) as answer:
                m.setup(kind)
                self.assertEqual(answer.call_count,1)
                enabled.assert_called_once()
    def test_show_links(self):
        import io
        with tempfile.TemporaryDirectory() as t,patch.object(m,"CURRENT",Path(t)),patch.object(m,"state",return_value={"kind":"vless"}):
            d=Path(t)/"export"
            d.mkdir()
            link="vless://demo@example.org:443?security=reality#SBM-vless"
            (d/"node.txt").write_text(link)
            (d/"remote.txt").write_text("sing-box://import-remote-profile?url=secret")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                m.dispatch("5")
            self.assertIn(link,out.getvalue().splitlines())
            self.assertNotIn("secret",out.getvalue())
            self.assertIn(str(d/"android.json"),out.getvalue())
            (d/"node.txt").unlink()
            with contextlib.redirect_stdout(io.StringIO()) as out:
                m.dispatch("5")
            self.assertIn("scan.html",out.getvalue())
    def test_auto_link_tty_only(self):
        for tty in (False,True):
            with tempfile.TemporaryDirectory() as t,patch.object(m,"HISTORY",Path(t)),patch.object(m,"CURRENT",Path(t)/"current"),patch.object(m,"service_ready"),patch.object(m,"swap"),patch.object(m,"run"),patch.object(m.subprocess,"run",return_value=types.SimpleNamespace(returncode=1)),patch.object(m.time,"sleep"),patch.object(sys.stdin,"isatty",return_value=True),patch.object(sys.stdout,"isatty",return_value=tty),patch.object(m,"show_links") as show:
                d=Path(t)/"version"
                d.mkdir()
                m.enable(d)
                self.assertEqual(show.call_count,int(tty))
    def test_android_default(self):
        with patch.object(m,"state",return_value={"kind":"vless"}),patch("builtins.input",return_value=""),patch.object(m,"android_qrs") as show:
            m.qr_menu()
            show.assert_called_once()
    def test_direct_qr(self):
        with patch("builtins.input",side_effect=AssertionError),patch.object(m,"android_qrs") as show:
            m.dispatch("20")
            show.assert_called_once_with(auto=True)

    def test_auto_small_screen(self):
        import io,select
        cfg={"data":os.urandom(700).hex()}
        buf=io.StringIO()
        with patch.dict(os.environ,TERM="xterm"),patch.object(m,"checked_payload",return_value=("SBM-vless",cfg)),patch.object(m.shutil,"get_terminal_size",return_value=os.terminal_size((80,24))),patch.object(select,"select",return_value=([1],[],[])),patch.object(sys,"stdin",io.StringIO("\n")),patch.object(sys.stdin,"isatty",return_value=True),contextlib.redirect_stdout(buf),patch.object(buf,"isatty",return_value=True):
            m.dispatch("20")
        self.assertIn("▀",buf.getvalue())
        self.assertIn("1/",buf.getvalue())
        self.assertIn("\033[?1049l",buf.getvalue())

    def test_send_or_manual(self):
        import io
        for sent in (True,False):
            with tempfile.TemporaryDirectory() as d,patch.object(m,"CURRENT",Path(d)),patch.object(m,"state",return_value={"kind":"vless"}),patch.object(m,"check"),patch.object(sys.stdin,"isatty",return_value=True),patch.object(sys.stdout,"isatty",return_value=True),patch.object(m,"send_zmodem",return_value=sent) as send,patch.object(m,"manual_file") as manual:
                src=Path(d)/"export/android.json"
                src.parent.mkdir()
                src.write_bytes(b'{"fixture":true}')
                with patch.object(m,"validate_export"),patch("builtins.input",return_value=""):m.dispatch("23")
                send.assert_called_once_with(src)
                self.assertEqual(manual.call_count,int(not sent))
                self.assertTrue(src.exists())

    def test_sz_cleanup(self):
        import io
        for failure in (None,subprocess.TimeoutExpired("sz",45),subprocess.CalledProcessError(1,"sz"),KeyboardInterrupt()):
            with tempfile.TemporaryDirectory() as d:
                src=Path(d)/"android.json"
                src.write_bytes(b'{"test":true}')
                files=[]
                def transmit(file):
                    files.append(file)
                    self.assertEqual(file.read_bytes(),src.read_bytes())
                    self.assertNotEqual(file,src)
                    if os.name=="posix":
                        self.assertEqual(file.stat().st_mode&0o777,0o600)
                    if failure:raise failure
                with patch.object(m,"ensure_sz",return_value=True),patch.object(m,"transmit_sz",side_effect=transmit),contextlib.redirect_stdout(io.StringIO()):
                    if isinstance(failure,KeyboardInterrupt):
                        with self.assertRaises(KeyboardInterrupt):m.send_zmodem(src)
                    else:self.assertEqual(m.send_zmodem(src),not failure)
                self.assertFalse(files[0].exists())
                self.assertTrue(src.exists())

    def test_refresh_menu(self):
        with patch.object(sys.stdin,"isatty",return_value=False),patch.object(m,"refresh_android") as refresh:
            m.dispatch("22")
            refresh.assert_called_once()

    def test_android_diagnostic(self):
        from test_sbm import decode
        for kind in p.TYPES:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as d:
                root=Path(d)
                (root/"export").mkdir()
                src=root/"export/android.json"
                node={"tag":"proxy","type":kind,"server":"192.0.2.1","server_port":443}
                m.dump(src,p.client(node,"android"))
                before=src.read_bytes()
                with patch.object(m,"CURRENT",root),patch.object(m,"state",return_value={"kind":kind}):
                    name,cfg=m.android_payload(True)
                    self.assertEqual(m.android_payload(False)[1],json.loads(before))
                self.assertIn("TEST",name)
                self.assertEqual(cfg["outbounds"][0],node)
                self.assertTrue(cfg["route"]["auto_detect_interface"])
                self.assertEqual(cfg["route"]["final"],"proxy")
                self.assertNotIn("rule_set",json.dumps(cfg))
                self.assertNotIn("http_clients",cfg)
                self.assertEqual(src.read_bytes(),before)
                self.assertEqual(decode([m.static_frame(name,cfg)]),(name,cfg))
    def test_android_roundtrip(self):
        from test_sbm import decode
        cfg={"test":os.urandom(1000).hex()}
        for cols,rows in [(80,24),(120,40)]:
            frames=m.terminal_frames("SBM-vless",cfg,cols,rows)
            self.assertEqual(decode(frames),("SBM-vless",cfg))
            for value in frames[:1]:
                grid=p.matrix(value)
                lines=m.qr_lines(grid)
                self.assertLess(len(lines),rows-1)
                self.assertLess(len(grid),cols)
                pairs={" ": (0,0),"▄":(0,1),"▀":(1,0),"█":(1,1)}
                recovered=[[pairs[ch][i] for ch in line] for line in lines for i in (0,1)]
                self.assertEqual(grid,recovered[:len(grid)])
    def test_small_window(self):
        with self.assertRaises(ValueError):m.terminal_frames("test",{},30,15)
    def test_no_remote(self):
        with patch.object(m,"state",return_value={"kind":"vless"}),patch("builtins.input",return_value="2"),patch.object(m,"audit_url") as audit:
            with self.assertRaisesRegex(ValueError,"HTTPS"):m.qr_menu()
            audit.assert_not_called()
    def test_static_screen(self):
        import io,select
        from test_sbm import decode
        cfg={"type":"tun","payload":"fixture"}
        grids=m.static_grids("SBM-vless",cfg)
        self.assertTrue(grids)
        minimum=len(grids[-1])
        sizes=[os.terminal_size((minimum,30)),os.terminal_size((205,100))]
        sizes.append(sizes[-1])
        with patch.object(m.shutil,"get_terminal_size",side_effect=sizes),patch.object(select,"select",side_effect=[([],[],[]),([],[],[]),([1],[],[])]),patch.object(sys,"stdin",io.StringIO("\n")),contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertTrue(m.terminal_static("SBM-vless",cfg))
        display=out.getvalue()
        self.assertIn("缩小字号",display)
        self.assertEqual(display.count("SSH"),1)
        self.assertEqual(display.count("\033[2J"),2)
        self.assertIn("\033[?1049l",display)
        self.assertIn("▀",display)
        self.assertNotIn("补帧",display)
        self.assertEqual(decode([m.static_frame("SBM-vless",cfg)]),("SBM-vless",cfg))

    def test_static_too_small(self):
        import io,select
        with patch.object(m.shutil,"get_terminal_size",return_value=os.terminal_size((72,18))),patch.object(select,"select",return_value=([1],[],[])),patch.object(sys,"stdin",io.StringIO("m\n")),contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertFalse(m.terminal_static("SBM-vless",{"payload":os.urandom(800).hex()}))
        self.assertNotIn("▀",out.getvalue())
        self.assertIn("\033[?1049l",out.getvalue())
        self.assertEqual(m.static_grids("large",{"payload":os.urandom(5000).hex()}),[])

    def test_static_restore_on_interrupt(self):
        import io,select
        with patch.object(m.shutil,"get_terminal_size",return_value=os.terminal_size((220,110))),patch.object(select,"select",side_effect=KeyboardInterrupt),contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(KeyboardInterrupt):
                m.terminal_static("SBM-vless",{})
        self.assertIn("\033[?1049l",out.getvalue())

    def test_terminal_loop(self):
        import io,select
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"export").mkdir()
            (root/"export/android.json").write_text('{"test":true}')
            buf=io.StringIO()
            with patch.dict(os.environ,TERM="xterm"),patch.object(m,"CURRENT",root),patch.object(m,"state",return_value={"kind":"vless"}),patch.object(m.shutil,"get_terminal_size",return_value=os.terminal_size((90,36))),patch.object(select,"select",side_effect=[([],[],[]),([1],[],[])]),patch.object(sys,"stdin",io.StringIO("\n")),patch.object(sys.stdin,"isatty",return_value=True),contextlib.redirect_stdout(buf),patch.object(buf,"isatty",return_value=True),patch("builtins.input",return_value="9"),patch.object(m,"validate_export"):
                m.qr_menu()
            self.assertEqual(buf.getvalue().count("\033[H"),2)
            self.assertIn("\033[?1049l",buf.getvalue())
    def test_recovery_cycle(self):
        import base64,struct
        from test_sbm import decode
        cfg={"payload":os.urandom(700).hex()}
        values=m.terminal_frames("node",cfg,120,40)
        self.assertLessEqual(len(p.matrix(values[0])),57)
        raw=[base64.b64decode(v) for v in values]
        for seed in range(len(raw)):
            known={seed:raw[seed][20:]}
            packets=[base64.b64decode(v) for v in m.repair_frames(values)]
            for _ in range(len(raw)):
                for pkt in packets:
                    degree,a,b=struct.unpack_from("<3I",pkt)
                    self.assertEqual(degree,2)
                    self.assertEqual(pkt[12:24],raw[0][8:20])
                    if b in known:a,b=b,a
                    if a in known:known[b]=bytes(x^y for x,y in zip(known[a],pkt[24:]))
            self.assertEqual([known[i] for i in range(len(raw))],[r[20:] for r in raw])
        self.assertEqual(decode(values),("node",cfg))
    def test_static_profile(self):
        from test_sbm import decode
        cfg={"payload":os.urandom(1024).hex()}
        single=m.static_frame("node",cfg)
        self.assertEqual(decode([single]),("node",cfg))
        self.assertLessEqual(len(p.matrix(single)),185)
if __name__=="__main__":unittest.main()
