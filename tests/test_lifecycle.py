"""M5-b: `rule_use.json` · 미사용 · 중복 · `evolve`의 `cleanup`과 `used`. 임시 HOME에서만 실행한다."""

import json
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from tests.test_evolve import APPEND, EvolveHome
from tests.test_pending import NOW
from wisp.core import cost, evolve, lifecycle, paths, profile_repo
from wisp.core.paths import inbox_dir, profile_dir

OLD = "20260901T000000Z-aaaaaa"  # NOW(2026-12-04)보다 60일 넘게 전
OLD2 = "20260901T000000Z-bbbbbb"
TODAY = NOW.date().isoformat()


def day(back: int) -> str:
    return (NOW.date() - timedelta(days=back)).isoformat()


class LifecycleHome(EvolveHome):
    def add(self, rule_id, body, agents="all"):
        (profile_dir() / "rules" / f"{rule_id}.md").write_text(f"agents: {agents}\n\n{body}\n", encoding="utf-8")
        profile_repo.run_git("add", "--", f"rules/{rule_id}.md")
        profile_repo.run_git("commit", "-q", "-m", "rule")

    def store(self, days=(), used=None):
        path = paths.rule_use_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"v": 1, "evolve_days": list(days), "used": used or {}}), encoding="utf-8")

    def stored(self) -> dict:
        return json.loads(paths.rule_use_file().read_text(encoding="utf-8"))


class RecordTest(LifecycleHome):
    def test_format_and_pruning(self):
        self.add(OLD, "커밋 전에 시험한다")
        gone = "20260901T000000Z-cccccc"
        self.store([day(61), day(60), day(1), day(1), "깨짐"], {gone: day(1), OLD: day(50)})
        count = lifecycle.record([OLD, OLD, gone], NOW)
        self.assertEqual(count, 1)
        self.assertEqual(self.stored(), {"v": 1, "evolve_days": [day(60), day(1), TODAY], "used": {OLD: TODAY}})
        self.assertEqual(list(paths.rule_use_file().parent.glob("*.tmp")), [])

    def test_uncommitted_rule_is_not_recorded(self):
        (profile_dir() / "rules" / f"{OLD}.md").write_text("agents: all\n\n미승인\n", encoding="utf-8")
        self.assertEqual(lifecycle.record([OLD], NOW), 0)
        self.assertEqual(self.stored()["used"], {})

    def test_broken_file_is_empty(self):
        paths.rule_use_file().parent.mkdir(parents=True, exist_ok=True)
        for raw in (b"{", b"\xff", b"[]", b'{"v": 2}', b'{"v": 1, "evolve_days": 3, "used": []}', b"[" * 60000):
            with self.subTest(raw=raw[:30]):
                paths.rule_use_file().write_bytes(raw)
                self.assertEqual(lifecycle.use_summary(), (0, 0))
                self.assertEqual(lifecycle.candidates(NOW)["evolve_days"], 0)
        lifecycle.record([], NOW)
        self.assertEqual(self.stored()["evolve_days"], [TODAY])


class UnusedTest(LifecycleHome):
    def unused(self, days, used=None) -> list:
        self.store(days, used)
        return lifecycle.candidates(NOW)["unused"]

    def test_three_evolve_days_boundary(self):
        self.add(OLD, "규칙")
        self.store([day(1), day(2)])
        found = lifecycle.candidates(NOW)
        self.assertEqual((found["judged"], found["evolve_days"], found["unused"]), (False, 2, []))
        self.assertEqual(self.unused([day(1), day(2), day(60)]), [OLD])
        self.assertEqual(self.unused([day(1), day(2), day(61)]), [])

    def test_used_date_boundary(self):
        self.add(OLD, "규칙")
        days = [day(1), day(2), day(3)]
        self.assertEqual(self.unused(days, {OLD: day(60)}), [])
        self.assertEqual(self.unused(days, {OLD: day(61)}), [OLD])

    def test_rule_age_boundary(self):
        exact = (NOW - timedelta(days=60)).strftime("%Y%m%dT%H%M%SZ") + "-aaaaaa"
        older = (NOW - timedelta(days=60, seconds=1)).strftime("%Y%m%dT%H%M%SZ") + "-bbbbbb"
        self.add(exact, "하나")
        self.add(older, "전혀 다른 둘째 규칙 본문")
        self.assertEqual(self.unused([day(1), day(2), day(3)]), [older])


class DuplicateTest(LifecycleHome):
    def duplicates(self, first, second, agents=("all", "all")) -> list:
        self.add(OLD, first, agents[0])
        self.add(OLD2, second, agents[1])
        return lifecycle.candidates(NOW)["duplicates"]

    def test_threshold_exact(self):  # 같은 글자 9개 / 10자씩 = 0.9
        self.assertEqual(self.duplicates("abcdefghij", "abcdefghix"), [[OLD, OLD2, 0.9]])

    def test_below_threshold(self):  # 0.8
        self.assertEqual(self.duplicates("abcdefghij", "abcdefghxy"), [])

    def test_normalized(self):
        self.assertEqual(self.duplicates("Run  TESTS, then commit.", "run tests then\ncommit!"), [[OLD, OLD2, 1.0]])

    def test_disjoint_agents_excluded(self):
        self.assertEqual(self.duplicates("같은 본문", "같은 본문", ("claude", "codex")), [])


class EvolveTest(LifecycleHome):
    def input_data(self) -> dict:
        return json.loads(evolve.prepare("claude", NOW).split("## 입력\n\n", 1)[1])

    def test_prepare_has_cleanup(self):
        self.add(OLD, "같은 본문")
        self.add(OLD2, "같은 본문")
        self.store([day(1), day(2), day(3)])
        big = {"agent": "claude", "region_bytes": cost.WARN_BYTES + 1, "file_bytes": 0}
        with mock.patch.object(cost, "turn_costs", return_value=[big]):
            cleanup = self.input_data()["cleanup"]
        self.assertEqual(cleanup, {
            "judged": True, "evolve_days": 3, "unused": [OLD, OLD2],
            "duplicates": [[OLD, OLD2, 1.0]], "over_budget": ["claude"]})
        with mock.patch.object(cost, "turn_costs", side_effect=FileNotFoundError):
            self.assertEqual(self.input_data()["cleanup"]["over_budget"], [])

    def submit_raw(self, data) -> list[str]:
        inbox_dir().mkdir(parents=True, exist_ok=True)
        path = inbox_dir() / "a.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return evolve.submit(path, "claude", NOW)

    def test_submit_records_used_with_zero_proposals(self):
        self.add(OLD, "규칙")
        lines = self.submit_raw({"v": 1, "proposals": [], "used": [OLD, "잘못된 id"]})
        self.assertEqual(lines, ["사용 기록: 규칙 1개", "대기 0건"])
        self.assertEqual(self.stored()["used"], {OLD: TODAY})

    def test_record_failure_keeps_result(self):
        with mock.patch.object(lifecycle, "record", side_effect=PermissionError("잠김")):
            lines = self.submit_raw({"v": 1, "proposals": [APPEND]})
        self.assertTrue(lines[0].startswith("저장: "))
        self.assertEqual(lines[1:], ["경고: 사용 기록을 쓰지 못했다: 잠김", "대기 1건"])

    def test_instructions(self):
        text = (Path(evolve.__file__).with_name("evolve_instructions.md")).read_text(encoding="utf-8")
        for phrase in ('"used": [', "0건이어도", "현재 규칙끼리 상충하거나 `cleanup` 후보가 있으면",
                       "병합은 `replace` 1건 + `remove` 건"):
            self.assertIn(phrase, text)
        self.assertNotIn("파일을 쓰지 말고", text)


if __name__ == "__main__":
    unittest.main()
