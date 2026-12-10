"""선택 훅(`extras`: reply-guard · compact-handoff): 켜기 · 끄기 · 중복 · 건너뛰기 · doctor · uninstall · 훅 하위 프로세스.

임시 HOME만 쓴다 (`TempHome`이 `isolate_home`을 건다). 에이전트는 실행하지 않는다.
"""

import json
import os
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

from tests.test_install import TempHome
from clew.commands import doctor as doctor_command
from clew.commands import init, uninstall
from clew.core import adapters, doctor, install, profile_repo, settings_edit

SCRIPT = Path(__file__).resolve().parents[1] / "clew-hook.py"
ENGLISH = "Now the robot is visible. Run the script again for the remaining robots."
USER_GUARD = b'{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "node korean-reply-guard.mjs"}]}]}}\n'
USER_HANDOFF = (
    b'{"hooks": {"SessionStart": [{"matcher": "compact", "hooks": [{"type": "command", '
    b'"command": "pwsh read-handoff-after-compact.ps1"}]}]}}\n'
)


class ExtrasHome(TempHome):
    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()
        self.settings = self.home / ".claude/settings.json"
        self.profile = self.home / ".clew/profile/profile.json"

    def init(self, *args: str) -> str:
        code, output = self.call(init, "--yes", *args)
        self.assertEqual(code, 0, output)
        return output

    def kinds(self) -> list[tuple[str, str | None, str]]:
        """settings.json의 clew 엔트리 (이벤트, matcher, kind). 정렬해 돌려준다."""
        hooks = json.loads(self.settings.read_text(encoding="utf-8")).get("hooks", {})
        return sorted(
            (event, entry.get("matcher"), settings_edit.hook_kind(hook["command"]))
            for event, group in hooks.items() for entry in group for hook in entry["hooks"]
            if settings_edit.is_clew(hook["command"])
        )

    def extras(self) -> list[str]:
        return json.loads(self.profile.read_text(encoding="utf-8")).get("extras", [])


BASE = [("Stop", None, "turn_end"), ("UserPromptSubmit", None, "turn_start")]
GUARD = ("Stop", None, "reply_guard")
COMPACT = ("SessionStart", "compact", "compact_handoff")


class ToggleTest(ExtrasHome):
    def test_default_off_then_on_off_on_uninstall(self):
        mine = b'{\n  "model": "m"\n}\n'
        self.settings.write_bytes(mine)
        self.init()
        self.assertEqual(self.kinds(), sorted(BASE))
        self.assertEqual(self.extras(), [])

        self.init("--with", "reply-guard,compact-handoff")
        self.assertEqual(self.kinds(), sorted([*BASE, GUARD, COMPACT]))
        self.assertEqual(self.extras(), ["codex-rules", "reply-guard", "compact-handoff"])  # 키가 없을 때의 기본값이 먼저 들어간다
        on = self.settings.read_bytes()

        self.init("--with", "reply-guard")  # 중복 없음, 바이트 같음
        self.init()  # 인자 없는 init은 저장된 extras를 다시 적용한다
        self.assertEqual(self.settings.read_bytes(), on)

        self.init("--without", "reply-guard")  # H1: 끄면 엔트리가 지워진다
        self.assertEqual(self.kinds(), sorted([*BASE, COMPACT]))
        self.assertEqual(self.extras(), ["codex-rules", "compact-handoff"])
        self.init("--without", "compact-handoff")
        self.assertEqual(self.kinds(), sorted(BASE))
        self.assertEqual(self.extras(), ["codex-rules"])

        self.init("--with", "reply-guard,compact-handoff")
        code, output = self.call(uninstall, "--yes")  # 모든 이벤트의 clew 엔트리를 지운다
        self.assertEqual(code, 0, output)
        self.assertEqual(self.settings.read_bytes(), mine)

    def test_entry_fields(self):
        self.init("--with", "reply-guard,compact-handoff")
        hooks = json.loads(self.settings.read_text(encoding="utf-8"))["hooks"]
        (compact,) = hooks["SessionStart"]
        self.assertEqual((compact["matcher"], compact["hooks"][0]["timeout"]), ("compact", 15))
        self.assertTrue(compact["hooks"][0]["command"].startswith('"'))  # Claude만: cmd /c로 감싸지 않는다
        guard = [e for e in hooks["Stop"] if "reply_guard" in e["hooks"][0]["command"]]
        self.assertEqual((len(guard), "matcher" in guard[0], guard[0]["hooks"][0]["timeout"]), (1, False, 10))
        self.assertFalse(self.home.joinpath(".codex").exists())

    def test_cancel_does_not_write_profile(self):
        self.init()
        before = self.profile.read_bytes()
        from unittest import mock

        with mock.patch("builtins.input", return_value="n"):
            code, output = self.call(init, "--with", "reply-guard")
        self.assertEqual(code, 1, output)
        self.assertIn("선택 기능 reply-guard (claude Stop 훅)", output)  # 미리보기에는 보인다
        self.assertEqual(self.profile.read_bytes(), before)
        self.assertEqual(self.kinds(), sorted(BASE))

    def test_unknown_name_is_rejected_and_conflict_too(self):
        self.init()
        before = self.profile.read_bytes()
        for args in (("--with", "nope"), ("--with", "reply-guard", "--without", "reply-guard")):
            code, output = self.call(init, "--yes", *args)
            self.assertEqual(code, 1, output)
            self.assertEqual(self.profile.read_bytes(), before)

    def test_file_extras_do_not_touch_hooks(self):
        self.init("--with", "agents,codex-rules")
        self.assertEqual(self.extras(), ["codex-rules", "agents"])
        self.assertEqual(self.kinds(), sorted(BASE))

    def test_project_rules_install_and_remove(self):
        self.init("--with", "project-rules")
        self.assertIn("project-rules", self.extras())
        self.assertEqual(self.kinds(), sorted([*BASE, ("SessionStart", None, "project_rules")]))
        hooks = json.loads(self.settings.read_text(encoding="utf-8"))["hooks"]
        (entry,) = hooks["SessionStart"]
        self.assertNotIn("matcher", entry)
        self.assertEqual(entry["hooks"][0]["timeout"], 10)

        self.init("--without", "project-rules")
        self.assertNotIn("project-rules", self.extras())
        self.assertEqual(self.kinds(), sorted(BASE))


class SkipTest(ExtrasHome):
    def test_user_hooks_with_same_job_are_skipped_with_warning(self):
        self.settings.write_bytes(USER_GUARD)
        output = self.init("--with", "reply-guard,compact-handoff")
        self.assertIn("reply-guard: 같은 기능의 사용자 훅이 있다 (Stop). 건너뛰었다", output)
        self.assertNotIn("compact-handoff: 같은", output)
        self.assertEqual(self.kinds(), sorted([*BASE, COMPACT]))
        self.assertIn(b"korean-reply-guard", self.settings.read_bytes())

        code, report = self.call(doctor_command)  # 정보 줄이고 문제가 아니다 (같은 판정 함수)
        self.assertNotIn("문제: 선택 훅", report)
        self.assertIn("reply-guard 건너뜀 (같은 기능의 사용자 훅이 있다 (Stop))", report)
        self.assertIn("compact-handoff 설치됨", report)

    def test_user_handoff_hook_skips_compact_handoff(self):
        self.settings.write_bytes(USER_HANDOFF)
        output = self.init("--with", "compact-handoff")
        self.assertIn("compact-handoff: 같은 기능의 사용자 훅이 있다 (SessionStart). 건너뛰었다", output)
        self.assertEqual(self.kinds(), sorted(BASE))
        self.assertIn(("claude", "SessionStart", "pwsh read-handoff-after-compact.ps1"), doctor.other_hooks())

    def test_language_other_than_ko_skips_reply_guard_only(self):
        self.init()
        data = json.loads(self.profile.read_text(encoding="utf-8"))
        data["language"] = "en"
        self.profile.write_text(json.dumps(data), encoding="utf-8")
        profile_repo.run_git("add", "-f", "--", "profile.json")
        profile_repo.run_git("commit", "-q", "-m", "en", "--", "profile.json")
        output = self.init("--with", "reply-guard,compact-handoff")
        self.assertIn("reply-guard: 언어 en은 지원하지 않는다. 건너뛰었다", output)
        self.assertEqual(self.kinds(), sorted([*BASE, COMPACT]))
        _, report = self.call(doctor_command)
        self.assertNotIn("문제: 선택 훅", report)
        self.assertNotIn("Issue: ", report)
        self.assertIn("reply-guard skipped (언어 en은 지원하지 않는다)", report)

    def test_unknown_name_in_profile_is_ignored_with_one_doctor_warning(self):
        self.init()
        data = json.loads(self.profile.read_text(encoding="utf-8"))
        data["extras"] = ["reply-guard", "from-a-newer-version"]
        self.profile.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(profile_repo.read_profile()["extras"], data["extras"])  # 읽기는 실패하지 않는다
        self.assertEqual(profile_repo.read_extras(), ["reply-guard"])
        problems, warnings = doctor.diagnose()
        self.assertEqual([p for p in problems if "extras" in p[0]], [])
        self.assertEqual([w for w in warnings if "모르는 이름" in w[0]], [warnings[0]])
        self.assertIn("from-a-newer-version", warnings[0][0])
        self.init()  # 다른 명령은 막히지 않고, 모르는 이름은 지워지지 않는다
        self.assertEqual(self.kinds(), sorted([*BASE, GUARD]))
        self.assertEqual(self.extras(), ["reply-guard", "from-a-newer-version"])


class DoctorTest(ExtrasHome):
    def test_missing_enabled_hook_is_a_problem_and_status_line(self):
        self.init("--with", "reply-guard")
        code, report = self.call(doctor_command)
        self.assertEqual(code, 0, report)
        self.assertIn("claude: 선택 훅 reply-guard 설치됨 · compact-handoff 꺼짐", report)
        # 엔트리를 사용자가 지웠다 → 켰는데 없음
        settings_edit.uninstall_hooks(self.settings)
        self.settings.write_bytes(settings_edit.plan_install(self.settings, "claude", [
            settings_edit.Row(event, adapters.hook_command("claude", kind)) for event, kind in adapters.HOOKS["claude"]
        ]))
        code, report = self.call(doctor_command)
        self.assertEqual(code, 1, report)
        self.assertIn("문제: 선택 훅 reply-guard이 없다", report)

    def test_unverified_extra_is_marked_in_doctor_line(self):  # reviewfix 3
        self.init("--with", "token-gate-claude")
        _, report = self.call(doctor_command)
        self.assertNotIn("token-gate-antigravity 꺼짐 (미검증)", report)  # 꺼짐에는 표시하지 않는다
        names = [n for n, _ in doctor.extra_states()]
        self.assertIn("token-gate-antigravity", names)
        with unittest.mock.patch.object(doctor, "extra_states", return_value=[("token-gate-antigravity", "설치됨")]):
            self.assertIn("token-gate-antigravity 설치됨 (미검증)", "\n".join(doctor.hook_status()))

    def test_installed_checks_kind_not_only_event(self):
        rows = [settings_edit.Row("Stop", adapters.hook_command("claude", "reply_guard"))]
        self.settings.write_bytes(settings_edit.plan_install(self.settings, "claude", rows))
        self.assertEqual(doctor._installed(self.settings, "claude"), "없음")
        rows = [settings_edit.Row(event, adapters.hook_command("claude", kind)) for event, kind in adapters.HOOKS["claude"]]
        self.settings.write_bytes(settings_edit.plan_install(self.settings, "claude", rows))
        self.assertEqual(doctor._installed(self.settings, "claude"), "설치됨")

    def test_session_start_is_not_listed_when_off(self):
        self.settings.write_bytes(USER_HANDOFF)
        self.init()
        self.assertEqual([h for h in doctor.other_hooks() if h[1] == "SessionStart"], [])

    def test_no_extras_means_no_extra_status_line(self):
        self.init()
        _, report = self.call(doctor_command)
        self.assertNotIn("선택 훅", report)


class AntigravityShapeTest(ExtrasHome):
    def test_init_upgrades_flat_pretooluse_to_nested(self):
        path = self.home / ".gemini/config/hooks.json"
        path.parent.mkdir(parents=True)
        self.init("--with", "token-gate-antigravity")
        data = json.loads(path.read_text(encoding="utf-8"))
        (nested,) = data["clew-hook"]["PreToolUse"]
        self.assertEqual(nested["matcher"], "run_command")
        self.assertNotIn("matcher", data["clew-hook"]["Stop"][0])

        data["clew-hook"]["PreToolUse"] = nested["hooks"]  # 예전 설치가 남긴 평면 모양
        path.write_text(json.dumps(data), encoding="utf-8")
        self.init()
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["clew-hook"]["PreToolUse"], [nested])

        self.init("--without", "token-gate-antigravity")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["clew-hook"].get("PreToolUse", []), [])


class UninstallPreviewTest(ExtrasHome):
    def test_preview_lists_optional_entries(self):
        self.init("--with", "reply-guard,compact-handoff")
        from unittest import mock

        with mock.patch("builtins.input", return_value="n"):
            _, output = self.call(uninstall)
        self.assertIn("(Stop 훅 reply_guard)", output)
        self.assertIn("(SessionStart 훅 compact_handoff)", output)


class HookProcessTest(ExtrasHome):
    """`clew-hook.py claude <kind>`를 하위 프로세스로 실행한다. cwd는 임시 폴더."""

    def setUp(self):
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.transcript = self.work / "t.jsonl"
        lines = [
            {"type": "user", "message": {"content": "해줘"}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": ENGLISH}]}},
        ]
        self.transcript.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")

    def set_profile(self, **values) -> None:
        self.profile.parent.mkdir(parents=True, exist_ok=True)
        self.profile.write_text(json.dumps({"language": "ko", "agents": ["claude"], **values}), encoding="utf-8")

    def run_hook(self, kind: str, stdin: bytes) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPT), "claude", kind],
            input=stdin, capture_output=True, cwd=self.work, env=os.environ.copy(), timeout=30,
        )

    def stop_payload(self, **extra) -> bytes:
        return json.dumps({"transcript_path": str(self.transcript), "cwd": str(self.work), **extra}).encode()

    def test_reply_guard_blocks_english_when_on(self):
        self.set_profile(extras=["reply-guard"])
        done = self.run_hook("reply_guard", self.stop_payload())
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertEqual(json.loads(done.stdout.decode("utf-8"))["decision"], "block")

    def test_reply_guard_silent_cases(self):
        cases = {
            "꺼짐": (dict(extras=[]), self.stop_payload()),
            "extras 키 없음": (dict(), self.stop_payload()),
            "다른 선택 기능만": (dict(extras=["compact-handoff"]), self.stop_payload()),
            "언어 en": (dict(extras=["reply-guard"], language="en"), self.stop_payload()),
            "stop_hook_active": (dict(extras=["reply-guard"]), self.stop_payload(stop_hook_active=True)),
            "깨진 stdin": (dict(extras=["reply-guard"]), b"{not json"),
            "빈 stdin": (dict(extras=["reply-guard"]), b""),
            "없는 기록": (dict(extras=["reply-guard"]), b'{"transcript_path": "D:\\\\none\\\\x.jsonl"}'),
        }
        for name, (profile, payload) in cases.items():
            with self.subTest(name):
                self.set_profile(**profile)
                done = self.run_hook("reply_guard", payload)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))

    def test_broken_profile_means_off(self):
        self.profile.parent.mkdir(parents=True)
        self.profile.write_bytes(b"{broken")
        for kind in ("reply_guard", "compact_handoff"):
            done = self.run_hook(kind, self.stop_payload())
            self.assertEqual((done.returncode, done.stdout), (0, b""))

    def test_compact_handoff_outputs_ascii_json_from_cwd(self):
        (self.work / "HANDOFF.md").write_text("다음 할 일: 시험\n", encoding="utf-8")
        self.set_profile(extras=["compact-handoff"])
        done = self.run_hook("compact_handoff", b"")  # payload에 cwd가 없으면 현재 폴더 = 임시 폴더
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.isascii())
        context = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("다음 할 일: 시험", context)

    def test_compact_handoff_silent_when_off_or_no_file(self):
        (self.work / "HANDOFF.md").write_text("x\n", encoding="utf-8")
        self.set_profile(extras=[])
        self.assertEqual(self.run_hook("compact_handoff", b"{}").stdout, b"")
        self.set_profile(extras=["compact-handoff"])
        (self.work / "HANDOFF.md").unlink()
        done = self.run_hook("compact_handoff", b"{}")
        self.assertEqual((done.returncode, done.stdout), (0, b""))

    def test_verify_gate_hook_runs_when_on_and_silent_when_off(self):
        subprocess.run(
            ["git", "-C", str(self.work), "init", "-q"],
            check=True, capture_output=True,
        )
        (self.work / "broken.py").write_text("def broken(:\n", encoding="utf-8")

        self.set_profile(extras=[])
        off = self.run_hook("verify_gate", self.stop_payload())
        self.assertEqual((off.returncode, off.stdout, off.stderr), (0, b"", b""))

        self.set_profile(extras=["verify-gate"])
        on = self.run_hook("verify_gate", self.stop_payload())
        self.assertEqual((on.returncode, on.stderr), (0, b""))
        result = json.loads(on.stdout.decode("utf-8"))
        self.assertEqual(result["decision"], "block")
        self.assertIn("broken.py", result["reason"])

    def test_project_rules_hook_runs_when_on_and_silent_when_off_or_empty(self):
        from clew.core import project_rules

        payload = json.dumps({"cwd": str(self.work)}).encode("utf-8")

        self.set_profile(extras=["project-rules"])
        empty = self.run_hook("project_rules", payload)
        self.assertEqual((empty.returncode, empty.stdout, empty.stderr), (0, b"", b""))

        project_rules.add_rule("style", "프로젝트 전용 규칙 본문이다.", self.work)

        self.set_profile(extras=[])
        off = self.run_hook("project_rules", payload)
        self.assertEqual((off.returncode, off.stdout, off.stderr), (0, b"", b""))

        self.set_profile(extras=["project-rules"])
        on = self.run_hook("project_rules", payload)
        self.assertEqual((on.returncode, on.stderr), (0, b""))
        self.assertTrue(on.stdout.isascii())
        specific = json.loads(on.stdout)["hookSpecificOutput"]
        self.assertEqual(specific["hookEventName"], "SessionStart")
        self.assertIn("프로젝트 전용 규칙 본문이다.", specific["additionalContext"])

    def test_extras_do_not_run_for_other_agents_or_unknown_kind(self):
        self.set_profile(extras=["reply-guard", "compact-handoff"])
        for agent, kind in (("codex", "reply_guard"), ("claude", "nope")):
            done = subprocess.run(
                [sys.executable, "-X", "utf8", str(SCRIPT), agent, kind],
                input=self.stop_payload(), capture_output=True, cwd=self.work, env=os.environ.copy(), timeout=30,
            )
            self.assertEqual((done.returncode, done.stdout), (0, b""))


class AdapterTableTest(unittest.TestCase):
    def test_turn_boundary_table_unchanged_and_extras_are_stop_or_session_start(self):
        self.assertEqual({e for rows in adapters.HOOKS.values() for e, _ in rows}, {"UserPromptSubmit", "Stop", "PreInvocation"})
        self.assertTrue({hook.event for hook in adapters.EXTRA_HOOKS.values()} <= {"Stop", "SessionStart", "PreToolUse", "UserPromptSubmit"})
        # 도구 호출마다 도는 PreToolUse는 토큰 관문만 쓴다 (2026-12-09). 다른 선택 훅이 쓰면 이 시험이 막는다.
        self.assertEqual({name for name, hook in adapters.EXTRA_HOOKS.items() if hook.event == "PreToolUse"},
                         {"token-gate-claude", "token-gate-codex", "token-gate-antigravity"})
        self.assertEqual({hook.agent for hook in adapters.EXTRA_HOOKS.values()}, {"claude", "codex", "antigravity"})
        self.assertTrue(set(adapters.EXTRA_HOOKS) <= set(adapters.EXTRA_NAMES))
        self.assertIn("verify-gate", adapters.EXTRA_NAMES)
        self.assertEqual(
            adapters.EXTRA_HOOKS["verify-gate"],
            adapters.ExtraHook("claude", "Stop", None, "verify_gate", 15, "clew-verify-gate"),
        )
        self.assertIn("project-rules", adapters.EXTRA_NAMES)
        self.assertEqual(
            adapters.EXTRA_HOOKS["project-rules"],
            adapters.ExtraHook("claude", "SessionStart", None, "project_rules", 10, "clew-project-rules"),
        )

    def test_hook_agent_table_matches_adapters(self):  # reviewfix 5: hook.main의 허용 표와 adapters 표가 어긋나면 실패
        from clew.core import hook

        pairs = {(h.kind, h.agent) for h in adapters.EXTRA_HOOKS.values()}
        self.assertEqual(pairs, {(kind, agent) for kind, agents in hook.EXTRA_AGENTS.items() for agent in agents})
        self.assertEqual(set(hook.EXTRA_AGENTS), set(hook.EXTRA_KINDS))

    def test_unverified_extra_and_cost_note_are_declared(self):  # reviewfix 3 · 6
        self.assertEqual(adapters.UNVERIFIED_EXTRAS, ("token-gate-antigravity",))
        self.assertTrue(set(adapters.UNVERIFIED_EXTRAS) <= set(adapters.EXTRA_HOOKS))
        self.assertIn("모든 셸 호출 직전에 훅 1회 실행", adapters.EXTRA_COST_NOTES["token-gate-claude"])

    def test_install_rows_follow_enabled_extras(self):
        rows = install._extra_rows("claude", ["compact-handoff", "agents"])
        self.assertEqual([(r.event, r.matcher, r.timeout) for r in rows], [("SessionStart", "compact", 15)])
        self.assertEqual(install._extra_rows("codex", ["reply-guard"]), [])


if __name__ == "__main__":
    unittest.main()
