"""`clew init --main-agent` · `--role` · `build_roles_for_main` · `set_orca_roles` 시험. 임시 HOME만 쓴다."""

import unittest
from unittest import mock

from clew.commands import init
from clew.core import profile_repo, sync
from clew.core.paths import AGENTS, ORCA_ROLES, agent_global_file, profile_dir
from clew.core.region import BEGIN, END
from tests.test_install import TempHome


def _count_commits() -> int:
    return int(profile_repo.run_git("rev-list", "--count", "HEAD").strip())


class BuildRolesForMainTest(unittest.TestCase):
    def test_all_three_agents_match_spec(self):
        all_agents = list(AGENTS)
        self.assertEqual(
            profile_repo.build_roles_for_main("claude", all_agents),
            {
                "총괄": "Claude",
                "설계 · 조사": "Claude → Antigravity",
                "구현": "Claude → Codex",
                "리뷰 · 통합 검증": "Antigravity 또는 Codex (구현자 외)",
                "화면 검증": "Antigravity",
            },
        )
        self.assertEqual(
            profile_repo.build_roles_for_main("antigravity", all_agents),
            {
                "총괄": "Antigravity",
                "설계 · 조사": "Antigravity → Claude",
                "구현": "Antigravity → Codex → Claude",
                "리뷰 · 통합 검증": "Claude 또는 Codex (구현자 외)",
                "화면 검증": "Antigravity → Codex",
            },
        )
        self.assertEqual(
            profile_repo.build_roles_for_main("codex", all_agents),
            {
                "총괄": "Codex",
                "설계 · 조사": "Codex → Claude",
                "구현": "Codex → Claude",
                "리뷰 · 통합 검증": "Claude 또는 Antigravity (구현자 외)",
                "화면 검증": "Antigravity → Codex",
            },
        )

    def test_all_subsets_pass_check_orca_and_use_only_present_agents(self):
        labels = {"claude": "Claude", "codex": "Codex", "antigravity": "Antigravity"}
        subsets = [
            [],
            ["claude"],
            ["codex"],
            ["antigravity"],
            ["claude", "codex"],
            ["claude", "antigravity"],
            ["codex", "antigravity"],
            ["claude", "codex", "antigravity"],
        ]
        for main in AGENTS:
            for avail in subsets:
                with self.subTest(main=main, avail=avail):
                    roles = profile_repo.build_roles_for_main(main, avail)
                    self.assertEqual(tuple(roles.keys()), ORCA_ROLES)
                    profile_repo._check_orca({"roles": roles})
                    present = set(avail) | {main}
                    absent = set(AGENTS) - present
                    for value in roles.values():
                        for missing in absent:
                            self.assertNotIn(labels[missing], value)
                    if present == {main}:
                        for value in roles.values():
                            self.assertEqual(value, labels[main])

    def test_unknown_agent_rejected(self):
        with self.assertRaises(ValueError):
            profile_repo.build_roles_for_main("unknown", list(AGENTS))
        with self.assertRaises(ValueError):
            profile_repo.build_roles_for_main("claude", ["claude", "other"])


class SetOrcaRolesTest(TempHome):
    def test_set_orca_roles_commits_and_is_idempotent(self):
        profile_repo.init_profile(["claude", "codex"])
        vault = self.tmp / "vault"
        vault.mkdir()
        profile_repo.set_orca(str(vault))
        commits = _count_commits()

        roles = profile_repo.build_roles_for_main("claude", ["claude", "codex"])
        self.assertTrue(profile_repo.set_orca_roles(roles))
        self.assertEqual(_count_commits(), commits + 1)
        saved = profile_repo.read_profile()["orca"]
        self.assertEqual(saved["vault"], str(vault))
        self.assertEqual(saved["roles"], roles)

        self.assertFalse(profile_repo.set_orca_roles(roles))
        self.assertEqual(_count_commits(), commits + 1)

    def test_set_orca_roles_rejects_invalid_values(self):
        profile_repo.init_profile(["claude"])
        bad_cases = [
            {"없는역할": "Claude"},
            {"구현": ""},
            {"구현": "x" * 81},
            {"구현": "a\nb"},
            {"구현": "<!-- BEGIN CLEW -->"},
        ]
        for bad in bad_cases:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                profile_repo.set_orca_roles(bad)


class InitMainAgentTest(TempHome):
    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()
        (self.home / ".codex").mkdir()
        (self.home / ".gemini" / "config").mkdir(parents=True)

    def region_text(self, agent: str) -> str:
        data = agent_global_file(agent).read_bytes()
        return data[data.index(BEGIN) : data.index(END) + len(END)].decode("utf-8")

    def test_init_main_agent_claude_saves_roles_and_renders_all_globals(self):
        code, output = self.call(init, "--main-agent", "claude", "--yes")
        self.assertEqual(code, 0, output)
        expected = profile_repo.build_roles_for_main("claude", list(AGENTS))
        self.assertEqual(profile_repo.read_profile()["orca"]["roles"], expected)

        self.assertIn("orca 역할 배정표", output)
        self.assertIn("총괄: Claude", output)
        self.assertIn("배정표는 ~/.clew/profile/profile.json의 orca.roles", output)

        for agent in AGENTS:
            region = self.region_text(agent)
            self.assertIn("## Orca 협업", region)
            self.assertIn("사용자 역할 값", region)
            self.assertIn("총괄 = Claude", region)
            self.assertIn("설계 · 조사 = Claude → Antigravity", region)
            self.assertIn("구현 = Claude → Codex", region)
            self.assertIn("화면 검증 = Antigravity", region)

        commits = _count_commits()
        code2, output2 = self.call(init, "--main-agent", "claude", "--yes")
        self.assertEqual(code2, 0, output2)
        self.assertEqual(_count_commits(), commits)
        self.assertEqual(sync.plan().plans, [])

    def test_init_main_agent_antigravity_and_codex(self):
        for main, expected_head in (("antigravity", "총괄 = Antigravity"), ("codex", "총괄 = Codex")):
            with self.subTest(main=main):
                code, output = self.call(init, "--main-agent", main, "--yes")
                self.assertEqual(code, 0, output)
                expected = profile_repo.build_roles_for_main(main, list(AGENTS))
                self.assertEqual(profile_repo.read_profile()["orca"]["roles"], expected)
                for agent in AGENTS:
                    self.assertIn(expected_head, self.region_text(agent))

    def test_role_override_with_and_without_main_agent(self):
        code, output = self.call(init, "--main-agent", "claude", "--role", "구현=Codex", "--yes")
        self.assertEqual(code, 0, output)
        roles = profile_repo.read_profile()["orca"]["roles"]
        self.assertEqual(roles["구현"], "Codex")
        self.assertEqual(roles["총괄"], "Claude")
        self.assertEqual(roles["화면 검증"], "Antigravity")
        self.assertIn("구현 = Codex", self.region_text("claude"))

        code2, output2 = self.call(init, "--role", "화면 검증=Codex", "--yes")
        self.assertEqual(code2, 0, output2)
        roles2 = profile_repo.read_profile()["orca"]["roles"]
        self.assertEqual(roles2["구현"], "Codex")
        self.assertEqual(roles2["총괄"], "Claude")
        self.assertEqual(roles2["화면 검증"], "Codex")
        self.assertIn("화면 검증 = Codex", self.region_text("antigravity"))

    def test_invalid_role_rejected_before_writing_profile(self):
        bad_args = [
            ("--role", "없는역할=Codex"),
            ("--role", "구현=<!-- BEGIN CLEW -->"),
            ("--role", "구현=<!-- END CLEW -->"),
            ("--role", "구현"),
            ("--role", "구현="),
            ("--role", "구현=" + "x" * 81),
        ]
        for pair in bad_args:
            with self.subTest(pair=pair):
                code, output = self.call(init, "--main-agent", "claude", *pair, "--yes")
                self.assertEqual(code, 1, output)
                self.assertFalse((profile_dir() / ".git").exists(), "거부는 profile을 만들기 전에 일어나야 한다")

    def test_interactive_role_adjustment(self):
        stdin = mock.Mock(isatty=mock.Mock(return_value=True))
        # 세부 조정? y -> 총괄(Enter), 설계·조사(Enter), 구현(Codex), 리뷰·통합 검증(Enter), 화면 검증(Codex) -> 진행할까? y -> 동의? n
        answers = iter(["y", "", "", "Codex", "", "Codex", "y", "n"])
        with mock.patch("sys.stdin", stdin), mock.patch("builtins.input", side_effect=answers):
            code, output = self.call(init, "--main-agent", "claude")
        self.assertEqual(code, 0, output)
        roles = profile_repo.read_profile()["orca"]["roles"]
        self.assertEqual(roles["총괄"], "Claude")
        self.assertEqual(roles["구현"], "Codex")
        self.assertEqual(roles["화면 검증"], "Codex")
        self.assertIn("구현 = Codex", self.region_text("codex"))
        self.assertIn("화면 검증 = Codex", self.region_text("codex"))

    def test_interactive_decline_adjustment_keeps_defaults(self):
        stdin = mock.Mock(isatty=mock.Mock(return_value=True))
        answers = iter(["n", "y", "n"])
        with mock.patch("sys.stdin", stdin), mock.patch("builtins.input", side_effect=answers):
            code, output = self.call(init, "--main-agent", "claude")
        self.assertEqual(code, 0, output)
        expected = profile_repo.build_roles_for_main("claude", list(AGENTS))
        self.assertEqual(profile_repo.read_profile()["orca"]["roles"], expected)


if __name__ == "__main__":
    unittest.main()
