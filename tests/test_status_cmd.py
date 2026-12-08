"""M3 W-B: `wisp status` · doctor 알림 줄 · sync 폴백 1줄. 임시 HOME만 쓴다."""

import ast
import io
import socket
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from tests.test_pending import QueueHome
from tests.test_signal import record
from wisp.__main__ import COMMANDS
from wisp.commands import doctor as doctor_command, pending as pending_command, status as status_command, sync
from wisp.core import doctor, notice, signal_store, state
from wisp.core.paths import AGENTS, NOTICE_AGENTS

NOW = datetime.now(timezone.utc)
FALLBACK = "대기 제안 2건. 확인: wisp pending"
ROOT = Path(__file__).resolve().parents[1]
NETWORK = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "asyncio", "xmlrpc", "requests"}


class Case(QueueHome):
    def run_command(self, command, *argv) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = command.run(list(argv))
        return code, out.getvalue(), err.getvalue()

    def two(self):
        self.queue()
        self.queue()


class StatusCommandTest(Case):
    INIT = False

    def test_one_line_exit_zero_without_profile(self):
        state.set_consent("yes")
        code, out, err = self.run_command(status_command)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "wisp: 제안 0건 · 승인 규칙 0개 · 마지막 신호 없음\n")

    def test_registered(self):
        self.assertEqual(COMMANDS[-1], "status")

    def test_unknown_argument_exits_two(self):
        with self.assertRaises(SystemExit) as raised, redirect_stderr(io.StringIO()):
            status_command.run(["--x"])
        self.assertEqual(raised.exception.code, 2)

    def test_failure_goes_to_stderr_with_code_one(self):
        for error in (OSError("잠김"), ValueError("깨짐"), RecursionError("깊다")):
            with self.subTest(error=type(error).__name__):
                with mock.patch.object(status_command.status, "status_line", side_effect=error):
                    code, out, err = self.run_command(status_command)
                self.assertEqual((code, out), (1, ""))
                self.assertTrue(err.startswith("status 실패: "))
                self.assertNotIn("Traceback", err)

    def test_no_network(self):
        self.two()
        with mock.patch.object(socket, "socket", side_effect=AssertionError("네트워크 호출")):
            self.assertEqual(self.run_command(status_command)[0], 0)
            self.run_command(sync, "--yes")  # profile이 없어 1이어도 폴백 줄 계산이 네트워크를 쓰지 않는지만 본다
            self.assertEqual(len(doctor.notice_lines()), len(AGENTS) + 1)

    def test_status_source_imports_no_network_module(self):
        for name in ("wisp/commands/status.py", "wisp/core/status.py"):
            tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
            names = {
                alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names
            } | {node.module.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
            self.assertEqual(names & NETWORK, set(), name)


class NoticeLinesTest(Case):
    def lines(self) -> dict:
        found = doctor.notice_lines()
        return {line.split(":")[0]: line for line in found}

    def test_hook_states(self):
        state.set_consent("yes")
        got = self.lines()
        self.assertEqual(got["claude"], "claude: 알림 훅 알림 · 훅 미발동")
        self.assertEqual(got["codex"], "codex: 알림 폴백 · 훅 미검증")
        self.assertEqual(got["antigravity"], "antigravity: 알림 폴백 · 훅 미발동")
        signal_store.append("claude", [record(NOW)])
        self.assertEqual(self.lines()["claude"], "claude: 알림 훅 알림 · 훅 발동")
        state.set_pause(True)
        self.assertEqual(self.lines()["antigravity"], "antigravity: 알림 폴백 · 훅 알 수 없음 (수집 꺼짐)")

    def test_notice_agents_label_follows_table(self):
        with mock.patch.object(doctor, "NOTICE_AGENTS", ("claude", "antigravity")):
            self.assertIn("알림 훅 알림", self.lines()["antigravity"])
        self.assertEqual(NOTICE_AGENTS, ("claude",))

    def test_last_line_counts_pending_even_zero(self):
        self.assertEqual(doctor.notice_lines()[-1], "대기 제안 0건")
        self.two()
        self.assertEqual(doctor.notice_lines()[-1], "대기 제안 2건")

    def test_one_agent_failure_keeps_other_lines(self):
        real = signal_store.span

        def span(agent):
            if agent == "claude":
                raise OSError("잠김")
            return real(agent)

        with mock.patch.object(signal_store, "span", span):
            lines = doctor.notice_lines()
        self.assertEqual(lines[0], "claude: 훅 상태를 읽지 못했다: 잠김")
        self.assertEqual(lines[1], "codex: 알림 폴백 · 훅 미검증")
        self.assertEqual(len(lines), len(AGENTS) + 1)

    def test_count_failure_replaces_last_line(self):
        with mock.patch.object(notice, "active_count", side_effect=OSError("깨짐")):
            lines = doctor.notice_lines()
        self.assertEqual(lines[-1], "대기 제안: 확인하지 못했다: 깨짐")

    def test_writes_nothing(self):
        self.two()
        before = sorted(p for p in self.home.rglob("*") if p.is_file() and ".git" not in p.parts)
        doctor.notice_lines()
        after = sorted(p for p in self.home.rglob("*") if p.is_file() and ".git" not in p.parts)
        self.assertEqual(before, after)

    def test_doctor_prints_lines_before_other_hooks_and_keeps_exit_code(self):
        code, out, _ = self.run_command(doctor_command)
        lines = out.splitlines()
        self.assertIn("codex: 알림 폴백 · 훅 미검증", lines)
        self.assertEqual(lines[lines.index("대기 제안 0건") - 3 :][:1], [f"claude: 알림 훅 알림 · 훅 알 수 없음 (수집 꺼짐)"])
        self.assertEqual(code, 0 if "문제 없음" in lines else 1)


class FallbackLineTest(Case):
    def test_last_line_is_pending_count_in_four_commands(self):
        self.two()
        pending_out = self.run_command(pending_command)[1].splitlines()[-1]
        status_out = self.run_command(status_command)[1].splitlines()[-1]
        sync_out = self.run_command(sync, "--yes")[1].splitlines()[-1]
        doctor_out = [l for l in self.run_command(doctor_command)[1].splitlines() if l.startswith("대기 제안")]
        self.assertEqual(pending_out, "대기 2건")
        self.assertIn("제안 2건", status_out)
        self.assertEqual(sync_out, FALLBACK)
        self.assertEqual(doctor_out, ["대기 제안 2건"])

    def test_sync_prints_no_line_when_zero(self):
        out = self.run_command(sync, "--yes")[1]
        self.assertNotIn("대기 제안", out)

    def test_sync_fallback_oserror_is_swallowed_and_code_kept(self):
        self.two()
        with mock.patch.object(sync.notice, "fallback_line", side_effect=OSError("x")):
            code, out, _ = self.run_command(sync, "--yes")
        self.assertEqual(code, 0)
        self.assertNotIn("대기 제안", out)

    def test_sync_failure_still_gets_fallback_line_with_same_code(self):
        self.two()
        with mock.patch.object(sync, "plan", side_effect=OSError("깨짐")):
            code, out, err = self.run_command(sync, "--yes")
        self.assertEqual(code, 1)
        self.assertIn("sync 실패", err)
        self.assertEqual(out.splitlines()[-1], FALLBACK)


if __name__ == "__main__":
    unittest.main()
