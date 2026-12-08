"""Codex 훅 command(`cmd /c "…"`)가 cmd와 PowerShell 양쪽에서 도는지 본다. Windows만. 임시 한글 폴더만 쓴다."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from wisp.core import settings_edit as se

PROBE = "import os, sys; open(os.environ['PROBE_OUT'], 'w', encoding='utf-8').write(sys.stdin.read() + '|' + '|'.join(sys.argv[1:]))"


@unittest.skipUnless(os.name == "nt", "Windows 셸 시험")
class CodexHookShellTest(unittest.TestCase):
    def run_in(self, shell_argv_of):
        with tempfile.TemporaryDirectory(prefix="위습 ") as tmp:
            script = Path(tmp) / "wisp-hook.py"  # 이름만 맞춘다. 내용은 시험용 탐침이다.
            script.write_text(PROBE, encoding="utf-8")
            inner = f'"{sys.executable}" -X utf8 "{script}" codex turn_end'
            _, hook = se.hook_entry("codex", "Stop", inner)
            command = hook["hooks"][0]["command"]
            out = Path(tmp) / "out.txt"
            done = subprocess.run(
                shell_argv_of(command), input=b"stdin-\xed\x95\x9c", capture_output=True, timeout=30,
                env={**os.environ, "PROBE_OUT": str(out)},
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(out.read_text(encoding="utf-8"), "stdin-한|codex|turn_end")

    def test_cmd_branch(self):  # Codex가 셸 정보를 못 얻을 때: cmd /C "<command>"
        self.run_in(lambda command: f'cmd.exe /C "{command}"')  # 문자열로 줘야 파이썬이 따옴표를 \\"로 바꾸지 않는다

    def test_powershell_branch(self):  # Windows 기본: powershell -NoProfile -Command <command>
        self.run_in(lambda command: ["powershell", "-NoProfile", "-Command", command])


if __name__ == "__main__":
    unittest.main()
