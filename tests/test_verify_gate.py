"""`verify_gate` Claude Stop 훅 단위 시험. 모두 임시 폴더와 격리 HOME에서만 실행한다."""

import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clew.core import verify_gate
from tests.home import isolate_home


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )


class VerifyGateTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        isolate_home(self, self.root / "home", self.root / "local")

    def _init_repo(self, name: str = "repo") -> Path:
        repo = self.root / name
        repo.mkdir()
        _git(repo, "init")
        _git(repo, "config", "user.email", "test@example.com")
        _git(repo, "config", "user.name", "Test")
        (repo / "ok.py").write_text("x = 1\n", encoding="utf-8")
        _git(repo, "add", "ok.py")
        _git(repo, "commit", "-m", "init")
        return repo

    def _run_main(self, payload: dict | str, *, enabled: bool = True, cwd: Path | None = None) -> str:
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        out = io.StringIO()
        verify_gate.main(raw, out, enabled=enabled, cwd=cwd)
        return out.getvalue()

    def test_valid_py_modification_passes_with_empty_output(self) -> None:
        repo = self._init_repo()
        (repo / "ok.py").write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n", encoding="utf-8")
        (repo / "added.py").write_text("VALUE = 42\n", encoding="utf-8")

        output = self._run_main({"cwd": str(repo)})
        self.assertEqual(output, "")
        # __pycache__를 작업 트리에 남기지 않는다.
        self.assertFalse((repo / "__pycache__").exists())

    def test_syntax_error_py_modification_blocks_with_filename_and_line(self) -> None:
        repo = self._init_repo()
        broken = repo / "broken.py"
        broken.write_text("x = 1\ndef oops(:\n    pass\n", encoding="utf-8")

        output = self._run_main({"cwd": str(repo)})
        self.assertNotEqual(output, "")
        result = json.loads(output)
        self.assertEqual(result["decision"], "block")
        self.assertIn("broken.py:2", result["reason"])
        self.assertIn("구문 오류", result["reason"])

    def test_stop_hook_active_skips_to_prevent_infinite_loop(self) -> None:
        repo = self._init_repo()
        (repo / "broken.py").write_text("def oops(:\n    pass\n", encoding="utf-8")

        output = self._run_main({"cwd": str(repo), "stop_hook_active": True})
        self.assertEqual(output, "")

    def test_non_git_directory_passes_safely(self) -> None:
        plain = self.root / "plain"
        plain.mkdir()
        (plain / "broken.py").write_text("def oops(:\n    pass\n", encoding="utf-8")

        output = self._run_main({"cwd": str(plain)})
        self.assertEqual(output, "")

    def test_git_missing_or_broken_payload_fails_open(self) -> None:
        repo = self._init_repo()
        (repo / "broken.py").write_text("def oops(:\n    pass\n", encoding="utf-8")

        with mock.patch("clew.core.verify_gate.subprocess.run", side_effect=FileNotFoundError("git")):
            self.assertEqual(self._run_main({"cwd": str(repo)}), "")

        for raw in ("", "   ", "{깨진", "[]", "null"):
            self.assertEqual(self._run_main(raw), "", raw)

        self.assertEqual(self._run_main({"cwd": str(repo)}, enabled=False), "")

    def test_deleted_py_file_is_ignored(self) -> None:
        repo = self._init_repo()
        (repo / "ok.py").unlink()

        self.assertEqual(self._run_main({"cwd": str(repo)}), "")

    def _run_main_with_err(self, repo: Path) -> tuple[str, str]:
        out = io.StringIO()
        err = io.StringIO()
        verify_gate.main(json.dumps({"cwd": str(repo)}), out, err=err)
        return out.getvalue(), err.getvalue()

    def test_over_max_files_warns_via_system_message(self) -> None:
        repo = self._init_repo()
        total = verify_gate.MAX_FILES + 1
        for idx in range(total):
            (repo / f"f{idx:02d}.py").write_text(f"X = {idx}\n", encoding="utf-8")

        self.assertEqual(len(verify_gate.find_changed_py_files(repo)), total)
        out, err = self._run_main_with_err(repo)
        self.assertEqual(err, "")
        self.assertEqual(
            json.loads(out),
            {"systemMessage": f"clew verify-gate: 변경 .py 파일 {total}개 중 앞 {verify_gate.MAX_FILES}개만 구문 검사했다"},
        )

    def test_over_max_files_and_syntax_error_merge_system_message(self) -> None:
        repo = self._init_repo()
        total = verify_gate.MAX_FILES + 1
        (repo / "f00.py").write_text("def oops(:\n    pass\n", encoding="utf-8")
        for idx in range(1, total):
            (repo / f"f{idx:02d}.py").write_text(f"X = {idx}\n", encoding="utf-8")

        out, err = self._run_main_with_err(repo)
        self.assertEqual(err, "")
        parsed = json.loads(out)
        self.assertEqual(parsed["decision"], "block")
        self.assertIn("f00.py:1", parsed["reason"])
        self.assertEqual(
            parsed["systemMessage"],
            f"clew verify-gate: 변경 .py 파일 {total}개 중 앞 {verify_gate.MAX_FILES}개만 구문 검사했다",
        )

    def test_at_max_files_has_no_warning(self) -> None:
        repo = self._init_repo()
        for idx in range(verify_gate.MAX_FILES):
            (repo / f"f{idx:02d}.py").write_text(f"X = {idx}\n", encoding="utf-8")

        self.assertEqual(self._run_main_with_err(repo), ("", ""))


if __name__ == "__main__":
    unittest.main()
