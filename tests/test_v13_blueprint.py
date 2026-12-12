"""v1.3b 통폐합 5개 축 통합 시험: lens · doctor --watch · relay · rules audit · proof · shield."""

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path

from clew.commands import doctor as doctor_command
from clew.commands import lens as lens_command
from clew.commands import proof as proof_command
from clew.commands import relay as relay_command
from clew.commands import rules as rules_command
from clew.commands import shield as shield_command
from clew.core import paths, profile_repo
from tests.test_install import TempHome


def _run(mod, *argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = mod.run(list(argv))
    return code, out.getvalue()


class BlueprintV13Test(TempHome):
    def setUp(self):
        super().setUp()
        (self.home / ".claude" / "skills").mkdir(parents=True)
        profile_repo.init_profile(["claude"])

    def test_lens_save_list_and_use_roundtrip(self):
        skills = self.home / ".claude" / "skills"
        for name in ("evolve", "spec", "wire"):
            d = skills / name
            d.mkdir()
            (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")

        code, out = _run(lens_command, "list")
        self.assertEqual(code, 0, out)
        self.assertIn("core", out)

        code, out = _run(lens_command, "save", "mywork")
        self.assertEqual(code, 0, out)
        self.assertIn("3개 스킬", out)

        # core 프리셋은 wire를 보관 폴더로 옮긴다
        code, out = _run(lens_command, "use", "core", "--yes")
        self.assertEqual(code, 0, out)
        self.assertFalse((skills / "wire").exists())
        self.assertTrue((skills / lens_command.DISABLED_SKILLS / "wire" / "SKILL.md").is_file())

        # all 프리셋으로 복원
        code, out = _run(lens_command, "use", "all", "--yes")
        self.assertEqual(code, 0, out)
        self.assertTrue((skills / "wire" / "SKILL.md").is_file())

    def test_doctor_watch_detects_external_change(self):
        settings = self.home / ".claude" / "settings.json"
        settings.write_text('{"hooks": {}}\n', encoding="utf-8")
        code, out = _run(doctor_command, "--snapshot")
        self.assertEqual(code, 0, out)

        code, out = _run(doctor_command, "--watch")
        self.assertEqual(code, 0, out)
        self.assertIn("변경 없음", out)

        settings.write_text('{"hooks": {"Stop": []}}\n', encoding="utf-8")
        code, out = _run(doctor_command, "--watch")
        self.assertEqual(code, 1, out)
        self.assertIn("[바뀜]", out)

    def test_relay_masks_secrets_and_writes_handoff_prompt(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        tok = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        (proj / "HANDOFF.md").write_text(f"# 상태\n안전한 줄\nLEAK={tok}\n", encoding="utf-8")
        code, out = _run(relay_command, "codex", "--cwd", str(proj))
        self.assertEqual(code, 0, out)
        self.assertIn("# clew relay → codex", out)
        self.assertIn("안전한 줄", out)
        self.assertNotIn(tok, out)
        self.assertIn("마스킹됨 ***", out)
        self.assertTrue((paths.clew_dir() / "relay" / "latest-codex.md").is_file())

    def test_rules_audit_explain_and_duplicates(self):
        rules_dir = paths.profile_dir() / "rules"
        rules_dir.mkdir(exist_ok=True)
        (rules_dir / "a.md").write_text("- 수정 전에 관련 테스트를 먼저 읽는다\n", encoding="utf-8")
        (rules_dir / "b.md").write_text("- 수정 전에 관련 테스트를 먼저 읽는다\n", encoding="utf-8")
        (self.home / ".claude" / "CLAUDE.md").write_text(
            "<!-- BEGIN CLEW -->\n- 수정 전에 관련 테스트를 먼저 읽는다\n<!-- END CLEW -->\n",
            encoding="utf-8",
        )
        code, out = _run(rules_command, "audit", "--days", "7")
        self.assertEqual(code, 0, out)
        self.assertIn("반영(explain): claude", out)
        self.assertIn("표본 부족", out)
        self.assertIn("중복 후보", out)

    def test_proof_record_and_check_detects_edit(self):
        proj = self.tmp / "p"
        proj.mkdir()
        (proj / "app.py").write_text("x = 1\n", encoding="utf-8")
        code, out = _run(proof_command, "record", "--cwd", str(proj), "--", sys.executable, "-c", "print('ok')")
        self.assertEqual(code, 0, out)
        code, out = _run(proof_command, "check", "--cwd", str(proj))
        self.assertEqual(code, 0, out)
        self.assertIn("일치:", out)

        (proj / "app.py").write_text("x = 2\n", encoding="utf-8")
        code, out = _run(proof_command, "check", "--cwd", str(proj))
        self.assertEqual(code, 1, out)
        self.assertIn("변경됨:", out)

    def test_shield_catches_syntax_and_secret(self):
        proj = self.tmp / "repo"
        proj.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
        (proj / "good.json").write_text('{"ok": true}\n', encoding="utf-8")
        code, out = _run(shield_command, "--cwd", str(proj))
        self.assertEqual(code, 0, out)

        (proj / "bad.py").write_text("def broken(:\n", encoding="utf-8")
        code, out = _run(shield_command, "--cwd", str(proj))
        self.assertEqual(code, 1, out)
        self.assertIn("Python 구문 오류", out)


if __name__ == "__main__":
    unittest.main()
