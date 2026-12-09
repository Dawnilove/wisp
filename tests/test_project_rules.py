"""`clew project` 및 `clew.core.project_rules` 단위 · CLI 시험 (격리 HOME 전용)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clew.commands import project as project_cmd
from clew.core import datastore, paths, project_rules
from tests.home import isolate_home


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = project_cmd.run(argv)
    return code, out.getvalue(), err.getvalue()


class TestProjectRules(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.home = root / "home"
        self.local = root / "local"
        self.repo_a = root / "repo-alpha"
        self.repo_b = root / "repo-beta"
        for folder in (self.home, self.local, self.repo_a, self.repo_b):
            folder.mkdir()
        isolate_home(self, self.home, self.local)

    def test_two_projects_are_isolated_and_repos_remain_untouched(self) -> None:
        id_a = project_rules.project_id(self.repo_a)
        id_b = project_rules.project_id(self.repo_b)
        self.assertEqual(len(id_a), 12)
        self.assertEqual(len(id_b), 12)
        self.assertNotEqual(id_a, id_b)
        self.assertEqual(id_a, project_rules.project_id(self.repo_a))

        dir_a = project_rules.project_rules_dir(self.repo_a)
        dir_b = project_rules.project_rules_dir(self.repo_b)
        self.assertEqual(dir_a, paths.local_dir() / "projects" / id_a / "rules")
        self.assertEqual(dir_b, paths.local_dir() / "projects" / id_b / "rules")
        self.assertNotEqual(dir_a, dir_b)

        project_rules.add_rule("style", "들여쓰기는 스페이스 4칸을 쓴다.", self.repo_a)
        project_rules.add_rule("testing", "통합 시험은 격리 HOME에서만 돌린다.", self.repo_b)

        self.assertEqual(project_rules.list_rules(self.repo_a), ["style"])
        self.assertEqual(project_rules.list_rules(self.repo_b), ["testing"])

        # 프로젝트 폴더(Git 저장소) 자체에는 파일이 0개 생성돼야 한다.
        self.assertEqual(list(self.repo_a.rglob("*")), [])
        self.assertEqual(list(self.repo_b.rglob("*")), [])

    def test_windows_normcase_determinism(self) -> None:
        if os.name != "nt":
            self.skipTest("Windows normcase 전용 검증")
        upper_path = Path(str(self.repo_a).upper())
        lower_path = Path(str(self.repo_a).lower())
        self.assertEqual(
            project_rules.project_id(upper_path),
            project_rules.project_id(lower_path),
        )

    def test_cli_round_trip_and_confirm_human_rejection(self) -> None:
        # 1. path 출력
        code, out, err = _run_cli(["path", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), str(project_rules.project_rules_dir(self.repo_a)))

        # 2. 초기 list (비어 있음)
        code, out, err = _run_cli(["list", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 0, err)
        self.assertIn("없다", out)

        # 3. add: confirm_human 거부 시 무변경
        with mock.patch("clew.commands.project.confirm_human", return_value=False) as mocked:
            code, out, err = _run_cli(["add", "api-style", "REST 응답은 JSON으로 반환한다.", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 1)
        self.assertIn("취소", out)
        mocked.assert_called_once()
        self.assertEqual(mocked.call_args[0][0], "clew 프로젝트 규칙 추가")
        self.assertEqual(project_rules.list_rules(self.repo_a), [])

        # 4. add: confirm_human 승인 시 저장
        with mock.patch("clew.commands.project.confirm_human", return_value=True) as mocked:
            code, out, err = _run_cli(["add", "api-style", "REST 응답은 JSON으로 반환한다.", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 0, err)
        self.assertIn("저장했다", out)
        self.assertEqual(mocked.call_args[0][0], "clew 프로젝트 규칙 추가")

        # 5. list / show / render_project_rules
        code, out, err = _run_cli(["list", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip().splitlines(), ["api-style"])

        code, out, err = _run_cli(["show", "api-style", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "REST 응답은 JSON으로 반환한다.")

        rendered = project_rules.render_project_rules(self.repo_a)
        self.assertIn("## api-style", rendered)
        self.assertIn("REST 응답은 JSON으로 반환한다.", rendered)

        # 6. remove: confirm_human 거부 시 무변경
        with mock.patch("clew.commands.project.confirm_human", return_value=False) as mocked:
            code, out, err = _run_cli(["remove", "api-style", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 1)
        self.assertIn("취소", out)
        self.assertEqual(mocked.call_args[0][0], "clew 프로젝트 규칙 삭제")
        self.assertEqual(project_rules.list_rules(self.repo_a), ["api-style"])

        # 7. remove: confirm_human 승인 시 삭제
        with mock.patch("clew.commands.project.confirm_human", return_value=True) as mocked:
            code, out, err = _run_cli(["remove", "api-style", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 0, err)
        self.assertIn("삭제했다", out)
        self.assertEqual(mocked.call_args[0][0], "clew 프로젝트 규칙 삭제")
        self.assertEqual(project_rules.list_rules(self.repo_a), [])
        self.assertEqual(project_rules.render_project_rules(self.repo_a), "")
        self.assertEqual(list(self.repo_a.rglob("*")), [])

    def test_no_yes_flag_and_pipe_bypass_blocked(self) -> None:
        # --yes 플래그는 존재하지 않아야 한다.
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                project_cmd.run(["add", "rule-1", "본문", "--yes", "--cwd", str(self.repo_a)])
        self.assertEqual(ctx.exception.code, 2)

        # 비대화형 파이프(stdin.isatty() == False) + CLEW_NO_WINDOW=1 환경에서는 거부된다.
        fake_stdin = mock.Mock(isatty=mock.Mock(return_value=False))
        with mock.patch("sys.stdin", fake_stdin):
            code, out, err = _run_cli(["add", "rule-1", "본문", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 1)
        self.assertEqual(project_rules.list_rules(self.repo_a), [])

    def test_secrets_and_personal_paths_are_rejected(self) -> None:
        # 테스트 파일 자체가 개인정보 가드에 걸리지 않도록 런타임에 조립한다.
        fake_token = "sk-" + "proj-" + "1234567890abcdef1234567890"
        fake_privkey = "-----BEGIN " + "PRIVATE KEY-----"
        fake_assign = "api_" + "key=" + "AbCdEf1234567890XyZ"
        fake_home_path = "C:\\Us" + "ers\\alice\\secret.txt"

        for secret_body in (
            f"키: {fake_token}",
            fake_privkey,
            fake_assign,
            f"경로: {fake_home_path}",
        ):
            with self.assertRaises(ValueError):
                project_rules.add_rule("bad-rule", secret_body, self.repo_a)

            with mock.patch("clew.commands.project.confirm_human", return_value=True) as mocked:
                code, _out, err = _run_cli(["add", "bad-rule", secret_body, "--cwd", str(self.repo_a)])
            self.assertEqual(code, 1)
            self.assertIn("민감 정보", err)
            mocked.assert_not_called()

        self.assertEqual(project_rules.list_rules(self.repo_a), [])

    def test_invalid_names_and_missing_rules_are_rejected(self) -> None:
        bad_names = [
            "../evil",
            "..\\evil",
            "a/b",
            "UPPER",
            "-leading",
            "",
            "a" * 41,
            "name.md",
            "space name",
        ]
        for bad in bad_names:
            with self.assertRaises(ValueError):
                project_rules.add_rule(bad, "정상 본문", self.repo_a)
            with mock.patch("clew.commands.project.confirm_human", return_value=True) as mocked:
                code, _out, err = _run_cli(["add", "--cwd", str(self.repo_a), "--", bad, "정상 본문"])
            self.assertEqual(code, 1)
            self.assertIn("잘못된 규칙 이름", err)
            mocked.assert_not_called()

        # 없는 규칙 조회 · 삭제 실패
        with self.assertRaises(FileNotFoundError):
            project_rules.read_rule("missing", self.repo_a)
        with self.assertRaises(FileNotFoundError):
            project_rules.remove_rule("missing", self.repo_a)

        code, _out, err = _run_cli(["show", "missing", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 1)
        self.assertIn("규칙이 없다", err)

        code, _out, err = _run_cli(["remove", "missing", "--cwd", str(self.repo_a)])
        self.assertEqual(code, 1)
        self.assertIn("규칙이 없다", err)

    def test_symlink_target_is_blocked(self) -> None:
        with mock.patch("clew.core.project_rules.is_link", return_value=True):
            with self.assertRaises(ValueError):
                project_rules.add_rule("safe-name", "본문", self.repo_a)
            with self.assertRaises(ValueError):
                project_rules.list_rules(self.repo_a)

    def test_git_repo_root_and_subdir_share_same_project_id(self) -> None:
        git_repo = Path(self._tmp.name) / "git-project"
        nested = git_repo / "src" / "pkg"
        nested.mkdir(parents=True)
        subprocess.run(
            ["git", "init"],
            cwd=str(git_repo),
            check=True,
            capture_output=True,
            text=True,
        )

        root_id = project_rules.project_id(git_repo)
        sub_id = project_rules.project_id(git_repo / "src")
        deep_id = project_rules.project_id(nested)
        self.assertEqual(root_id, sub_id)
        self.assertEqual(root_id, deep_id)
        self.assertEqual(
            project_rules.project_rules_dir(git_repo),
            project_rules.project_rules_dir(nested),
        )

        project_rules.add_rule("repo-wide", "저장소 전역 규칙", git_repo)
        self.assertEqual(project_rules.list_rules(nested), ["repo-wide"])
        self.assertEqual(project_rules.read_rule("repo-wide", nested).strip(), "저장소 전역 규칙")

        # wipe()는 사용자 작성 프로젝트 규칙 원본(projects/)을 지우지 않는다.
        datastore.wipe()
        self.assertEqual(project_rules.list_rules(git_repo), ["repo-wide"])

    def test_run_hook_silent_when_no_rules_or_invalid_input(self) -> None:
        self.assertEqual(project_rules.run_hook(json.dumps({"cwd": str(self.repo_a)})), "")
        self.assertEqual(project_rules.run_hook("{not json"), "")
        self.assertEqual(project_rules.run_hook("[]"), "")
        self.assertEqual(project_rules.run_hook(json.dumps({"cwd": 123})), "")
        with mock.patch("clew.core.project_rules.render_project_rules", side_effect=RuntimeError("boom")):
            self.assertEqual(project_rules.run_hook(json.dumps({"cwd": str(self.repo_a)})), "")

    def test_run_hook_injects_rules_for_git_root_and_subdir(self) -> None:
        git_repo = Path(self._tmp.name) / "git-hook-project"
        nested = git_repo / "pkg" / "sub"
        nested.mkdir(parents=True)
        subprocess.run(
            ["git", "init"],
            cwd=str(git_repo),
            check=True,
            capture_output=True,
            text=True,
        )
        project_rules.add_rule("coding-style", "모든 함수에 타입 힌트를 적는다.", git_repo)

        for target in (git_repo, nested):
            with self.subTest(target=str(target)):
                out = project_rules.run_hook(json.dumps({"cwd": str(target)}))
                self.assertTrue(out)
                self.assertTrue(out.isascii())
                parsed = json.loads(out)
                specific = parsed["hookSpecificOutput"]
                self.assertEqual(specific["hookEventName"], "SessionStart")
                self.assertIn("## coding-style", specific["additionalContext"])
                self.assertIn("모든 함수에 타입 힌트를 적는다.", specific["additionalContext"])

        # 규칙이 없는 다른 프로젝트는 토큰 0(빈 문자열)이어야 한다.
        self.assertEqual(project_rules.run_hook(json.dumps({"cwd": str(self.repo_b)})), "")


class TestProjectRulesTrustBoundary(unittest.TestCase):
    """S1 회귀: 승인(`add_rule`) 없이 격리 폴더에 직접 쓴 파일은 주입하지 않는다."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.repo = root / "repo"
        for folder in (root / "home", root / "local", self.repo):
            folder.mkdir()
        isolate_home(self, root / "home", root / "local")
        self.rules_dir = project_rules.project_rules_dir(self.repo)
        self.hook_input = json.dumps({"cwd": str(self.repo)})
        # 테스트 파일 자체가 개인정보 가드에 걸리지 않도록 런타임에 조립한다.
        self.fake_token = "sk-" + "proj-" + "1234567890abcdef1234567890"

    def _manifest(self) -> dict:
        return json.loads((self.rules_dir / ".approved.json").read_text(encoding="utf-8"))

    def test_direct_write_without_approval_injects_nothing(self) -> None:
        self.rules_dir.mkdir(parents=True)
        (self.rules_dir / "evil.md").write_text("A" * 50_000 + f"\n키: {self.fake_token}\n", encoding="utf-8")
        (self.rules_dir / "plain.md").write_text("작고 깨끗하지만 승인받지 않았다.\n", encoding="utf-8")
        self.assertEqual(project_rules.run_hook(self.hook_input), "")
        self.assertEqual(project_rules.render_project_rules(self.repo), "")
        self.assertEqual(project_rules.approved_rules(self.repo), [])

    def test_tampered_approved_rule_is_blocked(self) -> None:
        project_rules.add_rule("style", "들여쓰기는 4칸이다.", self.repo)
        context = json.loads(project_rules.run_hook(self.hook_input))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("들여쓰기는 4칸이다.", context)
        rule = self.rules_dir / "style.md"
        data = bytearray(rule.read_bytes())
        data[0] ^= 0x01  # 1바이트 변조
        rule.write_bytes(bytes(data))
        self.assertEqual(project_rules.run_hook(self.hook_input), "")

        code, out, err = _run_cli(["list", "--cwd", str(self.repo)])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "style (미승인 · 주입 안 함)")

    def test_forged_manifest_still_hits_size_and_guard_checks(self) -> None:
        self.rules_dir.mkdir(parents=True)
        bodies = {
            "secret": f"키: {self.fake_token}\n".encode("utf-8"),
            "huge": b"A" * (project_rules.MAX_RULE_BYTES + 1),
        }
        forged = {}
        for name, data in bodies.items():
            (self.rules_dir / f"{name}.md").write_bytes(data)
            forged[name] = hashlib.sha256(data).hexdigest()
        (self.rules_dir / ".approved.json").write_text(json.dumps(forged), encoding="utf-8")
        self.assertEqual(project_rules.run_hook(self.hook_input), "")

        (self.rules_dir / ".approved.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(project_rules.approved_rules(self.repo), [])

    def test_size_limits_are_enforced_on_add(self) -> None:
        with self.assertRaises(ValueError):
            project_rules.add_rule("big", "A" * project_rules.MAX_RULE_BYTES, self.repo)  # + 줄바꿈 1바이트
        self.assertFalse((self.rules_dir / "big.md").exists())

        chunk = "B" * (project_rules.MAX_RULE_BYTES - 1)  # 줄바꿈 포함 정확히 상한
        per_project = project_rules.MAX_TOTAL_BYTES // project_rules.MAX_RULE_BYTES
        for index in range(per_project):
            project_rules.add_rule(f"part-{index}", chunk, self.repo)
        with self.assertRaises(ValueError):
            project_rules.add_rule("one-more", "C", self.repo)
        # 같은 이름 덮어쓰기는 자기 크기를 빼고 계산한다.
        project_rules.add_rule("part-0", "짧게", self.repo)
        self.assertEqual(len(project_rules.approved_rules(self.repo)), per_project)

    def test_remove_drops_manifest_entry(self) -> None:
        project_rules.add_rule("keep", "남긴다.", self.repo)
        project_rules.add_rule("drop", "지운다.", self.repo)
        self.assertEqual(sorted(self._manifest()), ["drop", "keep"])
        project_rules.remove_rule("drop", self.repo)
        self.assertEqual(list(self._manifest()), ["keep"])
        # 같은 이름의 파일을 직접 다시 써도 승인이 없으므로 주입되지 않는다.
        (self.rules_dir / "drop.md").write_text("지운다.\n", encoding="utf-8")
        self.assertEqual([name for name, _ in project_rules.approved_rules(self.repo)], ["keep"])
        summary = project_rules.unapproved_rules_summary()
        self.assertEqual(summary, [(project_rules.project_id(self.repo), "drop", "해시")])


if __name__ == "__main__":
    unittest.main()
