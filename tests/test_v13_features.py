"""v1.3a 신규 기능 시험: `clew doctor --fix` 및 `clew profile export / import`."""

import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from clew.commands import doctor as doctor_command
from clew.commands import profile as profile_command
from clew.core import paths, profile_repo, state
from tests.test_install import TempHome


class DoctorFixTest(TempHome):
    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()
        profile_repo.init_profile(["claude"])
        state.ensure_salt()
        state.set_consent("yes")
        state.set_pause(False)

    def _run_doctor(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = doctor_command.run(list(argv))
        return code, out.getvalue()

    def test_fix_restores_missing_salt_and_respects_cancel(self):
        paths.state_file().write_text(json.dumps({"consent": {"value": "yes", "at": "2026-12-01T00:00:00Z"}, "pause": False}), encoding="utf-8")
        with mock.patch("builtins.input", return_value="n"):
            code, output = self._run_doctor("--fix")
        self.assertEqual(code, 1, output)
        self.assertIn("취소했다", output)
        self.assertIsNone(state.read_salt())

        code, output = self._run_doctor("--fix", "--yes")
        self.assertIn("복구함: 누락된 salt 생성", output)
        self.assertIsNotNone(state.read_salt())


class ProfileExportImportTest(TempHome):
    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()
        profile_repo.init_profile(["claude"])
        prof = profile_repo.read_profile()
        prof["orca"] = {"vault": str(self.tmp / "secret_vault"), "roles": {"총괄": "Antigravity"}}
        (paths.profile_dir() / "profile.json").write_text(json.dumps(prof, ensure_ascii=False), encoding="utf-8")
        rules_dir = paths.profile_dir() / "rules"
        rules_dir.mkdir(exist_ok=True)
        (rules_dir / "custom.md").write_text("- 수정 전에 관련 테스트를 먼저 확인한다\n", encoding="utf-8")

    def _run_profile(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = profile_command.run(list(argv))
        return code, out.getvalue()

    def test_export_strips_vault_and_blocks_secrets(self):
        snap_file = self.tmp / "snap.json"
        code, output = self._run_profile("export", "--out", str(snap_file))
        self.assertEqual(code, 0, output)
        data = json.loads(snap_file.read_text(encoding="utf-8"))
        self.assertEqual(data["v"], 1)
        self.assertNotIn("vault", data["profile"].get("orca", {}))
        self.assertIn("custom.md", data["rules"])

        # 비밀 토큰이 규칙에 있으면 export 차단
        token = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        (paths.profile_dir() / "rules" / "leak.md").write_text(token + "\n", encoding="utf-8")
        code2, output2 = self._run_profile("export")
        self.assertEqual(code2, 1, output2)
        self.assertIn("차단했다", output2)

    def test_import_requires_human_approval_and_merges_rules(self):
        snap_file = self.tmp / "incoming.json"
        snap_file.write_text(json.dumps({
            "v": 1,
            "profile": {"agents": ["claude"], "language": "ko", "extras": ["verify-gate"]},
            "rules": {"team.md": "- 결론을 먼저 쓴다\n"},
            "packs": ["spec"],
        }, ensure_ascii=False), encoding="utf-8")

        # 비대화형/거부 시 아무것도 바뀌지 않는다
        with mock.patch.object(profile_command, "confirm_human", return_value=False):
            code, output = self._run_profile("import", str(snap_file))
        self.assertEqual(code, 1, output)
        self.assertFalse((paths.profile_dir() / "rules" / "team.md").exists())

        # 승인 시 규칙과 extras가 병합되고 git 커밋된다
        with mock.patch.object(profile_command, "confirm_human", return_value=True):
            code, output = self._run_profile("import", str(snap_file))
        self.assertEqual(code, 0, output)
        self.assertTrue((paths.profile_dir() / "rules" / "team.md").is_file())
        self.assertIn("verify-gate", profile_repo.read_profile().get("extras", []))

    def test_import_rejects_path_traversal_rule_name(self):
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({
            "v": 1,
            "profile": {"agents": ["claude"]},
            "rules": {"../evil.md": "x"},
        }), encoding="utf-8")
        code, output = self._run_profile("import", str(bad))
        self.assertEqual(code, 1, output)
        self.assertIn("허용되지 않는 규칙 파일", output)


if __name__ == "__main__":
    unittest.main()
