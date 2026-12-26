import os, shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import patch,call
import operations as ops

class Maintenance(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        root=Path(td.name)
        self.root=root
        fixture=patch.multiple(ops,APP=root/"app",BASE=root/"base",BACK=root/"back",
                               UNIT=root/"sbm.service",CMD=root/"sbm",ALIAS=root/"sb")
        fixture.start()
        self.addCleanup(fixture.stop)
        for d in (ops.APP,ops.BASE,ops.BACK):d.mkdir()
        for name in ops.CODE:
            shutil.copyfile(Path(__file__).parent/name,ops.APP/name)
        (ops.APP/ops.CORE).write_bytes(b"mock core")
        (ops.BASE/"keep").write_bytes(b"saved")
        shutil.copyfile(Path(__file__).parent/"sbm.service",ops.UNIT)
        ops.CMD.write_bytes(ops.WRAPPER.encode())
        ops.ALIAS.write_text("other")
        ops.record()
        self.src=root/"next"
        shutil.copytree(ops.APP,self.src)
        self.new=self.src/"manager.py"
        self.new.write_bytes(self.new.read_bytes()+b"\n# upgrade\n")

    def test_program_upgrade_and_revert(self):
        original=(ops.APP/"manager.py").read_bytes()
        with patch.object(ops,"snapshot") as backup,patch.object(ops,"verify"),patch.object(ops,"restart") as restart:
            with patch.object(ops,"run",wraps=ops.run if os.name=="posix" else None):
                ops.upgrade(self.src)
                self.assertEqual((ops.APP/"manager.py").read_bytes(),self.new.read_bytes())
                ops.upgrade(self.src)
                self.assertEqual(backup.call_count,1)
                with patch("builtins.input",return_value="REVERT"):
                    ops.revert()
            restart.assert_not_called()
            self.assertEqual((ops.APP/"manager.py").read_bytes(),original)
            ops.check_install()
            self.assertEqual((ops.BASE/"keep").read_bytes(),b"saved")

    def test_core_restart_failure(self):
        (self.src/ops.CORE).write_bytes(b"new core")
        with patch.object(ops,"snapshot"),patch.object(ops,"verify"),patch.object(ops.subprocess,"run") as command,patch.object(ops,"restart",side_effect=[OSError("failed"),None]) as restart:
            command.return_value.returncode=0
            with self.assertRaises(OSError):ops.upgrade(self.src,only_core=True)
            self.assertEqual(restart.call_count,2)
        self.assertEqual((ops.APP/ops.CORE).read_bytes(),b"mock core")
        ops.check_install()

    def test_uninstall(self):
        with patch.object(ops,"run") as run,patch.object(ops,"snapshot") as backup:
            with patch("builtins.input",return_value="n"):
                with self.assertRaises(ValueError):ops.uninstall()
            backup.assert_not_called()
            run.assert_not_called()
            with patch("builtins.input",return_value="REMOVE"):
                ops.uninstall()
            backup.assert_called_once()
            self.assertEqual(run.call_args_list,[call("systemctl","disable","--now","sbm.service"),call("systemctl","daemon-reload")])
        self.assertEqual(ops.ALIAS.read_text(),"other")
        self.assertEqual((ops.BASE/"keep").read_bytes(),b"saved")
        self.assertTrue((ops.BASE/".retained").exists())
        self.assertFalse(ops.UNIT.exists())
        self.assertFalse(ops.CMD.exists())
        self.assertFalse(ops.APP.exists())

    def test_guards(self):
        with patch.object(ops,"run") as run:
            with self.assertRaises(ValueError):ops.core_update(["1.2.3","bad"])
            (ops.BASE/"pre-bbr.conf").touch()
            with self.assertRaises(ValueError):ops.uninstall()
            (ops.APP/"manager.py").write_text("# local")
            with self.assertRaises(ValueError):ops.upgrade(self.src)
            run.assert_not_called()
