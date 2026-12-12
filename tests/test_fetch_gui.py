"""tools/fetch_gui.py 단위 시험."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from tools.fetch_gui import desktop_dir, install_gui


class _FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class FetchGuiTest(unittest.TestCase):
    def test_saves_valid_pe_to_desktop(self):
        with tempfile.TemporaryDirectory() as tmp:
            desk = desktop_dir(Path(tmp))
            saved = install_gui(
                dest_dir=desk,
                opener=lambda req, timeout=30: _FakeResp(b"MZ\x90\x00test-gui"),
            )
            self.assertEqual(saved, desk / "clew.exe")
            self.assertEqual(saved.read_bytes(), b"MZ\x90\x00test-gui")

    def test_rejects_non_https_and_invalid_pe(self):
        with tempfile.TemporaryDirectory() as tmp:
            desk = desktop_dir(Path(tmp))
            with self.assertRaises(ValueError):
                install_gui(dest_dir=desk, url="http://example.com/clew.exe")
            with self.assertRaises(ValueError):
                install_gui(
                    dest_dir=desk,
                    opener=lambda req, timeout=30: _FakeResp(b"<html>404</html>"),
                )
            self.assertFalse((desk / "clew.exe").exists())


if __name__ == "__main__":
    unittest.main()
