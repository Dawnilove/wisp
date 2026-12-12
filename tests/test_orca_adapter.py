"""Orca 어댑터(J5 해제): `orca` 키 · 렌더 · 볼트 sync · 제거 · doctor · cost · init 입구 검사. 임시 HOME만 쓴다."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests.test_install import TempHome
from clew.commands import doctor as doctor_command
from clew.commands import init, uninstall
from clew.commands import sync as sync_command
from clew.core import cost, doctor, install, profile_repo, render, sync
from clew.core.atomic import backup_path
from clew.core.paths import AGENTS, profile_dir
from clew.core.region import BEGIN, END

O1 = "## Orca 협업"
VAULT_HEAD = "## 볼트 규칙 (clew 양식)"
USER_TEXT = b"# my vault\r\nhand written\r\n"
RULE = ("0001.md", "agents: all\n\nPERSONAL RULE\n")


def _count_commits() -> int:
    return int(profile_repo.run_git("rev-list", "--count", "HEAD").strip())


class RenderTest(TempHome):
    def test_without_orca_key_nothing_changes(self):  # T-A1
        for agent in AGENTS:
            base = render.render(agent, rules=[])
            self.assertNotIn(O1, base)
            self.assertNotIn("[협업]", base)
            self.assertEqual(base, render.render(agent, rules=[], profile={}))
            self.assertEqual(base, render.render(agent, rules=[], profile={"agents": [agent], "extras": {}}))

    def test_orca_fragment_sits_between_adapter_and_rules(self):  # T-A2
        text = render.render("claude", rules=[RULE], profile={"orca": {}})
        positions = [text.index(s) for s in ("## 핵심 규칙", "## Claude Code", O1, "## 승인한 개인 규칙")]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn(VAULT_HEAD, text)
        self.assertNotIn("사용자 역할 값", text)

    def test_roles_render_only_given_keys_in_fixed_order(self):  # T-A3
        roles = {"구현": "Codex", "총괄": "Claude"}
        text = render.render("codex", rules=[], profile={"orca": {"roles": roles}})
        self.assertIn("사용자 역할 값 (core 기본값보다 앞, 프로젝트 `ROLES.md`보다 뒤): 총괄 = Claude; 구현 = Codex", text)
        self.assertEqual(text.count("사용자 역할 값"), 1)
        self.assertLess(text.index("## Orca 자동 컴팩트"), text.index(O1))
        self.assertLess(text.index(O1), text.index("사용자 역할 값"))
        self.assertNotIn("사용자 역할 값", render.render("codex", rules=[], profile={"orca": {"roles": {}}}))

    def test_auto_compact_section_is_orca_only(self):
        text = render.render("claude", rules=[], profile={"orca": {}})
        self.assertIn("## Orca 자동 컴팩트", text)
        self.assertIn('orca agent send orca_session_id:<자기 ID> "/compact"', text)
        self.assertNotIn("orca agent send orca_session_id", render.render("claude", rules=[]))

    def test_fragment_size_budget(self):  # R2: 매 턴 토큰
        grown = len(render.render("claude", rules=[], profile={"orca": {}}).encode()) - len(render.render("claude", rules=[]).encode())
        self.assertLess(grown, 2100)  # 협업 절 + 자동 컴팩트 절

    def test_vault_form_has_no_core_or_personal_text(self):
        body = render.render_vault()
        self.assertIn(VAULT_HEAD, body)
        self.assertNotIn("## 핵심 규칙", body)
        for fragment in (Path(__file__).resolve().parents[1] / "clew/adapters/orca").rglob("*.md"):
            text = fragment.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"Users\\|[A-Za-z]:\\|@[a-z0-9-]+\.[a-z]{2,}|20\d\d-\d\d-\d\d|claude-\w+-\d")


class ProfileTest(TempHome):
    def read(self, orca) -> dict:
        profile_repo.init_profile(["claude"])
        path = profile_dir() / "profile.json"
        path.write_text(json.dumps({"language": "ko", "agents": ["claude"], "orca": orca}), encoding="utf-8")
        return profile_repo.read_profile()

    def test_valid_shapes(self):
        self.assertEqual(self.read({})["orca"], {})
        absolute = str(self.tmp / "vault")
        orca = {"vault": absolute, "roles": {"총괄": "Claude", "설계 · 조사": "Antigravity → Claude"}}
        self.assertEqual(self.read(orca)["orca"], orca)

    def test_invalid_shapes_are_rejected(self):  # T-A4
        absolute = str(self.tmp / "vault")
        bad = [
            [], "x", {"vualt": absolute}, {"vault": "relative/vault"}, {"vault": ""}, {"vault": absolute + "\n"},
            {"vault": "x" * 501}, {"vault": 3}, {"roles": []}, {"roles": {"감독": "Claude"}},
            {"roles": {"구현": "a\nb"}}, {"roles": {"구현": ""}}, {"roles": {"구현": "x" * 81}},
            {"roles": {"구현": "<!-- BEGIN CLEW -->"}}, {"roles": {"구현": 3}},
        ]
        for orca in bad:
            with self.subTest(orca=orca), self.assertRaises(ValueError) as caught:
                self.read(orca)
            self.assertIn("orca", str(caught.exception))

    def test_error_message_names_the_key_path(self):
        with self.assertRaises(ValueError) as caught:
            self.read({"roles": {"구현": "a\nb"}})
        self.assertIn("orca.roles.구현", str(caught.exception))

    def test_unknown_top_level_keys_stay_allowed(self):  # W1의 `extras` 키가 거부되지 않는다
        profile_repo.init_profile(["claude"])
        path = profile_dir() / "profile.json"
        path.write_text(json.dumps({"agents": ["claude"], "extras": {"agents": True}}), encoding="utf-8")
        self.assertEqual(profile_repo.read_profile()["extras"], {"agents": True})

    def test_vault_equal_to_an_agent_global_file_is_rejected(self):  # M3
        for folder in (self.home / ".codex", self.home):  # `~/.codex/AGENTS.md`가 Codex 전역 파일이다
            folder.mkdir(exist_ok=True)
            with self.subTest(folder=folder.name), self.assertRaises(ValueError):
                self.read({"vault": str(folder)})


class OrcaCase(TempHome):
    """claude · codex가 있는 HOME에 `init --yes --orca-vault`까지 끝낸 상태."""

    def setUp(self):
        super().setUp()
        (self.home / ".claude").mkdir()
        (self.home / ".codex").mkdir()
        self.vault = self.tmp / "vault"
        self.vault.mkdir()
        self.vault_md = self.vault / "AGENTS.md"
        self.vault_md.write_bytes(USER_TEXT)
        self.claude_md = self.home / ".claude/CLAUDE.md"
        self.codex_md = self.home / ".codex/AGENTS.md"

    def init_orca(self, *extra: str) -> tuple[int, str]:
        return self.call(init, "--yes", "--orca-vault", str(self.vault), *extra)

    def run_sync(self) -> tuple[int, str]:
        return self.call(sync_command, "--yes")

    def set_profile(self, **changes) -> None:
        data = profile_repo.read_profile()
        data.update(changes)
        (profile_dir() / "profile.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def region(self, path: Path) -> str:
        data = path.read_bytes()
        return data[data.index(BEGIN) : data.index(END) + len(END)].decode("utf-8")


class VaultSyncTest(OrcaCase):
    def test_init_writes_orca_key_vault_region_and_global_fragments(self):  # T-A5
        code, output = self.init_orca()
        self.assertEqual(code, 0, output)
        self.assertEqual(profile_repo.read_profile()["orca"], {"vault": str(self.vault)})
        self.assertIn("@AGENTS.md", output)  # M6 안내
        data = self.vault_md.read_bytes()
        self.assertTrue(data.startswith(USER_TEXT))
        region = self.region(self.vault_md)
        self.assertIn(VAULT_HEAD, region)
        self.assertNotIn("## 핵심 규칙", region)
        self.assertEqual(data[len(USER_TEXT) :].decode().count("BEGIN CLEW"), 1)
        for path in (self.claude_md, self.codex_md):
            self.assertIn(O1, path.read_text(encoding="utf-8"))
        self.assertEqual(sync.recorded_vaults(), [self.vault_md])
        self.assertEqual(install.read_runtime()["vault_files"], [str(self.vault_md)])

    def test_second_run_is_a_noop(self):
        self.init_orca()
        before = self.vault_md.read_bytes()
        commits = _count_commits()
        self.assertEqual(self.init_orca()[0], 0)
        self.assertEqual(self.vault_md.read_bytes(), before)
        self.assertEqual(_count_commits(), commits)
        self.assertEqual(sync.plan().plans, [])

    def test_missing_vault_skips_only_the_vault(self):  # T-A6 · H1
        self.init_orca()
        (self.vault_md).unlink()
        self.vault_md.parent.rename(self.tmp / "moved")
        self.set_profile(language="en")  # 전역 파일도 바뀌게 한다
        found = sync.plan()
        self.assertEqual([path for path, _ in found.plans], [self.claude_md, self.codex_md])
        self.assertEqual(len(found.warnings), 1)
        self.assertIn("clew init --orca-vault", found.warnings[0])
        code, output = self.run_sync()
        self.assertEqual(code, 0, output)
        self.assertIn("경고: 볼트를 건너뛴다", output)
        self.assertNotIn("clew init`을 먼저", output)  # M2: 틀린 안내 없음
        self.assertIn("영어", self.claude_md.read_text(encoding="utf-8"))  # language=en이 전역 파일에 반영됐다
        self.assertEqual(install.read_runtime()["vault_files"], [str(self.vault_md)])  # 돌아오면 지울 수 있게 기록을 남긴다

    def test_broken_vault_marker_skips_only_the_vault(self):
        self.init_orca()
        self.vault_md.write_bytes(BEGIN + b"\n")
        found = sync.plan()
        self.assertEqual(found.plans, [])
        self.assertIn("관리 구간 마커가 깨졌다", found.warnings[0])

    def test_approve_path_survives_missing_vault(self):  # sync_all이 막히지 않는다
        self.init_orca()
        self.vault_md.parent.rename(self.tmp / "gone")
        self.set_profile(language="en")
        self.assertEqual(sync.sync_all(), [self.claude_md, self.codex_md])

    def test_path_change_removes_old_region_and_backup(self):  # H2
        self.init_orca()
        new = self.tmp / "vault2"
        new.mkdir()
        self.set_profile(orca={"vault": str(new)})
        preview = sync.plan()
        self.assertIn(self.vault_md, [path for path, _ in preview.plans])  # 옛 볼트에서 구간 제거를 미리 보인다
        code, output = self.run_sync()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.vault_md.read_bytes(), USER_TEXT)
        self.assertFalse(backup_path(self.vault_md).exists())
        self.assertIn(VAULT_HEAD, (new / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(sync.recorded_vaults(), [new / "AGENTS.md"])

    def test_deleting_the_orca_key_cleans_the_vault(self):  # H2
        self.init_orca()
        data = profile_repo.read_profile()
        del data["orca"]
        (profile_dir() / "profile.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.run_sync()[0], 0)
        self.assertEqual(self.vault_md.read_bytes(), USER_TEXT)
        self.assertNotIn(O1, self.claude_md.read_text(encoding="utf-8"))
        self.assertNotIn("vault_files", install.read_runtime())

    def test_vault_file_created_by_clew_is_deleted_on_path_change(self):
        self.vault_md.unlink()
        self.init_orca()
        self.assertTrue(self.vault_md.exists())
        new = self.tmp / "vault2"
        new.mkdir()
        self.set_profile(orca={"vault": str(new)})
        self.run_sync()
        self.assertFalse(self.vault_md.exists())
        self.assertFalse(backup_path(self.vault_md).exists())


class VaultRecheckTest(OrcaCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows 정션(mklink /J) 전용 테스트")
    def test_vault_turned_into_junction_is_skipped(self):  # 보안 L1 · L2
        self.init_orca()
        other = self.tmp / "other"
        other.mkdir()
        (other / "AGENTS.md").write_bytes(USER_TEXT)
        self.vault.rename(self.tmp / "moved")
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.vault), str(other)], check=True, capture_output=True)
        self.addCleanup(os.rmdir, self.vault)  # 정션만 지운다
        self.set_profile(language="en")
        found = sync.plan()
        self.assertEqual(len(found.warnings), 1)
        self.assertIn("링크", found.warnings[0])
        self.assertEqual(sync.sync_all(), [self.claude_md, self.codex_md])
        self.assertEqual([p.name for p in other.iterdir()], ["AGENTS.md"])
        self.assertEqual((other / "AGENTS.md").read_bytes(), USER_TEXT)

    def test_hand_edited_profile_pointing_into_clew_is_skipped(self):
        self.init_orca()
        self.set_profile(orca={"vault": str(profile_dir())})
        self.assertIn("볼트를 건너뛴다", " ".join(sync.plan().warnings))
        sync.sync_all()
        self.assertFalse((profile_dir() / "AGENTS.md").exists())

    def test_forged_record_is_ignored(self):  # 보안 L3 (S4 · S6b)
        self.init_orca()
        victim = self.tmp / "victim.md"
        victim.write_bytes(USER_TEXT)
        backup_path(victim).write_bytes(b"user backup")
        runtime = install.read_runtime()
        install.save_runtime(runtime | {"vault_files": [str(victim), "AGENTS.md", str(self.vault_md)]})
        self.assertEqual(sync.recorded_vaults(), [self.vault_md])
        code, output = self.call(uninstall, "--yes")
        self.assertEqual(code, 0, output)
        self.assertEqual(backup_path(victim).read_bytes(), b"user backup")

    def test_drive_root_is_rejected(self):  # 보안 L6
        with self.assertRaisesRegex(ValueError, "드라이브 루트"):
            profile_repo.check_vault_dir(self.tmp.anchor)


class VaultEntryTest(OrcaCase):
    def assert_rejected(self, value: str) -> None:  # T-A9
        code, output = self.call(init, "--yes", "--orca-vault", value)
        self.assertEqual(code, 1, output)
        self.assertFalse((profile_dir() / ".git").exists(), "거부는 profile을 만들기 전에 일어나야 한다")
        self.assertEqual(self.vault_md.read_bytes(), USER_TEXT)

    def test_rejections_write_nothing(self):
        self.assert_rejected("relative/vault")
        self.assert_rejected(str(self.tmp / "no-such-folder"))
        self.assert_rejected(str(self.home / ".codex"))  # 에이전트 전역 파일과 같다
        self.assert_rejected(str(self.home))
        self.assert_rejected(str(Path(__file__).resolve().parents[1]))  # 저장소 아래

    @unittest.skipUnless(os.name == "nt", "정션은 Windows 전용")
    def test_junction_is_rejected(self):
        link = self.tmp / "junction"
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(self.vault)], capture_output=True)
        if done.returncode:
            self.skipTest("정션을 만들 수 없다")
        self.assert_rejected(str(link))

    def test_one_commit_and_rerun_adds_none(self):
        self.assertEqual(self.init_orca()[0], 0)
        commits = _count_commits()
        self.init_orca()
        self.assertEqual(_count_commits(), commits)
        self.assertEqual(profile_repo.run_git("log", "-1", "--format=%s").strip(), "clew init: orca 설정")

    def test_orca_flag_alone_enables_fragment_without_vault(self):
        code, output = self.call(init, "--yes", "--orca")
        self.assertEqual(code, 0, output)
        self.assertEqual(profile_repo.read_profile()["orca"], {})
        self.assertIn(O1, self.claude_md.read_text(encoding="utf-8"))
        self.assertEqual(self.vault_md.read_bytes(), USER_TEXT)
        self.assertNotIn("vault_files", install.read_runtime())

    def test_init_without_orca_flags_keeps_old_behavior(self):
        self.assertEqual(self.call(init, "--yes")[0], 0)
        self.assertNotIn("orca", profile_repo.read_profile())
        self.assertNotIn(O1, self.claude_md.read_text(encoding="utf-8"))


class UninstallTest(OrcaCase):
    def uninstall(self) -> tuple[int, str]:
        return self.call(uninstall, "--yes")

    def test_removes_vault_region_and_backup_keeps_orca_key(self):  # T-A7 · J7
        self.init_orca()
        code, output = self.uninstall()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.vault_md.read_bytes(), USER_TEXT)
        self.assertFalse(backup_path(self.vault_md).exists())
        self.assertEqual(profile_repo.read_profile()["orca"], {"vault": str(self.vault)})
        self.assertNotIn("vault_files", install.read_runtime())

    def test_deletes_a_vault_file_clew_created(self):
        self.vault_md.unlink()
        self.init_orca()
        self.assertEqual(self.uninstall()[0], 0)
        self.assertFalse(self.vault_md.exists())
        self.assertFalse(backup_path(self.vault_md).exists())

    def test_broken_profile_still_cleans_the_vault(self):  # H2: profile이 아니라 기록을 본다
        self.init_orca()
        (profile_dir() / "profile.json").write_text("{broken", encoding="utf-8")
        code, output = self.uninstall()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.vault_md.read_bytes(), USER_TEXT)
        self.assertFalse(backup_path(self.vault_md).exists())

    def test_missing_vault_folder_warns_and_does_not_block(self):
        self.init_orca()
        self.vault.rename(self.tmp / "gone")
        changed, warnings, errors = install.uninstall()
        self.assertEqual(errors, [])
        self.assertTrue(any("볼트 폴더를 찾지 못해" in warning for warning in warnings), warnings)
        self.assertNotIn(O1, self.claude_md.read_text(encoding="utf-8") if self.claude_md.exists() else "")


class DoctorCostTest(OrcaCase):
    def setUp(self):
        super().setUp()
        from clew.core import state

        self.assertEqual(self.init_orca()[0], 0)
        state.set_consent("yes")

    def problems(self) -> list[str]:
        return [reason for reason, _ in doctor.check()]

    def test_healthy(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual([reason for reason, _ in doctor.warnings() if "관리 구간이 최신" in reason], [])

    def test_missing_vault_row_and_fix(self):  # T-A8
        self.vault.rename(self.tmp / "gone")
        rows = [(reason, fix) for reason, fix in doctor.check() if "볼트 폴더가 없다" in reason]
        self.assertEqual(len(rows), 1)
        self.assertIn("clew init --orca-vault", rows[0][1])
        self.assertFalse([r for r, _ in doctor.check() if "점검 실패" in r])  # L3: 겹치는 실패 행이 없다

    def test_broken_vault_marker_row(self):
        self.vault_md.write_bytes(END + b"\n" + BEGIN + b"\n")
        rows = [reason for reason in self.problems() if str(self.vault_md) in reason]
        self.assertEqual(len(rows), 1, self.problems())

    def test_stale_vault_region_is_a_warning(self):
        self.vault_md.write_bytes(USER_TEXT)
        self.assertTrue([r for r, _ in doctor.warnings() if str(self.vault_md) in r])

    def test_unsynced_cost_counts_the_orca_fragment(self):  # H3
        synced = {c["agent"]: c for c in cost.turn_costs()}["claude"]
        self.claude_md.write_text("내 글\n", encoding="utf-8")
        unsynced = {c["agent"]: c for c in cost.turn_costs()}["claude"]
        self.assertFalse(unsynced["synced"])
        self.assertEqual(unsynced["region_bytes"], synced["region_bytes"])
        profile_dir_json = profile_dir() / "profile.json"
        data = json.loads(profile_dir_json.read_text(encoding="utf-8"))
        del data["orca"]
        profile_dir_json.write_text(json.dumps(data), encoding="utf-8")
        without = {c["agent"]: c for c in cost.turn_costs()}["claude"]
        self.assertGreater(unsynced["region_bytes"], without["region_bytes"])

    def test_doctor_command_exit_code(self):
        code, output = self.call(doctor_command)
        self.assertEqual(code, 0, output)


if __name__ == "__main__":
    unittest.main()
