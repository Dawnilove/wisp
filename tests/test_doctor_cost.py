"""M5-a: doctor 점검 표 · 경고 · cost · region_body · git_at. 임시 HOME만 쓴다."""

import json
import os
import subprocess
import unittest
from unittest import mock

from tests.test_install import TempHome
from clew.commands import cost as cost_command
from clew.commands import doctor as doctor_command
from clew.commands import init
from clew.core import cost, doctor, profile_repo, project_rules, signal_store, state
from clew.core.region import RegionError, region_body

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
        (self.home / ".clew/profile/.git").rename(self.home / ".clew/profile/gone")
        output = self.assert_problem("profile 저장소가 없다", "clew init")
        self.assertEqual(output.count("문제: "), 1, output)

    def test_profile_json_broken(self):
        (self.home / ".clew/profile/profile.json").write_text("{oops", encoding="utf-8")
        output = self.assert_problem("profile.json이 깨졌다", "checkout HEAD -- profile.json")
        self.assertIn("diff HEAD -- profile.json", output)
        self.assertNotIn("고치는 명령: clew init", output)

    def test_profile_json_invalid_value_guides_key_fix_not_checkout(self):
        (self.home / ".clew/profile/profile.json").write_text(
            '{"language": "en", "agents": ["claude", "gemini"]}\n', encoding="utf-8"
        )
        output = self.assert_problem("profile.json 형식이 틀렸다", "오류가 가리키는 키를 고친다")
        self.assertNotIn("checkout HEAD", output)

    def test_init_profile_uses_write_atomic(self):
        (self.home / ".clew/profile/profile.json").unlink()
        with mock.patch.object(profile_repo, "write_atomic", wraps=profile_repo.write_atomic) as atomic:
            profile_repo.init_profile(["claude"])
        self.assertGreaterEqual(atomic.call_count, 1)

    def test_salt_missing(self):
        (self.tmp / "local/clew/state.json").write_text("{}", encoding="utf-8")
        self.assert_problem("salt가 없다", "clew init")

    def test_hook_missing(self):
        (self.home / ".claude/settings.json").write_text("{}", encoding="utf-8")
        output = self.assert_problem("claude: clew 훅 항목이 없다", "clew init")
        self.assertNotIn("antigravity: clew 훅 항목이 없다", output)

    def test_broken_marker(self):
        self.claude_md.write_text("<!-- BEGIN CLEW -->\n", encoding="utf-8")
        output = self.assert_problem("마커가 깨졌다", f"{self.claude_md}에서 <!-- BEGIN CLEW -->")
        self.assertEqual(output.count("문제: "), 1, output)

    def test_check_exception_becomes_a_problem(self):
        with mock.patch.object(signal_store, "span", side_effect=OSError("잠김")):
            self.assert_problem("점검 실패 (old_signals): 잠김", "clew pending")
        with mock.patch.object(doctor, "plan_sync", side_effect=profile_repo.GitError("x")):
            self.assert_problem("점검 실패 (stale_regions): x", "clew sync")


class DoctorWarningTest(Installed):
    def assert_warning(self, text: str, fix: str) -> str:
        code, output = self.doctor()
        self.assertEqual(code, 0, output)
        lines = output.splitlines()
        index = next(i for i, line in enumerate(lines) if line.startswith("경고: ") and text in line)
        self.assertIn(fix, lines[index + 1])
        return output

    def test_stale_region(self):
        self.claude_md.write_text("<!-- BEGIN CLEW -->\nold\n<!-- END CLEW -->\n", encoding="utf-8")
        self.assert_warning("관리 구간이 최신이 아니다", "clew sync")

    def test_old_signal_is_one_line(self):
        for agent in ("claude", "codex"):
            record = {"v": 1, "ts": "2020-01-01T00:00:00Z", "agent": agent, "kind": "turn_end", "proj": "a"}
            signal_store.append(agent, [record])
        output = self.assert_warning("60일 지난 신호가 있다", "clew pending")
        self.assertEqual(output.count("경고: "), 1, output)

    def test_paused(self):
        state.set_pause(True)
        self.assert_warning("수집이 멈춰 있다", "clew privacy resume")

    def forget_consent(self) -> None:
        path = self.tmp / "local/clew/state.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["consent"]
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_consent_unrecorded(self):
        self.forget_consent()
        output = self.assert_warning("동의 기록이 없어 수집하지 않는다", "clew privacy consent")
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
            self.assert_warning("claude 관리 구간 18001바이트", "/evolve 또는 clew rollback")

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

    def test_unapproved_project_rules_warning(self):
        project = self.tmp / "legacy-proj"
        project.mkdir()
        rules_dir = project_rules.project_rules_dir(project)
        rules_dir.mkdir(parents=True)
        (rules_dir / "legacy.md").write_text("승인 매니페스트 없는 기존 규칙\n", encoding="utf-8")

        self.assert_warning(
            "미승인 프로젝트 규칙 1개가 주입되지 않는다",
            "clew project list로 확인 후 clew project add로 다시 승인한다",
        )
        self.assertEqual(len(doctor.warnings()), 1)

        # 승인 뒤에는 경고가 사라진다.
        project_rules.add_rule("legacy", "승인 매니페스트 없는 기존 규칙", project)
        self.assertEqual(doctor.warnings(), [])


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
        self.claude_md.write_bytes(b"<!-- BEGIN CLEW -->\n" + b"a" * 18_000 + b"\n<!-- END CLEW -->\n")
        code, output = self.call(cost_command)
        self.assertEqual(code, 0, output)
        self.assertIn("경고: claude 관리 구간 18001바이트가 18,000바이트", output)

    def test_failures_exit_1(self):
        self.claude_md.write_text("<!-- END CLEW -->\n", encoding="utf-8")
        with self.assertRaises(RegionError):
            cost.turn_costs()
        code, output = self.call(cost_command)
        self.assertEqual(code, 1)
        self.assertIn(str(self.claude_md), output)
        (self.home / ".clew/profile/profile.json").unlink()
        code, output = self.call(cost_command)
        self.assertEqual(code, 1)
        self.assertIn("clew init", output)

    def test_cost_summary_and_detail_with_skills_and_agents(self):
        # claude에 스킬 1개(멀티라인 block scalar)와 에이전트 정의 1개 추가 (evolve는 init이 이미 설치)
        skill_dir = self.home / ".claude/skills/my-skill"
        skill_dir.mkdir(parents=True)
        skill_desc = "테스트 스킬 설명\n둘째 줄"
        (skill_dir / "SKILL.md").write_text(
            "---\nname: my-skill\ndescription: |\n  테스트 스킬 설명\n  둘째 줄\n---\n본문\n",
            encoding="utf-8",
        )
        agents_dir = self.home / ".claude/agents"
        agents_dir.mkdir(parents=True)
        agent_desc = "검토 전용 에이전트"
        (agents_dir / "reviewer.md").write_text(
            f"---\nname: reviewer\ndescription: {agent_desc}\n---\n본문\n",
            encoding="utf-8",
        )

        claude_desc = cost.skill_description_cost("claude")
        anti_desc = cost.skill_description_cost("antigravity")
        self.assertEqual(claude_desc["skill_count"], 2)  # evolve + my-skill
        self.assertEqual(claude_desc["agent_count"], 1)
        my_skill = next(s for s in claude_desc["skills"] if s["name"] == "my-skill")
        self.assertEqual(my_skill["bytes"], len(skill_desc.encode("utf-8")))
        self.assertEqual(my_skill["tokens"], cost.estimate_tokens(skill_desc))
        self.assertEqual(claude_desc["agent_bytes"], len(agent_desc.encode("utf-8")))
        self.assertEqual(claude_desc["agent_tokens"], cost.estimate_tokens(agent_desc))

        total_skills = claude_desc["skill_count"] + anti_desc["skill_count"]
        total_agents = claude_desc["agent_count"] + anti_desc["agent_count"]
        total_bytes = (
            claude_desc["skill_bytes"] + claude_desc["agent_bytes"]
            + anti_desc["skill_bytes"] + anti_desc["agent_bytes"]
        )
        total_tokens = (
            claude_desc["skill_tokens"] + claude_desc["agent_tokens"]
            + anti_desc["skill_tokens"] + anti_desc["agent_tokens"]
        )

        # 기본 `clew cost`: 요약만 출력하고 개별 [skill]/[agent] 줄은 숨긴다
        code, output = self.call(cost_command)
        self.assertEqual(code, 0, output)
        self.assertIn(
            f"스킬·에이전트 description: 스킬 {total_skills}개 · 에이전트 {total_agents}개"
            f" · {total_bytes}바이트 ≈ {total_tokens}토큰",
            output,
        )
        self.assertNotIn("[skill] my-skill:", output)
        self.assertNotIn("[agent] reviewer:", output)

        # `clew cost --detail`: 개별 스킬·에이전트 내역을 출력한다
        code, detail_out = self.call(cost_command, "--detail")
        self.assertEqual(code, 0, detail_out)
        self.assertIn(f"[skill] my-skill: {my_skill['bytes']}바이트 ≈ {my_skill['tokens']}토큰", detail_out)
        self.assertIn(
            f"[agent] reviewer: {claude_desc['agent_bytes']}바이트 ≈ {claude_desc['agent_tokens']}토큰",
            detail_out,
        )

    def test_cost_when_no_skills_or_agents(self):
        for path in (
            self.home / ".claude/skills/evolve/SKILL.md",
            self.home / ".gemini/config/skills/evolve/SKILL.md",
        ):
            if path.exists():
                path.unlink()
        code, output = self.call(cost_command)
        self.assertEqual(code, 0, output)
        self.assertNotIn("스킬·에이전트 description:", output)

        code, detail_out = self.call(cost_command, "--detail")
        self.assertEqual(code, 0, detail_out)
        self.assertIn("스킬·에이전트 description: 없음 (스킬 0개 · 에이전트 0개)", detail_out)

    def test_cost_includes_approved_project_rules_of_cwd(self):
        project = self.tmp / "proj"
        project.mkdir()
        previous = os.getcwd()
        os.chdir(project)
        self.addCleanup(os.chdir, previous)

        code, output = self.call(cost_command)
        self.assertEqual(code, 0, output)
        self.assertNotIn("프로젝트 규칙", output)  # 승인 규칙 0개면 기존 출력 그대로
        self.assertIn("한국어는 실제 BPE 토크나이저보다 약 20% 낮게", output)
        self.assertIn("tiktoken cl100k_base", output)

        body = "모든 함수에 타입 힌트를 적는다."
        project_rules.add_rule("style", body, project)
        (project_rules.project_rules_dir(project) / "rogue.md").write_text("승인 없음\n", encoding="utf-8")
        expected = cost.project_rules_cost(project)
        self.assertEqual(expected["count"], 1)  # 직접 쓴 rogue.md는 세지 않는다
        self.assertEqual(expected["bytes"], len((body + "\n").encode("utf-8")))
        self.assertEqual(expected["tokens"], cost.estimate_tokens(body + "\n"))

        code, output = self.call(cost_command)
        self.assertEqual(code, 0, output)
        self.assertIn(
            f"프로젝트 규칙 (현재 폴더, SessionStart): 1개 · {expected['bytes']}바이트 ≈ {expected['tokens']}토큰",
            output,
        )


class DescriptionCostTest(TempHome):
    def test_codex_toml_and_yaml_variants(self):
        # Codex 스킬 (~/.agents/skills/<name>/SKILL.md) — 따옴표 + folded(>)
        s1 = self.home / ".agents/skills/quoted"
        s1.mkdir(parents=True)
        (s1 / "SKILL.md").write_text('---\nname: quoted\ndescription: "hello world"\n---\n', encoding="utf-8")

        s2 = self.home / ".agents/skills/folded"
        s2.mkdir(parents=True)
        (s2 / "SKILL.md").write_text("---\nname: folded\ndescription: >-\n  first\n  second\n---\n", encoding="utf-8")

        # Codex 에이전트 (~/.codex/agents/*.toml)
        a_dir = self.home / ".codex/agents"
        a_dir.mkdir(parents=True)
        (a_dir / "builder.toml").write_text(
            '# clew-agent\nname = "builder"\ndescription = "구현 전담"\n',
            encoding="utf-8",
        )

        result = cost.skill_description_cost("codex")
        self.assertEqual(result["skill_count"], 2)
        self.assertEqual(result["agent_count"], 1)
        by_name = {s["name"]: s for s in result["skills"]}
        self.assertEqual(by_name["quoted"]["bytes"], len(b"hello world"))
        self.assertEqual(by_name["quoted"]["tokens"], cost.estimate_tokens("hello world"))
        self.assertEqual(by_name["folded"]["bytes"], len(b"first second"))
        self.assertEqual(by_name["folded"]["tokens"], cost.estimate_tokens("first second"))
        self.assertEqual(result["agent_bytes"], len("구현 전담".encode("utf-8")))
        self.assertEqual(result["agent_tokens"], cost.estimate_tokens("구현 전담"))

    def test_skips_broken_yaml_toml_encoding_and_links(self):
        skills = self.home / ".claude/skills"
        agents = self.home / ".codex/agents"
        skills.mkdir(parents=True)
        agents.mkdir(parents=True)

        # 정상 1개
        good = skills / "good"
        good.mkdir()
        (good / "SKILL.md").write_text("---\nname: good\ndescription: valid desc\n---\n", encoding="utf-8")

        # 깨진 YAML 4종: 닫힘 없음, 미닫힘 따옴표, 잘못된 키, 리스트 값
        bad_cases = {
            "unclosed-fm": "---\nname: x\ndescription: nope\n",
            "unclosed-quote": '---\nname: x\ndescription: "nope\n---\n',
            "bad-key": "---\ndescription: ok\n: [broken\n---\n",
            "list-desc": "---\ndescription:\n  - a\n  - b\n---\n",
            "no-desc": "---\nname: only-name\n---\n",
        }
        for name, content in bad_cases.items():
            folder = skills / name
            folder.mkdir()
            (folder / "SKILL.md").write_text(content, encoding="utf-8")

        # 인코딩 오류 (유효하지 않은 UTF-8)
        bad_enc = skills / "bad-encoding"
        bad_enc.mkdir()
        (bad_enc / "SKILL.md").write_bytes(b"---\ndescription: \xff\xfe\x00\n---\n")

        # 깨진 TOML + 문자열 아닌 TOML description
        (agents / "broken.toml").write_text('description = [oops\n', encoding="utf-8")
        (agents / "non_str.toml").write_text("description = 123\n", encoding="utf-8")

        # 링크(심볼릭 링크/정션) 건너뛰기: 실제 정션 또는 is_link 모의로 검증
        linked_target = self.tmp / "external-skill"
        linked_target.mkdir()
        (linked_target / "SKILL.md").write_text(
            "---\nname: ext\ndescription: should be skipped\n---\n",
            encoding="utf-8",
        )
        link_folder = skills / "linked"
        created_link = False
        try:
            os.symlink(linked_target, link_folder, target_is_directory=True)
            created_link = True
        except OSError:
            if os.name == "nt":
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_folder), str(linked_target)],
                    capture_output=True,
                )
                created_link = proc.returncode == 0

        res_claude = cost.skill_description_cost("claude")
        self.assertEqual(res_claude["skill_count"], 1)
        self.assertEqual([s["name"] for s in res_claude["skills"]], ["good"])
        if created_link:
            self.assertNotIn("linked", [s["name"] for s in res_claude["skills"]])

        # 파일 단위 링크도 건너뛰는지 검증
        real_is_link = cost.is_link
        good_file = good / "SKILL.md"
        with mock.patch.object(cost, "is_link", side_effect=lambda p: p == good_file or real_is_link(p)):
            self.assertEqual(cost.skill_description_cost("claude")["skill_count"], 0)

        res_codex = cost.skill_description_cost("codex")
        self.assertEqual(res_codex["agent_count"], 0)


class RegionBodyTest(unittest.TestCase):
    def test_region_body(self):
        self.assertIsNone(region_body("본문만\n".encode()))
        self.assertEqual(region_body(b"x\n<!-- BEGIN CLEW -->\na\nb\n<!-- END CLEW -->\ny\n"), b"a\nb\n")
        self.assertEqual(region_body(b"<!-- BEGIN CLEW --> \r\na\r\n<!-- END CLEW -->"), b"a\r\n")
        self.assertEqual(region_body(b"\xef\xbb\xbf<!-- BEGIN CLEW -->\n<!-- END CLEW -->\n"), b"")
        with self.assertRaises(RegionError):
            region_body(b"<!-- BEGIN CLEW -->\n")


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
