"""F2: 승인 · reject · rollback 경로 보안 수정의 회귀 시험. 모두 임시 HOME에서만 실행한다."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from tests.home import human_yes
from tests.test_core import ID1, ID2, HomeCase
from clew import __main__ as cli
from clew.core import approval, pending, profile_repo, region, rollback, rules
from clew.core.paths import agent_global_file, pending_dir, profile_dir

ID3 = "20261204T030000Z-cccccc"


class FixCase(HomeCase):
    def setUp(self):
        super().setUp()
        profile_repo.init_profile(["claude"])
        self.claude = agent_global_file("claude")

    def call(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out), human_yes(list(argv)) as args:
            code = cli.main(args)
        return code, out.getvalue()


class PrivacyTest(FixCase):
    def test_hand_written_queue_file_is_checked(self):
        # 가드가 소스의 가짜 값을 막지 않게 나눠 쓴다.
        private = "D:" + "\\work\\a.txt"
        for case in ({"text": f"열어 {private}"}, {"summary": f"열어 {private}"}):
            with self.subTest(case=list(case)):
                queued = self.propose(ID1, **case)
                with self.assertRaisesRegex(approval.ApprovalError, "개인정보: 드라이브 경로"):
                    approval.approve(ID1)
                self.assertTrue(queued.exists())
        self.assertEqual(self.commits(), 1)


class SwapTest(FixCase):
    def test_swapped_after_preview_is_refused(self):
        self.propose(ID1, text="SHOWN")

        def swap(_prompt):
            self.propose(ID1, text="HIDDEN")
            return "y"

        with mock.patch("builtins.input", swap), mock.patch("sys.stdin.isatty", return_value=True):
            code, output = self.call("approve", ID1)
        self.assertEqual(code, 1, output)
        self.assertIn("SHOWN", output)
        self.assertIn("바뀌었다", output)
        self.assertEqual(self.commits(), 1)
        self.assertTrue((pending_dir() / f"{ID1}.json").exists())

    def test_unchanged_is_applied(self):
        self.propose(ID1)
        with mock.patch("builtins.input", return_value="y"), mock.patch("sys.stdin.isatty", return_value=True):
            code, output = self.call("approve", ID1)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.commits(), 2)


class BrokenQueueTest(FixCase):
    def broken(self, name, data: bytes):
        pending_dir().mkdir(parents=True, exist_ok=True)
        path = pending_dir() / name
        path.write_bytes(data)
        return path

    def test_reject_removes_unreadable_files(self):
        for data in (b"{broken", b"\xff\xfe", b"[]", b"[" * 100_000):
            with self.subTest(data=data[:8]):
                path = self.broken(f"{ID1}.json", data)
                code, output = self.call("reject", ID1, "--yes")
                self.assertEqual(code, 0, output)
                self.assertFalse(path.exists())

    def test_reject_asks_first(self):
        path = self.broken(f"{ID1}.json", b"{broken")
        with mock.patch("builtins.input", return_value="n"):
            self.assertEqual(self.call("reject", ID1)[0], 1)
        self.assertTrue(path.exists())

    def test_reject_refuses_bad_id(self):
        outside = self.broken("x.json", b"{broken")
        above = pending_dir().parent / "y.json"
        above.write_bytes(b"{broken")
        for bad in ("x", "../y"):
            self.assertEqual(self.call("reject", bad, "--yes")[0], 1)
        self.assertTrue(outside.exists() and above.exists())
        with self.assertRaises(FileNotFoundError):
            pending.load_for_reject(ID2)


class CommittedHeadTest(FixCase):
    def test_replace_takes_agents_line_from_head(self):
        target = f"rules/{ID1}.md"
        self.commit_rule(f"{ID1}.md", b"\xef\xbb\xbfagents: codex\r\n\r\nOLD\r\n")
        (profile_dir() / target).write_bytes(b"agents: all\n\nOLD\n")  # 커밋하지 않은 머리 수정
        self.propose(ID2, op="replace", text="NEW", target=target)
        approval.approve(ID2)
        self.assertEqual(profile_repo.run_git("show", f"HEAD:{target}"), "agents: codex\n\nNEW\n")

    def test_replace_of_uncommitted_rule_is_refused(self):
        (profile_dir() / "rules" / f"{ID1}.md").write_bytes(b"agents: all\n\nOLD\n")
        self.propose(ID2, op="replace", text="NEW", target=f"rules/{ID1}.md")
        with self.assertRaisesRegex(approval.ApprovalError, "replace 대상이 없다"):
            approval.approve(ID2)


class RollbackSyncTest(FixCase):
    def test_revert_committed_but_not_synced(self):
        self.propose(ID1, text="ONE")
        approval.approve(ID1)
        self.propose(ID3, text="THREE")
        approval.approve(ID3)
        self.claude.write_bytes(region.BEGIN + b"\n")  # 마커 1개뿐이면 sync가 거부한다.
        before = self.commits()
        code, output = self.call("rollback", "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("커밋됨 · 반영 실패", output)
        self.assertNotIn("rollback 실패", output)
        self.assertEqual((self.commits(), rules.count_rules()), (before + 1, 1))
        with self.assertRaises(approval.CommittedNotSynced):
            rollback.rollback()

    def test_existing_revert_conflict_is_not_aborted(self):
        self.propose(ID1, text="ONE")
        approval.approve(ID1)
        first = profile_repo.run_git("rev-parse", "HEAD").strip()
        self.propose(ID2, op="replace", text="TWO", target=f"rules/{ID1}.md")
        approval.approve(ID2)
        with self.assertRaises(profile_repo.GitError):
            profile_repo.run_git("revert", "--no-edit", first)
        rule_file = profile_dir() / "rules" / f"{ID1}.md"
        rule_file.write_text("manual resolution\n", encoding="utf-8")
        self.assertTrue((profile_dir() / ".git" / "REVERT_HEAD").exists())

        with self.assertRaises(profile_repo.GitError):
            rollback.rollback()
        self.assertTrue((profile_dir() / ".git" / "REVERT_HEAD").exists())
        self.assertEqual(rule_file.read_text(encoding="utf-8"), "manual resolution\n")


if __name__ == "__main__":
    unittest.main()
