"""M2-C: 어댑터 설치 표 · 스킬 · init 재실행 · Orca 프로필 · doctor, 그리고 M2 통합 시험.

임시 HOME · 임시 LOCALAPPDATA에서만 실행한다. 에이전트는 실행하지 않는다.
"""

import io
import json
import os
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests.test_install import TempHome, WINDOWS
from clew import __main__ as cli
from clew.commands import doctor as doctor_command
from clew.commands import init, uninstall
from clew.core import adapters, doctor, install, paths, profile_repo, settings_edit, signal_store, state
from clew.core.paths import inbox_dir, profile_dir

SKILLS = (".claude/skills/evolve", ".agents/skills/evolve", ".gemini/config/skills/evolve")
# 권한 · 신뢰 키가 든 사용자 설정. 설치 → 제거 뒤 바이트가 같아야 한다.
USER_SETTINGS = {
    ".claude/settings.json": b'{\r\n  "permissions": {"allow": ["x"], "deny": []},\r\n  "model": "m"\r\n}\r\n',
    ".codex/hooks.json": b'{"trust": {"hooks.json:Stop:0:0": "h"}, "hooks": {}}\n',
    ".gemini/config/hooks.json": b'{\n\t"trustedWorkspaces": ["E:\\\\w"]\n}',
}


class AgentHome(TempHome):
    def setUp(self):
        super().setUp()
        for folder in (".claude", ".codex", ".gemini/config"):
            (self.home / folder).mkdir(parents=True)

    def ok(self, command) -> str:
        code, output = self.call(command, "--yes")
        self.assertEqual(code, 0, output)
        return output

    def commands(self, relative: str) -> dict[str, list[str]]:
        """이벤트 → clew command 목록."""
        data = json.loads((self.home / relative).read_text(encoding="utf-8-sig"))
        found = {}
        for event, entries in data.get("clew-hook", data.get("hooks")).items():
            flat = [hook for entry in entries for hook in entry.get("hooks", [entry])]
            found[event] = [h["command"] for h in flat if "clew-hook.py" in h["command"]]
        return found


class HookTableTest(AgentHome):
    def test_entries_match_table_and_user_bytes_return(self):
        for relative, data in USER_SETTINGS.items():
            self.write(relative, data)
        self.ok(init)
        total = 0
        for agent, relative in zip(("claude", "codex", "antigravity"), USER_SETTINGS):
            found = self.commands(relative)
            self.assertEqual(sorted(found), sorted(event for event, _ in adapters.HOOKS[agent]))
            for event, kind in adapters.HOOKS[agent]:
                (command,) = found[event]
                self.assertIn(f'clew-hook.py" {agent} {kind}', command)
                self.assertEqual(command.startswith('cmd /c "'), agent in ("codex", "antigravity"))
                self.assertTrue(command.startswith('"') or agent != "claude")  # Claude는 감싸지 않는다
                total += 1
        self.assertEqual(total, 6)

        before = {r: (self.home / r).read_bytes() for r in USER_SETTINGS}
        self.ok(init)  # 재실행은 같은 바이트다
        self.assertEqual({r: (self.home / r).read_bytes() for r in USER_SETTINGS}, before)
        self.ok(uninstall)
        self.assertEqual({r: (self.home / r).read_bytes() for r in USER_SETTINGS}, USER_SETTINGS)

    def test_hook_command_always_uses_absolute_python(self):  # J11
        script = f'-X utf8 "{adapters.repo_root() / "clew-hook.py"}" claude turn_end'
        for probe_passes in (True, False):
            with self.subTest(probe_passes=probe_passes), \
                    mock.patch.object(adapters, "py_works", return_value=probe_passes):
                self.assertEqual(adapters.hook_command("claude", "turn_end"), f'"{sys.executable}" {script}')

    @unittest.skipUnless(sys.platform == "win32", "Windows py 런처 shim 전용 테스트")
    def test_shim_uses_absolute_python_only_without_py(self):  # py 실행기가 없을 때만 shim이 절대 경로를 쓴다
        with mock.patch.object(adapters, "py_works", return_value=False):
            self.assertIn(f'"{sys.executable}"', install._shim_files()[0].decode("ascii"))

    def test_py_works_needs_launcher_and_probe(self):
        self.addCleanup(adapters.py_works.cache_clear)
        for launcher, probe, expected in ((None, True, False), ("py", False, False), ("py", True, True)):
            adapters.py_works.cache_clear()
            with mock.patch.object(shutil, "which", return_value=launcher), \
                    mock.patch.object(adapters, "runs", return_value=probe) as runs:
                self.assertEqual(adapters.py_works(), expected)
            if launcher:
                self.assertEqual(runs.call_args.args[0], ["py", "-3", "-P", "-c", adapters.PROBE])


class InstalledPythonTest(AgentHome):
    """J11: 설정 파일의 command는 `runtime.json`에 기록한 python의 절대 경로다."""

    def test_settings_command_uses_runtime_python(self):
        with mock.patch.object(adapters, "py_works", return_value=True):
            self.ok(init)
        (command,) = self.commands(".claude/settings.json")["Stop"]
        self.assertTrue(command.startswith(f'"{install.read_runtime()["python"]}" -X utf8 "'), command)


class SkillTest(AgentHome):
    def test_install_and_uninstall(self):
        self.ok(init)
        for agent, relative in zip(("claude", "codex", "antigravity"), SKILLS):
            folder = self.home / relative
            self.assertEqual(adapters.skill_target(agent), folder)
            text = (folder / "SKILL.md").read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\nname: evolve\ndescription: "))
            self.assertIn("<!-- clew-skill -->", text)
            self.assertIn(f"clew evolve --prepare --agent {agent}", text)
            self.assertEqual("disable-model-invocation: true" in text, agent == "claude")
        policy = self.home / SKILLS[1] / "agents/openai.yaml"
        self.assertIn("allow_implicit_invocation: false", policy.read_text(encoding="utf-8"))

        mine = self.write(f"{SKILLS[0]}/notes.md", b"mine")
        output = self.ok(uninstall)
        self.assertEqual(mine.read_bytes(), b"mine")
        self.assertEqual([p.name for p in mine.parent.iterdir()], ["notes.md"])
        self.assertIn("폴더를 남겼다", output)
        for relative in SKILLS[1:]:
            self.assertFalse((self.home / relative).exists())

    def test_folder_that_is_not_ours_is_skipped(self):
        theirs = self.write(f"{SKILLS[0]}/SKILL.md", b"---\nname: evolve\n---\nmine\n")
        output = self.ok(init)
        self.assertIn("건너뛰었다", output)
        self.ok(uninstall)
        self.assertEqual(theirs.read_bytes(), b"---\nname: evolve\n---\nmine\n")


class ReinitTest(AgentHome):
    def test_new_agent_is_added_and_committed_none_removed(self):
        shutil.rmtree(self.home / ".codex")
        self.ok(init)
        self.assertEqual(profile_repo.read_profile()["agents"], ["claude", "antigravity"])
        shutil.rmtree(self.home / ".gemini")  # 폴더가 없어져도 목록에서 빼지 않는다
        (self.home / ".codex").mkdir()
        output = self.ok(init)
        self.assertIn("agents에 추가: codex", output)
        self.assertEqual(profile_repo.read_profile()["agents"], ["claude", "antigravity", "codex"])
        self.assertEqual(profile_repo.run_git("status", "--porcelain", "--", "profile.json"), "")
        self.assertEqual(profile_repo.merge_agents(["codex", "claude"]), [])

    def test_removed_agent_is_not_revived(self):  # F5 1
        self.ok(init)
        data = profile_repo.read_profile()
        data["agents"].remove("codex")
        data["removed_agents"] = ["codex"]
        (profile_repo.profile_dir() / "profile.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(profile_repo.merge_agents(["codex", "claude"]), [])
        self.assertNotIn("codex", profile_repo.read_profile()["agents"])
        data["removed_agents"] = ["nope"]
        (profile_repo.profile_dir() / "profile.json").write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "removed_agents"):
            profile_repo.read_profile()

    def test_init_does_not_revive_removed_agent(self):
        self.ok(init)
        data = profile_repo.read_profile()
        data["agents"].remove("codex")
        data["removed_agents"] = ["codex"]
        (profile_repo.profile_dir() / "profile.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        profile_repo.run_git("add", "-f", "--", "profile.json")
        profile_repo.run_git("commit", "-q", "-m", "remove codex", "--", "profile.json")
        (self.home / ".codex" / "hooks.json").unlink()
        shutil.rmtree(self.home / ".agents" / "skills" / "evolve")

        self.assertEqual(install.planned_agents(), (["claude", "antigravity"], []))
        output = self.ok(init)
        self.assertNotIn("agents에 추가: codex", output)
        self.assertFalse((self.home / ".codex" / "hooks.json").exists())
        self.assertFalse((self.home / ".agents" / "skills" / "evolve").exists())


ORCA_SETTINGS = b'{\n  "env": {\n    "KEEP": "1"\n  },\n  "model": "m"\n}\n'


def _claude_rows() -> list[tuple[str, str]]:
    return [(event, adapters.hook_command("claude", kind)) for event, kind in adapters.HOOKS["claude"]]


@unittest.skipUnless(sys.platform == "win32", "Windows Orca 프로필 경로·정션 전용 테스트")
class OrcaProfileTest(AgentHome):
    """B′: init은 `~/.claude`만 쓴다. uninstall이 Orca 프로필의 clew 훅을 지운다. doctor는 읽기만 한다."""

    def setUp(self):
        super().setUp()
        self.profiles = self.home / "AppData" / "Roaming" / "orca" / "claude-profiles"

    def profile(self, name: str, raw: bytes = ORCA_SETTINGS, hooked: bool = False) -> Path:
        path = self.profiles / name / "home" / "settings.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(raw)
        if hooked:
            path.write_bytes(settings_edit.plan_install(path, "claude", _claude_rows()))
        return path

    def watch_open(self):
        """열린 파일 이름 목록. 시험이 끝나면 patch가 풀린다."""
        seen: list[str] = []
        real = io.open

        def spy(file, *args, **kwargs):
            seen.append(str(file))
            return real(file, *args, **kwargs)

        for target in ("builtins.open", "io.open"):
            patch = mock.patch(target, spy)
            patch.start()
            self.addCleanup(patch.stop)
        return seen

    def assertNoSecretOpen(self, seen):
        names = {"profile.json", "settings-sync.json", ".claude.json", ".credentials.json"}
        self.assertEqual([s for s in seen if Path(s).name in names and "claude-profiles" in s], [])

    def test_profile_lists(self):  # 시험 4
        a, b = self.profile("b"), self.profile("a")
        (self.profiles / "c" / "home").mkdir(parents=True)  # settings.json 없는 프로필
        self.assertEqual(paths.orca_profile_settings(), [b.parent.parent.parent / "a" / "home" / "settings.json", a])
        outside = self.tmp / "outside"
        outside.mkdir()
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(outside)}):
            self.assertIsNone(paths.extra_claude_settings())  # 파일 없음
            (outside / "settings.json").write_bytes(b"{}")
            self.assertEqual(paths.extra_claude_settings(), outside / "settings.json")
        for same in (self.home / ".claude", a.parent):  # ~/.claude와 같음 · 프로필 목록 안
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(same)}):
                self.write(".claude/settings.json", b"{}")
                self.assertIsNone(paths.extra_claude_settings())
        with mock.patch.dict(os.environ):
            os.environ.pop("APPDATA")
            self.assertEqual(paths.orca_profile_settings(), [])

    def test_init_writes_only_visible_claude_files(self):  # 시험 2
        self.write(".claude/settings.json", b'{"model": "m"}\n')
        self.ok(init)
        self.ok(init)
        files = sorted(p.name for p in (self.home / ".claude").iterdir() if p.is_file() and not p.name.startswith("."))
        self.assertEqual(files, ["CLAUDE.md", "settings.json"])

    def test_init_does_not_touch_config_dir_or_profiles(self):  # 시험 3
        profile = self.profile("a")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(profile.parent)}):
            output = self.ok(init)
        self.assertEqual(profile.read_bytes(), ORCA_SETTINGS)
        self.assertEqual([p.name for p in profile.parent.iterdir()], ["settings.json"])
        self.assertNotIn("claude_dirs", install.read_runtime())
        self.assertIn("새로 시작하는 세션부터 훅이 돈다", output)

    def test_uninstall_cleans_profiles_without_backup(self):  # 시험 5 · 9
        self.ok(init)
        a, b = self.profile("a", hooked=True), self.profile("b", hooked=True)
        self.assertEqual(a.read_bytes().count(b"clew-hook.py"), 2)
        self.ok(uninstall)
        for path in (a, b):
            self.assertNotIn(b"clew-hook.py", path.read_bytes())
            self.assertEqual(json.loads(path.read_bytes())["env"], {"KEEP": "1"})
        self.assertEqual(list(self.profiles.rglob("*clew-*")), [])
        self.assertTrue(state.read_pause())
        output = self.ok(init)  # init은 pause를 풀지 않는다
        self.assertTrue(state.read_pause())
        self.assertIn("주의: 수집이 멈춤 상태다. 다시 켜기: clew privacy resume", output)

    def test_locked_profile_is_an_error_until_fixed(self):  # 시험 6
        self.ok(init)
        a, b = self.profile("a", hooked=True), self.profile("b", hooked=True)
        state.set_pause(False)
        os.chmod(b, stat.S_IREAD)
        self.addCleanup(os.chmod, b, stat.S_IWRITE)
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("오류:", output)
        self.assertIn("clew privacy resume", output)
        self.assertTrue(install.shim_file().exists())
        self.assertTrue(state.read_pause())
        self.assertNotIn(b"clew-hook.py", a.read_bytes())
        self.assertIn(b"clew-hook.py", b.read_bytes())
        os.chmod(b, stat.S_IWRITE)
        self.ok(uninstall)
        self.assertNotIn(b"clew-hook.py", b.read_bytes())
        self.assertFalse(install.shim_file().exists())

    def test_broken_profile_json_is_a_warning(self):  # 시험 7
        self.ok(init)
        broken = self.profile("a", raw=b'{"hooks": ')
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("경고:", output)
        self.assertNotIn("오류:", output)
        self.assertEqual(broken.read_bytes(), b'{"hooks": ')
        self.assertFalse(install.shim_file().exists())

    def test_linked_and_outside_files_are_not_written(self):  # 시험 8
        self.ok(init)
        real = self.tmp / "elsewhere" / "settings.json"
        real.parent.mkdir()
        real.write_bytes(ORCA_SETTINGS)
        real.write_bytes(settings_edit.plan_install(real, "claude", _claude_rows()))
        before = real.read_bytes()
        link = self.profiles / "l" / "home" / "settings.json"
        link.parent.mkdir(parents=True)
        try:
            os.symlink(real, link)
            linked = True
        except OSError:  # 권한이 없는 PC. 심볼릭 링크 검사만 건너뛴다.
            linked = False
        junction = self.profiles / "j" / "home"
        junction.parent.mkdir(parents=True)
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(self.home / ".claude")],
                              capture_output=True, check=False)
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "settings.json").write_bytes(before)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(outside)}):
            code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(real.read_bytes(), before)
        self.assertEqual((outside / "settings.json").read_bytes(), before)
        if linked:
            self.assertIn(f"{link} (Orca 프로필: 건너뛴다 (링크이거나", output)
        self.assertTrue(linked or made.returncode == 0, "링크 · junction을 모두 만들지 못했다")
        if made.returncode == 0:
            self.assertIn(f"{junction / 'settings.json'} (Orca 프로필: 건너뛴다 (링크이거나", output)

    def junction(self, link: Path, target: Path) -> None:
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=False)
        if made.returncode != 0:
            self.skipTest("정션을 만들 수 없다")

    def outside_settings(self) -> tuple[Path, bytes]:
        """밖에 둔 훅 있는 settings.json. 정션이 여기로 이어진다."""
        outside = self.tmp / "outside_home"
        outside.mkdir()
        path = outside / "settings.json"
        path.write_bytes(settings_edit.plan_install(path, "claude", _claude_rows()))
        return outside, path.read_bytes()

    def test_junction_at_each_level_is_skipped(self):  # 보안 F1
        self.ok(init)
        for level in ("id", "home", "root"):
            with self.subTest(level=level):
                shutil.rmtree(self.profiles, ignore_errors=True)
                outside, before = self.outside_settings()
                if level == "id":  # <id> 폴더가 정션: 밖/home/settings.json
                    (outside / "home").mkdir(exist_ok=True)
                    (outside / "home" / "settings.json").write_bytes(before)
                    self.profiles.mkdir(parents=True)
                    self.junction(self.profiles / "a", outside)
                    target = self.profiles / "a" / "home" / "settings.json"
                elif level == "home":
                    (self.profiles / "a").mkdir(parents=True)
                    self.junction(self.profiles / "a" / "home", outside)
                    target = self.profiles / "a" / "home" / "settings.json"
                else:  # claude-profiles 자체가 정션: 밖/a/home/settings.json
                    (outside / "a" / "home").mkdir(parents=True)
                    (outside / "a" / "home" / "settings.json").write_bytes(before)
                    self.profiles.parent.mkdir(parents=True, exist_ok=True)
                    self.junction(self.profiles, outside)
                    target = self.profiles / "a" / "home" / "settings.json"
                real_file = target.resolve()
                self.assertEqual(paths.orca_profile_targets(), ([], [target]))
                code, output = self.call(uninstall, "--yes")
                self.assertEqual(code, 0, output)
                self.assertEqual(real_file.read_bytes(), before)
                if level == "root":
                    os.rmdir(self.profiles)  # 정션만 지운다
                shutil.rmtree(outside)

    def test_swap_to_junction_after_filtering_is_skipped(self):  # 보안 F2
        self.ok(init)
        a = self.profile("a", hooked=True)
        outside, before = self.outside_settings()
        real_targets = install.orca_profile_targets

        def swap_after_filter():
            result = real_targets()
            shutil.rmtree(a.parent)  # 거른 뒤 home을 정션으로 바꾼다
            self.junction(a.parent, outside)
            return result

        with mock.patch.object(install, "orca_profile_targets", swap_after_filter):
            changed, warnings, errors = install.uninstall()
        self.assertEqual(errors, [])
        self.assertEqual((outside / "settings.json").read_bytes(), before)
        self.assertTrue(any("링크로 바뀌어 건너뛴다" in w for w in warnings), warnings)

    def test_oversized_profile_is_not_read(self):  # 보안 F9
        self.ok(init)
        raw = ORCA_SETTINGS + b" " * (paths.PROFILE_SETTINGS_MAX_BYTES + 1)
        big = self.profile("a", raw=raw)
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn(f"경고: 너무 커서 건드리지 않는다: {big}", output)
        self.assertEqual(big.read_bytes(), raw)
        _, shown = self.call(doctor_command)
        self.assertIn(f"{big}: 훅 읽지 못함", shown)

    def test_preview_wording_and_pause_failure_message(self):  # 문구
        self.ok(init)
        a = self.profile("a", hooked=True)
        os.chmod(a, stat.S_IREAD)  # 오류 종료를 만든다
        self.addCleanup(os.chmod, a, stat.S_IWRITE)
        state.set_pause(False)
        with mock.patch.object(state, "set_pause", side_effect=OSError("막힘")):
            code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("수집을 멈추지 못했다.", output)
        self.assertNotIn("clew privacy resume", output)
        state.set_pause(True)
        code, output = self.call(uninstall, "--yes")
        self.assertIn("clew privacy resume", output)

    def test_doctor_reports_profiles_read_only(self):  # 시험 10
        self.ok(init)
        a = self.profile("a", hooked=True)
        b = self.profile("b")
        c = self.profile("c", raw=b'{"hooks": ')
        secret = {name: (a.parent / name) for name in ("profile.json", "settings-sync.json")}
        for path in secret.values():
            path.write_bytes(b"{}")
        files = [a, b, c, *secret.values()]
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in files]
        seen = self.watch_open()
        _, output = self.call(doctor_command)
        self.assertIn(f"{a}: 훅 설치됨", output)
        self.assertIn(f"{b}: 훅 없음", output)
        self.assertIn(f"{c}: 훅 읽지 못함", output)
        self.assertEqual(sum("Orca 프로필" in problem for problem, _ in doctor.check()), 0)
        self.assertIn("Orca 세션을 새로 시작한다", output)
        self.assertNotIn("clew uninstall", output)
        self.assertNoSecretOpen(list(seen))  # 아래 비교가 여는 파일은 세지 않는다
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns) for p in files], before)
        self.assertEqual(list(self.profiles.rglob("*clew-*")), [])

    def test_doctor_profile_without_hook_after_init_is_notice_not_problem(self):
        self.ok(init)
        b = self.profile("b")
        code, output = self.call(doctor_command)
        self.assertEqual(code, 0, output)
        self.assertIn("문제 없음", output)
        self.assertIn(f"안내: 아직 clew 훅이 없는 Orca 프로필이 있다: {b}", output)
        self.assertIn("Orca 세션을 새로 시작한다", output)
        self.assertNotIn("clew uninstall", output)

    def test_doctor_profile_with_leftover_hook_after_uninstall_is_problem(self):
        self.ok(init)
        a = self.profile("a", hooked=True)
        # `~/.claude/settings.json`에서 훅이 빠진 뒤(제거 후) Orca 프로필에만 남은 상태
        (self.home / ".claude" / "settings.json").write_bytes(ORCA_SETTINGS)
        code, output = self.call(doctor_command)
        self.assertEqual(code, 1, output)
        self.assertIn(f"문제: Orca 프로필에 clew 훅이 남아 있다: {a}", output)
        self.assertIn("clew uninstall을 다시 실행한다", output)
        self.assertNotIn("Orca 세션을 새로 시작한다", output)

    def test_doctor_broken_or_outside_gives_no_problem(self):  # 시험 10
        self.ok(init)
        self.profile("c", raw=b'{"hooks": ')
        self.profile("a", hooked=True)
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "settings.json").write_bytes(ORCA_SETTINGS)
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(outside)}):
            _, output = self.call(doctor_command)
            self.assertEqual([p for p, _ in doctor.check() if "Orca 프로필" in p], [])
        self.assertIn(f"{outside / 'settings.json'}: 훅 없음 (정보: Orca가 동기화하지 않는다)", output)

    def test_uninstall_and_doctor_never_open_profile_extras(self):  # 시험 10
        self.ok(init)
        a = self.profile("a", hooked=True)
        (a.parent / "profile.json").write_bytes(b"{}")
        (a.parent / "settings-sync.json").write_bytes(b"{}")
        seen = self.watch_open()
        self.call(doctor_command)
        self.call(uninstall, "--yes")
        self.assertNoSecretOpen(seen)
        self.assertTrue(any(s.endswith("settings.json") and "claude-profiles" in s for s in seen))


class DoctorStatusTest(AgentHome):
    def test_status_lines_and_codex_fallback(self):
        _, output = self.call(doctor_command)
        self.assertIn("claude: 훅 없음 · 검증됨", output)
        self.ok(init)
        _, output = self.call(doctor_command)
        self.assertIn("claude: 훅 설치됨 · 검증됨", output)
        self.assertIn("antigravity: 훅 설치됨 · 검증됨", output)
        lines = output.splitlines()
        fallback = lines[lines.index("codex: 훅 설치됨 · 미검증") + 1]
        self.assertIn("clew pending", fallback)
        self.assertIn("/hooks", fallback)


@unittest.skipUnless(WINDOWS, "설치한 훅 command를 cmd로 실행한다")
class IntegrationTest(AgentHome):
    """init → 설치한 훅 command → evolve prepare · submit → approve → 관리 구간 → uninstall."""

    def clew(self, *argv) -> str:
        code, output = self.call(mock.Mock(run=lambda a: cli.main(a)), *argv)
        self.assertEqual(code, 0, output)
        return output

    def test_signal_to_rule_to_uninstall(self):
        self.ok(init)
        state.set_consent("yes")  # 동의가 없으면 훅이 신호를 버린다
        work = self.tmp / "비밀 프로젝트"
        work.mkdir()
        (command,) = self.commands(".claude/settings.json")["Stop"]
        stdin = json.dumps({"cwd": str(work), "permission_mode": "default", "prompt": "원문 문장"})
        for _ in range(5):  # 훅은 100ms를 넘기면 버린다. 느린 순간의 헛실패를 막는다.
            done = subprocess.run(command, shell=True, input=stdin.encode(), capture_output=True, timeout=60)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))
            records = list(signal_store.read("claude"))
            if records:
                break
        self.assertEqual([r["kind"] for r in records[:1]], ["turn_end"])
        raw = json.dumps(records, ensure_ascii=False)
        self.assertNotIn("원문", raw)
        self.assertNotIn("비밀 프로젝트", raw)

        prepared = self.clew("evolve", "--prepare", "--agent", "claude")
        self.assertIn(records[0]["proj"], prepared)
        submitted = inbox_dir() / "a.json"
        item = {"op": "append", "summary": "시험 실행", "text": "커밋 전에 테스트를 실행한다."}
        submitted.write_text(json.dumps({"v": 1, "proposals": [item]}), encoding="utf-8")
        output = self.clew("evolve", "--submit", str(submitted), "--agent", "claude")
        proposal_id = output.split("저장: ")[1].split()[0]
        claude_md = self.home / ".claude/CLAUDE.md"
        self.assertNotIn(item["text"], claude_md.read_text(encoding="utf-8"))

        self.clew("approve", proposal_id, "--yes")
        self.assertIn(item["text"], claude_md.read_text(encoding="utf-8"))

        self.clew("uninstall", "--yes")
        for folder in (".claude", ".codex", ".gemini", ".agents"):
            self.assertEqual([p for p in (self.home / folder).rglob("*") if p.is_file()], [], folder)
        self.assertFalse(install.shim_file().exists())
        self.assertTrue((profile_dir() / "rules" / f"{proposal_id}.md").is_file())


if __name__ == "__main__":
    unittest.main()
