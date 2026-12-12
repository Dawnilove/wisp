"""M5-a: `clew update`. 출처는 임시 폴더의 bare 저장소뿐이고 `socket`을 막은 채로 돈다."""

import socket
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests.test_install import TempHome
from clew.commands import update as update_command
from clew.core import profile_repo, update
from clew.core.profile_repo import git_at

_IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false")


class UpdateTest(TempHome):
    def setUp(self):
        super().setUp()
        blocked = mock.patch.object(socket, "socket", side_effect=AssertionError("네트워크 금지"))
        blocked.start()
        self.addCleanup(blocked.stop)

        self.seed = self.tmp / "seed"
        self.upstream = self.tmp / "up.git"
        self.repo = self.tmp / "repo"
        git_at(self.tmp, "init", "-q", "-b", "main", str(self.seed))
        git_at(self.seed, "config", "core.autocrlf", "false")
        self.commit(self.seed, "README.md", "1\n", "처음")
        git_at(self.tmp, "clone", "-q", "--bare", str(self.seed), str(self.upstream))
        git_at(self.tmp, "clone", "-q", "-c", "core.autocrlf=false", str(self.upstream), str(self.repo))
        url = git_at(self.repo, "remote", "get-url", "origin").strip()
        assert Path(url).resolve() == self.upstream, "출처가 로컬이 아니면 시험을 멈춘다"
        root = mock.patch.object(update, "repo_root", return_value=self.repo)
        root.start()
        self.addCleanup(root.stop)

        self.syncs = []
        self.sync_code = 0
        real = subprocess.run

        def run(command, **kwargs):
            if command[0] != sys.executable:
                return real(command, **kwargs)
            self.syncs.append((command[1:], kwargs.get("cwd")))
            return subprocess.CompletedProcess(command, self.sync_code)

        patch = mock.patch.object(subprocess, "run", run)
        patch.start()
        self.addCleanup(patch.stop)

    def commit(self, folder: Path, name: str, text: str, message: str) -> None:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        git_at(folder, "add", "--", name)
        git_at(folder, *_IDENTITY, "commit", "-q", "-m", message)

    def publish(self, name: str, text: str = "new\n", message: str = "새 커밋") -> None:
        self.commit(self.seed, name, text, message)
        git_at(self.upstream, "fetch", "-q", str(self.seed), "main:main")

    def head(self) -> str:
        return git_at(self.repo, "rev-parse", "HEAD").strip()

    def assert_refused(self, reason: str) -> None:
        before = self.head()
        code, output = self.call(update_command, "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn(reason, output)
        self.assertEqual((self.head(), self.syncs), (before, []))

    def test_fast_forward_keeps_profile(self):
        profile_repo.init_profile(["claude"])
        profile = self.home / ".clew/profile"

        def snapshot():
            files = {p: p.read_bytes() for p in profile.rglob("*") if p.is_file() and ".git" not in p.parts}
            return files, profile_repo.run_git("log", "--format=%H")

        before, old = snapshot(), self.head()
        self.publish("clew/core/fragments/10_work.md", message="조각 변경")
        self.publish("clew/adapters/claude/evolve/SKILL.md", message="스킬 변경")
        code, output = self.call(update_command, "--yes")
        self.assertEqual(code, 0, output)
        for text in ("조각 변경", "스킬 변경", "2 files changed", "관리 구간 조각이 바뀐다", "스킬 원본이 바뀐다",
                     "`clew init`을 다시 실행해", f'git -C "{self.repo}" reset --keep {old} 뒤 clew sync'):
            self.assertIn(text, output)
        self.assertEqual(self.head(), git_at(self.upstream, "rev-parse", "main").strip())
        self.assertEqual(self.syncs, [(["-m", "clew", "sync", "--yes"], self.repo)])
        self.assertEqual(snapshot(), before)

    def test_change_flags(self):
        for name, expected in (
            ("clew/adapters/codex/10_codex.md", (True, False)),
            ("clew/adapters/orca/vault/10_vault.md", (True, False)),  # 볼트 조각도 sync 안내 대상
            ("clew/adapters/codex/evolve/agents/openai.yaml", (False, True)),
            ("clew/adapters/codex/clew.rules", (False, True)),
            ("clew/agents/relay-build.md", (False, True)),
            ("docs/a.md", (False, False)),
            # 선택 훅 모듈은 훅 command가 저장소 파일을 가리키므로 재설치 안내(`init` 다시 실행)가 필요 없다
            ("clew/core/reply_guard.py", (False, False)),
            ("clew/core/compact_handoff.py", (False, False)),
        ):
            with self.subTest(name=name):
                self.publish(name)
                info = update.check()
                self.assertEqual((info["fragments"], info["skills"]), expected)
                update.apply(info)

    def test_up_to_date(self):
        code, output = self.call(update_command)
        self.assertEqual((code, output.strip()), (0, "최신이다"))
        self.assertEqual(self.syncs, [])

    def test_cancel(self):
        self.publish("a.txt")
        before = self.head()
        with mock.patch("builtins.input", return_value="n"):
            code, output = self.call(update_command)
        self.assertEqual(code, 1, output)
        self.assertEqual((self.head(), self.syncs), (before, []))

    def test_confirmed_without_yes_lets_sync_ask(self):
        self.publish("a.txt")
        with mock.patch("builtins.input", return_value="y"):
            code, output = self.call(update_command)
        self.assertEqual(code, 0, output)
        self.assertEqual(self.syncs, [(["-m", "clew", "sync"], self.repo)])

    def test_sync_failure(self):
        self.publish("a.txt")
        self.sync_code = 1
        code, output = self.call(update_command, "--yes")
        self.assertEqual(code, 1, output)
        self.assertIn("코드는 갱신됨 · 반영 실패: clew sync를 실행한다", output)
        self.assertIn("reset --keep", output)
        self.assertTrue((self.repo / "a.txt").exists())

    def test_local_change_refused(self):
        self.publish("a.txt")
        (self.repo / "README.md").write_text("mine\n", encoding="utf-8")
        self.assert_refused("커밋하지 않은 변경")

    def test_local_commit_refused(self):
        self.commit(self.repo, "mine.txt", "m\n", "내 커밋")
        self.assert_refused("fast-forward가 아니다")  # 업스트림이 그대로여도 거부
        self.publish("a.txt")
        self.assert_refused("fast-forward가 아니다")

    def test_no_upstream_refused(self):
        git_at(self.repo, "branch", "--unset-upstream")
        self.assert_refused("업스트림이 없다")

    def test_detached_refused(self):
        git_at(self.repo, "checkout", "-q", "--detach")
        self.assert_refused("detached")

    def test_fetch_failure(self):
        git_at(self.repo, "remote", "set-url", "origin", str(self.tmp / "gone.git"))
        self.assert_refused("fetch 실패")

    def test_not_a_repository(self):
        with mock.patch.object(update, "repo_root", return_value=self.home):
            with self.assertRaisesRegex(update.UpdateError, "git 저장소가 아니다"):
                update.check()

    def test_head_moved_after_preview(self):
        self.publish("a.txt")
        info = update.check()
        self.commit(self.repo, "mine.txt", "m\n", "내 커밋")
        with self.assertRaisesRegex(update.UpdateError, "HEAD가 바뀌었다"):
            update.apply(info)

    def test_ignored_file_not_overwritten(self):
        exclude = self.repo / ".git" / "info" / "exclude"
        exclude.write_text("secret.local\n", encoding="utf-8")
        mine = self.repo / "secret.local"
        mine.write_text("내 파일\n", encoding="utf-8")
        self.publish("secret.local", "새 릴리스\n", "무시 파일 추적")
        info = update.check()
        with self.assertRaisesRegex(update.UpdateError, "secret.local"):
            update.apply(info)
        self.assertEqual(mine.read_text(encoding="utf-8"), "내 파일\n")


if __name__ == "__main__":
    unittest.main()
