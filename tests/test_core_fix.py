"""코어(승인 · 동기화 · 롤백) 검토 지적의 회귀 시험. 모두 임시 HOME에서만 실행한다."""

import io
import os
import stat
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from tests.test_core import ID1, ID2, HomeCase
from wisp import __main__ as cli
from wisp.core import approval, atomic, install, profile_repo, region, render, rollback, rules, sync
from wisp.core.paths import agent_global_file, profile_dir

ID3 = "20261204T030000Z-cccccc"


class GlobalGitConfigTest(HomeCase):  # 지적 1 · 2
    def test_hostile_global_config_does_not_break_approve_or_rollback(self):
        hooks = self.home / "hooks"
        hooks.mkdir()
        for name in ("pre-commit", "commit-msg", "post-commit"):
            (hooks / name).write_text(
                f'#!/bin/sh\necho ran >> "{(self.home / "ran.txt").as_posix()}"\nexit 1\n', newline="\n")
        (self.home / ".gitconfig").write_text(
            f"[revert]\n\treference = true\n[core]\n\thooksPath = {hooks.as_posix()}\n", encoding="utf-8")
        profile_repo.init_profile(["claude"])
        for pid in (ID1, ID2):
            self.propose(pid)
            approval.approve(pid)
        self.assertIn(ID2, rollback.rollback()[0])
        self.assertIn(ID1, rollback.rollback()[0])
        self.assertEqual(rules.count_rules(), 0)
        self.assertFalse((self.home / "ran.txt").exists())

    def test_existing_repo_gets_config_on_next_init(self):
        profile_repo.init_profile(["claude"])
        for key in ("revert.reference", "core.hooksPath"):
            profile_repo.run_git("config", "--local", "--unset", key)
        profile_repo.init_profile(["claude"])
        self.assertEqual(profile_repo.run_git("config", "--local", "revert.reference").strip(), "false")
        self.assertEqual(profile_repo.run_git("config", "--local", "core.hooksPath").strip(),
                         ".git/wisp-no-hooks")


class ProfileCase(HomeCase):
    def setUp(self):
        super().setUp()
        profile_repo.init_profile(["claude", "codex"])
        self.claude = agent_global_file("claude")
        self.codex = agent_global_file("codex")

    def write(self, path, data: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class CommittedOnlyTest(ProfileCase):  # 지적 3 · 7
    def test_uncommitted_files_are_not_rendered_or_counted(self):
        (profile_dir() / "rules" / f"{ID3}.md").write_text("agents: all\n\nINJECT\n", encoding="utf-8")
        self.commit_rule(f"{ID1}.md", b"agents: all\n\nAPPROVED\n")
        (profile_dir() / "rules" / f"{ID1}.md").write_text("agents: all\n\nEDITED\n", encoding="utf-8")
        sync.sync_all()
        text = self.claude.read_bytes()
        self.assertIn(b"APPROVED", text)
        self.assertNotIn(b"INJECT", text)
        self.assertNotIn(b"EDITED", text)
        self.assertEqual(rules.count_rules(), 1)

    def test_files_without_rule_id_name_are_ignored(self):
        self.commit_rule("notes.md", b"no header\n")
        self.assertEqual(rules.count_rules(), 0)
        self.propose(ID1, text="RULE")
        approval.approve(ID1)
        self.assertIn(b"RULE", self.claude.read_bytes())

    def test_sync_failure_after_commit_is_distinct(self):
        self.write(self.claude, region.BEGIN + b"\n")
        queued = self.propose(ID1)
        with self.assertRaisesRegex(approval.CommittedNotSynced, "커밋됨 · 반영 실패"):
            approval.approve(ID1)
        self.assertFalse(queued.exists())
        self.assertEqual(rules.count_rules(), 1)

    def test_core_fragment_covers_commit(self):  # 지적 4
        self.assertIn("- 커밋, `git push`", render.render("claude"))

    def test_initial_commit_holds_profile_json(self):  # 지적 13
        self.assertEqual(profile_repo.run_git("ls-tree", "--name-only", "HEAD").split(), ["profile.json"])
        self.assertEqual(profile_repo.run_git("status", "--porcelain"), "")


class PayloadTest(ProfileCase):  # 지적 5 · 16
    def test_long_or_control_text_is_refused(self):
        for text in ("가" * 4001, "a\x00b", "a\x1b[2Jb", "a\rb", "a\x7f", "a\x85b"):
            with self.subTest(text=text[:10]):
                queued = self.propose(ID1, text=text)
                with self.assertRaises(approval.ApprovalError):
                    approval.approve(ID1)
                self.assertTrue(queued.exists())
        self.assertEqual(self.commits(), 1)

    def test_limit_tab_and_crlf_are_accepted(self):
        for pid, text in ((ID1, "가" * 4000), (ID2, "a\r\n\tb")):
            self.propose(pid, text=text)
            approval.approve(pid)
        self.assertEqual(rules.count_rules(), 2)

    def test_oversized_queue_file_is_not_read(self):
        queued = self.propose(ID1, padding="x" * 65536)
        with mock.patch.object(approval.json, "loads") as loads:
            with self.assertRaises(approval.ApprovalError):
                approval.approve(ID1)
        loads.assert_not_called()
        self.assertTrue(queued.exists())


class ReplayTest(ProfileCase):  # 지적 11
    def test_reapproving_a_committed_item_only_clears_queue(self):
        target = f"rules/{ID1}.md"
        for pid, proposal in ((ID1, {"text": "ONE"}),
                              (ID2, {"op": "replace", "text": "TWO", "target": target}),
                              (ID3, {"op": "remove", "target": target})):
            with self.subTest(pid=pid):
                queued = self.propose(pid, **proposal)
                saved = queued.read_bytes()
                approval.approve(pid)
                count = self.commits()
                queued.write_bytes(saved)  # 커밋 뒤 큐 삭제 전에 죽은 상태
                self.claude.unlink()  # sync도 못 한 상태
                self.assertIn(self.claude, approval.approve(pid))
                self.assertFalse(queued.exists())
                self.assertEqual(self.commits(), count)

    def test_same_id_with_other_text_is_not_a_replay(self):
        self.propose(ID1, text="ONE")
        approval.approve(ID1)
        queued = self.propose(ID1, text="OTHER")
        with self.assertRaises(approval.ApprovalError):
            approval.approve(ID1)
        self.assertTrue(queued.exists())


class AtomicWriteTest(ProfileCase):  # 지적 9 · 12 · 15
    def test_backup_keeps_first_original(self):
        self.write(self.claude, b"mine\n")
        sync.sync_all()
        atomic.write_atomic(self.claude, b"later\n")
        backup = self.claude.with_name(".CLAUDE.md.wisp-bak")
        self.assertEqual(backup.read_bytes(), b"mine\n")
        self.assertFalse(self.claude.with_name("CLAUDE.md.wisp-bak").exists())
        self.assertEqual(self.claude.read_bytes(), b"later\n")
        self.assertEqual(sorted(p.name for p in self.claude.parent.iterdir()),
                         [".CLAUDE.md.wisp-bak", "CLAUDE.md"])

    def test_failed_write_keeps_original_and_no_temp(self):
        self.write(self.claude, b"mine\n")
        with mock.patch.object(atomic.os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                atomic.write_atomic(self.claude, b"new\n", backup=False)
        self.assertEqual(self.claude.read_bytes(), b"mine\n")
        self.assertEqual([p.name for p in self.claude.parent.iterdir()], ["CLAUDE.md"])

    def test_temp_name_is_hidden_pid_and_left_nothing(self):  # 보안 F3 · F8
        seen = []
        real = os.replace
        with mock.patch.object(atomic.os, "replace", side_effect=lambda a, b: (seen.append(a.name), real(a, b))):
            atomic.write_atomic(self.claude, b"new\n", backup=False)
        self.assertEqual(seen, [f".CLAUDE.md.{os.getpid()}.wisp-tmp"])
        self.assertEqual([p.name for p in self.claude.parent.iterdir()], ["CLAUDE.md"])

    def test_preplanted_temp_hardlink_is_not_overwritten(self):  # 보안 F3
        self.write(self.claude, b"mine\n")
        victim = self.home / "victim.txt"
        victim.write_bytes(b"victim\n")
        planted = self.claude.with_name(f".CLAUDE.md.{os.getpid()}.wisp-tmp")
        os.link(victim, planted)
        with self.assertRaises(OSError):
            atomic.write_atomic(self.claude, b"new\n", backup=False)
        self.assertEqual(victim.read_bytes(), b"victim\n")
        self.assertEqual(self.claude.read_bytes(), b"mine\n")
        self.assertTrue(planted.exists())  # 이미 있는 임시 파일은 지우지 않는다

    def test_two_threads_never_mix_content(self):  # 보안 F8
        self.write(self.claude, b"mine\n")
        payloads = [b"A" * 200_000, b"B" * 200_000]

        def worker(data):
            for _ in range(20):
                try:
                    atomic.write_atomic(self.claude, data, backup=False)
                except OSError:  # 같은 임시 이름이 겹치면 실패한다. 섞어 쓰지는 않는다.
                    pass

        threads = [threading.Thread(target=worker, args=(d,)) for d in payloads]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertIn(self.claude.read_bytes(), payloads + [b"mine\n"])
        self.assertEqual([p.name for p in self.claude.parent.iterdir()], ["CLAUDE.md"])

    def test_hardlink_target_blocks_all_writes(self):
        self.write(self.codex, b"mine\n")
        other = self.home / "other.md"
        os.link(self.codex, other)
        with self.assertRaisesRegex(OSError, "하드링크"):
            sync.sync_all()
        self.assertFalse(self.claude.exists())
        self.assertEqual(os.stat(self.codex).st_nlink, 2)
        self.assertEqual(other.read_bytes(), b"mine\n")

    def test_readonly_second_target_blocks_first(self):
        self.write(self.codex, b"mine\n")
        os.chmod(self.codex, stat.S_IREAD)
        self.addCleanup(os.chmod, self.codex, stat.S_IREAD | stat.S_IWRITE)
        with self.assertRaises(PermissionError):
            sync.sync_all()
        self.assertFalse(self.claude.exists())


class ConfirmTest(ProfileCase):  # 원칙 6
    def run_cli(self, argv, answer):
        with mock.patch("builtins.input", return_value=answer), redirect_stdout(io.StringIO()) as out, \
                redirect_stderr(io.StringIO()):
            return cli.main(argv), out.getvalue()

    def test_sync_shows_diff_and_asks(self):
        self.write(self.claude, b"mine\n")
        code, out = self.run_cli(["sync"], "n")
        self.assertEqual(code, 1)
        self.assertIn(f"바꾼다: {self.claude}", out)
        self.assertIn("+<!-- BEGIN WISP -->", out)
        self.assertEqual(self.claude.read_bytes(), b"mine\n")
        self.assertFalse(self.codex.exists())
        self.assertEqual(self.run_cli(["sync"], "y")[0], 0)
        self.assertIn(b"BEGIN WISP", self.codex.read_bytes())
        code, out = self.run_cli(["sync"], "n")  # 바뀔 것이 없으면 묻지 않는다.
        self.assertEqual(code, 0)
        self.assertIn("바뀐 파일이 없다", out)

    def test_rollback_shows_subject_and_asks(self):
        self.propose(ID1)
        approval.approve(ID1)
        terminal = mock.Mock(isatty=mock.Mock(return_value=True))
        with mock.patch("sys.stdin", terminal):
            code, out = self.run_cli(["rollback"], "n")
            self.assertEqual(code, 1)
            self.assertIn(f"wisp approve {ID1}", out)
            self.assertEqual(rules.count_rules(), 1)
            self.assertEqual(self.run_cli(["rollback"], "y")[0], 0)
        self.assertEqual(rules.count_rules(), 0)


class PartialRemoveTest(ProfileCase):
    def test_broken_file_does_not_block_others(self):
        sync.sync_all()
        broken = region.BEGIN + b"\n"
        self.claude.write_bytes(broken)  # 첫 번째 대상이 깨져도 뒤의 파일은 지운다.
        with self.assertRaises(sync.RemoveError) as caught:
            sync.remove_all()
        self.assertEqual(caught.exception.changed, [self.codex])
        self.assertIn(str(self.claude), str(caught.exception))
        self.assertEqual(self.claude.read_bytes(), broken)
        self.assertNotIn(b"BEGIN WISP", self.codex.read_bytes())

    def test_uninstall_reports_only_broken_file(self):
        sync.sync_all()
        self.claude.write_bytes(region.BEGIN + b"\n")
        with mock.patch.object(install, "remove_from_path") as removed:
            _, _, errors = install.uninstall()
        removed.assert_not_called()
        self.assertEqual(len(errors), 1)
        self.assertNotIn(b"BEGIN WISP", self.codex.read_bytes())


if __name__ == "__main__":
    unittest.main()
