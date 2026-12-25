import unittest,sys,types,os,subprocess,shutil,json,tempfile,contextlib
from pathlib import Path
from unittest.mock import patch
if os.name=="nt":
    sys.modules.setdefault("fcntl",types.ModuleType("fcntl"))
    sys.modules.setdefault("grp",types.ModuleType("grp"))
import manager as m
import profilegen as p
class Release(unittest.TestCase):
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
            self.assertEqual(len(list(out.iterdir())),6)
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
