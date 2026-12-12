"""명령 잠금 (`~/.clew/clew.lock`). 임시 HOME · 임시 LOCALAPPDATA에서만 실행한다."""

import json
import os
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from tests.test_pending import QueueHome
from tests.test_signal import record
from clew.commands import edit
from clew.core import approval, lock, rollback, signal_store, state
from clew.core.paths import lock_file, pending_dir, profile_dir, signal_file, clew_dir

ROOT = Path(__file__).resolve().parents[1]
BUSY = str(lock.Busy())
HOLDER = """
import sys
from clew.core import lock
with lock.held():
    print("held", flush=True)
    sys.stdin.read()
"""


class LockCase(QueueHome):
    def hold_in_child(self) -> subprocess.Popen:
        """잠금을 잡은 자식 프로세스. 임시 HOME은 환경 변수로 물려받는다."""
        child = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-c", HOLDER], cwd=ROOT,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.addCleanup(self.end, child)
        self.assertEqual(child.stdout.readline().strip(), b"held")
        return child

    def end(self, child: subprocess.Popen) -> None:
        child.kill()
        child.wait(30)
        child.stdin.close()
        child.stdout.close()

    def assert_free(self) -> None:
        with lock.held():
            pass

    def snapshot(self) -> tuple[dict, int]:
        files = {
            path: path.read_bytes()
            for root in (pending_dir(), profile_dir())
            for path in root.rglob("*")
            if path.is_file() and ".git" not in path.parts
        }
        return files, self.commits()

    def approved(self) -> str:
        pid = self.queue()
        approval.approve(pid)
        return pid

    def commands(self) -> list[tuple[str, ...]]:
        """잠그는 명령 5개. `rollback`이 되돌릴 승인 1건과 대기 4건을 만든다."""
        self.approved()
        return [
            ("approve", self.queue(), "--yes"),
            ("reject", self.queue(), "--yes"),
            ("edit", self.queue(), "--text", "새 본문", "--yes"),
            ("later", self.queue()),
            ("rollback", "--yes"),
        ]

    def old_signal(self) -> Path:
        """보존 기간이 지난 신호 1줄. `prune`이 실행되면 파일이 바뀐다."""
        signal_store.append("claude", [record(datetime(2020, 1, 1, tzinfo=timezone.utc))])
        return signal_file("claude")


class LockTest(LockCase):
    def test_second_hold_is_busy_and_release(self):
        with lock.held():
            with self.assertRaises(lock.Busy), lock.held():
                pass
        self.assert_free()
        self.assertTrue(lock_file().exists())

    def test_released_after_exception(self):
        with self.assertRaises(KeyError), lock.held():
            raise KeyError("x")
        self.assert_free()

    def test_hardlinked_lock_file_is_refused(self):
        victim = clew_dir() / "victim.txt"
        victim.write_bytes(b"keep")
        os.link(victim, lock_file())
        with self.assertRaisesRegex(OSError, "잠금 파일이 링크다"), lock.held():
            pass
        self.assertEqual(victim.read_bytes(), b"keep")

    def test_symlinked_lock_file_is_refused(self):
        # 심볼릭 링크 생성은 권한이 필요하다. 판정만 가짜로 바꾼다.
        with mock.patch.object(lock, "is_link", lambda path: path == lock_file()):
            with self.assertRaisesRegex(OSError, "잠금 파일이 링크다"), lock.held():
                pass
        self.assertFalse(lock_file().exists())

    def test_handle_is_closed_after_release(self):
        self.assert_free()
        lock_file().unlink()  # Windows는 열린 핸들이 있으면 지우지 못한다.

    def test_busy_command_leaves_signals(self):
        path = self.old_signal()
        before = path.read_bytes()
        commands = self.commands()
        self.hold_in_child()
        for argv in commands:
            with self.subTest(command=argv[0]):
                self.assertEqual(self.call(*argv)[0], 1)
                self.assertEqual(path.read_bytes(), before)

    def test_commands_prune_signals_when_not_busy(self):
        self.approved()
        for argv in (("approve", self.queue(), "--yes"), ("reject", self.queue(), "--yes"),
                     ("edit", self.queue(), "--text", "새 본문", "--yes"), ("later", self.queue()),
                     ("pending",), ("evolve", "--prepare", "--agent", "claude")):
            with self.subTest(command=argv[0]):
                path = self.old_signal()
                code, output = self.call(*argv)
                self.assertEqual(code, 0, output)
                self.assertEqual(list(signal_store.read("claude")), [], path)

    def test_canceled_approval_commands_do_not_prune_signals(self):
        for argv in (("approve", self.queue()), ("reject", self.queue()),
                     ("edit", self.queue(), "--text", "새 본문")):
            with self.subTest(command=argv[0]):
                path = self.old_signal()
                before = path.read_bytes()
                with mock.patch("builtins.input", return_value="n"), mock.patch("sys.stdin.isatty", return_value=True):
                    code, output = self.call(*argv)
                self.assertEqual(code, 1, output)
                self.assertIn("바꾼 것이 없다", output)
                self.assertEqual(path.read_bytes(), before)

    def test_busy_is_not_oserror(self):
        self.assertFalse(issubclass(lock.Busy, OSError))

    def test_commands_fail_while_child_holds_then_succeed_after_kill(self):
        commands = self.commands()
        child = self.hold_in_child()
        before = self.snapshot()
        for argv in commands:
            with self.subTest(command=argv[0]), mock.patch.object(edit, "run_editor") as editor:
                code, output = self.call(*argv)
                self.assertEqual((code, output), (1, BUSY + "\n"))
                self.assertEqual(self.snapshot(), before)
                editor.assert_not_called()

        self.end(child)  # 정상 해제 없이 죽인다.
        self.assertTrue(lock_file().exists())
        for argv in commands:
            with self.subTest(command=argv[0]):
                code, output = self.call(*argv)
                self.assertEqual(code, 0, output)

    def test_held_during_confirm_and_released_after_cancel(self):
        for command in self.commands():
            if command[0] == "later":  # 확인 질문이 없다.
                continue
            argv = command[:-1]  # `--yes`를 빼서 확인 질문까지 간다.
            seen = []

            def answer(prompt):
                try:
                    with lock.held():
                        seen.append("free")
                except lock.Busy:
                    seen.append("busy")
                return "n"

            with self.subTest(command=argv[0]), mock.patch("builtins.input", answer), \
                    mock.patch("sys.stdin.isatty", return_value=True):
                code, output = self.call(*argv)
                self.assertEqual((code, seen), (1, ["busy"]), output)
                self.assert_free()

    def test_held_while_editor_waits(self):
        pid = self.queue()
        seen = []

        def editor(command, path):
            with self.assertRaises(lock.Busy), lock.held():
                pass
            seen.append(path)
            return 1

        with mock.patch.object(edit, "run_editor", editor):
            code, output = self.call("edit", pid)
        self.assertEqual((code, len(seen)), (1, 1), output)
        self.assert_free()

    def test_hook_sync_pending_ignore_lock(self):
        pid = self.queue()
        state.ensure_salt()
        state.set_consent("yes")
        self.hold_in_child()
        for argv in (("pending",), ("sync", "--yes")):
            with self.subTest(command=argv[0]):
                code, output = self.call(*argv)
                self.assertEqual(code, 0, output)
                self.assertNotIn(BUSY, output)
        done = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "clew-hook.py"), "claude", "turn_start"],
            input=json.dumps({"session_id": "s", "cwd": "x"}).encode(), capture_output=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.assertEqual(done.returncode, 0)
        self.assertEqual(len(list(signal_store.read("claude"))), 1)
        self.assertTrue((pending_dir() / f"{pid}.json").exists())

    def test_rollback_reverts_the_shown_approval(self):
        first = self.approved()
        shown = rollback.last_approval()
        second = self.approved()  # 보여 준 뒤에 생긴 승인.
        subject, _ = rollback.rollback(shown)
        self.assertIn(first, subject)
        self.assertFalse((profile_dir() / "rules" / f"{first}.md").exists())
        self.assertTrue((profile_dir() / "rules" / f"{second}.md").exists())

    def test_rollback_command_passes_what_it_showed(self):
        self.approved()
        shown = rollback.last_approval()
        with mock.patch("clew.commands.rollback.rollback", return_value=("제목", [])) as called:
            code, output = self.call("rollback", "--yes")
        self.assertEqual(code, 0, output)
        called.assert_called_once_with(shown)


class NoClewDirTest(LockCase):
    INIT = False

    def test_lock_does_not_create_folder(self):
        with self.assertRaises(FileNotFoundError), lock.held():
            pass
        self.assert_all_ask_init()
        self.assertFalse(clew_dir().exists())

    def test_folder_without_profile_makes_no_lock_file(self):
        clew_dir().mkdir()
        self.assert_all_ask_init()
        self.assertEqual(list(clew_dir().iterdir()), [])

    def assert_all_ask_init(self):
        for argv in (("approve", "x"), ("reject", "x"), ("edit", "x"), ("later", "x"), ("rollback", "--yes")):
            with self.subTest(command=argv[0]):
                code, output = self.call(*argv)
                self.assertEqual(code, 1, output)
                self.assertIn("`clew init`을 먼저 실행한다", output)

    @unittest.skipUnless(os.name == "nt", "정션은 Windows 전용")
    def test_junction_clew_dir_is_refused(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        subprocess.run(["cmd", "/c", "mklink", "/J", str(clew_dir()), str(outside)],
                       check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(os.rmdir, clew_dir())
        with self.assertRaisesRegex(OSError, "링크 · 정션"), lock.held():
            pass
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
