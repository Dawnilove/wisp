"""훅 알림 시험 (M3 W-C). `turn_start`에서만 한 줄을 stdout에 쓴다. 임시 HOME에서만 돈다."""

import io
import json
import shutil
import socket
import subprocess
import sys
import unittest
from datetime import timedelta
from unittest import mock

from clew.core import adapters, hook, notice, paths, signal_store

from tests.test_hook import SCRIPT, ready, sample, stream
from tests.test_pending import NOW, QueueHome

TEXT_1 = "[clew] 규칙 제안 1건 대기. 확인: clew pending"
TEXT_2 = "[clew] 규칙 제안 2건 대기. 확인: clew pending"


class NoticeHookHome(QueueHome):
    INIT = False

    def run_main(self, argv, *, stdin=None, clock=lambda: 0.0, now=NOW) -> str:
        out = io.StringIO()
        hook.main(argv, stdin or stream(sample()), now, clock, out)
        return out.getvalue()

    def run_script(self, args, stdin=b"{}"):
        done = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPT), *args], input=stdin, capture_output=True, timeout=30
        )
        # Windows 텍스트 stdout은 \n을 \r\n으로 바꾼다. 줄 끝 모양은 시험 대상이 아니다.
        return subprocess.CompletedProcess(done.args, done.returncode, done.stdout.replace(b"\r\n", b"\n"), done.stderr)


class OutputConditionTest(NoticeHookHome):
    def setUp(self):
        super().setUp()
        ready()
        self.queue(now=NOW)

    def test_only_turn_start_prints(self):
        self.assertEqual(self.run_main(["claude", "turn_end"]), "")
        self.assertFalse(paths.notified_file("claude").exists())
        self.assertEqual(self.run_main(["claude", "turn_start"]), TEXT_1 + "\n")

    def test_agents_outside_notice_agents_print_nothing(self):
        for agent in ("codex", "antigravity"):
            with self.subTest(agent=agent):
                self.assertEqual(self.run_main([agent, "turn_start"]), "")
                self.assertFalse(paths.notified_file(agent).exists())

    def test_bad_argv_prints_nothing(self):
        for argv in ([], ["claude"], ["claude", "error"], ["nope", "turn_start"], ["claude", "turn_start", "x"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_main(argv), "")

    def test_second_call_is_silent_then_new_entry_prints_again(self):
        self.assertEqual(self.run_main(["claude", "turn_start"]), TEXT_1 + "\n")
        self.assertEqual(self.run_main(["claude", "turn_start"]), "")
        later = NOW + timedelta(hours=1)
        self.queue(now=later)
        self.assertEqual(self.run_main(["claude", "turn_start"], now=later), TEXT_2 + "\n")

    def test_broken_notified_prints_once(self):
        paths.notified_file("claude").parent.mkdir(parents=True, exist_ok=True)
        paths.notified_file("claude").write_bytes(b"{broken")
        self.assertEqual(self.run_main(["claude", "turn_start"]), TEXT_1 + "\n")
        self.assertEqual(self.run_main(["claude", "turn_start"]), "")

    def test_default_out_is_stdout(self):
        with mock.patch.object(sys, "stdout", io.StringIO()) as captured:
            hook.main(["claude", "turn_start"], stream(sample()), NOW)
        self.assertEqual(captured.getvalue(), TEXT_1 + "\n")

    def test_no_network(self):
        with mock.patch.object(socket, "socket", side_effect=AssertionError("네트워크 사용")):
            self.assertEqual(self.run_main(["claude", "turn_start"]), TEXT_1 + "\n")


class CollectionOffTest(NoticeHookHome):
    """결정 N1: 수집 멈춤 · 동의 없음에서도 알림은 나오고 신호는 늘지 않는다."""

    def test_notice_without_consent_or_pause(self):
        self.queue(now=NOW)
        for case, prepare in (("salt 없음", lambda: None), ("동의 없음", ready)):
            with self.subTest(case=case):
                paths.notified_file("claude").unlink(missing_ok=True)
                if case == "동의 없음":
                    from clew.core import state
                    state.set_consent("no")
                self.assertEqual(self.run_main(["claude", "turn_start"]), TEXT_1 + "\n")
                self.assertFalse(paths.signals_dir().exists())

    def test_notice_while_paused(self):
        from clew.core import state
        ready()
        state.set_pause(True)
        self.queue(now=NOW)
        self.assertEqual(self.run_main(["claude", "turn_start"]), TEXT_1 + "\n")
        self.assertFalse(paths.signals_dir().exists())


class TimeBudgetTest(NoticeHookHome):
    def setUp(self):
        super().setUp()
        self.queue(now=NOW)

    def clock_after_start(self, elapsed: float):
        """첫 호출(deadline 계산)은 0초, 이후 호출은 elapsed초를 돌려준다."""
        values = iter([0.0])
        return lambda: next(values, elapsed)

    def test_reserve_boundary(self):
        enough = hook.BUDGET - hook.NOTICE_RESERVE
        self.assertEqual(self.run_main(["claude", "turn_start"], clock=self.clock_after_start(enough - 0.001)), TEXT_1 + "\n")
        paths.notified_file("claude").unlink()
        self.assertEqual(self.run_main(["claude", "turn_start"], clock=self.clock_after_start(enough + 0.001)), "")
        self.assertFalse(paths.notified_file("claude").exists(), "건너뛰면 notified도 쓰지 않는다")


class FaultTest(NoticeHookHome):
    def test_signal_phase_error_still_notifies_then_raises(self):
        # 신호 단계 예외(깨진 stdin · 디스크 가득)와 무관하게 알림 단계가 돈다. 예외는 그 뒤에 그대로 올라간다.
        ready()
        self.queue(now=NOW)
        out = io.StringIO()
        with self.assertRaises(ValueError):
            hook.main(["claude", "turn_start"], io.BytesIO(b"{broken"), NOW, lambda: 0.0, out)
        self.assertEqual(out.getvalue(), TEXT_1 + "\n")

    def test_signal_append_oserror_still_notifies_then_raises(self):
        ready()
        self.queue(now=NOW)
        out = io.StringIO()
        with mock.patch.object(signal_store, "append", side_effect=OSError("디스크 가득")), self.assertRaises(OSError):
            hook.main(["claude", "turn_start"], stream(sample()), NOW, lambda: 0.0, out)
        self.assertEqual(out.getvalue(), TEXT_1 + "\n")

    def test_notice_phase_error_propagates_with_no_output(self):
        self.queue(now=NOW)
        out = io.StringIO()
        with mock.patch.object(notice, "notice_line", side_effect=OSError("잠김")), self.assertRaises(OSError):
            hook.main(["claude", "turn_start"], stream(sample()), NOW, lambda: 0.0, out)
        self.assertEqual(out.getvalue(), "")

    def test_hook_does_not_touch_pending_or_state(self):
        ready()
        self.queue(now=NOW)
        def snapshot():
            return {p: p.read_bytes() for p in paths.pending_dir().iterdir()} | {paths.state_file(): paths.state_file().read_bytes()}

        before = snapshot()
        self.run_main(["claude", "turn_start"])
        self.assertEqual(snapshot(), before)  # 파일 추가 · 변경 · 삭제가 모두 없다 (notified는 pending 밖)


class ScriptOutputTest(NoticeHookHome):
    """`clew-hook.py`는 os._exit(0)로 끝난다. flush가 없으면 줄이 사라진다."""

    def test_line_arrives_on_stdout_as_utf8(self):
        # 수집을 켜지 않는다: 신호 단계가 느린 디스크에서 100ms를 넘으면 알림을 건너뛰므로 시간에 흔들린다.
        self.queue()  # 하위 프로세스는 실제 시각을 쓴다
        done = self.run_script(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, (TEXT_1 + "\n").encode("utf-8"), b""))
        again = self.run_script(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        self.assertEqual((again.returncode, again.stdout), (0, b""), "빈도 제한")

    def test_pending_empty_prints_nothing(self):
        ready()
        done = self.run_script(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))

    def test_collection_off_still_notifies(self):
        self.queue()
        done = self.run_script(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        self.assertEqual((done.returncode, done.stdout), (0, (TEXT_1 + "\n").encode("utf-8")))
        self.assertFalse(paths.signals_dir().exists())

    def test_bad_stdin_exits_zero_and_still_notifies(self):
        # 신호 단계가 실패해도 알림은 나가고 종료 코드는 0이다 (clew-hook.py가 예외를 잡는다).
        ready()
        self.queue()
        for stdin in (b"", b"{broken", b"\xff\xfe\x00"):
            with self.subTest(stdin=stdin):
                paths.notified_file("claude").unlink(missing_ok=True)
                done = self.run_script(["claude", "turn_start"], stdin)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, (TEXT_1 + "\n").encode("utf-8"), b""))

    @unittest.skipUnless(shutil.which("powershell"), "PowerShell이 없다")
    def test_no_resident_process_after_exit(self):
        ready()
        self.queue()
        self.run_script(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        command = (
            "@(Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^pythonw?\\.exe$|^py\\.exe$' "
            "-and $_.CommandLine -like '*clew-hook.py*claude turn_start*' -and $_.ProcessId -ne $PID }).Count"
        )
        done = subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, timeout=60)
        self.assertEqual(done.stdout.decode("utf-8", "replace").strip(), "0")


class InstallShapeTest(unittest.TestCase):
    def test_every_hook_entry_uses_clew_hook_script_and_no_notice_entry(self):
        """⑦ 훅 프로세스 1개: 설치가 쓰는 표(HOOKS)와 command 문자열에 notice용 별도 엔트리가 없다."""
        for agent, entries in adapters.HOOKS.items():
            for _event, kind in entries:
                with self.subTest(agent=agent, kind=kind):
                    self.assertNotIn("notice", kind)
                    self.assertIn("clew-hook.py", adapters.hook_command(agent, kind))


if __name__ == "__main__":
    unittest.main()
