"""M1-a: 관리 구간 · profile · 렌더 · sync · 승인 · rollback. 모두 임시 HOME에서만 실행한다."""

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tests.home import isolate_home
from clew import __main__ as cli
from clew.core import approval, profile_repo, region, render, rollback, rules, sync
from clew.core.paths import AGENTS, agent_global_file, pending_dir, profile_dir

ID1 = "20261204T010000Z-aaaaaa"
ID2 = "20261204T020000Z-bbbbbb"


class HomeCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        isolate_home(self, self.home, self.home / "local")

    def propose(self, pid, op="append", text="답변은 존댓말로 쓴다.", target=None, **extra):
        pending_dir().mkdir(parents=True, exist_ok=True)
        data = {"v": 1, "id": pid, "kind": op,
                "payload": {"target": target or f"rules/{pid}.md", "op": op, "text": text}, **extra}
        path = pending_dir() / f"{pid}.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def commits(self):
        return len(profile_repo.run_git("log", "--format=%H").split())

    def commit_rule(self, name, data: bytes):
        (profile_dir() / "rules" / name).write_bytes(data)
        profile_repo.run_git("add", "--", f"rules/{name}")
        profile_repo.run_git("commit", "-q", "-m", "test rule")


class RegionTest(unittest.TestCase):
    SAMPLES = (b"", b"a\n", b"a", b"a\r\nb\r\n", b"a\r\nb", b"\xef\xbb\xbf", b"\xef\xbb\xbfa\n",
               "한글\n\n".encode(), b"a\n\n\n")

    def test_outside_bytes_unchanged_and_removal_restores(self):
        for original in self.SAMPLES:
            with self.subTest(original=original):
                applied = region.apply_region(original, "x\ny\n")
                self.assertTrue(applied.startswith(original))
                self.assertEqual(region.apply_region(applied, "x\ny\n"), applied)
                self.assertEqual(region.remove_region(applied), original)
                if b"\r\n" in original:
                    self.assertNotIn(b"\n", applied.replace(b"\r\n", b""))

    def test_replace_keeps_head_and_tail(self):
        head, tail = b"\xef\xbb\xbfhead\r\n", b"\r\ntail without newline"
        data = head + region.BEGIN + b"\r\nold\r\n" + region.END + tail
        new = region.apply_region(data, "new")
        self.assertEqual(new, head + region.BEGIN + b"\r\nnew\r\n" + region.END + tail)

    def test_broken_markers_and_unsafe_input_are_refused(self):
        b, e = region.BEGIN + b"\n", region.END + b"\n"
        for data in (b, e, b + e + b + e, e + b, b + b + e):
            with self.subTest(data=data):
                with self.assertRaises(region.RegionError):
                    region.apply_region(data, "x")
                with self.assertRaises(region.RegionError):
                    region.remove_region(data)
        for data, body in ((b"", "<!-- END CLEW -->"), (b"\xff\xfea\x00", "x"), ("한".encode("cp949"), "x")):
            with self.assertRaises(region.RegionError):
                region.apply_region(data, body)

    def test_inline_mention_is_not_a_marker(self):
        data = b"see `<!-- BEGIN CLEW -->` and `<!-- END CLEW -->`\n"
        self.assertEqual(region.remove_region(data), data)


class ProfileTest(HomeCase):
    def test_layout_count_rules_and_repeat_init(self):
        profile_repo.init_profile(["claude"])
        profile_repo.init_profile(["codex"])
        self.assertTrue((profile_dir() / "rules").is_dir())
        self.assertEqual(profile_repo.read_profile(), {"language": "ko", "agents": ["claude"]})
        self.assertEqual(self.commits(), 1)
        self.assertEqual(rules.count_rules(), 0)
        self.commit_rule(f"{ID1}.md", b"agents: all\n\nx\n")
        self.assertEqual(rules.count_rules(), 1)

    def test_identity_is_local_to_profile_repo_only(self):
        profile_repo.init_profile(["claude"])
        self.assertEqual(profile_repo.run_git("config", "--local", "user.name").strip(), "clew")
        self.assertEqual(profile_repo.run_git("config", "--local", "user.email").strip(), "clew@localhost")
        self.assertFalse((self.home / ".gitconfig").exists())

    def test_git_refuses_without_own_repo(self):
        profile_dir().mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.home)], check=True, capture_output=True)
        with self.assertRaises(profile_repo.GitError):
            profile_repo.run_git("log")

    def test_render_order_and_agent_scope(self):
        profile_repo.init_profile(["claude", "codex"])
        self.commit_rule(f"{ID2}.md", b"agents: all\n\nSECOND\n")
        self.commit_rule(f"{ID1}.md", b"agents: claude\r\n\r\nFIRST\r\n")
        text = render.render("claude")
        positions = [text.index(s) for s in ("## 핵심 규칙", "## Claude Code", "FIRST", "SECOND")]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual(text, render.render("claude"))
        self.assertNotIn("FIRST", render.render("codex"))
        self.assertNotIn("{language}", text)

    def test_rule_header_errors(self):
        for bad in ("", "x\n\ny", "agents: all\nbody", "agents: gpt\n\ny"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rules.parse_rule(bad)

    def test_rendered_size_under_antigravity_budget(self):
        for agent in AGENTS:
            self.assertLess(len(render.render(agent).encode()), 18_000)


class SyncTest(HomeCase):
    def test_sync_preserves_outside_bytes_and_creates_missing(self):
        profile_repo.init_profile(["claude", "codex"])
        claude = agent_global_file("claude")
        claude.parent.mkdir(parents=True)
        original = "\ufeff# 내 규칙\r\n마지막 줄".encode()
        claude.write_bytes(original)
        self.assertEqual(sync.sync_all(), [claude, agent_global_file("codex")])
        self.assertTrue(claude.read_bytes().startswith(original))
        self.assertEqual(sync.sync_all(), [])
        self.assertFalse(agent_global_file("antigravity").exists())
        sync.remove_all()
        self.assertEqual(claude.read_bytes(), original)

    def test_broken_marker_writes_nothing(self):
        profile_repo.init_profile(["claude", "codex"])
        codex = agent_global_file("codex")
        codex.parent.mkdir(parents=True)
        codex.write_bytes(region.BEGIN + b"\n")
        with self.assertRaises(region.RegionError):
            sync.sync_all()
        self.assertFalse(agent_global_file("claude").exists())
        self.assertEqual(codex.read_bytes(), region.BEGIN + b"\n")

    def test_command_reports_missing_profile(self):
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.main(["sync"]), 1)
        self.assertIn("clew init", err.getvalue())


class ApprovalTest(HomeCase):
    def setUp(self):
        super().setUp()
        profile_repo.init_profile(["claude"])
        self.agent_file = agent_global_file("claude")

    def rule(self, pid=ID1):
        return profile_dir() / "rules" / f"{pid}.md"

    def test_append_replace_remove(self):
        queued = self.propose(ID1, text="RULE-ONE")
        self.assertEqual(approval.approve(ID1), [self.agent_file])
        self.assertFalse(queued.exists())
        self.assertEqual(self.rule().read_bytes(), b"agents: all\n\nRULE-ONE\n")
        self.assertEqual(self.commits(), 2)
        self.assertIn(b"RULE-ONE", self.agent_file.read_bytes())
        self.propose(ID2, op="replace", text="RULE-TWO", target=f"rules/{ID1}.md")
        approval.approve(ID2)
        self.assertEqual(self.rule().read_bytes(), b"agents: all\n\nRULE-TWO\n")
        self.propose(ID2, op="remove", target=f"rules/{ID1}.md")
        approval.approve(ID2)
        self.assertFalse(self.rule().exists())
        self.assertNotIn(b"RULE-TWO", self.agent_file.read_bytes())

    def assert_rejected(self, pid, **proposal):
        queued = self.propose(pid, **proposal)
        with self.assertRaises(ValueError):
            approval.approve(pid)
        self.assertTrue(queued.exists())
        self.assertEqual(self.commits(), 1)
        self.assertFalse(self.agent_file.exists())

    def test_core_rule_target_is_refused_and_bytes_unchanged(self):
        core = render.CORE_FRAGMENTS / "00_protected.md"
        before = core.read_bytes()
        relative = os.path.relpath(core, profile_dir()) if core.drive == self.home.drive else "../../core.md"
        for op in ("append", "replace", "remove"):
            for target in (str(core), core.as_posix(), relative, f"rules/../{core.name}"):
                with self.subTest(op=op, target=target):
                    self.assert_rejected(ID1, op=op, target=target)
        self.assertEqual(core.read_bytes(), before)

    def test_bad_targets(self):
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_bytes(b"{}")
        for target in (f"../rules/{ID1}.md", f"rules/../../{ID1}.md", f"/rules/{ID1}.md",
                       f"C:/rules/{ID1}.md", f"C:rules/{ID1}.md", str(settings),
                       "../../.claude/settings.json", f"rules/{ID1}.md\n", "profile.json", 3):
            with self.subTest(target=target):
                self.assert_rejected(ID1, target=target or "x")
        self.assertEqual(settings.read_bytes(), b"{}")

    def test_bad_proposals(self):
        cases = {"marker": {"text": "a\n<!-- END CLEW -->"}, "empty": {"text": "  "},
                 "kind": {"kind": "remove"}, "version": {"v": 2},
                 "append-other-id": {"target": f"rules/{ID2}.md"},
                 "replace-missing": {"op": "replace"}, "remove-missing": {"op": "remove"}}
        for name, case in cases.items():
            with self.subTest(name):
                self.assert_rejected(ID1, **case)
        with self.assertRaises(approval.ApprovalError):
            approval.approve("../x")

    def test_existing_append_target(self):
        self.propose(ID1)
        approval.approve(ID1)
        self.propose(ID1, text="other")
        with self.assertRaises(approval.ApprovalError):
            approval.approve(ID1)

    @unittest.skipUnless(os.name == "nt", "정션은 Windows 전용")
    def test_junction_is_refused(self):
        outside = self.home / "outside"
        outside.mkdir()
        folder = profile_dir() / "rules"
        folder.rmdir()
        subprocess.run(["cmd", "/c", "mklink", "/J", str(folder), str(outside)],
                       check=True, capture_output=True)
        self.addCleanup(folder.rmdir)
        self.assert_rejected(ID1)
        self.assertEqual(list(outside.iterdir()), [])

    def test_commit_failure_restores_profile_and_skips_sync(self):
        self.propose(ID1, text="OLD")
        approval.approve(ID1)
        before = self.rule().read_bytes()
        queued = self.propose(ID2, op="replace", text="NEW", target=f"rules/{ID1}.md")
        real = approval.run_git

        def fail_commit(*args):
            if args[0] == "commit":
                raise profile_repo.GitError("boom")
            return real(*args)

        with mock.patch.object(approval, "run_git", fail_commit), \
                mock.patch.object(approval, "sync_all") as synced:
            with self.assertRaises(profile_repo.GitError):
                approval.approve(ID2)
        synced.assert_not_called()
        self.assertEqual(self.rule().read_bytes(), before)
        self.assertTrue(queued.exists())
        self.assertEqual(profile_repo.run_git("status", "--porcelain", "--", "rules"), "")

    def test_rollback_reverts_one_approval_at_a_time(self):
        self.propose(ID1, text="RULE-ONE")
        approval.approve(ID1)
        after_first = self.agent_file.read_bytes()
        self.propose(ID2, text="RULE-TWO")
        approval.approve(ID2)
        subject, changed = rollback.rollback()
        self.assertIn(ID2, subject)
        self.assertEqual(changed, [self.agent_file])
        self.assertEqual(self.agent_file.read_bytes(), after_first)
        terminal = mock.Mock(isatty=mock.Mock(return_value=True))
        with redirect_stdout(io.StringIO()) as out, mock.patch("sys.stdin", terminal), \
                mock.patch("builtins.input", return_value="y"):
            self.assertEqual(cli.main(["rollback"]), 0)
        self.assertIn(ID1, out.getvalue())
        self.assertEqual(rules.count_rules(), 0)
        self.assertNotIn(b"RULE-ONE", self.agent_file.read_bytes())
        with self.assertRaises(rollback.NothingToRollback):
            rollback.rollback()


if __name__ == "__main__":
    unittest.main()
