"""쓰기 명령(`sync` · `approve` · `rollback`)의 옛 wisp 설치 가드 시험."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from clew import __main__ as cli
from clew.core import legacy, paths, profile_repo, sync
from tests.home import human_yes, isolate_home


class LegacyWriteGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.home = root / "home"
        self.local = root / "local"
        self.home.mkdir()
        self.local.mkdir()
        isolate_home(self, self.home, self.local)
        profile_repo.init_profile(["claude"])
        self.claude_md = self.home / ".claude" / "CLAUDE.md"
        self.claude_md.parent.mkdir(parents=True, exist_ok=True)

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            human_yes(argv) as effective,
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = cli.main(effective)
        return code, out.getvalue(), err.getvalue()

    def test_sync_blocks_when_legacy_marker_present_and_writes_nothing(self) -> None:
        original = "<!-- BEGIN WISP -->\nold block\n<!-- END WISP -->\n"
        self.claude_md.write_text(original, encoding="utf-8")

        code, _, err = self._run_cli(["sync", "--yes"])
        self.assertEqual(code, 1)
        self.assertEqual(self.claude_md.read_text(encoding="utf-8"), original)
        self.assertNotIn("BEGIN CLEW", self.claude_md.read_text(encoding="utf-8"))
        self.assertIn("발견:", err)
        self.assertIn("CLAUDE.md", err)
        self.assertIn(legacy.INIT_MESSAGE, err)

    def test_sync_succeeds_in_clean_home(self) -> None:
        code, _, err = self._run_cli(["sync", "--yes"])
        self.assertEqual(code, 0, err)
        self.assertIn("<!-- BEGIN CLEW -->", self.claude_md.read_text(encoding="utf-8"))

    def test_sync_all_raises_without_printing(self) -> None:
        original = "<!-- BEGIN WISP -->\nold block\n<!-- END WISP -->\n"
        self.claude_md.write_text(original, encoding="utf-8")

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(legacy.LegacyInstallError) as ctx:
                sync.sync_all()
        self.assertEqual(ctx.exception.files, [self.claude_md])
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(self.claude_md.read_text(encoding="utf-8"), original)

    def test_approve_does_not_write_clew_block_next_to_legacy_block(self) -> None:
        original = "<!-- BEGIN WISP -->\nold block\n<!-- END WISP -->\n"
        self.claude_md.write_text(original, encoding="utf-8")
        pid = "20261209T120000Z-abcdef"
        queued = paths.pending_dir() / f"{pid}.json"
        queued.parent.mkdir(parents=True, exist_ok=True)
        queued.write_text(
            json.dumps({
                "v": 1,
                "id": pid,
                "kind": "append",
                "summary": "테스트",
                "payload": {"op": "append", "target": f"rules/{pid}.md", "text": "테스트 규칙"},
            }),
            encoding="utf-8",
        )

        code, _, err = self._run_cli(["approve", pid, "--yes"])
        self.assertEqual(code, 1)
        self.assertEqual(self.claude_md.read_text(encoding="utf-8"), original)
        self.assertIn(legacy.INIT_MESSAGE, err)

    def test_rollback_does_not_write_clew_block_next_to_legacy_block(self) -> None:
        rule = paths.profile_dir() / "rules" / "r-one.md"
        rule.parent.mkdir(parents=True, exist_ok=True)
        rule.write_text("agents: all\n\n테스트 규칙\n", encoding="utf-8")
        profile_repo.run_git("add", "-A", "--", "rules/r-one.md")
        profile_repo.run_git("commit", "-q", "-m", "clew approve r-one (append)", "--", "rules/r-one.md")

        original = "<!-- BEGIN WISP -->\nold block\n<!-- END WISP -->\n"
        self.claude_md.write_text(original, encoding="utf-8")

        code, _, err = self._run_cli(["rollback", "--yes"])
        self.assertEqual(code, 1)
        self.assertEqual(self.claude_md.read_text(encoding="utf-8"), original)
        self.assertIn(legacy.INIT_MESSAGE, err)
