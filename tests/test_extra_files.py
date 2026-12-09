"""선택 파일(`extras`: codex-rules · agents): 기본값 · 켜기 · 끄기 · uninstall · 사용자 파일 보존 · doctor · 미리보기.

임시 HOME만 쓴다 (`TempHome`이 `isolate_home`을 건다). 에이전트는 실행하지 않는다.
"""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from tests.test_install import TempHome
from clew.commands import doctor as doctor_command
from clew.commands import init, uninstall
from clew.core import adapters, agent_defs, doctor, install, paths, profile_repo

DEF_COUNT = len(agent_defs.load_sources())


class FilesHome(TempHome):
    def setUp(self):
        super().setUp()
        for folder in (".claude", ".codex", ".gemini/config"):
            (self.home / folder).mkdir(parents=True)
        self.rules = self.home / ".codex/rules/clew.rules"
        self.profile = self.home / ".clew/profile/profile.json"

    def init(self, *args: str) -> str:
        code, output = self.call(init, "--yes", *args)
        self.assertEqual(code, 0, output)
        return output

    def stored_extras(self):
        return json.loads(self.profile.read_text(encoding="utf-8")).get("extras")

    def definitions(self) -> dict[str, list[str]]:
        """에이전트 → 폴더에 있는 정의 파일 이름."""
        return {
            agent: sorted(p.name for p in install.agent_def_folder(agent).glob("*") if p.is_file())
            for agent in agent_defs.AGENTS
        }


class CodexRulesTest(FilesHome):
    def test_default_extras_on_for_rules_off_for_agents(self):
        self.assertEqual(adapters.DEFAULT_EXTRAS, ("codex-rules",))
        self.init()
        self.assertIsNone(self.stored_extras())  # 키 없음 = 기본값
        self.assertEqual(self.rules.read_bytes(), adapters.rules_source().read_bytes())
        self.assertEqual(self.definitions(), {"claude": [], "codex": [], "antigravity": []})

    def test_off_removes_file_and_empty_folder_then_stays_off(self):
        self.init()
        self.init("--without", "codex-rules")
        self.assertFalse(self.rules.exists())
        self.assertFalse(self.rules.parent.exists())  # clew가 만든 폴더
        self.assertEqual(self.stored_extras(), [])
        self.init()  # 끈 상태는 다시 켜지지 않는다 (`[]`가 키로 남는다)
        self.assertFalse(self.rules.exists())
        self.init("--with", "codex-rules")
        self.assertTrue(self.rules.is_file())

    def test_uninstall_removes_but_keeps_other_rules(self):
        self.init()
        other = self.rules.with_name("default.rules")
        other.write_text('prefix_rule(pattern=["x"], decision="allow")\n', encoding="utf-8")
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertFalse(self.rules.exists())
        self.assertTrue(other.is_file())  # 폴더는 사용자 파일이 있어 남는다

    def test_user_file_without_mark_is_kept_with_warning(self):
        self.rules.parent.mkdir()
        self.rules.write_bytes(b"# mine\nprefix_rule(pattern=[\"ls\"], decision=\"prompt\")\n")
        mine = self.rules.read_bytes()
        output = self.init()
        self.assertIn("codex-rules: clew가 만든 파일이 아닌 같은 이름의 파일이 있다", output)
        self.assertEqual(self.rules.read_bytes(), mine)
        self.init("--without", "codex-rules")  # 끄기도 사용자 파일은 지우지 않는다
        self.assertEqual(self.rules.read_bytes(), mine)
        self.init("--with", "codex-rules")
        code, report = self.call(doctor_command)  # 정보 줄이다. 문제가 아니다
        self.assertEqual(code, 0, report)
        self.assertIn("codex-rules 건너뜀", report)
        code, _ = self.call(uninstall, "--yes")
        self.assertEqual((code, self.rules.read_bytes()), (0, mine))

    def test_rewrites_clew_file_when_content_differs(self):
        self.init()
        self.rules.write_bytes(b"# clew-rules\nold\n")
        self.init()
        self.assertEqual(self.rules.read_bytes(), adapters.rules_source().read_bytes())

    def test_no_codex_means_no_file_no_warning_no_doctor_line(self):
        import shutil

        shutil.rmtree(self.home / ".codex")
        output = self.init()
        self.assertFalse((self.home / ".codex").exists())
        self.assertNotIn("codex-rules", output)  # 기본 켬이 codex 없는 PC에서 소음을 내지 않는다
        code, report = self.call(doctor_command)
        self.assertEqual(code, 0, report)
        self.assertNotIn("선택 파일", report)

    def test_preview_has_rules_line_and_off_line(self):
        with mock.patch("builtins.input", return_value="n"):
            _, output = self.call(init)
        self.assertIn(f"선택 기능 codex-rules ({self.rules}", output)
        with mock.patch("builtins.input", return_value="n"):
            _, output = self.call(init, "--without", "codex-rules")
        self.assertIn("선택 기능 codex-rules: 끈다 (clew 표시가 있는 파일을 지운다)", output)
        self.assertFalse(self.rules.exists())  # 미리보기 · 취소는 쓰지 않는다

    def test_uninstall_preview_lists_owned_files(self):
        self.init("--with", "agents")
        with mock.patch("builtins.input", return_value="n"):
            _, output = self.call(uninstall)
        self.assertIn(str(self.rules), output)
        self.assertIn(str(install.agent_def_folder("codex") / "summarizer.toml"), output)


class AgentDefsTest(FilesHome):
    def test_on_writes_all_definitions_per_agent_and_off_removes(self):
        output = self.init("--with", "agents")
        names = self.definitions()
        for agent in agent_defs.AGENTS:
            self.assertEqual(len(names[agent]), DEF_COUNT, agent)
        self.assertEqual(DEF_COUNT, 4)
        self.assertTrue(all(n.endswith(".toml") for n in names["codex"]))
        self.assertTrue(all(n.endswith(".md") for n in names["claude"] + names["antigravity"]))
        self.assertIn(str(install.agent_def_folder("claude") / "summarizer.md"), output)
        first = {a: (install.agent_def_folder(a) / n[0]).read_bytes() for a, n in names.items()}
        self.init()  # 다시 실행해도 같다
        self.assertEqual({a: (install.agent_def_folder(a) / n[0]).read_bytes() for a, n in names.items()}, first)

        self.init("--without", "agents")
        self.assertEqual(self.definitions(), {"claude": [], "codex": [], "antigravity": []})
        self.assertTrue(self.rules.is_file())  # 다른 선택 기능은 그대로

    def test_uninstall_removes_definitions(self):
        self.init("--with", "agents")
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.definitions(), {"claude": [], "codex": [], "antigravity": []})

    def test_only_profile_agents_get_definitions(self):
        import shutil

        shutil.rmtree(self.home / ".gemini")
        self.init("--with", "agents")
        self.assertEqual(self.definitions()["antigravity"], [])
        self.assertEqual(len(self.definitions()["claude"]), DEF_COUNT)

    def test_language_comes_from_profile(self):
        self.init()
        data = json.loads(self.profile.read_text(encoding="utf-8"))
        data["language"] = "en"
        self.profile.write_text(json.dumps(data), encoding="utf-8")
        profile_repo.run_git("add", "-f", "--", "profile.json")
        profile_repo.run_git("commit", "-q", "-m", "en", "--", "profile.json")
        self.init("--with", "agents")
        text = (install.agent_def_folder("claude") / "relay-build.md").read_text(encoding="utf-8")
        self.assertIn("영어", text)
        self.assertNotIn("한국어", text)

    def test_user_file_with_same_name_is_kept_with_warning_and_doctor_is_quiet(self):
        folder = install.agent_def_folder("claude")
        folder.mkdir(parents=True)
        (folder / "summarizer.md").write_text("내 정의\n", encoding="utf-8")
        output = self.init("--with", "agents")
        self.assertIn("summarizer.md: clew가 만든 파일이 아니라 건너뛴다", output)
        self.assertEqual((folder / "summarizer.md").read_text(encoding="utf-8"), "내 정의\n")
        self.assertEqual(len(self.definitions()["claude"]), DEF_COUNT)  # 나머지 3개 + 사용자 파일 1개
        code, report = self.call(doctor_command)  # 무한 "clew init" 권고가 없다
        self.assertEqual(code, 0, report)
        self.assertIn("agents 설치됨 (건너뜀 1개", report)
        self.init("--without", "agents")
        code, _ = self.call(uninstall, "--yes")
        self.assertEqual((folder / "summarizer.md").read_text(encoding="utf-8"), "내 정의\n")
        self.assertEqual(self.definitions()["claude"], ["summarizer.md"])


class DoctorFilesTest(FilesHome):
    def test_status_line_and_missing_is_a_problem_only_when_init_can_fix_it(self):
        self.init("--with", "agents")
        code, report = self.call(doctor_command)
        self.assertEqual(code, 0, report)
        self.assertIn("선택 파일 agents 설치됨 · codex-rules 설치됨", report)
        self.assertEqual(dict(doctor.extra_file_states()), {"agents": "설치됨", "codex-rules": "설치됨"})

        self.rules.unlink()
        (install.agent_def_folder("codex") / "summarizer.toml").unlink()
        code, report = self.call(doctor_command)
        self.assertEqual(code, 1, report)
        self.assertIn("문제: 선택 기능 codex-rules 파일이 없다", report)
        self.assertIn("문제: 선택 기능 agents 파일이 없다", report)
        self.init()  # 고칠 명령이 실제로 고친다
        code, report = self.call(doctor_command)
        self.assertEqual(code, 0, report)

    def test_off_shows_no_line_when_everything_is_off(self):
        self.init("--without", "codex-rules")
        _, report = self.call(doctor_command)
        self.assertNotIn("선택 파일", report)
        self.assertEqual(dict(doctor.extra_file_states()), {"agents": "꺼짐", "codex-rules": "꺼짐"})

    def test_skip_decision_is_shared_with_install(self):
        self.init()
        self.rules.write_bytes(b"mine\n")
        reason = install.extra_skip_reason("codex-rules", ["claude", "codex"], "ko")
        self.assertIn("같은 이름의 파일", reason)
        self.assertEqual(dict(doctor.extra_file_states())["codex-rules"], f"건너뜀 ({reason})")


class RulesHelpersTest(unittest.TestCase):
    def test_source_has_mark_on_first_line(self):
        self.assertEqual(adapters.rules_source().read_bytes().splitlines()[0], b"# clew-rules")

    @unittest.skipUnless(os.name == "nt", "대소문자 구분 없는 경로는 Windows 규칙이다")
    def test_same_file_ignores_case_and_trailing_slash(self):
        self.assertTrue(paths.same_file(Path("C:\\Vault"), Path("c:\\vault\\")))
        self.assertFalse(paths.same_file(Path("C:\\Vault"), Path("C:\\Vault2")))

    def test_extras_of_ignores_non_string_items(self):
        known, unknown = profile_repo.extras_of({"extras": [{"x": 1}, ["a"], "reply-guard"]})
        self.assertEqual(known, ["reply-guard"])
        self.assertEqual(unknown, [{"x": 1}, ["a"]])

    def test_is_quiet_skip_uses_code_not_text(self):
        self.assertTrue(install.is_quiet_skip("codex-rules", ["claude"], "ko"))  # codex가 대상이 아님
        self.assertFalse(install.is_quiet_skip("codex-rules", ["claude", "codex"], "ko"))  # 건너뛰지 않음
        self.assertFalse(install.is_quiet_skip("reply-guard", ["codex"], "ko"))  # 사용자가 고른 기능


class BrokenExtrasTest(FilesHome):
    def test_doctor_and_init_survive_non_string_extras(self):
        self.init()
        data = json.loads(self.profile.read_text(encoding="utf-8"))
        data["extras"] = [{"x": 1}, ["a"], "reply-guard"]
        self.profile.write_text(json.dumps(data), encoding="utf-8")
        self.call(doctor_command)  # 예외 없이 끝나면 된다 (결과 코드는 보지 않는다)
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)


class MadeDirsTest(FilesHome):
    """uninstall은 clew가 새로 만든 빈 폴더만 지우고, 사용자가 미리 만든 빈 폴더는 남긴다."""

    def folders(self):
        return [self.rules.parent] + [install.agent_def_folder(a) for a in agent_defs.AGENTS]

    def test_clew_made_folders_are_removed(self):
        self.init("--with", "agents")
        self.assertTrue(all(f.is_dir() for f in self.folders()))
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual([f for f in self.folders() if f.exists()], [])

    def test_user_made_empty_folders_are_kept(self):
        kept = [self.rules.parent, install.agent_def_folder("claude")]
        for folder in kept:
            folder.mkdir(parents=True)
        self.init("--with", "agents")
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertTrue(all(f.is_dir() and not any(f.iterdir()) for f in kept))
        self.assertFalse(install.agent_def_folder("codex").exists())  # clew가 만든 폴더는 지웠다

    def test_forged_record_does_not_delete_other_folders(self):  # 보안 L3 (S1 · S4)
        outside, relative = self.tmp / "outside", self.tmp / "cwd" / "rel_empty"
        outside.mkdir()
        relative.mkdir(parents=True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(relative.parent)
        install.save_runtime({"made_dirs": [str(outside), "rel_empty", 3]})
        install._prune_made_dirs()
        self.assertTrue(outside.is_dir() and relative.is_dir())
        self.assertNotIn("made_dirs", install.read_runtime())

    def test_busy_folder_does_not_fail_and_stays_recorded(self):  # 보안 L5
        folder = self.rules.parent
        folder.mkdir()
        install.save_runtime({"made_dirs": [str(folder)]})
        with mock.patch.object(Path, "rmdir", side_effect=PermissionError("busy")):
            install._prune_made_dirs()
        self.assertEqual(install.read_runtime()["made_dirs"], [str(folder)])


class UninstallVaultPreviewTest(FilesHome):
    def test_preview_lists_recorded_vault_file(self):
        vault = self.home / "vault"
        vault.mkdir()
        self.init("--orca-vault", str(vault))
        with mock.patch("builtins.input", return_value="n"):
            _, output = self.call(uninstall)
        self.assertIn(f"{vault / 'AGENTS.md'} (볼트: CLEW 관리 구간만 지움)", output)


class RepeatedFlagTest(FilesHome):
    def test_with_twice_keeps_both(self):
        self.init("--with", "reply-guard", "--with", "compact-handoff")
        self.assertEqual(sorted(self.stored_extras()), ["codex-rules", "compact-handoff", "reply-guard"])


if __name__ == "__main__":
    unittest.main()
