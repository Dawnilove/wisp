"""창 승인: 확인 창 함수를 가짜로 바꿔 명령별 동작을 본다. 진짜 창은 띄우지 않는다."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.home import isolate_home
from tests import test_pending
from clew import __main__ as cli
from clew.commands import confirm_window
from clew.commands.init import ask_consent, confirm_human
from clew.core import approval, pending, state
from clew.core.paths import pending_dir

WINDOW = "clew.commands.init.ask_in_window"
NO_TERMINAL = mock.Mock(isatty=mock.Mock(return_value=False))
TERMINAL = mock.Mock(isatty=mock.Mock(return_value=True))
REFUSAL = "대화형 터미널이 아니라 진행하지 않는다."


class WindowCase(test_pending.QueueHome):
    def run_without_terminal(self, answer, *argv):
        """터미널이 아닌 stdin + 창 함수의 답. (종료 코드, 출력, 창 호출 목록)."""
        with mock.patch("sys.stdin", NO_TERMINAL), mock.patch(WINDOW, return_value=answer) as window, \
                mock.patch("builtins.input", side_effect=AssertionError("터미널이 아니면 input()을 부르지 않는다")):
            code, output = self.call(*argv)
        return code, output, window.call_args_list

    def queue_bytes(self, pid: str) -> bytes:
        return (pending_dir() / f"{pid}.json").read_bytes()


class QueueCommandsTest(WindowCase):
    def test_approve_by_window(self):
        pid = self.queue()
        before = self.commits()
        code, output, calls = self.run_without_terminal(True, "approve", pid)
        self.assertEqual((code, self.commits(), pending.count_queue()), (0, before + 1, 0), output)
        (title, body), _ = calls[0]
        self.assertIn(pid, title)
        self.assertIn("답변은 존댓말로 쓴다.", body)  # 창 본문 = 터미널 미리보기

    def test_cancel_changes_nothing(self):
        for answer, refused in ((False, False), (None, True)):
            for command in ("approve", "reject"):
                pid = self.queue()
                raw, before = self.queue_bytes(pid), self.commits()
                with self.subTest(command=command, answer=answer):
                    code, output, calls = self.run_without_terminal(answer, command, pid)
                    self.assertEqual(code, 1, output)
                    self.assertIn("취소했다. 바꾼 것이 없다.", output)
                    self.assertEqual(REFUSAL in output, refused, output)
                    self.assertEqual((self.queue_bytes(pid), self.commits(), len(calls)), (raw, before, 1))

    def test_reject_by_window(self):
        pid = self.queue()
        before = self.commits()
        code, output, calls = self.run_without_terminal(True, "reject", pid)
        self.assertEqual((code, pending.count_queue(), self.commits()), (0, 0, before), output)
        self.assertIn("존댓말", calls[0].args[1])

    def test_edit_by_window_and_cancel(self):
        pid = self.queue()
        raw, before = self.queue_bytes(pid), self.commits()
        for answer in (False, None):
            with self.subTest(answer=answer):
                code, output, _ = self.run_without_terminal(answer, "edit", pid, "--text", "새 본문")
                self.assertEqual((code, self.queue_bytes(pid), self.commits()), (1, raw, before), output)
                self.assertIn("취소했다. 바꾼 것이 없다.", output)
        code, output, calls = self.run_without_terminal(True, "edit", pid, "--text", "새 본문")
        self.assertEqual((code, self.commits()), (0, before + 1), output)
        self.assertIn("새 본문", calls[0].args[1])

    def test_terminal_uses_input_not_window(self):
        pid = self.queue()
        with mock.patch("sys.stdin", TERMINAL), mock.patch(WINDOW, side_effect=AssertionError("창 금지")), \
                mock.patch("builtins.input", return_value="n"):
            code, output = self.call("approve", pid)
        self.assertEqual(code, 1, output)
        self.assertEqual(pending.count_queue(), 1)


class RollbackTest(WindowCase):
    def approved(self) -> str:
        pid = self.queue()
        approval.approve(pid)
        return pid

    def test_yes_option_is_gone(self):
        self.approved()
        before = self.commits()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            cli.main(["rollback", "--yes"])
        self.assertEqual((raised.exception.code, self.commits()), (2, before))

    def test_window_answers(self):
        pid = self.approved()
        before = self.commits()
        for answer in (False, None):
            with self.subTest(answer=answer):
                code, output, calls = self.run_without_terminal(answer, "rollback")
                self.assertEqual((code, self.commits()), (1, before), output)
                self.assertIn("취소했다. 바꾼 것이 없다.", output)
                self.assertIn(pid, calls[0].args[1])  # 본문 = 되돌릴 승인의 요약
        code, output, _ = self.run_without_terminal(True, "rollback")
        self.assertEqual((code, self.commits()), (0, before + 1), output)


class ConsentTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        tmp = Path(temp.name).resolve()
        (tmp / "home").mkdir()
        isolate_home(self, tmp / "home", tmp / "local")

    def test_window_answers_for_consent(self):
        for answer, value in ((True, "yes"), (False, None), (None, None)):
            with self.subTest(answer=answer), mock.patch("sys.stdin", NO_TERMINAL), \
                    mock.patch(WINDOW, return_value=answer) as window, contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch("builtins.input", side_effect=AssertionError("input 금지")):
                self.assertEqual(ask_consent("동의 문구 전체"), value)
                body = window.call_args.args[1]
                self.assertTrue(body.startswith("동의 문구 전체"))
                self.assertTrue(body.endswith("거부 기록: `clew privacy consent --no`"))
        self.assertIsNone(state.read_consent())  # 함수는 기록하지 않는다

    def test_window_announcement_goes_to_stderr_before_the_window(self):
        for call in (lambda: confirm_human("t", "b"), lambda: ask_consent("b")):
            out, err = io.StringIO(), io.StringIO()
            with mock.patch("sys.stdin", NO_TERMINAL), mock.patch(WINDOW, return_value=None) as window, \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                call()
            self.assertIn(f"최대 {confirm_window.DEFAULT_TIMEOUT_S}초", err.getvalue())
            self.assertNotIn("확인 창을 열었다", out.getvalue())
            window.assert_called_once()

    def test_confirm_human_refusal_text_only_when_window_is_missing(self):
        for answer, refusal in ((True, False), (False, False), (None, True)):
            out = io.StringIO()
            with self.subTest(answer=answer), mock.patch("sys.stdin", NO_TERMINAL), \
                    mock.patch(WINDOW, return_value=answer), contextlib.redirect_stdout(out):
                self.assertEqual(confirm_human("t", "b"), answer is True)
            self.assertEqual(REFUSAL in out.getvalue(), refusal)


class NoWindowSwitchTest(unittest.TestCase):
    def test_switch_returns_none_without_importing_tkinter(self):
        with mock.patch.dict(os.environ, {"CLEW_NO_WINDOW": "1"}), \
                mock.patch.dict("sys.modules", {"tkinter": None}):  # import하면 ImportError가 난다
            self.assertIsNone(confirm_window.ask_in_window("t", "b", timeout_s=1))

    def test_default_timeout_is_90_seconds(self):
        self.assertEqual(confirm_window.DEFAULT_TIMEOUT_S, 90)
        self.assertEqual(confirm_window.ask_in_window.__defaults__, (confirm_window.DEFAULT_TIMEOUT_S,))

    def test_approve_button_starts_disabled_and_is_enabled_after_delay(self):
        fake = mock.MagicMock()
        fake.TclError = type("TclError", (Exception,), {})
        with mock.patch.dict(os.environ, {"CLEW_NO_WINDOW": "0", "DISPLAY": ":0"}), mock.patch.dict("sys.modules", {"tkinter": fake}):
            self.assertFalse(confirm_window.ask_in_window("t", "b"))
        approve_call = next(c for c in fake.Button.call_args_list if c.kwargs["text"] == "승인")
        self.assertEqual(approve_call.kwargs["state"], "disabled")
        cancel_call = next(c for c in fake.Button.call_args_list if c.kwargs["text"] == "취소")
        self.assertNotIn("state", cancel_call.kwargs)
        delays = [c.args[0] for c in fake.Tk.return_value.after.call_args_list]
        self.assertEqual(sorted(delays), [1000, 90 * 1000])

    def test_isolated_tests_set_the_switch(self):
        class Probe(unittest.TestCase):
            def runTest(self):
                pass

        probe = Probe()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
            tmp = Path(name).resolve()
            (tmp / "home").mkdir()
            with mock.patch.dict(os.environ):
                isolate_home(probe, tmp / "home", tmp / "local")
                self.assertEqual(os.environ["CLEW_NO_WINDOW"], "1")
                self.assertIsNone(confirm_window.ask_in_window("t", "b"))
                probe.doCleanups()


if __name__ == "__main__":
    unittest.main()
