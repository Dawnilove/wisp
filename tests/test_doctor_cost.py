"""M5-a: doctor 점검 표 · 경고 · cost · region_body · git_at. 임시 HOME만 쓴다."""

import json
import os
import subprocess
import unittest
from unittest import mock

from tests.test_install import TempHome
from wisp.commands import cost as cost_command
from wisp.commands import doctor as doctor_command
from wisp.commands import init
from wisp.core import cost, doctor, profile_repo, signal_store, state
from wisp.core.region import RegionError, region_body

_CLEAN = {"judged": True, "evolve_days": 3, "unused": [], "duplicates": []}


class Installed(TempHome):
    """claude · antigravity가 `init`까지 끝난 임시 HOME."""

    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()
        (self.home / ".gemini/config").mkdir(parents=True)
        code, output = self.call(init, "--yes")
        self.assertEqual(code, 0, output)
        state.set_consent("yes")  # `--yes`는 동의가 아니다. 미기록 경고가 다른 시험에 섞이지 않게 한다
        self.claude_md = self.home / ".claude/CLAUDE.md"
        self.candidates = dict(_CLEAN)
        patch = mock.patch.object(doctor.lifecycle, "candidates", lambda: self.candidates)
        patch.start()
        self.addCleanup(patch.stop)

    def doctor(self) -> tuple[int, str]:
        return self.call(doctor_command)


class DoctorProblemTest(Installed):
    def assert_problem(self, text: str, fix: str) -> str:
        code, output = self.doctor()
        self.assertEqual(code, 1, output)
        lines = output.splitlines()
        index = next(i for i, line in enumerate(lines) if line.startswith("문제: ") and text in line)
        self.assertIn(fix, lines[index + 1])
        return output

    def test_healthy(self):
        code, output = self.doctor()
        self.assertEqual(code, 0, output)
        self.assertIn("문제 없음", output)
        self.assertNotIn("경고: ", output)
        self.assertEqual((doctor.check(), doctor.warnings()), ([], []))

    def test_environment(self):
        with mock.patch.object(doctor, "git_problem", return_value="git을 실행하지 못했다"):
            self.assert_problem("git을 실행하지 못했다", "winget install Git.Git")

    def test_profile_repo_missing(self):
        (self.home / ".wisp/profile/.git").rename(self.home / ".wisp/profile/gone")
        output = self.assert_problem("profile 저장소가 없다", "wisp init")
        self.assertEqual(output.count("문제: "), 1, output)

    def test_profile_json_broken(self):
        (self.home / ".wisp/profile/profile.json").write_text("{oops", encoding="utf-8")
        output = self.assert_problem("profile.json이 깨졌다", "checkout HEAD -- profile.json")
        self.assertIn("diff HEAD -- profile.json", output)
        self.assertNotIn("고치는 명령: wisp init", output)

    def test_profile_json_invalid_value_guides_key_fix_not_checkout(self):
        (self.home / ".wisp/profile/profile.json").write_text(
            '{"language": "en", "agents": ["claude", "gemini"]}\n', encoding="utf-8"
        )
        output = self.assert_problem("profile.json 형식이 틀렸다", "오류가 가리키는 키를 고친다")
        self.assertNotIn("checkout HEAD", output)

    def test_init_profile_uses_write_atomic(self):
        (self.home / ".wisp/profile/profile.json").unlink()
        with mock.patch.object(profile_repo, "write_atomic", wraps=profile_repo.write_atomic) as atomic:
            profile_repo.init_profile(["claude"])
        self.assertGreaterEqual(atomic.call_count, 1)

    def test_salt_missing(self):
        (self.tmp / "local/wisp/state.json").write_text("{}", encoding="utf-8")
        self.assert_problem("salt가 없다", "wisp init")

    def test_hook_missing(self):
        (self.home / ".claude/settings.json").write_text("{}", encoding="utf-8")
        output = self.assert_problem("claude: wisp 훅 항목이 없다", "wisp init")
        self.assertNotIn("antigravity: wisp 훅 항목이 없다", output)

    def test_broken_marker(self):
        self.claude_md.write_text("<!-- BEGIN WISP -->\n", encoding="utf-8")
        output = self.assert_problem("마커가 깨졌다", f"{self.claude_md}에서 <!-- BEGIN WISP -->")
        self.assertEqual(output.count("문제: "), 1, output)

    def test_check_exception_becomes_a_problem(self):
        with mock.patch.object(signal_store, "span", side_effect=OSError("잠김")):
            self.assert_problem("점검 실패 (old_signals): 잠김", "wisp pending")
        with mock.patch.object(doctor, "plan_sync", side_effect=profile_repo.GitError("x")):
            self.assert_problem("점검 실패 (stale_regions): x", "wisp sync")


class DoctorWarningTest(Installed):
    def assert_warning(self, text: str, fix: str) -> str:
        code, output = self.doctor()
        self.assertEqual(code, 0, output)
        lines = output.splitlines()
        index = next(i for i, line in enumerate(lines) if line.startswith("경고: ") and text in line)
        self.assertIn(fix, lines[index + 1])
        return output

    def test_stale_region(self):
        self.claude_md.write_text("<!-- BEGIN WISP -->\nold\n<!-- END WISP -->\n", encoding="utf-8")
        self.assert_warning("관리 구간이 최신이 아니다", "wisp sync")

    def test_old_signal_is_one_line(self):
        for agent in ("claude", "codex"):
            record = {"v": 1, "ts": "2020-01-01T00:00:00Z", "agent": agent, "kind": "turn_end", "proj": "a"}
            signal_store.append(agent, [record])
        output = self.assert_warning("60일 지난 신호가 있다", "wisp pending")
        self.assertEqual(output.count("경고: "), 1, output)

    def test_paused(self):
        state.set_pause(True)
        self.assert_warning("수집이 멈춰 있다", "wisp privacy resume")

    def forget_consent(self) -> None:
        path = self.tmp / "local/wisp/state.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["consent"]
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_consent_unrecorded(self):
        self.forget_consent()
        output = self.assert_warning("동의 기록이 없어 수집하지 않는다", "wisp privacy consent")
        self.assertEqual(output.count("경고: "), 1, output)

    def test_consent_no_is_not_a_warning(self):
        state.set_consent("no")
        code, output = self.doctor()
        self.assertEqual(code, 0, output)
        self.assertNotIn("경고: ", output)

    def test_consent_comes_before_pause(self):
        self.forget_consent()
        state.set_pause(True)
        _, output = self.doctor()
        self.assertEqual(output.count("경고: "), 2, output)
        self.assertLess(output.index("동의 기록이 없어"), output.index("수집이 멈춰 있다"))

    def test_size(self):
        big = {"agent": "claude", "region_bytes": 18_001, "file_bytes": 18_001}
        with mock.patch.object(cost, "turn_costs", return_value=[big]):
            self.assert_warning("claude 관리 구간 18001바이트", "/evolve 또는 wisp rollback")

    def test_cleanup_candidates(self):
        self.candidates = {"judged": True, "evolve_days": 5, "unused": ["r1"], "duplicates": [["r2", "r3", 0.93]]}
        output = self.assert_warning("정리 후보: r1 60일 미사용", "/evolve")
        self.assertIn("경고: 정리 후보: r2 · r3 중복 (0.93)", output)

    def test_cleanup_deferred(self):
        self.candidates = _CLEAN | {"judged": False, "evolve_days": 2}
        with mock.patch.object(doctor.rules, "count_rules", return_value=1):
            self.assert_warning("정리 판정 보류: 최근 60일 /evolve 2일 (3일 미만)", "/evolve")

    def test_cleanup_deferred_hidden_without_rules(self):  # F5 4: 설치 직후 소음
        self.candidates = _CLEAN | {"judged": False, "evolve_days": 0}
        code, output = self.doctor()
        self.assertEqual(code, 0, output)
        self.assertNotIn("정리 판정 보류", output)


class CostTest(Installed):
    def test_estimate_tokens(self):
        self.assertEqual(cost.estimate_tokens(""), 0)
        self.assertEqual(cost.estimate_tokens("abcd" * 10), 10)
        self.assertEqual(cost.estimate_tokens("가나다"), 3)
        self.assertEqual(cost.estimate_tokens("abcde가"), 3)

    def test_synced_then_unsynced(self):
        costs = {c["agent"]: c for c in cost.turn_costs()}
        self.assertEqual(sorted(costs), ["antigravity", "claude"])
        synced = costs["claude"]
        self.assertTrue(synced["synced"])
        self.assertEqual(synced["file_bytes"], self.claude_md.stat().st_size)
        self.assertLess(synced["region_bytes"], synced["file_bytes"])

        self.claude_md.write_text("내 글\n", encoding="utf-8")
        unsynced = next(c for c in cost.turn_costs() if c["agent"] == "claude")
        self.assertFalse(unsynced["synced"])
        self.assertEqual(unsynced["region_bytes"], synced["region_bytes"])  # render 결과 = sync가 쓸 바이트
        code, output = self.call(cost_command)
        self.assertEqual(code, 0, output)
        claude = next(line for line in output.splitlines() if line.startswith("claude: "))
        self.assertTrue(claude.endswith("(sync 전)"), claude)
        total = sum(c["region_tokens"] for c in cost.turn_costs())
        self.assertIn(f"합계 (관리 구간): 약 {total}토큰/턴", output)

    def test_size_warning_boundaries(self):
        def warned(agent, region, whole):
            return len(cost.size_warnings([{"agent": agent, "region_bytes": region, "file_bytes": whole}]))

        self.assertEqual([warned("claude", n, n) for n in (17_999, 18_000, 18_001)], [0, 0, 1])
        self.assertEqual([warned("antigravity", 10, n) for n in (24_000, 24_001)], [0, 1])
        self.assertEqual(warned("claude", 10, 30_000), 0)
        self.assertEqual(warned("antigravity", 18_001, 24_001), 2)

    def test_command_prints_size_warning(self):
        self.claude_md.write_bytes(b"<!-- BEGIN WISP -->\n" + b"a" * 18_000 + b"\n<!-- END WISP -->\n")
        code, output = self.call(cost_command)
        self.assertEqual(code, 0, output)
        self.assertIn("경고: claude 관리 구간 18001바이트가 18,000바이트", output)

    def test_failures_exit_1(self):
        self.claude_md.write_text("<!-- END WISP -->\n", encoding="utf-8")
        with self.assertRaises(RegionError):
            cost.turn_costs()
        code, output = self.call(cost_command)
        self.assertEqual(code, 1)
        self.assertIn(str(self.claude_md), output)
        (self.home / ".wisp/profile/profile.json").unlink()
        code, output = self.call(cost_command)
        self.assertEqual(code, 1)
        self.assertIn("wisp init", output)


class RegionBodyTest(unittest.TestCase):
    def test_region_body(self):
        self.assertIsNone(region_body("본문만\n".encode()))
        self.assertEqual(region_body(b"x\n<!-- BEGIN WISP -->\na\nb\n<!-- END WISP -->\ny\n"), b"a\nb\n")
        self.assertEqual(region_body(b"<!-- BEGIN WISP --> \r\na\r\n<!-- END WISP -->"), b"a\r\n")
        self.assertEqual(region_body(b"\xef\xbb\xbf<!-- BEGIN WISP -->\n<!-- END WISP -->\n"), b"")
        with self.assertRaises(RegionError):
            region_body(b"<!-- BEGIN WISP -->\n")


class GitAtTest(TempHome):
    def test_environment_and_errors(self):
        profile_repo.git_at(self.tmp, "init", "-q", "repo")
        fake = {"GIT_DIR": str(self.tmp / "elsewhere"), "GIT_TERMINAL_PROMPT": "1"}
        with mock.patch.dict(os.environ, fake), mock.patch.object(subprocess, "run", wraps=subprocess.run) as run:
            top = profile_repo.git_at(self.tmp / "repo", "rev-parse", "--git-dir").strip()
        self.assertEqual(top, ".git")
        env = run.call_args.kwargs["env"]
        self.assertEqual((env.get("GIT_DIR"), env["GIT_TERMINAL_PROMPT"]), (None, "0"))
        with self.assertRaises(profile_repo.GitError):
            profile_repo.git_at(self.tmp / "repo", "rev-parse", "--verify", "HEAD")
        with self.assertRaisesRegex(profile_repo.GitError, "^git rev-parse 실패"):
            profile_repo.git_at(self.tmp / "repo", "-c", "a.b=c", "rev-parse", "--verify", "HEAD")
        for error in (OSError("없음"), subprocess.TimeoutExpired("git", 1)):
            with mock.patch.object(subprocess, "run", side_effect=error), self.assertRaises(profile_repo.GitError):
                profile_repo.git_at(self.tmp, "version")


if __name__ == "__main__":
    unittest.main()
