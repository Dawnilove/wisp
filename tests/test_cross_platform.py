"""macOS · Linux 크로스플랫폼 경로 · shim · PATH · 확인 창 · install.sh 시험."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.home import isolate_home
from clew.commands import confirm_window
from clew.core import adapters, install, paths

ROOT = Path(__file__).resolve().parents[1]
INSTALL_SH = ROOT / "install.sh"


class _OsProxy:
    """표준 라이브러리 pathlib이 참조하는 전역 os.name은 건드리지 않고 대상 모듈의 os.name만 바꾼다."""

    def __init__(self, name: str):
        self.name = name

    def __getattr__(self, attr: str):
        return getattr(os, attr)


class CrossPlatformPathsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        isolate_home(self, self.home, self.tmp / "local")

    def test_local_dir_windows(self):
        with mock.patch.object(paths, "os", _OsProxy("nt")):
            self.assertEqual(paths.local_dir(), self.tmp / "local" / "clew")
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": ""}):
                self.assertEqual(paths.local_dir(), self.home / "AppData" / "Local" / "clew")

    def test_local_dir_macos(self):
        with mock.patch.object(paths, "os", _OsProxy("posix")), \
                mock.patch.object(paths.sys, "platform", "darwin"):
            self.assertEqual(
                paths.local_dir(),
                self.home / "Library" / "Application Support" / "clew",
            )

    def test_local_dir_linux_default_and_xdg(self):
        with mock.patch.object(paths, "os", _OsProxy("posix")), \
                mock.patch.object(paths.sys, "platform", "linux"):
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": ""}):
                self.assertEqual(paths.local_dir(), self.home / ".local" / "share" / "clew")
            xdg = self.tmp / "xdg-data"
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(xdg)}):
                self.assertEqual(paths.local_dir(), xdg / "clew")

    def test_orca_profile_settings_non_windows_safe(self):
        for platform in ("darwin", "linux"):
            with self.subTest(platform=platform), \
                    mock.patch.object(paths, "os", _OsProxy("posix")), \
                    mock.patch.object(paths.sys, "platform", platform), \
                    mock.patch.dict(os.environ, {"APPDATA": "", "XDG_CONFIG_HOME": ""}):
                self.assertEqual(paths.orca_profile_settings(), [])
                self.assertEqual(paths.orca_profile_targets(), ([], []))


class PosixShimAndPathTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        isolate_home(self, self.home, self.tmp / "local")

    def test_shim_file_name_per_os(self):
        with mock.patch.object(install, "os", _OsProxy("nt")):
            self.assertEqual(install.shim_file().name, "clew.cmd")
        with mock.patch.object(install, "os", _OsProxy("posix")):
            self.assertEqual(install.shim_file(), self.home / ".clew" / "bin" / "clew")

    def test_posix_shim_creation_chmod_and_removal(self):
        posix_os = _OsProxy("posix")
        with mock.patch.object(install, "os", posix_os), \
                mock.patch.object(os, "chmod", wraps=os.chmod) as chmod_mock:
            shim = install.write_shim()
            self.assertEqual(shim.name, "clew")
            raw = shim.read_bytes()
            self.assertNotIn(b"\r\n", raw)
            text = raw.decode("utf-8")
            self.assertTrue(text.startswith("#!/bin/sh\n# clew-shim\n"))
            self.assertIn('-P -X utf8 -m clew "$@"', text)
            chmod_mock.assert_called_once_with(shim, 0o755)
            self.assertTrue(install.is_clew_shim(shim))

            # 사용자가 한 줄 덧붙이면 소유 판정이 False가 된다
            edited = raw + b"# my note\n"
            shim.write_bytes(edited)
            self.assertFalse(install.is_clew_shim(shim))

            # 원복 후 제거 왕복
            shim.write_bytes(raw)
            removed = install.remove_shim()
            self.assertEqual(len(removed), 2)
            self.assertFalse(shim.exists())

    def test_is_clew_shim_recognizes_windows_and_posix(self):
        win_shim = self.tmp / "clew.cmd"
        win_shim.write_bytes(install.shim_text("C:/Python312/python.exe", True).encode("ascii"))
        self.assertTrue(install.is_clew_shim(win_shim))

        posix_shim = self.tmp / "clew"
        posix_shim.write_bytes(install.posix_shim_text("/usr/bin/python3", ROOT).encode("utf-8"))
        self.assertTrue(install.is_clew_shim(posix_shim))

        other = self.tmp / "other"
        other.write_bytes(b"#!/bin/sh\necho hi\n")
        self.assertFalse(install.is_clew_shim(other))

    def test_posix_path_helpers_do_not_import_winreg(self):
        fake_shim = Path("/opt/clew-test/.clew/bin/clew")
        with mock.patch.object(install, "os", _OsProxy("posix")), \
                mock.patch.object(install, "shim_file", return_value=fake_shim), \
                mock.patch.dict(sys.modules, {"winreg": None}):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}), contextlib.redirect_stdout(out):
                self.assertFalse(install.add_to_path())
            self.assertIn("export PATH=", out.getvalue())

            # 이미 PATH에 있으면 안내를 출력하지 않는다
            out2 = io.StringIO()
            shim_dir = str(fake_shim.parent)
            with mock.patch.dict(os.environ, {"PATH": f"{shim_dir}:/usr/bin"}), contextlib.redirect_stdout(out2):
                self.assertFalse(install.add_to_path())
            self.assertEqual(out2.getvalue(), "")

            self.assertFalse(install.remove_from_path())
            self.assertEqual(install.read_user_path()[1], 0)
            install.write_user_path("/usr/bin", 0)


class InstallShTest(unittest.TestCase):
    def test_install_sh_exists_lf_and_shebang(self):
        self.assertTrue(INSTALL_SH.is_file())
        raw = INSTALL_SH.read_bytes()
        self.assertNotIn(b"\r\n", raw, "install.sh는 LF 줄바꿈이어야 한다")
        text = raw.decode("utf-8")
        self.assertTrue(text.startswith("#!/usr/bin/env sh\n"))
        self.assertIn(adapters.PROBE, text)
        self.assertIn('PYTHONPATH="$ROOT" exec "$PY" -P -X utf8 -m clew init "$@"', text)


class HeadlessConfirmWindowTest(unittest.TestCase):
    def test_linux_headless_returns_none_without_importing_tkinter(self):
        with mock.patch.object(confirm_window, "os", _OsProxy("posix")), \
                mock.patch.object(confirm_window.sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {"CLEW_NO_WINDOW": "0", "DISPLAY": "", "WAYLAND_DISPLAY": ""}), \
                mock.patch.dict(sys.modules, {"tkinter": None}):
            self.assertIsNone(confirm_window.ask_in_window("t", "b", timeout_s=1))

    def test_linux_with_display_handles_tcl_error_and_import_error(self):
        with mock.patch.object(confirm_window, "os", _OsProxy("posix")), \
                mock.patch.object(confirm_window.sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {"CLEW_NO_WINDOW": "0", "DISPLAY": ":0", "WAYLAND_DISPLAY": ""}):
            with mock.patch.dict(sys.modules, {"tkinter": None}):
                self.assertIsNone(confirm_window.ask_in_window("t", "b", timeout_s=1))

            fake = mock.MagicMock()
            fake.TclError = type("TclError", (Exception,), {})
            fake.Tk.side_effect = fake.TclError("no display")
            with mock.patch.dict(sys.modules, {"tkinter": fake}):
                self.assertIsNone(confirm_window.ask_in_window("t", "b", timeout_s=1))

    def test_macos_ssh_headless_returns_none(self):
        with mock.patch.object(confirm_window, "os", _OsProxy("posix")), \
                mock.patch.object(confirm_window.sys, "platform", "darwin"), \
                mock.patch.dict(os.environ, {"CLEW_NO_WINDOW": "0", "SSH_TTY": "/dev/ttys001", "DISPLAY": ""}), \
                mock.patch.dict(sys.modules, {"tkinter": None}):
            self.assertIsNone(confirm_window.ask_in_window("t", "b", timeout_s=1))


if __name__ == "__main__":
    unittest.main()
