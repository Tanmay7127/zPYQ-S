from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch

import gpu_setup as setup


class GPUSetup(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.gpu = self.home / ".gpu"
        self.gpu.mkdir()
        self.exe = self.gpu / "Scripts" / "python.exe"
        self.marker = self.gpu / "verified"
        self.info = dict(version="3.12", platform="win-amd64", implementation="cpython",
                         threaded=False, venv=True, prefix=str(self.gpu), executable=str(self.exe))
        (self.gpu / "pyvenv.cfg").touch()
        for ctx in (patch.object(setup, "GPU", self.gpu),
                    patch.object(setup, "TOOLS", self.home / ".gpu-tools"),
                    redirect_stdout(StringIO())):
            ctx.__enter__()
            self.addCleanup(ctx.__exit__, None, None, None)

    def test_probe_real_interpreter(self):
        self.assertEqual(setup.probe(sys.executable)["version"], "%d.%d" % sys.version_info[:2])
        self.assertIsNone(setup.probe(self.home / "missing.exe"))

    def test_only_supported_windows_builds(self):
        for version in ("3.10", "3.11", "3.12"):
            self.assertTrue(setup.compatible(dict(self.info, version=version)))
        for change in (dict(version="3.14"), dict(platform="win32"),
                       dict(platform="win-arm64"), dict(implementation="pypy"),
                       dict(threaded=True)):
            self.assertFalse(setup.compatible(dict(self.info, **change)))

    def test_reuse_compatible_environment(self):
        with patch.object(setup, "probe", return_value=self.info), patch.object(setup, "local_python") as find:
            self.assertEqual(setup.gpu_python(), (self.exe, "3.12"))
            find.assert_not_called()

    def test_bad_environment_backed_up_and_rechecked(self):
        self.marker.touch()
        with patch.object(setup, "probe", side_effect=[dict(self.info, version="3.14"), self.info]), \
                patch.object(setup, "local_python", return_value="py312.exe"), \
                patch.object(subprocess, "run") as run:
            self.assertEqual(setup.gpu_python(), (self.exe, "3.12"))
            run.assert_called_once_with(["py312.exe", "-I", "-m", "venv", self.gpu], check=True)
        self.assertTrue(next(self.home.glob(".gpu-backup-*/verified")).is_file())

    def test_no_change_when_replacement_unavailable(self):
        self.marker.touch()
        with patch.object(setup, "probe", return_value=None), \
                patch.object(setup, "private_python", side_effect=OSError("offline")), \
                self.assertRaisesRegex(RuntimeError, "Install 64-bit Python"):
            setup.gpu_python()
        self.assertTrue(self.marker.exists())

    def test_private_python_does_not_register_or_change_path(self):
        exe = setup.TOOLS / "python" / "cpython-3.12.10-windows-x86_64-none" / "python.exe"
        exe.parent.mkdir(parents=True)
        (setup.TOOLS / "pyvenv.cfg").touch()
        exe.touch()
        with patch.object(subprocess, "run") as run, patch.object(setup, "probe", return_value=self.info):
            self.assertEqual(setup.private_python(), exe)
        cmd = run.call_args.args[0]
        self.assertIn("--no-bin", cmd)
        self.assertIn("--no-registry", cmd)
        self.assertIn(setup.TOOLS / "python", cmd)

    def test_index_failure_uses_correct_wheel_then_checks_gpu(self):
        with patch.object(setup, "probe", return_value=self.info), \
                patch.object(setup, "install", side_effect=[subprocess.CalledProcessError(1, "pip"),
                                                          None, None]) as install, \
                patch.object(subprocess, "run") as run:
            setup.setup()
        self.assertEqual(install.call_args_list[1].args[1], setup.CDN +
                         "paddlepaddle_gpu-3.2.2-cp312-cp312-win_amd64.whl")
        self.assertEqual(run.call_args.args[0][-1], "--check")
        self.assertTrue(self.marker.exists())

    def test_package_error_never_runs_gpu_or_leaves_marker(self):
        self.marker.touch()
        with patch.object(setup, "probe", return_value=self.info), \
                patch.object(setup, "install", side_effect=subprocess.CalledProcessError(1, "pip")), \
                patch.object(subprocess, "run") as run, self.assertRaisesRegex(RuntimeError, "Package"):
            setup.setup()
        self.assertEqual(run.call_count, 1)
        self.assertFalse(self.marker.exists())

    def test_failed_prediction_never_enables_gpu(self):
        self.marker.touch()
        with patch.object(setup, "probe", return_value=self.info), patch.object(setup, "install"), \
                patch.object(subprocess, "run", side_effect=[None, subprocess.CalledProcessError(1, "check")]), \
                self.assertRaisesRegex(RuntimeError, "GPU test failed"):
            setup.setup()
        self.assertFalse(self.marker.exists())
