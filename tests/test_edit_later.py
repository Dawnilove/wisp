"""M4-a: `edit` · `later` · `pending` 표시 · 주간 카운터 연결 · 제출 `used`."""

import json
import os
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from tests.test_pending import NOW, QueueHome
from clew.commands import edit
from clew.core import approval, lock, notice, paths, pending, profile_repo, proposal, stats
from clew.core.paths import inbox_dir, pending_dir, profile_dir

NEW = "답변은 한국어 존댓말로 쓴다."
MISSING = "20260101T000000Z-000000"


class Home(QueueHome):
    def setUp(self):
        super().setUp()
        # 실제 편집기를 열지 않는다. `isolate_home`의 patch.dict가 되돌린다.
        os.environ.pop("EDITOR", None)

    def queued_bytes(self, pid) -> bytes:
        return (pending_dir() / f"{pid}.json").read_bytes()

    def counts(self) -> dict:
        return stats.read()[0][1]


class EditTest(Home):
    def fake_editor(self, content=None, code=0, seconds=5.0, error=None, bom=False):
        """가짜 편집기 · 시계. `content`가 None이면 파일을 건드리지 않는다."""
        self.temp_files: list[Path] = []

        def run(command, path):
            self.temp_files.append(path)
            if error:
                raise error
            if content is not None:
                path.write_text(content, encoding="utf-8-sig" if bom else "utf-8")
                os.utime(path, ns=(1, 1))  # mtime 해상도에 기대지 않는다.
            return code

        clock = iter((100.0, 100.0 + seconds))
        for patcher in (mock.patch.object(edit, "run_editor", run),
                        mock.patch.object(edit.time, "monotonic", lambda: next(clock))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_editor_change_commits_once(self):
        pid, before = self.queue(), self.commits()
        self.fake_editor(NEW + "\r\n", bom=True)
        code, output = self.call("edit", pid, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.commits(), before + 1)
        rule = (profile_dir() / "rules" / f"{pid}.md").read_text(encoding="utf-8")
        self.assertEqual(rule, f"agents: all\n\n{NEW}\n")
        self.assertIn(f"+ {NEW}", output)
        self.assertIn(f"수정 승인: {pid}", output)
        self.assertEqual(pending.count_queue(), 0)
        self.assertEqual(self.counts(), {"approve": 0, "reject": 0, "edit": 1})
        self.assertFalse(self.temp_files[0].exists())

    def test_editor_failures_change_nothing(self):
        cases = [
            ("바뀐 내용이 없다", {}),
            ("바뀐 내용이 없다", {"content": "답변은 존댓말로 쓴다.\n"}),
            ("편집기가 바로 끝났다", {"seconds": 0.5}),
            ("편집기를 열지 못했다", {"code": 1, "content": NEW}),
            ("편집기를 열지 못했다", {"error": OSError("없음")}),
        ]
        pid, before = self.queue(), self.commits()
        saved = self.queued_bytes(pid)
        for expected, options in cases:
            with self.subTest(options=options):
                self.fake_editor(**options)
                code, output = self.call("edit", pid, "--yes")
                self.assertEqual(code, 1, output)
                self.assertIn(expected, output)
                self.assertFalse(self.temp_files[0].exists())
                self.assertEqual((self.queued_bytes(pid), self.commits()), (saved, before))

    def test_editor_command(self):
        for value, expected in (("", ["notepad"]), ("  ", ["notepad"]), ("code --wait", ["code", "--wait"]),
                                (r'"C:\a b\ed.exe" -n', [r"C:\a b\ed.exe", "-n"])):
            with self.subTest(value=value), mock.patch.dict(os.environ, {"EDITOR": value}):
                self.assertEqual(edit.editor_command(), expected)

    def test_text_option_rejections_keep_queue(self):
        pid, before = self.queue(), self.commits()
        saved = self.queued_bytes(pid)
        cases = [
            ("개인정보: ", "mail someone@" "corp-mail.co.kr"), ("마커 문자열", "<!-- END CLEW -->"),
            ("text 오류", " "), ("text 오류", "a\u202eb"), ("text 오류", "a\u2066b"), ("text 오류", "a" * 4001),
            ("바뀐 내용이 없다", "답변은 존댓말로 쓴다.\n"),
        ]
        for expected, text in cases:
            with self.subTest(text=text[:20]):
                code, output = self.call("edit", pid, "--text", text, "--yes")
                self.assertEqual(code, 1, output)
                self.assertIn(expected, output)
                self.assertEqual((self.queued_bytes(pid), self.commits()), (saved, before))
        self.assertEqual(self.counts()["edit"], 0)

    def test_cancel_keeps_queue_bytes(self):
        pid, before = self.queue(), self.commits()
        saved = self.queued_bytes(pid)
        with mock.patch("builtins.input", return_value="n"):
            code, output = self.call("edit", pid, "--text", NEW)
        self.assertEqual(code, 1, output)
        self.assertEqual((self.queued_bytes(pid), self.commits()), (saved, before))

    def test_failed_approve_keeps_revision(self):
        pid = self.queue()
        with mock.patch.object(approval, "approve", side_effect=profile_repo.GitError("index.lock")):
            code, output = self.call("edit", pid, "--text", NEW, "--yes")
        self.assertEqual(code, 1, output)
        self.assertEqual(pending.load(pid)["payload"]["text"], NEW)
        self.assertEqual(self.counts()["edit"], 0)

    def test_unfit_entries_do_not_open_editor(self):
        removal = self.queue(kind="remove", payload={"target": f"rules/{MISSING}.md", "op": "remove"})
        other = self.queue()
        spoofed = self.queue()
        (pending_dir() / f"{spoofed}.json").write_text(
            json.dumps({**pending.load(spoofed), "id": other}), encoding="utf-8")
        saved = self.queued_bytes(other)
        deep = self.queue()
        (pending_dir() / f"{deep}.json").write_bytes(b"[" * 60000)
        with mock.patch.object(edit, "run_editor", side_effect=AssertionError("열면 안 된다")):
            for pid in (removal, spoofed, deep, MISSING, "../x"):
                with self.subTest(pid=pid):
                    code, output = self.call("edit", pid, "--yes")
                    self.assertEqual(code, 1, output)
        self.assertEqual(self.queued_bytes(other), saved)
        code, output = self.call("pending", "--show", deep)
        self.assertEqual(code, 1, output)


class LaterTest(Home):
    def test_snooze_leaves_active_count_until_due(self):
        pid = self.queue(now=NOW)
        self.assertEqual(notice.active_count(NOW), 1)
        self.assertEqual(pending.snooze(pid, 1, NOW), "2026-12-05T08:00:00Z")
        self.assertEqual(notice.active_count(NOW), 0)
        self.assertEqual(notice.active_count(NOW + timedelta(days=1)), 1)

    def test_busy_while_locked_keeps_queue(self):
        pid = self.queue()
        before = (pending_dir() / f"{pid}.json").read_bytes()
        with lock.held():
            code, output = self.call("later", pid)
        self.assertEqual((code, output), (1, f"{lock.Busy()}\n"))
        self.assertEqual((pending_dir() / f"{pid}.json").read_bytes(), before)

    def test_command_defaults_to_one_day(self):
        pid = self.queue()
        code, output = self.call("later", pid)
        self.assertEqual(code, 0, output)
        entry = pending.load(pid)
        until = entry["snoozed_until"]
        self.assertEqual(output.strip(), f"나중에: {pid} ({until}까지 알림 · status 건수에서 뺀다)")
        left = pending.parse_time(until) - pending.parse_time(entry["created"])
        self.assertAlmostEqual(left.total_seconds(), 86400, delta=60)
        self.assertEqual(notice.active_count(), 0)

    def test_bad_arguments_and_files(self):
        pid = self.queue()
        for argv in (("--days", "0"), ("--days", "31"), ("--days", "x")):
            self.assertEqual(self.call("later", pid, *argv)[0], 2)
        for days in (0, 31):
            with self.assertRaises(ValueError):
                pending.snooze(pid, days)
        self.assertEqual(self.call("later", MISSING)[0], 1)
        (pending_dir() / f"{pid}.json").write_text(json.dumps({"v": 2, "id": pid}), encoding="utf-8")
        self.assertEqual(self.call("later", pid)[0], 1)
        (pending_dir() / f"{pid}.json").write_bytes(b"[" * 60000)
        self.assertEqual(self.call("later", pid)[0], 1)

    def test_replaces_when_queue_full(self):
        ids = [self.queue() for _ in range(pending.CAP)]
        code, output = self.call("later", ids[0], "--days", "30")
        self.assertEqual(code, 0, output)
        self.assertEqual(pending.count_queue(), pending.CAP)

    def test_pending_marks_snoozed_only(self):
        later, plain = self.queue(), self.queue()
        past = self.queue(snoozed_until="2000-01-01T00:00:00Z")
        self.call("later", later)
        lines = {line.split()[0]: line for line in self.call("pending")[1].splitlines()}
        self.assertTrue(lines[later].endswith(f"  나중에 {pending.load(later)['snoozed_until']}"))
        self.assertNotIn("나중에", lines[plain])
        self.assertNotIn("나중에", lines[past])


class CounterCommandTest(Home):
    def test_approve_and_reject_count(self):
        notified = [paths.notified_file(agent) for agent in paths.AGENTS]
        content = b'{"v": 1, "last": "2026-12-04T00:00:00Z"}'
        for path in notified:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        approved, rejected, before = self.queue(), self.queue(), self.commits()
        self.assertEqual(self.call("approve", approved, "--yes")[0], 0)
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.call("reject", rejected, "--yes")[0], 0)
        self.assertEqual(self.commits(), before + 1)
        self.assertEqual(self.counts(), {"approve": 1, "reject": 1, "edit": 0})
        self.assertEqual([path.read_bytes() for path in notified], [content] * len(notified))

    def test_committed_not_synced_counts(self):  # F5 3: 커밋은 됐다
        error = approval.CommittedNotSynced("커밋됨 · 반영 실패")
        with mock.patch.object(approval, "approve", side_effect=error):
            code, output = self.call("approve", self.queue(), "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("커밋됨 · 반영 실패", output)
        self.assertEqual(self.counts(), {"approve": 1, "reject": 0, "edit": 0})

    def test_failed_commands_do_not_count(self):
        self.assertEqual(self.call("approve", MISSING, "--yes")[0], 1)
        self.assertEqual(self.call("reject", MISSING, "--yes")[0], 1)
        self.assertFalse(paths.stats_file().exists())

    def test_write_failure_warns_and_keeps_exit_code(self):
        ids = [self.queue() for _ in range(3)]
        with mock.patch.object(stats, "bump", side_effect=OSError("막힘")):
            for argv in (("approve", ids[0]), ("reject", ids[1]), ("edit", ids[2], "--text", NEW)):
                with self.subTest(command=argv[0]):
                    code, output = self.call(*argv, "--yes")
                    self.assertEqual(code, 0, output)
                    self.assertEqual(output.count("경고: 주간 카운터를 쓰지 못했다: 막힘"), 1)


class SubmissionTest(Home):
    RULE = "20261201T000000Z-abcdef"

    def submission(self, body) -> Path:
        inbox_dir().mkdir(parents=True, exist_ok=True)
        path = inbox_dir() / "a.json"
        path.write_text(json.dumps({"v": 1, **body}), encoding="utf-8")
        return path

    def test_empty_proposals_and_used(self):
        path = self.submission({"proposals": []})
        self.assertEqual(proposal.read_submission(path), ([], []))
        self.assertFalse(path.exists())
        path = self.submission({"proposals": [], "used": [self.RULE, "../x", 1, None, self.RULE + "\n"]})
        self.assertEqual(proposal.read_submission(path), ([], [self.RULE]))
        self.assertEqual(proposal.read_submission(self.submission({"proposals": []}))[0], [])
        path = self.submission({"proposals": [], "used": ["x", *[self.RULE] * 250]})
        self.assertEqual(len(proposal.read_submission(path)[1]), 200)

    def test_bad_shapes(self):
        for body in ({"proposals": [], "used": "a"}, {"proposals": [], "used": None}, {"proposals": {}},
                     {"proposals": [{}] * 21}, {"used": []}):
            with self.subTest(body=str(body)[:40]):
                path = self.submission(body)
                with self.assertRaises(proposal.SubmitError):
                    proposal.read_submission(path)
                self.assertFalse(path.exists())

    def test_build_rejects_direction_controls(self):
        item = {"op": "append", "summary": "s"}
        for code in (*range(0x202A, 0x202F), *range(0x2066, 0x206A)):
            with self.subTest(code=hex(code)), self.assertRaisesRegex(ValueError, "text 오류"):
                proposal.build({**item, "text": f"a{chr(code)}b"}, "claude", NOW)
        proposal.build({**item, "text": "a\u200db"}, "claude", NOW)  # 다른 서식 문자(ZWJ)는 받는다.


if __name__ == "__main__":
    unittest.main()
