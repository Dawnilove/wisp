"""M4-b: state · privacy · wipe · show · status_line · report. 임시 HOME · LOCALAPPDATA만 쓴다.

다른 워커의 함수(notice · stats · cost · lifecycle)는 가짜로 바꾼다.
"""

import importlib.util
import io
import json
import os
import subprocess
import sys
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import clew.core
from tests.test_install import TempHome
from tests.test_signal import NOW, TempEnv, record

# 다른 워커의 모듈(cost · lifecycle)이 아직 없으면 import하는 동안만 빈 가짜를 끼운다.
_STUBS = {
    name: types.SimpleNamespace(**{function: None})
    for name, function in (("cost", "turn_costs"), ("lifecycle", "use_summary"))
    if importlib.util.find_spec(f"clew.core.{name}") is None
}
with mock.patch.dict(sys.modules, {f"clew.core.{name}": stub for name, stub in _STUBS.items()}):
    for _name, _stub in _STUBS.items():
        setattr(clew.core, _name, _stub)
    from clew.commands import init, privacy as privacy_command, report
    from clew.core import (
        approval, cost, datastore, lifecycle, notice, paths, pending, privacy, profile_repo,
        signal_store, state, stats, status,
    )
    for _name in _STUBS:
        delattr(clew.core, _name)

ID1 = "20261204T010000Z-aaaaaa"
RULE_BODY = "SECRETRULEBODY"
STAMP = "2026-12-04T12:00:00Z"
# (동의, 멈춤, `꺼짐` 이유. 켜짐이면 None)
COLLECTION = (
    ("yes", False, None),
    (None, False, "동의 미기록"),
    ("no", False, "동의 아니오"),
    ("yes", True, "멈춤"),
    (None, True, "동의 미기록 · 멈춤"),
    ("no", True, "동의 아니오 · 멈춤"),
)


def put_collection(consent: str | None, pause: bool) -> None:
    paths.state_file().unlink(missing_ok=True)
    if consent:
        state.set_consent(consent, NOW)
    state.set_pause(pause)


def counts(approve=0, reject=0, edit=0) -> dict:
    return {"approve": approve, "reject": reject, "edit": edit}


def fake_stdin(tty: bool):
    return mock.patch.object(sys, "stdin", mock.Mock(isatty=mock.Mock(return_value=tty)))


class Case(TempEnv):
    def setUp(self):
        super().setUp()
        self.fake(notice, "active_count", 2)
        self.fake(stats, "read", [("2026-W49", counts(1, 2, 3))])
        self.fake(lifecycle, "use_summary", (4, 5))

    def fake(self, module, name, value):
        patch = mock.patch.object(module, name, return_value=value)
        self.addCleanup(patch.stop)
        return patch.start()

    def call(self, command, *argv, answer=None, tty=True):
        out = io.StringIO()
        asked = {"side_effect": answer} if isinstance(answer, type) else {"return_value": answer}
        with redirect_stdout(out), redirect_stderr(out), mock.patch("builtins.input", **asked), fake_stdin(tty):
            code = command.run(list(argv))
        return code, out.getvalue()

    def put(self, path, data: bytes = b"{}"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def commit_rule(self, rule_id=ID1):
        profile_repo.init_profile(["claude"])
        self.put(paths.profile_dir() / "rules" / f"{rule_id}.md", f"agents: all\n\n{RULE_BODY}\n".encode())
        profile_repo.run_git("add", "--", "rules")
        profile_repo.run_git("commit", "-q", "-m", "test rule")

    def queue(self, rule_id=ID1, op="append", text="x", **extra):
        data = {"v": 1, "id": rule_id, "kind": op,
                "payload": {"target": f"rules/{rule_id}.md", "op": op, "text": text}, **extra}
        return self.put(paths.pending_dir() / f"{rule_id}.json", json.dumps(data).encode())


class StateTest(Case):
    def stored(self) -> dict:
        return json.loads(paths.state_file().read_text(encoding="utf-8"))

    def test_defaults_without_file(self):
        self.assertEqual((state.read_pause(), state.collecting(), state.read_consent()), (False, False, None))
        self.assertFalse(paths.state_file().exists())

    def test_collection_table(self):
        for consent, pause, reason in COLLECTION:
            with self.subTest(consent=consent, pause=pause):
                put_collection(consent, pause)
                text = f"꺼짐 ({reason})" if reason else "켜짐"
                word = {"yes": f"예 ({STAMP})", "no": f"아니오 ({STAMP})", None: "미기록"}[consent]
                self.assertEqual((state.collecting(), status.collection_text()), (reason is None, text))
                self.assertEqual(datastore.show(NOW)[0], f"수집: {text} · 동의: {word} · salt: 없음")
                suffix = f" · 수집 {text}" if reason else ""
                self.assertEqual(
                    status.status_line(NOW), f"clew: 제안 2건 · 승인 규칙 0개 · 마지막 신호 없음{suffix}"
                )
        self.put(paths.state_file(), b"{broken")
        self.assertEqual((state.collecting(), status.collection_text()), (False, "꺼짐 (동의 미기록 · 멈춤)"))

    def test_writes_keep_other_keys(self):
        self.put(paths.state_file(), b'{"other": 1}')
        state.ensure_salt()
        state.set_consent("yes", NOW)
        state.set_pause(True)
        salt = self.stored()["salt"]
        state.new_salt()
        data = self.stored()
        self.assertNotEqual(data["salt"], salt)
        self.assertEqual((data["other"], data["pause"]), (1, True))
        self.assertEqual(state.read_consent(), {"value": "yes", "at": STAMP})
        state.set_pause(False)
        self.assertTrue(state.collecting())

    def test_broken_file_means_paused_and_writes_start_paused(self):
        writes = (state.ensure_salt, state.new_salt, lambda: state.set_consent("no", NOW))
        for broken in (b"{broken", b"[1]", b"\xff\xfe", b"[" * 100_000):
            for write in writes:
                with self.subTest(broken=broken[:8]):
                    self.put(paths.state_file(), broken)
                    self.assertTrue(state.read_pause())
                    self.assertIsNone(state.read_salt())
                    write()
                    self.assertIs(self.stored()["pause"], True)

    def test_bad_consent(self):
        with self.assertRaises(ValueError):
            state.set_consent("maybe")
        for consent in (None, "yes", {"value": "maybe", "at": STAMP}, {"value": "yes", "at": "raw text"}):
            self.put(paths.state_file(), json.dumps({"consent": consent}).encode())
            self.assertIsNone(state.read_consent())


class CommandTest(Case):
    def test_pause_resume(self):
        self.assertEqual(
            self.call(privacy_command, "pause"), (0, "수집 멈춤. 다시 켜기: clew privacy resume\n")
        )
        self.assertTrue(state.read_pause())
        # 동의 미기록이면 멈춤을 풀어도 켜짐이 아니다.
        self.assertEqual(self.call(privacy_command, "resume"), (0, "수집: 꺼짐 (동의 미기록)\n"))
        self.assertFalse(state.read_pause())

    def test_consent(self):
        for argv, answer, tty, value, word in (
            ([], "y", True, "yes", "예"), (["--no"], None, False, "no", "아니오"),
            ([], "y", True, "yes", "예"), ([], "", True, "no", "아니오"),
        ):
            code, output = self.call(privacy_command, "consent", *argv, answer=answer, tty=tty)
            self.assertEqual(code, 0, output)
            self.assertIn("60일", output)
            self.assertIn("동의가 예일 때만 수집한다. 동의해도 멈춤이면 수집하지 않는다 (clew privacy resume).", output)
            self.assertIn(f"동의: {word} (", output)
            self.assertIn("수집: 켜짐\n" if value == "yes" else "수집: 꺼짐 (동의 아니오)\n", output)
            self.assertEqual(state.read_consent()["value"], value)
            self.assertEqual(state.collecting(), value == "yes")

    def test_consent_while_paused_says_still_off(self):
        state.set_pause(True)
        _, output = self.call(privacy_command, "consent", answer="y")
        self.assertIn("수집: 꺼짐 (멈춤)\n", output)

    def test_consent_yes_flag_is_gone(self):
        with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()):
            privacy_command.run(["consent", "--yes"])
        self.assertEqual((caught.exception.code, state.read_consent()), (2, None))

    def test_consent_yes_needs_a_terminal(self):
        code, output = self.call(privacy_command, "consent", answer="y", tty=False)
        self.assertEqual((code, state.read_consent()), (1, None), output)
        self.assertIn("PowerShell · cmd", output)
        self.assertIn("취소했다. 바꾼 것이 없다.", output)

    def test_consent_eof_keeps_the_record(self):
        # Windows의 `NUL`은 isatty가 참이라 EOF 처리가 막아야 한다.
        for before in (None, "yes"):
            for tty in (True, False):
                with self.subTest(before=before, tty=tty):
                    paths.state_file().unlink(missing_ok=True)
                    if before:
                        state.set_consent(before, NOW)
                    code, output = self.call(privacy_command, "consent", answer=EOFError, tty=tty)
                    self.assertEqual(code, 1, output)
                    self.assertIn("취소했다. 바꾼 것이 없다.", output)
                    self.assertEqual((state.read_consent() or {}).get("value"), before)

    def test_consent_over_broken_state_stays_paused(self):
        self.put(paths.state_file(), b"{broken")
        code, output = self.call(privacy_command, "consent", answer="y")
        self.assertEqual(code, 0, output)
        self.assertIn("수집: 꺼짐 (멈춤)\n", output)
        self.assertTrue(state.read_pause())

    def test_write_failure_is_1(self):
        paths.local_dir().parent.mkdir(parents=True)
        paths.local_dir().write_bytes(b"")  # 폴더 자리에 파일
        for argv in (["pause"], ["resume"], ["consent", "--no"]):
            code, output = self.call(privacy_command, *argv)
            self.assertEqual(code, 1, output)

    def test_resume_with_consent_is_on(self):
        state.set_consent("yes")
        state.set_pause(True)
        self.assertEqual(self.call(privacy_command, "resume"), (0, "수집: 켜짐\n"))

    def test_init_preview_skips_consent(self):
        # 동의 안내는 설치 뒤 동의 질문이 한다 (겹치지 않게).
        out = io.StringIO()
        with redirect_stdout(out):
            init._print_preview([], [])
        self.assertNotIn("clew privacy consent", out.getvalue())


class InitConsentTest(TempHome):
    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()

    def run_init(self, *argv, answers=(), tty=True):
        with mock.patch("builtins.input", side_effect=list(answers)) as asked, fake_stdin(tty):
            code, output = self.call(init, *argv)
        self.assertEqual(code, 0, output)
        return output, asked.call_count

    def test_yes_flag_is_not_consent(self):
        output, asked = self.run_init("--yes")
        self.assertEqual((asked, state.read_consent()), (0, None))
        self.assertEqual(output.count("수집은 꺼져 있다. 켜기: clew privacy consent"), 1)

    def test_answer_is_recorded_once(self):
        for answer, value in (("y", "yes"), ("", "no")):
            with self.subTest(answer=answer):
                paths.state_file().unlink(missing_ok=True)
                output, asked = self.run_init(answers=["y", answer])
                self.assertEqual((asked, state.read_consent()["value"]), (2, value))
                self.assertIn("60일", output)
                self.assertIn("수집: ", output)
        # 기록이 있으면 설치 승인만 묻는다.
        output, asked = self.run_init(answers=["y"])
        self.assertEqual((asked, state.read_consent()["value"]), (1, "no"))
        output, _ = self.run_init("--yes")
        self.assertNotIn("수집은 꺼져 있다", output)

    def test_eof_records_nothing(self):
        output, asked = self.run_init(answers=["y", EOFError()])
        self.assertEqual((asked, state.read_consent()), (2, None))
        self.assertEqual(output.count("수집은 꺼져 있다. 켜기: clew privacy consent"), 1)

    def test_yes_without_a_terminal_records_nothing(self):
        output, asked = self.run_init(answers=["y", "y"], tty=False)
        self.assertEqual((asked, state.read_consent()), (1, None), "동의 질문은 isatty를 먼저 봐서 input()을 부르지 않는다")
        self.assertIn("PowerShell · cmd", output)
        self.assertEqual(output.count("수집은 꺼져 있다. 켜기: clew privacy consent"), 1)

    def test_write_failure_keeps_install_success(self):
        with mock.patch.object(state, "set_consent", side_effect=PermissionError("잠김")):
            output, _ = self.run_init(answers=["y", "y"])
        self.assertIn("동의를 기록하지 못했다: 잠김", output)


class WipeTest(Case):
    def fill(self) -> list:
        local, queue = paths.local_dir(), paths.pending_dir()
        return [self.put(path) for path in (
            paths.signal_file("claude"), paths.signals_dir() / "signals.codex.jsonl.7.tmp",
            queue / f"{ID1}.json", queue / f"{ID1}.json.7.tmp", paths.inbox_dir() / "a.json",
            *(paths.notified_file(agent) for agent in paths.AGENTS),
            paths.stats_file(), paths.rule_use_file(),
            # F5 5: 쓰다 남은 임시 파일도 지운다
            local / f"{paths.stats_file().name}.7.tmp", local / f"{paths.rule_use_file().name}.7.tmp",
        )] + [local / "state.json", queue]

    def snapshot(self, root):
        return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

    def test_wipe_clears_five_places_only(self):
        self.commit_rule()
        state.ensure_salt()
        state.set_consent("yes", NOW)
        state.set_pause(True)
        *targets, state_path, _ = self.fill()
        keep = self.put(paths.runtime_file())
        profile, salt = self.snapshot(paths.profile_dir()), state.read_salt()
        code, output = self.call(privacy_command, "wipe", "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual([path for path in targets if path.exists()], [])
        for line in ("지움: 신호 2개", "지움: 대기 제안 3개", "지움: 알림 시각 3개", "지움: 주간 카운터 2개",
                     "지움: 규칙 사용 기록 2개", "salt: 새 값으로 바꿨다", "남김: profile/ · consent · pause"):
            self.assertIn(line, output)
        self.assertTrue(keep.exists())
        self.assertEqual(self.snapshot(paths.profile_dir()), profile)
        self.assertNotEqual(state.read_salt(), salt)
        self.assertEqual((state.read_consent()["value"], state.read_pause()), ("yes", True))

    def test_cancel_changes_nothing(self):
        state.ensure_salt()
        self.fill()
        before = self.snapshot(self.tmp)
        code, output = self.call(privacy_command, "wipe", answer="n")
        self.assertEqual(code, 1, output)
        self.assertIn("신호: 2개", output)
        self.assertEqual(self.snapshot(self.tmp), before)

    @unittest.skipUnless(os.name == "nt", "정션은 Windows 전용")
    def test_junction_folder_is_refused(self):
        outside = self.tmp / "outside"
        victim = self.put(outside / "signals.claude.jsonl")
        paths.local_dir().mkdir(parents=True)
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(paths.signals_dir()), str(outside)],
            check=True, capture_output=True,
        )
        self.addCleanup(os.rmdir, paths.signals_dir())
        stats_path = self.put(paths.stats_file())
        code, output = self.call(privacy_command, "wipe", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("링크 · 정션", output)
        self.assertTrue(victim.exists())
        self.assertFalse(stats_path.exists())  # 나머지는 계속 지운다

    def test_one_failure_does_not_stop_the_rest(self):
        first, second = self.put(paths.stats_file()), self.put(paths.rule_use_file())
        real = type(first).unlink

        def unlink(path, *args, **kwargs):
            if path == first:
                raise PermissionError("잠김")
            real(path, *args, **kwargs)

        with mock.patch.object(type(first), "unlink", unlink):
            removed, errors = datastore.wipe()
        self.assertEqual(len(errors), 1)
        self.assertFalse(second.exists())
        self.assertEqual(dict(removed)["주간 카운터"], 0)


class ShowTest(Case):
    def test_lines_and_no_secrets(self):
        self.commit_rule()
        state.ensure_salt()
        state.set_consent("yes", NOW)
        signal_store.append("claude", [record(NOW), record(NOW.replace(hour=13))])
        self.queue(snoozed_until="2026-12-09T00:00:00Z", summary="SECRETSUMMARY", text="SECRETTEXT")
        self.put(paths.notified_file("claude"), json.dumps({"v": 1, "last": STAMP}).encode())
        self.put(paths.notified_file("codex"), json.dumps({"v": 1, "last": "SECRETLAST"}).encode())
        lines = datastore.show(NOW)
        self.assertEqual(lines[:-1], [
            f"수집: 켜짐 · 동의: 예 ({STAMP}) · salt: 있음",
            "신호 claude: 2줄 (2026-12-04T12:00:00Z ~ 2026-12-04T13:00:00Z)",
            "신호 codex: 없음",
            "신호 antigravity: 없음",
            "대기 제안: 2건 (미룬 건 1)",
            f"알림 시각 claude: {STAMP}",
            "알림 시각 codex: 없음",
            "알림 시각 antigravity: 없음",
            "주간 카운터 2026-W49: 승인 1 · 거절 2 · 수정 3",
            "규칙 사용 기록: 규칙 4개 · /evolve 5일",
            "승인 규칙: 1개 (wipe가 지우지 않는다)",
        ])
        self.assertEqual(lines[-1], f"저장 위치: {paths.local_dir()} · {paths.pending_dir()}")
        blob = "\n".join(lines)
        for secret in (state.read_salt(), RULE_BODY, "SECRET", "ab12cd34"):
            self.assertNotIn(secret, blob)
        # 마지막 줄은 위치를 알려 주는 줄이라 경로가 있다.
        self.assertEqual(privacy.find("\n".join(lines[:-1])), [])

    def test_empty_machine(self):
        code, output = self.call(privacy_command, "show")
        self.assertEqual(code, 0, output)
        self.assertIn("수집: 꺼짐 (동의 미기록) · 동의: 미기록 · salt: 없음", output)
        self.assertIn("승인 규칙: 0개", output)
        self.assertFalse(paths.local_dir().exists())

    def test_unreadable_counter_is_one_line(self):
        self.fake(stats, "read", None).side_effect = PermissionError("잠김")
        self.assertIn("주간 카운터: 읽지 못했다", datastore.show(NOW))


class StatusTest(Case):
    def test_format_and_pause_suffix(self):
        state.set_consent("yes", NOW)
        self.assertEqual(status.status_line(NOW), "clew: 제안 2건 · 승인 규칙 0개 · 마지막 신호 없음")
        self.commit_rule()
        signal_store.append("claude", [record(NOW)])
        signal_store.append("codex", [record(NOW.replace(hour=11))])
        state.set_pause(True)
        self.assertEqual(
            status.status_line(NOW), f"clew: 제안 2건 · 승인 규칙 1개 · 마지막 신호 {STAMP} · 수집 꺼짐 (멈춤)"
        )

    def test_git_error_is_question_mark(self):
        paths.profile_dir().mkdir(parents=True)
        self.assertIn("승인 규칙 ?개", status.status_line(NOW))


class ReportTest(Case):
    def setUp(self):
        super().setUp()
        self.read = self.fake(stats, "read", [("2026-W49", counts(approve=1, reject=2, edit=1))])
        self.costs = self.fake(cost, "turn_costs", [{"region_tokens": 100}, {"region_tokens": 20}])
        self.line = "clew 주간 보고 2026-W49: 교정 3건 (거절 2 · 수정 1) · 승인 1건"

    def test_current_week_with_tokens(self):
        self.assertEqual(self.call(report), (0, f"{self.line} · 매 턴 고정 약 120토큰\n"))
        self.read.assert_called_with(1)

    def test_weeks_adds_lines_without_tokens(self):
        self.read.return_value = self.read.return_value + [("2026-W48", counts())]
        code, output = self.call(report, "--weeks", "2")
        self.read.assert_called_with(2)
        self.assertEqual(output.splitlines()[1], "clew 주간 보고 2026-W48: 교정 0건 (거절 0 · 수정 0) · 승인 0건")

    def test_token_part_is_dropped_on_failure(self):
        for error in (FileNotFoundError(), ValueError(), profile_repo.GitError()):
            self.costs.side_effect = error
            self.assertEqual(self.call(report), (0, self.line + "\n"))

    def test_read_failure_warns_and_counts_zero(self):
        # `stats.json` 읽기 실패는 경고 1줄이고 종료 코드를 바꾸지 않는다.
        self.read.side_effect = PermissionError("잠김")
        code, output = self.call(report)
        self.assertEqual(code, 0, output)
        self.assertIn("경고: 주간 카운터를 읽지 못했다: 잠김", output)
        self.assertIn("교정 0건 (거절 0 · 수정 0) · 승인 0건", output)

    def test_weeks_range(self):
        for value in ("0", "13", "x"):
            with self.assertRaises(SystemExit) as caught, redirect_stderr(io.StringIO()):
                report.run(["--weeks", value])
            self.assertEqual(caught.exception.code, 2)


class ApprovalExtraTest(Case):
    def test_direction_control_characters_are_refused(self):
        profile_repo.init_profile(["claude"])
        for code in (0x202A, 0x202E, 0x2066, 0x2069):
            with self.subTest(code=hex(code)):
                self.queue(text=f"a{chr(code)}b")
                with self.assertRaisesRegex(approval.ApprovalError, "방향 제어 문자"):
                    approval.approve(ID1)
                self.assertTrue((paths.pending_dir() / f"{ID1}.json").exists())

    def test_remove_checks_head_not_worktree(self):
        profile_repo.init_profile(["claude"])
        loose = self.put(paths.profile_dir() / "rules" / f"{ID1}.md", b"agents: all\n\nx\n")
        self.queue(op="remove")
        with self.assertRaisesRegex(approval.ApprovalError, "remove 대상이 없다"):
            approval.approve(ID1)
        self.assertTrue(loose.exists())

    def test_remove_works_when_worktree_file_is_gone(self):
        self.commit_rule()
        (paths.profile_dir() / "rules" / f"{ID1}.md").unlink()
        self.queue(op="remove")
        approval.approve(ID1)
        self.assertEqual(profile_repo.run_git("ls-tree", "--name-only", "HEAD", "--", "rules/"), "")
        self.assertEqual(pending.count_queue(), 0)


class PauseKeepsNoticeTest(TempEnv):  # 가짜 없이 실제 notice를 쓴다
    def test_notice_line_is_unchanged_by_pause(self):
        paths.pending_dir().mkdir(parents=True)
        entry = {"v": 1, "id": ID1, "created": STAMP}
        (paths.pending_dir() / f"{ID1}.json").write_text(json.dumps(entry), encoding="utf-8")
        before = notice.notice_line("claude", NOW)
        self.assertIsNotNone(before)
        state.set_pause(True)
        paths.notified_file("claude").unlink()  # 빈도 제한이 둘째 호출을 막으므로 같은 조건으로 되돌린다
        self.assertEqual(notice.notice_line("claude", NOW), before)


if __name__ == "__main__":
    unittest.main()
