"""install.cmd · init · doctor · uninstall 시험.

임시 HOME만 쓴다. 사용자 PATH 읽기 · 쓰기는 항상 가짜로 바꾼다 (실제 레지스트리를 건드리지 않는다).
"""

import contextlib
import io
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.home import human_yes, isolate_home
from clew.commands import doctor as doctor_command
from clew.commands import init, uninstall
from clew.core import adapters, atomic, doctor, install, profile_repo, settings_edit, state

ROOT = Path(__file__).resolve().parents[1]
INSTALL_CMD = ROOT / "install.cmd"
WINDOWS = os.name == "nt"


class TempHome(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        isolate_home(self, self.home, self.tmp / "local")
        self.user_path = (r"C:\tools;%USERPROFILE%\bin;", 2)
        for name, fake in (
            ("read_user_path", lambda: self.user_path),
            ("write_user_path", lambda value, kind: setattr(self, "user_path", (value, kind))),
        ):
            patch = mock.patch.object(install, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, relative: str, data: bytes) -> Path:
        path = self.home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def call(self, command, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), human_yes(list(argv)) as args:
            code = command.run(args)
        return code, out.getvalue()


CLEW_CMD = 'py -3 "C:/repo/clew-hook.py" claude turn_end'


def add_clew_hook(path: Path, agent: str, event: str = "Stop") -> None:
    path.write_bytes(settings_edit.plan_install(path, agent, [(event, CLEW_CMD)]))


@unittest.skipUnless(sys.platform == "win32", "Windows shim·레지스트리 PATH 전용 테스트")
class InitUninstallTest(TempHome):
    def test_init_then_uninstall(self):
        claude_md = self.write(".claude/CLAUDE.md", "# 내 규칙\r\n".encode())
        mine = b'{\r\n  "permissions": {"allow": ["x"]},\r\n  "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "korean-reply-guard"}]}]}\r\n}\r\n'
        settings = self.write(".claude/settings.json", mine)

        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("korean-reply-guard", output)
        profile = json.loads((self.home / ".clew/profile/profile.json").read_text(encoding="utf-8"))
        self.assertEqual(profile["agents"], ["claude"])
        runtime = json.loads((self.home / ".clew/runtime.json").read_text(encoding="utf-8"))
        self.assertEqual(("claude_dirs" in runtime, runtime["path_added"]), (False, True))
        self.assertIn(b"BEGIN CLEW", claude_md.read_bytes())
        self.assertTrue(install.shim_file().exists())
        self.assertIn(str(install.shim_file().parent), self.user_path[0])
        self.assertEqual(settings.read_bytes().count(b"clew-hook.py"), 2)
        self.assertFalse((self.home / ".codex").exists())
        self.assertFalse((self.home / ".clew/path_backup.txt").exists())

        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(settings.read_bytes(), mine)
        self.assertEqual(list(self.home.rglob("*.clew-bak")), [])
        self.assertEqual(claude_md.read_bytes(), "# 내 규칙\r\n".encode())
        self.assertFalse(install.shim_file().exists())
        self.assertEqual(self.user_path, (r"C:\tools;%USERPROFILE%\bin;", 2))
        self.assertTrue((self.home / ".clew/profile/.git").is_dir())

    def test_init_without_approval_changes_nothing(self):
        with mock.patch("builtins.input", return_value="n"):
            code, _ = self.call(init)
        self.assertEqual(code, 1)
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertEqual(self.user_path[0], r"C:\tools;%USERPROFILE%\bin;")

    def test_path_failure_prints_full_shim_path(self):
        with mock.patch.object(install, "write_user_path", side_effect=OSError("거부")):
            code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn(f'"{install.shim_file()}" doctor', output)

    def test_uninstall_warns_when_item_follows_clew(self):
        settings = self.write(".codex/hooks.json", b"{}")
        add_clew_hook(settings, "codex")
        data = settings.read_text(encoding="utf-8")
        settings.write_text(data.replace("]}]}", ']}, {"hooks": [{"command": "mine"}]}]}'), encoding="utf-8")
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("경고", output)
        self.assertEqual(
            json.loads(settings.read_text(encoding="utf-8")),
            {"hooks": {"Stop": [{"hooks": [{"command": "mine"}]}]}},
        )

    def test_uninstall_keeps_command_when_settings_broken(self):
        broken = self.write(".claude/settings.json", b"{broken")
        install.write_shim()
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 1, output)
        self.assertEqual(broken.read_bytes(), b"{broken")
        self.assertTrue(install.shim_file().exists())


@unittest.skipUnless(sys.platform == "win32", "Windows shim·레지스트리 PATH 전용 테스트")
class UninstallFixTest(TempHome):
    """uninstall: 한 파일의 실패 · clew가 만든 파일 · 사용자 PATH · 재설치 기록."""

    def test_one_bad_file_does_not_stop_the_others(self):
        self.write(".claude/CLAUDE.md", "# 내 규칙\n".encode())
        self.write(".codex/AGENTS.md", b"")
        self.write(".gemini/config/GEMINI.md", b"")
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        claude_settings = self.home / ".claude/settings.json"
        broken_region = self.write(".codex/AGENTS.md", b"<!-- BEGIN CLEW -->\n")
        deep = self.write(".gemini/config/hooks.json", b'{"a": ' * 100_000 + b"1" + b"}" * 100_000)

        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 1, output)
        for name in (broken_region, deep):
            self.assertIn(str(name), output)
        self.assertIn("`clew uninstall`을 다시 실행한다", output)
        self.assertFalse(claude_settings.exists(), "clew가 만든 파일은 지운다")
        self.assertEqual((self.home / ".claude/CLAUDE.md").read_bytes(), "# 내 규칙\n".encode())
        # RemoveError.changed가 "고쳤다:" 목록에 든다.
        self.assertIn(f"고쳤다: {self.home / '.claude' / 'CLAUDE.md'}", output)
        self.assertTrue(install.shim_file().exists())
        self.assertIn(str(install.shim_file().parent), self.user_path[0])

    def test_files_made_by_clew_are_deleted_and_user_empty_files_stay(self):
        (self.home / ".claude").mkdir()  # 설정 파일 · 지시 파일이 없다
        empty_md = self.write(".codex/AGENTS.md", b"")
        empty_json = self.write(".codex/hooks.json", b"{}\n")
        for command in (init, uninstall):
            code, output = self.call(command, "--yes")
            self.assertEqual(code, 0, output)
        self.assertEqual(list((self.home / ".claude").rglob("*.*")), [])
        self.assertEqual((empty_md.read_bytes(), empty_json.read_bytes()), (b"", b"{}\n"))

    def test_created_instruction_file_is_deleted_after_retry(self):
        (self.home / ".codex").mkdir()
        claude_md = self.write(".claude/CLAUDE.md", b"mine\n")
        self.call(init, "--yes")
        claude_md.write_bytes(b"<!-- BEGIN CLEW -->\n")
        self.assertEqual(self.call(uninstall, "--yes")[0], 1)
        claude_md.write_bytes(b"mine\n")  # 사용자가 고친 뒤 다시 실행한다
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())
        self.assertEqual(claude_md.read_bytes(), b"mine\n")

    def test_path_entry_added_by_user_stays(self):
        directory = str(install.shim_file().parent)
        self.user_path = (directory, 1)
        for command in (init, uninstall):
            code, output = self.call(command, "--yes")
            self.assertEqual(code, 0, output)
        self.assertEqual(self.user_path, (directory, 1))
        self.assertIn("기록이 없어 남겼다", output)

    def test_reinit_keeps_path_record_and_first_backup(self):
        original = b'{"model": "x"}'
        settings = self.write(".claude/settings.json", original)
        self.call(init, "--yes")
        with mock.patch.object(sys, "executable", "C:/new/python.exe"):
            code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(settings.read_bytes().count(b"clew-hook.py"), 2, "옛 command가 남으면 안 된다")
        self.assertEqual(settings.read_bytes().count(b"C:/new/python.exe"), 2)
        self.assertEqual(atomic.backup_path(settings).read_bytes(), original)
        self.assertTrue(install.read_runtime()["path_added"])

    def test_readonly_backup_keeps_shim_and_path(self):
        settings = self.write(".claude/settings.json", b'{"model": "x"}')
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        bak = atomic.backup_path(settings)
        self.assertTrue(bak.exists())
        os.chmod(bak, stat.S_IREAD)
        self.addCleanup(lambda: bak.exists() and os.chmod(bak, stat.S_IWRITE | stat.S_IREAD))

        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 1, output)
        self.assertTrue(install.shim_file().exists(), "백업 삭제 실패 시 shim을 남겨야 한다")
        self.assertIn(str(install.shim_file().parent), self.user_path[0], "백업 삭제 실패 시 PATH를 남겨야 한다")
        self.assertIn("clew 명령은 남겼다", output)

    def test_profile_commit_failure_rolls_back_and_refuses_dirty(self):
        profile_repo.init_profile(["claude"])
        real_git = profile_repo.run_git

        def fail_commit(*args):
            if args[:1] == ("commit",):
                raise profile_repo.GitError("commit 실패 모의")
            return real_git(*args)

        with mock.patch.object(profile_repo, "run_git", fail_commit):
            with self.assertRaises(profile_repo.GitError):
                profile_repo.set_extras(["reply-guard"], [])
        self.assertEqual(profile_repo.run_git("status", "--porcelain", "--", "profile.json").strip(), "")
        self.assertEqual(profile_repo.read_extras(), list(adapters.DEFAULT_EXTRAS))

        # 호출 전에 staged / 미커밋 수정이 있으면 덮거나 reset · 자동 커밋하지 않고 중단한다
        pfile = self.home / ".clew/profile/profile.json"
        data = json.loads(pfile.read_text(encoding="utf-8"))
        data["language"] = "en"
        pfile.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        profile_repo.run_git("add", "-f", "--", "profile.json")
        data["language"] = "ja"
        pfile.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        with self.assertRaisesRegex(profile_repo.GitError, "커밋되지 않은 변경"):
            profile_repo.set_extras(["reply-guard"], [])
        with self.assertRaisesRegex(profile_repo.GitError, "커밋되지 않은 변경"):
            profile_repo.merge_agents(["codex"])
        # 추가할 에이전트가 없는 merge_agents는 사용자 미커밋 변경을 자동 커밋하지 않는다
        self.assertEqual(profile_repo.merge_agents(["claude"]), [])
        self.assertEqual(json.loads(pfile.read_text(encoding="utf-8"))["language"], "ja")
        self.assertIn('"en"', profile_repo.run_git("show", ":profile.json"))
        self.assertNotIn('"en"', profile_repo.run_git("show", "HEAD:profile.json"))

    def _interrupt_before_add(self, call):
        """profile.json을 쓴 뒤 `git add` 전에 프로세스가 멈춘 상태를 만든다 (예외 처리 · 원복이 돌지 않는다)."""
        real_git = profile_repo.run_git

        def stop_at_add(*args):
            if args[:1] == ("add",):
                raise KeyboardInterrupt
            return real_git(*args)

        with mock.patch.object(profile_repo, "run_git", stop_at_add), self.assertRaises(KeyboardInterrupt):
            call()
        self.assertTrue(profile_repo.run_git("status", "--porcelain", "--", "profile.json").strip())

    def test_interrupted_profile_write_is_committed_on_retry(self):  # S20 높음 2
        profile_repo.init_profile(["claude"])
        self._interrupt_before_add(lambda: profile_repo.set_orca(None))
        self.assertTrue(profile_repo.set_orca(None))  # 같은 명령의 재시도가 커밋한다
        self.assertEqual(profile_repo.run_git("status", "--porcelain", "--", "profile.json").strip(), "")
        self.assertIn('"orca"', profile_repo.run_git("show", "HEAD:profile.json"))
        self.assertEqual(profile_repo.merge_agents(["codex"]), ["codex"])  # 다음 설치도 막히지 않는다

    def test_interrupted_profile_write_then_other_command_gives_exact_recovery(self):  # S20 높음 2
        profile_repo.init_profile(["claude"])
        self._interrupt_before_add(lambda: profile_repo.set_orca(None))
        with self.assertRaisesRegex(profile_repo.GitError, "커밋되지 않은 변경") as caught:
            profile_repo.merge_agents(["codex"])
        line = next(part for part in str(caught.exception).split("`") if part.startswith("git -C") and "commit" in part)
        subprocess.run(line, shell=True, check=True, capture_output=True)  # 안내한 복구 명령 그대로
        self.assertEqual(profile_repo.merge_agents(["codex"]), ["codex"])
        self.assertIn('"orca"', profile_repo.run_git("show", "HEAD:profile.json"))


@unittest.skipUnless(sys.platform == "win32", "Windows shim·레지스트리 PATH 전용 테스트")
class LockedRunPyTest(TempHome):
    @unittest.skipUnless(WINDOWS, "열린 파일 삭제 실패는 Windows 동작")
    def test_locked_run_py_keeps_entry_point_for_retry(self):  # S20 높음 4
        self.write(".claude/CLAUDE.md", b"")
        self.assertEqual(self.call(init, "--yes")[0], 0)
        handle = open(install.run_file(), "rb")  # 다른 프로세스가 잠깐 읽는 중
        try:
            code, output = self.call(uninstall, "--yes")
        finally:
            handle.close()
        self.assertEqual(code, 1, output)
        self.assertTrue(install.shim_file().is_file(), "clew.cmd가 남아야 다시 실행할 수 있다")
        self.assertTrue(install.run_file().is_file())
        self.assertIn(str(install.shim_file().parent), self.user_path[0], "PATH가 남아야 한다")
        self.assertIn("clew 명령은 남겼다", output)

        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertFalse(install.shim_file().exists() or install.run_file().exists())
        self.assertEqual(self.user_path, (r"C:\tools;%USERPROFILE%\bin;", 2))

    def test_path_failure_restores_shim(self):  # S20 높음 4: PATH 쓰기 실패도 같은 명령으로 다시 실행한다
        self.write(".claude/CLAUDE.md", b"")
        self.assertEqual(self.call(init, "--yes")[0], 0)
        shim, script = install.shim_file().read_bytes(), install.run_file().read_bytes()
        with mock.patch.object(install, "write_user_path", side_effect=OSError("레지스트리 거부 모의")):
            code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 1, output)
        self.assertEqual((install.shim_file().read_bytes(), install.run_file().read_bytes()), (shim, script))
        self.assertEqual(self.call(uninstall, "--yes")[0], 0)
        self.assertFalse(install.shim_file().exists())


class UserEditBackupTest(TempHome):
    """S20 높음 3: 소유 표시가 남은 clew 파일에 사용자가 덧붙인 메모를 덮거나 지우기 전에 사본을 남긴다."""

    def setUp(self):
        super().setUp()
        self.write(".claude/CLAUDE.md", b"")

    def backups(self) -> list[str]:
        root = self.home / ".clew" / "backup" / "files"
        return sorted(p.read_text(encoding="utf-8") for p in root.rglob("*") if p.is_file()) if root.is_dir() else []

    def test_evolve_memo_survives_reinstall_and_uninstall(self):
        self.assertEqual(self.call(init, "--yes")[0], 0)
        skill = adapters.skill_target("claude") / "SKILL.md"
        original = skill.read_text(encoding="utf-8")
        skill.write_text(original + "\n내 메모 1\n", encoding="utf-8")
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(skill.read_text(encoding="utf-8"), original)
        self.assertIn("사본을 남겼다", output)
        self.assertEqual(self.backups(), [original + "\n내 메모 1\n"])

        skill.write_text(original + "\n내 메모 2\n", encoding="utf-8")
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertFalse(skill.exists())
        self.assertEqual(self.backups(), [original + "\n내 메모 1\n", original + "\n내 메모 2\n"])

    def test_untouched_files_make_no_backup(self):
        self.assertEqual(self.call(init, "--yes", "--with", "agents")[0], 0)
        self.assertEqual(self.call(init, "--yes")[0], 0)
        self.assertEqual(self.call(uninstall, "--yes")[0], 0)
        self.assertEqual(self.backups(), [])

    def test_agent_definition_and_rules_memo_kept_on_uninstall(self):
        self.write(".codex/AGENTS.md", b"")
        self.assertEqual(self.call(init, "--yes", "--with", "agents")[0], 0)
        rules = adapters.rules_target()
        definition = next(p for p in install.clew_files() if p != rules)
        self.assertTrue(rules.is_file())
        rules.write_bytes(rules.read_bytes() + b"# my rule memo\n")
        lines = definition.read_text(encoding="utf-8").splitlines(keepends=True)
        if lines[0].startswith("# clew-agent"):  # toml: 표시는 첫 줄
            definition.write_text("".join(lines) + "# my memo\n", encoding="utf-8")
        else:  # md: 표시는 끝 줄
            definition.write_text("".join(lines[:-1]) + "my memo\n" + lines[-1], encoding="utf-8")
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertFalse(rules.exists() or definition.exists())
        kept = "".join(self.backups())
        self.assertIn("# my rule memo", kept)
        self.assertIn("my memo", kept)


@unittest.skipUnless(sys.platform == "win32", "Windows py 런처·shim 전용 테스트")
class InitPrecheckTest(TempHome):
    """init 사전 검사: 검사에 실패하면 아무것도 쓰지 않는다."""

    def assert_nothing_written(self):
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 1, output)
        self.assertFalse((self.home / ".clew").exists())
        self.assertFalse((self.tmp / "local").exists())
        self.assertEqual(self.user_path[0], r"C:\tools;%USERPROFILE%\bin;")

    def test_non_ascii_python_without_launcher(self):
        (self.home / ".claude").mkdir()
        with mock.patch.object(install.sys, "executable", "C:/파이썬/python.exe"), \
                mock.patch.object(adapters, "py_works", return_value=False):
            self.assert_nothing_written()

    def test_shell_characters_in_repo_path(self):
        (self.home / ".claude").mkdir()
        for bad in ("%", "$", '"'):
            with self.subTest(bad=bad), \
                    mock.patch.object(install, "repo_root", return_value=Path(f"C:/a{bad}b")):
                code, output = self.call(init, "--yes")
                self.assertEqual(code, 1, output)
                self.assertIn(f"저장소 경로에 {bad} 글자가 있다", output)
                self.assertNotIn("clew가 아래를", output, "미리보기 전에 거부한다")
                self.assertFalse((self.home / ".clew").exists())

    def test_bash_powershell_cmd_characters_rejected(self):
        for bad in ("`", "\u201d", "!"):
            with self.subTest(bad=bad), mock.patch.object(sys, "executable", f"C:/a{bad}b/python.exe"):
                with self.assertRaisesRegex(ValueError, f"python 경로에 {bad} 글자가 있다"):
                    install.check_repo_path()

    def test_shell_characters_in_python_path(self):  # J11: py가 있어도 훅은 이 경로를 쓴다
        (self.home / ".claude").mkdir()
        for probe_passes in (True, False):
            for bad in ("%", "$", '"'):
                with self.subTest(probe_passes=probe_passes, bad=bad), \
                        mock.patch.object(sys, "executable", f"C:/a{bad}b/python.exe"), \
                        mock.patch.object(adapters, "py_works", return_value=probe_passes):
                    code, output = self.call(init, "--yes")
                    self.assertEqual(code, 1, output)
                    self.assertIn(f"python 경로에 {bad} 글자가 있다", output)
                    self.assertFalse((self.home / ".clew").exists())

    def test_init_probes_py_launcher_once(self):
        (self.home / ".claude").mkdir()
        with mock.patch.object(adapters, "py_works", return_value=True) as probe:
            code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(probe.call_count, 1)
        self.assertIn("py -3", install.shim_file().read_text(encoding="ascii"))

    def test_broken_marker(self):
        self.write(".claude/CLAUDE.md", b"<!-- BEGIN CLEW -->\n")
        self.assert_nothing_written()
        self.assertFalse((self.home / ".claude/settings.json").exists())

    def test_broken_settings(self):
        claude_md = self.write(".claude/CLAUDE.md", b"mine\n")
        broken = self.write(".claude/settings.json", b"{broken")
        self.assert_nothing_written()
        self.assertEqual((claude_md.read_bytes(), broken.read_bytes()), (b"mine\n", b"{broken"))

    def test_foreign_shim_refused_and_legacy_shim_accepted(self):
        (self.home / ".claude").mkdir()
        # 비-clew clew.cmd 거부
        foreign = self.write(".clew/bin/clew.cmd", b"@echo off\r\necho my-tool\r\n")
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 1, output)
        self.assertEqual(foreign.read_bytes(), b"@echo off\r\necho my-tool\r\n")
        foreign.unlink()

        # 비-clew run.py 거부
        foreign_run = self.write(".clew/bin/run.py", b"print('mine')\n")
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 1, output)
        self.assertEqual(foreign_run.read_bytes(), b"print('mine')\n")
        foreign_run.unlink()

        # 이전 판의 표식 없는 clew shim은 업그레이드 허용
        legacy_cmd = (
            '@echo off\r\nsetlocal\r\n'
            'py -3 -P -X utf8 "%~dp0run.py" %* && ((goto) 2>nul & cmd /c exit 0) || ((goto) 2>nul & cmd /c exit 1)\r\n'
        ).encode("ascii")
        legacy_run = (
            'import runpy\nimport sys\n\n'
            f'sys.path.insert(0, {str(ROOT)!r})\n'
            'runpy.run_module("clew", run_name="__main__", alter_sys=True)\n'
        ).encode("utf-8")
        self.write(".clew/bin/clew.cmd", legacy_cmd)
        self.write(".clew/bin/run.py", legacy_run)
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("rem clew-shim", install.shim_file().read_text(encoding="ascii"))
        self.assertIn("# clew-run", install.run_file().read_text(encoding="utf-8"))

        # 사용자가 메모 주석 1줄만 추가해도 덮어쓰기 · 제거를 거부한다
        edited_cmd = install.shim_file().read_bytes() + b"rem my note\r\n"
        install.shim_file().write_bytes(edited_cmd)
        self.assertFalse(install.is_clew_shim(install.shim_file()))
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 1, output)
        self.assertEqual(install.shim_file().read_bytes(), edited_cmd)
        rem_warnings: list[str] = []
        install.remove_shim(rem_warnings)
        self.assertTrue(install.shim_file().exists())
        self.assertTrue(any("남겼다" in w for w in rem_warnings))

        # 링크 · 정션 shim 경로는 거부한다
        with mock.patch.object(install, "is_link", lambda p: p == install.shim_file()):
            self.assertFalse(install.is_clew_shim(install.shim_file()))
            with self.assertRaisesRegex(ValueError, "링크"):
                install._check_shim_ownership()

    def test_init_preview_includes_run_py_and_warns_shadowing_clew(self):
        (self.home / ".claude").mkdir()
        other_bin = self.tmp / "other-bin"
        other_bin.mkdir()
        shadow = other_bin / "clew.cmd"
        shadow.write_text("@echo off\r\n", encoding="ascii")
        with mock.patch.dict(os.environ, {"PATH": f"{other_bin};{os.environ.get('PATH', '')}"}):
            code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn(str(install.run_file()), output)
        self.assertIn(str(shadow), output)

    @unittest.skipUnless(WINDOWS, "정션은 Windows 전용")
    def test_junction_conflicting_real_path_is_refused(self):
        # ~/.claude와 ~/.codex가 같은 폴더를 정션으로 공유하면 다른 내용의 훅 파일이 충돌해야 한다
        shared = self.tmp / "shared-agent"
        shared.mkdir()
        for name in (".claude", ".codex"):
            link = self.home / name
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(shared)],
                           check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            self.addCleanup(lambda p=link: p.exists() and os.rmdir(p))
        # 두 에이전트의 전역 지시 파일 이름은 다르지만(CLAUDE.md vs AGENTS.md),
        # atomic.dedupe_plans를 통해 같은 실제 파일에 다른 내용을 쓰려는 계획은 거부된다.
        from clew.core import atomic
        with self.assertRaisesRegex(ValueError, "같은 실제 파일"):
            atomic.dedupe_plans([
                (self.home / ".claude" / "same.md", b"A"),
                (self.home / ".codex" / "same.md", b"B"),
            ])
        # 내용이 같으면 1번만 남긴다
        deduped = atomic.dedupe_plans([
            (self.home / ".claude" / "same.md", b"SAME"),
            (self.home / ".codex" / "same.md", b"SAME"),
        ])
        self.assertEqual(len(deduped), 1)
        # 미리보기 경로와 실제 경로가 다르면 실제 경로를 같이 보인다
        shown = atomic.display_path(self.home / ".claude" / "CLAUDE.md")
        self.assertIn(str(shared / "CLAUDE.md"), shown)

    @unittest.skipUnless(WINDOWS, "정션은 Windows 전용")
    def test_junction_shared_evolve_refuses_alternating_overwrite(self):
        # ~/.claude/skills와 ~/.agents/skills가 같은 폴더를 정션으로 공유할 때,
        # 한쪽 evolve가 이미 설치돼 있어도 다른 에이전트와 내용이 다르면 거부한다 (번갈아 덮어쓰기 방지).
        shared_skills = self.tmp / "shared-skills"
        shared_skills.mkdir()
        (self.home / ".claude").mkdir()
        (self.home / ".codex").mkdir()
        (self.home / ".agents").mkdir()
        for link in (self.home / ".claude" / "skills", self.home / ".agents" / "skills"):
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(shared_skills)],
                           check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            self.addCleanup(lambda p=link: p.exists() and os.rmdir(p))
        # 먼저 claude만 설치해 evolve/SKILL.md를 채워둔다
        install.install(["claude"])
        self.assertTrue((shared_skills / "evolve" / "SKILL.md").is_file())
        # 이제 claude + codex를 함께 계획하면 claude 쪽은 이미 최신이지만, 변경 전 목표 비교로 충돌을 잡는다
        with self.assertRaisesRegex(ValueError, "같은 실제 파일"):
            install._plan_skills(["claude", "codex"])


class RegistryTest(unittest.TestCase):
    """지적 16: 결과가 빈 값이면 `Path` 값을 지운다. 레지스트리 함수는 전부 가짜다."""

    @unittest.skipUnless(WINDOWS, "winreg는 Windows 전용")
    def test_empty_value_is_deleted(self):
        import ctypes
        import winreg

        with mock.patch.object(winreg, "OpenKey"), mock.patch.object(winreg, "SetValueEx") as set_value, \
                mock.patch.object(winreg, "DeleteValue") as delete, mock.patch.object(ctypes, "windll"):
            install.write_user_path("", winreg.REG_EXPAND_SZ)
            self.assertEqual((delete.call_count, set_value.call_count), (1, 0))
            install.write_user_path("a", winreg.REG_EXPAND_SZ)
            self.assertEqual((delete.call_count, set_value.call_count), (1, 1))


class DoctorTest(TempHome):
    def test_broken_runtime_prints_repair_command(self):
        for raw in (None, b"{oops", b"[]", b'{"python": 3}', b'{"python": "Z:\\\\gone\\\\python.exe"}'):
            with self.subTest(raw=raw):
                if raw is not None:
                    self.write(".clew/runtime.json", raw)
                code, output = self.call(doctor_command)
                self.assertEqual(code, 1)
                self.assertIn(f'고치는 명령: "{ROOT / "install.cmd"}"', output)

    def test_healthy(self):
        install.write_runtime()
        profile_repo.init_profile([])
        state.ensure_salt()
        self.assertEqual(doctor.check(), [])

    def test_32bit_python_is_reported(self):  # 위험 4
        with mock.patch.object(struct, "calcsize", return_value=4):
            self.assertIn("64비트", doctor.python_problem())
            code, output = self.call(init, "--yes")
        self.assertEqual(code, 1, output)
        self.assertFalse((self.home / ".clew").exists())

    def test_secret_in_user_hook_is_masked(self):  # 지적 13
        secret = "sk-" + "a1" * 12  # 리터럴로 쓰면 pre-commit 가드가 막는다
        command = f'curl -H "x-api-key: {secret}" localhost'
        self.write(".claude/settings.json", json.dumps({"hooks": {"Stop": [{"command": command}]}}).encode())
        code, output = self.call(doctor_command)
        self.assertIn("(비밀값 가림)", output)
        self.assertNotIn(secret, output)

    def test_personal_path_in_user_hook_is_shown(self):  # F5 2: 경로가 보여야 고친다
        command = str(self.home / "tools" / "hook.py")
        self.write(".claude/settings.json", json.dumps({"hooks": {"Stop": [{"command": command}]}}).encode())
        with mock.patch.object(doctor.guard, "scan", return_value=[doctor.guard.Finding(1, "개인 경로")]):
            code, output = self.call(doctor_command)
        self.assertIn(command, output)
        self.assertNotIn("(비밀값 가림)", output)

    def test_other_hooks_listed_per_agent(self):
        self.write(".claude/settings.json", b'{"hooks": {"Stop": [{"hooks": [{"command": "a"}, {"command": "x/clew-hook.py"}]}], "PreToolUse": [{"command": "no"}]}}')
        self.write(".gemini/config/hooks.json", b'{"orca": {"PreInvocation": [{"command": "b"}]}}')
        self.write(".codex/hooks.json", b"{broken")
        self.assertEqual(doctor.other_hooks(), [("claude", "Stop", "a"), ("antigravity", "PreInvocation", "b")])


@unittest.skipUnless(sys.platform == "win32", "Windows PATH·clew.cmd shim 전용 테스트")
class PathValueTest(unittest.TestCase):
    def test_add_remove_roundtrip(self):
        for value in ("", "a", "a;b;", ";", r"%X%\bin;c"):
            added = install.path_with(value, r"C:\w\bin")
            self.assertEqual(install.path_with(added, "c:\\W\\bin\\") if WINDOWS else added, added)
            self.assertEqual(install.path_without(added, r"C:\w\bin"), value)

    def test_shim_without_py_launcher_uses_absolute_path(self):  # 위험 1 · 5
        self.assertIn('\r\npy -3 -P -X utf8 "%~dp0run.py" %* && ', install.shim_text("C:/p.exe", True))
        self.assertIn('"C:/100%%/p.exe" -P -X utf8 "%~dp0run.py" %* && ', install.shim_text("C:/100%/p.exe", False))

    def test_shim_is_ascii_and_has_no_repo_path(self):
        self.assertTrue(install.shim_text("C:/p.exe", True).isascii())
        self.assertNotIn("PYTHONPATH", install.shim_text("C:/p.exe", True))

    def test_non_ascii_python_without_launcher_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "ASCII"):
            install.shim_text("C:/파이썬/p.exe", False)
        install.shim_text("C:/파이썬/p.exe", True)  # py 실행기가 있으면 python 경로는 배치에 안 들어간다

    def test_non_ascii_python_uses_env_var(self):
        profile = r"C:\sample\사용자"
        local = profile + r"\AppData\Local"
        py_path = local + r"\Programs\Python\Python312\python.exe"
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": local, "USERPROFILE": profile}):
            text = install.shim_text(py_path, False)
        self.assertTrue(text.isascii())
        self.assertIn('"%LOCALAPPDATA%\\Programs\\Python\\Python312\\python.exe"', text)

    def test_run_py_is_utf8_and_holds_repo_path(self):
        root = Path("D:/예시 폴더/100%/clew 저장소")
        text = install.run_py_text(root)
        self.assertIn(repr(str(root)), text)
        scope: dict = {}
        with mock.patch.object(sys, "path", []), mock.patch("runpy.run_module"):
            exec(compile(text, "run.py", "exec"), scope)
            self.assertEqual(sys.path, [str(root)])


@unittest.skipUnless(WINDOWS, "cmd 배치 시험은 Windows 전용")
class ShimTest(TempHome):
    def test_shim_files_are_ascii_batch_and_utf8_run_py(self):
        install.write_shim()
        self.assertTrue(install.shim_file().read_bytes().isascii())
        self.assertIn(repr(str(install.repo_root())), install.run_file().read_text(encoding="utf-8"))

    def test_shim_runs_from_any_folder_and_is_removed(self):
        shim = install.write_shim()
        install.add_to_path()
        elsewhere = self.tmp / "다른 폴더"
        elsewhere.mkdir()
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        for code_page in (949, 65001):  # 콘솔 코드 페이지와 무관해야 한다
            with self.subTest(code_page=code_page):
                done = subprocess.run(
                    f'cmd /d /s /c "chcp {code_page} >nul & "{shim}" doctor"', cwd=elsewhere, env=env,
                    capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                )
                # runtime.json이 없으니 doctor는 1과 복구 명령을 낸다. import에 성공했다는 뜻이다.
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn("install.cmd", done.stdout)
        install.remove_shim()
        install.remove_from_path()
        self.assertFalse(shim.parent.exists())  # clew.cmd · run.py 둘 다 지우고 빈 bin도 지운다
        self.assertEqual(self.user_path[0], r"C:\tools;%USERPROFILE%\bin;")

    def test_env_var_python_shim_actually_runs(self):
        ko_local = self.tmp / "사용자폴더" / "Local"
        py_dir = ko_local / "Programs" / "Python"
        py_dir.mkdir(parents=True)
        stub = py_dir / "python.cmd"
        stub.write_text("@echo off\r\necho ENV_SHIM_OK %*\r\n", encoding="ascii", newline="")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(ko_local)}):
            batch = install.shim_text(str(stub), False)
            shim = install.shim_file()
            shim.parent.mkdir(parents=True, exist_ok=True)
            shim.write_text(batch, encoding="ascii", newline="")
            install.run_file().write_text(install.run_py_text(ROOT), encoding="utf-8")
            done = subprocess.run(
                ["cmd", "/d", "/c", str(shim), "doctor"], cwd=self.tmp,
                env=dict(os.environ, LOCALAPPDATA=str(ko_local)),
                capture_output=True, encoding="utf-8", errors="replace", timeout=60,
            )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("ENV_SHIM_OK", done.stdout)


@unittest.skipUnless(WINDOWS, "cmd 배치 시험은 Windows 전용")
class HijackTest(TempHome):
    """지적 2: 현재 폴더의 가짜 `clew/` 패키지 · `struct.py`가 실행되지 않는다."""

    def setUp(self):
        super().setUp()
        self.trap = self.tmp / "trap"
        (self.trap / "clew").mkdir(parents=True)
        (self.trap / "clew" / "__init__.py").write_text("", encoding="utf-8")
        for name in ("clew/__main__.py", "struct.py"):
            (self.trap / name).write_text("print('HIJACK')\n", encoding="utf-8")
        self.env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

    def run_cmd(self, *args) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["cmd", "/d", "/c", *map(str, args)], cwd=self.trap, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        )

    def test_shim(self):
        shim = install.write_shim()
        for code_page in (949, 65001):
            with self.subTest(code_page=code_page):
                done = subprocess.run(
                    f'cmd /d /s /c "chcp {code_page} >nul & "{shim}" doctor"', cwd=self.trap, env=self.env,
                    stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=60,
                )
                self.assertNotIn("HIJACK", done.stdout)
                self.assertIn("install.cmd", done.stdout)

    def test_install_cmd(self):
        done = self.run_cmd(INSTALL_CMD, "--help")
        self.assertNotIn("HIJACK", done.stdout)
        self.assertIn("clew init", done.stdout)


@unittest.skipUnless(WINDOWS, "cmd 배치 시험은 Windows 전용")
class ShimSelfDeleteTest(unittest.TestCase):
    def test_command_may_delete_its_own_shim(self):  # clew uninstall
        for exit_code, expected in ((0, 0), (3, 1)):
            with self.subTest(exit_code=exit_code), tempfile.TemporaryDirectory() as temp:
                package = Path(temp) / "clew"
                package.mkdir()
                shim = Path(temp) / "clew.cmd"
                (package / "__main__.py").write_text(
                    f"import os, sys\nos.remove({str(shim)!r})\nsys.exit({exit_code})\n", encoding="utf-8"
                )
                (Path(temp) / "run.py").write_text(install.run_py_text(Path(temp)), encoding="utf-8")
                shim.write_text(install.shim_text(sys.executable, False), encoding="ascii", newline="")
                done = subprocess.run(
                    ["cmd", "/d", "/c", str(shim)], cwd=temp, capture_output=True, timeout=60
                )
                self.assertEqual((done.returncode, done.stderr), (expected, b""))


@unittest.skipUnless(WINDOWS, "install.cmd 시험은 Windows 전용")
class RealPythonTest(unittest.TestCase):
    def test_install_cmd_reaches_init_with_real_python(self):
        # --help는 아무것도 쓰지 않는다. 진짜 탐색과 import만 확인한다.
        done = subprocess.run(
            ["cmd", "/d", "/c", str(INSTALL_CMD), "--help"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(b"clew init", done.stdout)


@unittest.skipUnless(WINDOWS, "install.cmd 시험은 Windows 전용")
class InstallCmdTest(unittest.TestCase):
    """가짜 python.cmd로 탐색만 본다. 진짜 init은 실행되지 않는다."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.log = self.tmp / "calls.log"

    def stub(self, folder: str, name: str, ok: bool = True) -> Path:
        path = self.tmp / folder / "python.cmd"
        path.parent.mkdir(parents=True, exist_ok=True)
        text = f'@echo off\r\n>>"{self.log}" echo {name} %*\r\nexit /b {0 if ok else 1}\r\n'
        path.write_text(text, encoding="oem", newline="")
        return path.parent

    def install(self, *path_dirs: Path) -> tuple[int, list[str]]:
        system32 = Path(os.environ["SystemRoot"]) / "System32"
        env = dict(
            os.environ,
            PATH=os.pathsep.join(map(str, [*path_dirs, system32])),  # py.exe가 있는 폴더는 뺀다
            HOME=str(self.tmp),
            USERPROFILE=str(self.tmp),
            LOCALAPPDATA=str(self.tmp / "local"),
            ProgramFiles=str(self.tmp / "programs"),
            PSExecutionPolicyPreference="Restricted",  # 위험 2
        )
        self.assertIsNone(shutil.which("py", path=env["PATH"]))
        done = subprocess.run(
            ["cmd", "/d", "/c", str(INSTALL_CMD), "--yes"], cwd=self.tmp, env=env,
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
        )
        calls = self.log.read_text(encoding="oem").splitlines() if self.log.exists() else []
        return done.returncode, calls

    def test_without_py_skips_windowsapps_and_unfit_python(self):  # 위험 1 · 2 · 4
        alias = self.stub("Microsoft/WindowsApps", "alias")
        old = self.stub("old32", "old32", ok=False)
        good = self.stub("good", "good")
        code, calls = self.install(alias, old, good)
        self.assertEqual(code, 0, calls)
        self.assertEqual([c.split()[0] for c in calls], ["old32", "good", "good"])
        self.assertIn("-X utf8 -m clew init --yes", calls[-1])

    def test_only_windowsapps_alias_fails(self):
        code, calls = self.install(self.stub("Microsoft/WindowsApps", "alias"))
        self.assertEqual((code, calls), (1, []))

    def test_probe_rejects_32bit(self):  # 위험 4
        probe = re.search(r'set "PROBE=(.*)"', INSTALL_CMD.read_text(encoding="ascii")).group(1)
        with mock.patch.object(struct, "calcsize", return_value=4), self.assertRaises(SystemExit) as caught:
            exec(probe, {})
        self.assertTrue(caught.exception.code)
        self.assertEqual(probe, adapters.PROBE)

    def test_file_is_ascii_crlf_without_powershell(self):  # 위험 2 · 3
        raw = INSTALL_CMD.read_bytes()
        raw.decode("ascii")
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))
        code_lines = [x for x in raw.lower().splitlines() if not x.startswith(b"rem")]
        self.assertNotIn(b"powershell", b"\n".join(code_lines))


class SafeDefaultsTest(unittest.TestCase):
    BANNED = re.compile(
        r"""--yolo|--dangerously-bypass|approval_policy["']?\s*[:=]\s*["']?never"""
        r"""|(?<![\w-])(?:-a|--ask-for-approval)(?:\s+|=)never"""
    )

    def test_pattern_catches_every_form(self):  # D11 · 지적 17
        for text in (
            "codex --yolo", 'approval_policy = "never"', '"approval_policy": "never"',
            "codex -a never", "codex --ask-for-approval never", "--ask-for-approval=never",
        ):
            self.assertRegex(text, self.BANNED)
        self.assertNotRegex("--ask-for-approval on-request", self.BANNED)

    def test_no_yolo_defaults_in_shipped_files(self):  # D11
        files = [INSTALL_CMD]
        for folder in ("clew", "clew/adapters", "packs"):
            files += [p for p in (ROOT / folder).rglob("*") if p.is_file() and p.suffix != ".pyc"]
        hits = {str(p) for p in files if self.BANNED.search(p.read_text(encoding="utf-8", errors="replace"))}
        self.assertEqual(hits, set())


class FailureWarningTest(TempHome):
    def test_init_failure_still_prints_backup_warning(self):
        (self.home / ".claude").mkdir()
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        skill = self.home / ".claude" / "skills" / "evolve" / "SKILL.md"
        skill.write_text(skill.read_text(encoding="utf-8") + "\n사용자 메모\n", encoding="utf-8")
        with mock.patch.object(install, "_write_extra_files", side_effect=OSError("쓰기 실패")):
            code, output = self.call(init, "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("사본을 남겼다:", output)


if __name__ == "__main__":
    unittest.main()
