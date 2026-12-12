"""Phase 2A W2-3: `clew/core/i18n.py` 우선순위 · `CLEW_LANG=en` CLI 영문 출력 검증."""

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock

from tests.test_install import TempHome
from clew.commands import (
    cost as cost_command,
    doctor as doctor_command,
    init,
    pending as pending_command,
    status as status_command,
)
from clew.core import doctor, i18n, paths, pending, profile_repo, state


def _run_cmd(command, *argv) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = command.run(list(argv))
    return code, out.getvalue(), err.getvalue()


class LangPriorityTest(TempHome):
    def setUp(self):
        super().setUp()
        self._env_patch = mock.patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        os.environ.pop("CLEW_LANG", None)
        self.addCleanup(self._env_patch.stop)

    def _write_profile(self, language: str) -> None:
        profile_repo.init_profile(["claude"])
        path = self.home / ".clew/profile/profile.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["language"] = language
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def test_default_ko_without_profile(self):
        self.assertEqual(i18n.current_lang(), "ko")
        self.assertFalse(i18n.is_en())
        self.assertEqual(i18n.t("한국어", "English"), "한국어")

    def test_profile_language_en(self):
        self._write_profile("en")
        self.assertEqual(i18n.current_lang(), "en")
        self.assertTrue(i18n.is_en())
        self.assertEqual(i18n.t("한국어", "English"), "English")

    def test_env_overrides_profile(self):
        self._write_profile("en")
        os.environ["CLEW_LANG"] = "ko"
        self.assertEqual(i18n.current_lang(), "ko")

        self._write_profile("ko")
        os.environ["CLEW_LANG"] = "en"
        self.assertEqual(i18n.current_lang(), "en")

    def test_env_case_and_invalid_fallback(self):
        self._write_profile("en")
        os.environ["CLEW_LANG"] = "  KO  "
        self.assertEqual(i18n.current_lang(), "ko")

        os.environ["CLEW_LANG"] = "fr"
        self.assertEqual(i18n.current_lang(), "en")

    def test_broken_profile_falls_back_to_ko(self):
        profile_repo.init_profile(["claude"])
        (self.home / ".clew/profile/profile.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(i18n.current_lang(), "ko")


class EnglishCommandsTest(TempHome):
    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()
        (self.home / ".gemini/config").mkdir(parents=True)
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        state.set_consent("yes")
        self._clean_patch = mock.patch.object(
            doctor.lifecycle,
            "candidates",
            lambda: {"judged": True, "evolve_days": 3, "unused": [], "duplicates": []},
        )
        self._clean_patch.start()
        self.addCleanup(self._clean_patch.stop)

    def test_status_en(self):
        with mock.patch.dict(os.environ, {"CLEW_LANG": "en"}):
            code, out, err = _run_cmd(status_command)
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(out, "clew: 0 pending · 0 rules · last signal none\n")

            state.set_pause(True)
            code, out, _ = _run_cmd(status_command)
            self.assertEqual(code, 0)
            self.assertIn("collection off (paused)", out)

            with mock.patch.object(status_command.status, "status_line", side_effect=OSError("locked")):
                code, out, err = _run_cmd(status_command)
            self.assertEqual((code, out), (1, ""))
            self.assertTrue(err.startswith("status failed: "))

    def test_cost_en(self):
        with mock.patch.dict(os.environ, {"CLEW_LANG": "en"}):
            code, out, err = _run_cmd(cost_command, "--detail")
            self.assertEqual((code, err), (0, ""))
            self.assertIn("managed block", out)
            self.assertIn("Total (managed block): ~", out)
            self.assertIn("tiktoken cl100k_base", out)
            self.assertIn("tokens/turn", out)
            self.assertIn("Skill/agent descriptions:", out)
            self.assertNotIn("바이트", out)
            self.assertNotIn("토큰", out)

            # 크기 경고 영문 출력 확인
            claude_md = self.home / ".claude/CLAUDE.md"
            claude_md.write_bytes(b"<!-- BEGIN CLEW -->\n" + b"a" * 18_000 + b"\n<!-- END CLEW -->\n")
            code, out, _ = _run_cmd(cost_command)
            self.assertEqual(code, 0, out)
            self.assertIn("Warning: claude managed block is 18001 bytes", out)

            # 실패 시 영문 오류 메시지
            (self.home / ".clew/profile/profile.json").unlink()
            code, _, err = _run_cmd(cost_command)
            self.assertEqual(code, 1)
            self.assertIn("cost failed: file not found", err)

    def test_doctor_en(self):
        with mock.patch.dict(os.environ, {"CLEW_LANG": "en"}):
            code, out, err = _run_cmd(doctor_command)
            self.assertEqual((code, err), (0, ""), out)
            self.assertIn("No issues", out)
            self.assertIn("claude: hooks installed · verified", out)
            self.assertIn("claude: notice hook · hook not fired", out)
            self.assertIn("Pending proposals: 0", out)
            self.assertNotIn("문제 없음", out)

            state.set_pause(True)
            code, out, _ = _run_cmd(doctor_command)
            self.assertEqual(code, 0, out)
            self.assertIn("Warning: collection is paused", out)
            self.assertIn("Fix: clew privacy resume", out)

            # 미승인 프로젝트 규칙 경고 영문 번역 확인
            rules_dir = paths.local_dir() / "projects/abcdef012345/rules"
            rules_dir.mkdir(parents=True)
            (rules_dir / "legacy.md").write_text("unapproved rule\n", encoding="utf-8")
            code, out, _ = _run_cmd(doctor_command)
            self.assertEqual(code, 0, out)
            self.assertIn("Warning: 1 unapproved project rule is not injected", out)
            self.assertIn("Fix: check with `clew project list` and re-approve with `clew project add`", out)

    def test_pending_en(self):
        now = datetime.now(timezone.utc)
        pid = pending.new_id(now)
        until = (now + timedelta(days=2)).strftime(pending.TIME_FORMAT)
        pending.write({
            "v": 1,
            "id": pid,
            "created": now.strftime(pending.TIME_FORMAT),
            "agent": "claude",
            "kind": "append",
            "summary": "test rule",
            "preview": "preview",
            "snoozed_until": until,
            "payload": {"target": f"rules/{pid}.md", "op": "append", "text": "Use concise responses."},
        })
        with mock.patch.dict(os.environ, {"CLEW_LANG": "en"}):
            code, out, err = _run_cmd(pending_command)
            self.assertEqual((code, err), (0, ""), out)
            self.assertIn(f"snoozed until {until}", out)
            self.assertTrue(out.endswith("Pending: 1\n"), out)

            code, _, err = _run_cmd(pending_command, "--show", "20261204T000000Z-aaaaaa")
            self.assertEqual(code, 1)
            self.assertIn("Unknown id:", err)

    def test_profile_language_en_without_env(self):
        path = self.home / ".clew/profile/profile.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["language"] = "en"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CLEW_LANG", None)
            code, out, _ = _run_cmd(pending_command)
            self.assertEqual(code, 0, out)
            self.assertTrue(out.endswith("Pending: 0\n"), out)


if __name__ == "__main__":
    unittest.main()
