import unittest,sys,types,os,subprocess,shutil,json,tempfile,contextlib
from pathlib import Path
from unittest.mock import patch
if os.name=="nt":
    sys.modules.setdefault("fcntl",types.ModuleType("fcntl"))
    sys.modules.setdefault("grp",types.ModuleType("grp"))
import manager as m
import profilegen as p

class Menu(unittest.TestCase):
    def test_private_not_selected(self):
        with patch.object(m,"lookup_ip",side_effect=["10.1.0.7","8.8.8.8"]):
            self.assertEqual(m.detect_ip(),"8.8.8.8")
    def test_offline(self):
        with patch.object(m,"lookup_ip",side_effect=OSError):
            self.assertIsNone(m.detect_ip())
    def test_quick(self):
        for kind in ("hysteria2","tuic","anytls"):
            with patch.object(m,"detect_ip",return_value="8.8.8.8"),patch("builtins.input",side_effect=AssertionError):
                self.assertEqual(m.defaults(kind),("8.8.8.8",443,"8.8.8.8",True))
    def test_reality(self):
        with patch.object(m,"detect_ip",return_value="8.8.8.8"),patch.object(m.diagnose,"rank",return_value=[(20,22,"example.org")]),patch("builtins.input",side_effect=AssertionError):
            self.assertEqual(m.defaults("vless"),("8.8.8.8",443,"example.org",True))
    def test_manual(self):
        with patch.object(m,"detect_ip",return_value=None),patch("builtins.input",side_effect=["","node.example.org"]):
            self.assertEqual(m.defaults("tuic")[0],"node.example.org")
    def test_no_candidate(self):
        with patch.object(m,"detect_ip",return_value="8.8.8.8"),patch.object(m.diagnose,"rank",return_value=[]):
            with self.assertRaises(ValueError):m.defaults("vless")
    def test_layout(self):
        import io,re
        with patch.object(m,"CURRENT",Path("missing-node")),contextlib.redirect_stdout(io.StringIO()) as out:
            m.menu()
        lines=out.getvalue().splitlines()
        self.assertEqual(sorted(int(a.group(1)) for l in lines if (a:=re.match(r'^ *(\d+)\.',l))),list(range(22)))
        self.assertTrue(any("一键无域名 REALITY" in l for l in lines))
    def test_one_confirmation(self):
        for kind in p.TYPES:
            with tempfile.TemporaryDirectory() as t,patch.object(m,"CURRENT",Path(t)/"current"),patch.object(m,"HISTORY",Path(t)),patch.object(m,"defaults",return_value=("8.8.8.8",443,"example.org",True)),patch.object(m.socket,"socket"),patch.object(p,"create",return_value=dict(kind=kind,addr="8.8.8.8",port=443,sni="example.org")),patch.object(p,"certificate"),patch.object(m,"generate"),patch.object(m,"enable") as enabled,patch("builtins.input",side_effect=["y"]) as answer:
                m.setup(kind)
                self.assertEqual(answer.call_count,1)
                enabled.assert_called_once()
if __name__=="__main__":unittest.main()
