"""M2-b: 큐 · `pending` · `approve` · `reject`. 임시 HOME · 임시 LOCALAPPDATA에서만 실행한다."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from tests.home import human_yes, isolate_home
from clew import __main__ as cli
from clew.core import pending, profile_repo
from clew.core.paths import agent_global_file, inbox_dir, pending_dir, profile_dir

NOW = datetime(2026, 12, 4, 8, 0, 0, tzinfo=timezone.utc)


class QueueHome(unittest.TestCase):
    INIT = True

    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir()
        isolate_home(self, self.home, self.tmp / "local")
        if self.INIT:
            profile_repo.init_profile(["claude"])

    def call(self, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), human_yes(list(argv)) as args:
            try:
                code = cli.main(args)
            except SystemExit as error:
                code = error.code
        return code, out.getvalue()

    def entry(self, now=None, text="답변은 존댓말로 쓴다.", **changes) -> dict:
        now = now or datetime.now(timezone.utc)
        pid = pending.new_id(now)
        data = {
            "v": 1, "id": pid, "created": now.strftime(pending.TIME_FORMAT), "agent": "claude",
            "kind": "append", "summary": "존댓말", "preview": "저장된 미리보기",
            "payload": {"target": f"rules/{pid}.md", "op": "append", "text": text},
        }
        data.update(changes)
        return data

    def queue(self, **changes) -> str:
        data = self.entry(**changes)
        pending.write(data)
        return data["id"]

    def commits(self) -> int:
        return len(profile_repo.run_git("log", "--format=%H").split())


class QueueTest(QueueHome):
    def test_schema(self):
        pid = self.queue(extra_field="모르는 필드")
        (pending_dir() / f"{pid}.json.123.tmp").write_text("{", encoding="utf-8")
        (pending_dir() / "20261204T000000Z-000000.json").write_text("{깨짐", encoding="utf-8")
        (pending_dir() / "20261204T000000Z-000001.json").write_text(
            '{"v": 2, "id": "20261204T000000Z-000001"}', encoding="utf-8")
        listed = pending.list_queue()
        self.assertEqual([e["id"] for e in listed], [pid])
        self.assertTrue({"v", "id", "created", "agent", "kind", "summary", "preview", "payload"} <= set(listed[0]))
        self.assertEqual(listed[0]["extra_field"], "모르는 필드")
        self.assertEqual(pending.count_queue(), 3, ".tmp는 세지 않고 깨진 건 · v2는 자리를 차지한다")
        self.assertRegex(pid, r"^\d{8}T\d{6}Z-[0-9a-f]{6}$")

    def test_load_rejects_bad_id(self):
        for bad in ("../x", "20261204T000000Z-aaaaaa\n", "C:\\x"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pending.load(bad)
        with self.assertRaises(FileNotFoundError):
            pending.load("20261204T000000Z-aaaaaa")

    def test_cap(self):
        for _ in range(pending.CAP):
            self.queue()
        with self.assertRaises(pending.QueueFull):
            pending.write(self.entry())
        pending.write(pending.list_queue()[0])  # 있는 건을 다시 쓰는 것은 자리를 늘리지 않는다.
        self.assertEqual(pending.count_queue(), pending.CAP)

    def test_replace_retries_then_fails_without_tmp(self):
        with mock.patch.object(pending.os, "replace", side_effect=PermissionError) as replace, \
                mock.patch.object(pending.time, "sleep"), self.assertRaises(OSError):
            pending.write(self.entry())
        self.assertEqual(replace.call_count, 6)
        self.assertEqual(list(pending_dir().iterdir()), [])

    def test_cleanup(self):
        old = self.queue(now=NOW - timedelta(days=31))
        fresh = self.queue(now=NOW - timedelta(days=29))
        future_schema = self.queue(now=NOW - timedelta(days=99), v=2)
        inbox_dir().mkdir()
        files = {}
        for name, age in (("a.json.1.tmp", 301), ("b.json.1.tmp", 10),
                          ("inbox/old.json", 86401), ("inbox/new.json", 10)):
            files[name] = path = pending_dir() / name
            path.write_text("x", encoding="utf-8")
            os.utime(path, (NOW.timestamp() - age,) * 2)
        self.assertEqual(pending.cleanup(NOW), {"expired": 1, "tmp": 1, "inbox": 1})
        self.assertFalse((pending_dir() / f"{old}.json").exists())
        self.assertTrue((pending_dir() / f"{fresh}.json").exists())
        self.assertTrue((pending_dir() / f"{future_schema}.json").exists())
        self.assertEqual([n for n, p in files.items() if p.exists()], ["b.json.1.tmp", "inbox/new.json"])


class CommandTest(QueueHome):
    def test_list_show_and_cleanup(self):
        pid = self.queue()
        expired = self.queue(now=datetime.now(timezone.utc) - timedelta(days=31))
        stale = pending_dir() / "x.json.1.tmp"
        stale.write_text("x", encoding="utf-8")
        os.utime(stale, (0, 0))
        code, output = self.call("pending")
        self.assertEqual(code, 0, output)
        self.assertIn(f"{pid}  append  claude  ", output)
        self.assertNotIn(expired, output)
        self.assertTrue(output.endswith("대기 1건\n"))
        self.assertFalse(stale.exists())

        code, output = self.call("pending", "--show", pid)
        self.assertEqual(code, 0, output)
        self.assertIn("+ 답변은 존댓말로 쓴다.", output)
        self.assertNotIn("저장된 미리보기", output)
        self.assertEqual(self.call("pending", "--show", "20261204T000000Z-aaaaaa")[0], 1)
        self.assertEqual(self.call("pending", "--show", "../x")[0], 1)

    def test_control_characters_do_not_reach_terminal(self):
        pid = self.queue(summary="a\x1b[2Jb")
        for argv in (("pending",), ("pending", "--show", pid)):
            self.assertNotIn("\x1b", self.call(*argv)[1])

    def test_no_commit_without_approval(self):
        pid = self.queue()
        before = self.commits()
        with mock.patch("builtins.input", return_value="n"):
            self.assertEqual(self.call("approve", pid)[0], 1)
        with mock.patch("builtins.input", side_effect=EOFError):
            self.assertEqual(self.call("approve", pid)[0], 1)
        self.assertEqual(self.commits(), before)
        self.assertEqual(pending.count_queue(), 1)

    def test_approve_applies_to_region(self):
        pid = self.queue()
        before = self.commits()
        code, output = self.call("approve", pid, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("+ 답변은 존댓말로 쓴다.", output)
        self.assertIn(f"반영: {agent_global_file('claude')}", output)
        self.assertIn("답변은 존댓말로 쓴다.", agent_global_file("claude").read_text(encoding="utf-8"))
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(pending.count_queue(), 0)
        self.assertEqual(self.call("approve", pid, "--yes")[0], 1)

    def test_reject(self):
        pid = self.queue()
        before = self.commits()
        with mock.patch("builtins.input", return_value="n"):
            self.assertEqual(self.call("reject", pid)[0], 1)
        self.assertEqual(pending.count_queue(), 1)
        code, output = self.call("reject", pid, "--yes")
        self.assertEqual(code, 0, output)
        self.assertIn("존댓말", output)
        self.assertIn(f"거절: {pid}", output)
        self.assertEqual((pending.count_queue(), self.commits()), (0, before))
        self.assertEqual(self.call("reject", pid, "--yes")[0], 1)

    def test_yes_option_is_gone(self):
        pid = self.queue()
        for command in ("approve", "reject", "edit"):
            with self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    cli.main([command, pid, "--yes"])
                self.assertEqual(raised.exception.code, 2)
        self.assertEqual(pending.count_queue(), 1)

    def test_y_needs_interactive_terminal(self):
        pid = self.queue()
        before = self.commits()
        for command in ("approve", "reject"):
            for tty, answers in ((False, ["y"]), (True, EOFError()), (False, EOFError())):
                with self.subTest(command=command, tty=tty), \
                        mock.patch("builtins.input", side_effect=answers), \
                        mock.patch("sys.stdin", mock.Mock(isatty=mock.Mock(return_value=tty))):
                    code, output = self.call(command, pid)
                    self.assertEqual(code, 1, output)
                    self.assertIn("취소했다. 바꾼 것이 없다.", output)
        self.assertEqual((pending.count_queue(), self.commits()), (1, before))

    def test_open_pipe_stdin_does_not_hang(self):
        """닫히지 않는 파이프로 사람 확인을 부르면 input()에서 멈추지 않고 거부한다."""
        root = Path(__file__).resolve().parents[1]
        # 환경 변수 CLEW_NO_WINDOW=1(isolate_home)을 물려받아 하위 프로세스도 진짜 창을 열지 않는다.
        for call in ("confirm_human('t', 'b')", "ask_consent('b') is not None"):
            with self.subTest(call=call):
                child = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "-c",
                     f"import sys; from clew.commands.init import confirm_human, ask_consent; sys.exit(0 if {call} else 1)"],
                    cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                try:
                    child.wait(timeout=10)  # communicate()는 stdin을 닫아 버려서 쓰지 않는다. 멈추면 timeout
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
                    self.fail("input()에서 멈췄다")
                finally:
                    out = child.stdout.read()
                    child.stdout.close()
                    child.stdin.close()
                self.assertEqual(child.returncode, 1, out)
                self.assertIn("대화형 터미널이 아니라", out.decode("utf-8", "replace"))

    def test_approve_refuses_bad_target(self):
        pid = pending.new_id()
        self.queue(id=pid, payload={"target": "rules/../../settings.json", "op": "append", "text": "x"})
        before = self.commits()
        code, output = self.call("approve", pid, "--yes")
        self.assertEqual(code, 1, output)
        self.assertEqual(self.commits(), before)
        self.assertFalse((profile_dir().parent / "settings.json").exists())

    def test_committed_but_not_synced(self):
        pid = self.queue()
        target = agent_global_file("claude")
        target.parent.mkdir(parents=True)
        target.write_bytes(b"<!-- BEGIN CLEW -->\n")  # 마커 1개뿐이면 sync가 거부한다.
        before = self.commits()
        code, output = self.call("approve", pid, "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("커밋됨 · 반영 실패", output)
        self.assertNotIn("approve 실패", output)
        self.assertEqual(self.commits(), before + 1)

    def test_index_lock_hint(self):
        pid = self.queue()
        (profile_dir() / ".git" / "index.lock").write_bytes(b"")
        code, output = self.call("approve", pid, "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("profile의 다른 git 작업이 끝난 뒤 다시 실행한다.", output)
        self.assertEqual(pending.count_queue(), 1)

    def test_every_command_prunes_signals(self):
        p1, p2 = self.queue(), self.queue()
        with mock.patch("clew.core.signal_store.prune") as prune:
            for argv in (("pending",), ("approve", p1, "--yes"), ("reject", p2, "--yes"),
                         ("evolve", "--prepare", "--agent", "claude")):
                self.call(*argv)
        self.assertEqual(prune.call_count, 4)


class NoProfileTest(QueueHome):
    INIT = False

    def test_every_command_asks_for_init(self):
        for argv in (("pending",), ("approve", "x"), ("reject", "x"),
                     ("evolve", "--prepare", "--agent", "claude")):
            with self.subTest(argv=argv):
                code, output = self.call(*argv)
                self.assertEqual(code, 1)
                self.assertIn("clew init", output)
        self.assertFalse(pending_dir().exists())


if __name__ == "__main__":
    unittest.main()
