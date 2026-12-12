"""옛 이름(wisp) 설치 감지 및 승인 커밋 rollback 호환 시험."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clew import __main__ as cli
from clew.core import doctor, legacy, paths, profile_repo, rollback, settings_edit
from tests.home import isolate_home


class _IsolatedHomeCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.home = root / "home"
        self.local = root / "local"
        self.home.mkdir()
        self.local.mkdir()
        isolate_home(self, self.home, self.local)


class LegacyRollbackTest(_IsolatedHomeCase):
    def test_last_approval_finds_legacy_wisp_approve_commit(self) -> None:
        profile_repo.init_profile(["claude"])
        rule = paths.profile_dir() / "rules" / "r-legacy.md"
        rule.parent.mkdir(parents=True, exist_ok=True)
        rule.write_text("agents: all\n\n테스트 규칙\n", encoding="utf-8")
        profile_repo.run_git("add", "-A", "--", "rules/r-legacy.md")
        profile_repo.run_git("commit", "-q", "-m", "wisp approve r-legacy (append)", "--", "rules/r-legacy.md")

        commit, subject = rollback.last_approval()
        self.assertTrue(commit)
        self.assertEqual(subject, "wisp approve r-legacy (append)")


class LegacyDetectionTest(_IsolatedHomeCase):
    def _run_init(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch("clew.core.install.add_to_path"),
            mock.patch("clew.core.install.read_user_path", return_value=("", None)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = cli.main(["init", *args])
        return code, out.getvalue(), err.getvalue()

    def test_legacy_hook_blocks_init_and_creates_nothing(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(
            json.dumps({
                "hooks": {
                    "Stop": [{
                        "hooks": [{
                            "type": "command",
                            "command": '"C:/Python/python.exe" -X utf8 "C:/repo/wisp-hook.py" claude turn_end',
                            "timeout": 10,
                        }]
                    }]
                }
            }),
            encoding="utf-8",
        )
        code, _, err = self._run_init("--yes")
        self.assertEqual(code, 1)
        self.assertIn("wisp uninstall", err)
        self.assertIn("settings.json", err)
        self.assertFalse(paths.clew_dir().exists())

    @unittest.skipUnless(sys.platform == "win32", "Windows Orca 프로필 경로 전용 테스트")
    def test_legacy_module_hook_and_orca_profile_detected(self) -> None:
        orca_settings = (
            self.home / "AppData" / "Roaming" / "orca" / "claude-profiles" / "p1" / "home" / "settings.json"
        )
        orca_settings.parent.mkdir(parents=True)
        orca_settings.write_text(
            json.dumps({
                "hooks": {
                    "UserPromptSubmit": [{
                        "hooks": [{
                            "type": "command",
                            "command": '"C:/Python/python.exe" -X utf8 -P -m wisp.hook claude turn_start',
                            "timeout": 10,
                        }]
                    }]
                }
            }),
            encoding="utf-8",
        )
        found = legacy.find_legacy()
        self.assertIn(orca_settings, found)

    def test_legacy_marker_blocks_init_and_creates_nothing(self) -> None:
        claude_md = self.home / ".claude" / "CLAUDE.md"
        claude_md.parent.mkdir(parents=True)
        claude_md.write_text("<!-- BEGIN WISP -->\nhello\n<!-- END WISP -->\n", encoding="utf-8")

        code, _, err = self._run_init("--yes")
        self.assertEqual(code, 1)
        self.assertIn("wisp uninstall", err)
        self.assertIn("CLAUDE.md", err)
        self.assertFalse(paths.clew_dir().exists())

    def test_legacy_vault_marker_and_codex_rules_detected(self) -> None:
        vault = self.home / "vault"
        vault.mkdir()
        vault_md = vault / "AGENTS.md"
        vault_md.write_text("<!-- BEGIN WISP -->\nhello\n<!-- END WISP -->\n", encoding="utf-8")
        codex_rules = self.home / ".codex" / "rules" / "wisp.rules"
        codex_rules.parent.mkdir(parents=True)
        codex_rules.write_text("# wisp-rules\n", encoding="utf-8")

        found = legacy.find_legacy(vault)
        self.assertIn(vault_md, found)
        self.assertIn(codex_rules, found)

    def test_clean_home_has_zero_legacy_and_init_succeeds(self) -> None:
        (self.home / ".claude").mkdir()
        self.assertEqual(legacy.find_legacy(), [])
        code, _, err = self._run_init("--yes")
        self.assertEqual(code, 0, err)
        self.assertTrue((paths.profile_dir() / "profile.json").is_file())

    def test_doctor_reports_legacy_problem(self) -> None:
        claude_md = self.home / ".claude" / "CLAUDE.md"
        claude_md.parent.mkdir(parents=True)
        claude_md.write_text("<!-- BEGIN WISP -->\nhello\n<!-- END WISP -->\n", encoding="utf-8")

        problems = doctor.check()
        legacy_rows = [(msg, fix) for msg, fix in problems if fix == legacy.DOCTOR_FIX]
        self.assertEqual(len(legacy_rows), 1)
        self.assertIn("CLAUDE.md", legacy_rows[0][0])
        self.assertEqual(legacy_rows[0][1], "wisp uninstall (옛 판에서), 안 되면 `clew init`의 안내를 따른다")

    def test_init_message_has_two_paths_and_manual_checklist(self) -> None:
        msg = legacy.INIT_MESSAGE
        for token in (
            "wisp uninstall",
            "git checkout 5727566^",
            "git checkout main",
            "wisp-hook.py",
            "<!-- BEGIN WISP -->",
            "<!-- END WISP -->",
            "wisp.rules",
            "<!-- wisp-skill -->",
            "wisp-agent",
        ):
            self.assertIn(token, msg)

    def test_find_legacy_handles_nul_vault_without_raising(self) -> None:
        self.assertEqual(legacy.find_legacy("C:/bad\x00vault"), [])

    def test_find_legacy_skips_oversized_marker_and_rules(self) -> None:
        claude_md = self.home / ".claude" / "CLAUDE.md"
        claude_md.parent.mkdir(parents=True)
        claude_md.write_text("<!-- BEGIN WISP -->\nhello\n<!-- END WISP -->\n", encoding="utf-8")
        codex_rules = self.home / ".codex" / "rules" / "wisp.rules"
        codex_rules.parent.mkdir(parents=True)
        codex_rules.write_text("# wisp-rules\n", encoding="utf-8")

        with mock.patch.object(legacy, "PROFILE_SETTINGS_MAX_BYTES", 5):
            self.assertEqual(legacy.find_legacy(), [])

    def test_legacy_skill_detected_and_blocks_init(self) -> None:
        skill_md = self.home / ".claude" / "skills" / "evolve" / "SKILL.md"
        skill_md.parent.mkdir(parents=True)
        skill_md.write_text("# evolve\n<!-- wisp-skill -->\n", encoding="utf-8")

        self.assertEqual(legacy.find_legacy(), [skill_md])
        code, _, err = self._run_init("--yes")
        self.assertEqual(code, 1)
        self.assertIn("SKILL.md", err)
        self.assertFalse(paths.clew_dir().exists())

    def test_legacy_agent_defs_md_and_toml_detected(self) -> None:
        claude_def = self.home / ".claude" / "agents" / "summarizer.md"
        claude_def.parent.mkdir(parents=True)
        claude_def.write_text("---\nname: summarizer\n---\n\nbody\n<!-- wisp-agent -->\n", encoding="utf-8")
        codex_def = self.home / ".codex" / "agents" / "summarizer.toml"
        codex_def.parent.mkdir(parents=True)
        codex_def.write_text('# wisp-agent\nname = "summarizer"\n', encoding="utf-8")

        found = legacy.find_legacy()
        self.assertEqual(found, [claude_def, codex_def])

    def test_user_skill_and_agent_defs_are_ignored(self) -> None:
        skill_md = self.home / ".claude" / "skills" / "evolve" / "SKILL.md"
        skill_md.parent.mkdir(parents=True)
        skill_md.write_text("# user custom skill\n", encoding="utf-8")
        claude_def = self.home / ".claude" / "agents" / "summarizer.md"
        claude_def.parent.mkdir(parents=True)
        claude_def.write_text("---\nname: summarizer\n---\n\nuser body\n", encoding="utf-8")

        self.assertEqual(legacy.find_legacy(), [])

    def test_legacy_hooks_are_not_treated_as_clew_owned(self) -> None:
        self.assertFalse(settings_edit.is_clew('"C:/Python/python.exe" -X utf8 "C:/repo/wisp-hook.py" claude turn_end'))
        self.assertFalse(settings_edit.is_clew('"C:/Python/python.exe" -X utf8 -P -m wisp.hook claude turn_end'))
