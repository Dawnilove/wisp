"""signal · signal_store · privacy · state 시험. 임시 HOME · LOCALAPPDATA만 쓴다.

개인정보 샘플은 pre-commit 가드에 걸리지 않게 실행 중에 조립한다.
"""

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from tests.home import isolate_home
from wisp.core import paths, privacy, signal, signal_store, state

NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)
SALT = "0123456789abcdef" * 2


class TempEnv(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        isolate_home(self, self.tmp / "home", self.tmp / "local")
        assert paths.local_dir() == self.tmp / "local" / "wisp"


def record(ts: datetime, kind: str = "turn_start", proj: str = "ab12cd34", **extra) -> dict:
    return {"v": 1, "ts": ts.strftime(signal.TS_FORMAT), "agent": "claude", "kind": kind, "proj": proj} | extra


class BuildTest(unittest.TestCase):
    def build(self, agent, kind, data):
        return signal.build(agent, kind, data, SALT, NOW)

    def test_claude_and_codex_sample(self):
        data = {"cwd": r"D:\fake\proj", "permission_mode": "plan", "prompt": "secret words"}
        for agent in ("claude", "codex"):
            [row] = self.build(agent, "turn_start", data)
            self.assertEqual(sorted(row), ["agent", "kind", "permission_mode", "proj", "ts", "v"])
            self.assertEqual((row["agent"], row["ts"]), (agent, "2026-12-04T12:00:00Z"))
            self.assertRegex(row["proj"], r"^[0-9a-f]{8}$")

    def test_no_cwd_or_not_object(self):
        for data in ({}, {"cwd": ""}, {"cwd": 3}, [], "x", None):
            self.assertEqual(self.build("claude", "turn_start", data), [])

    def test_proj_follows_path_and_salt(self):
        def proj(cwd, salt=SALT):
            return signal.build("claude", "turn_start", {"cwd": cwd}, salt, NOW)[0]["proj"]

        self.assertEqual(proj("/a/b"), proj("/a/./b/"))
        self.assertNotEqual(proj("/a/b"), proj("/a/c"))
        self.assertNotEqual(proj("/a/b"), proj("/a/b", "f" * 32))
        proj("/a/\ud800")  # 짝 없는 서로게이트도 예외가 없다

    def test_values_outside_allow_list_are_dropped(self):
        for mode in ("nope", ["plan"], 1):
            [row] = self.build("claude", "turn_end", {"cwd": "/a", "permission_mode": mode})
            self.assertNotIn("permission_mode", row)
        for reason, number in (("has space", -1), ("x" * 33, True), (r"D:\x", 1_000_001), (3, "1")):
            [row] = self.build(
                "antigravity", "turn_end", {"cwd": "/a", "terminationReason": reason, "executionNum": number}
            )
            self.assertEqual(sorted(row), ["agent", "kind", "proj", "ts", "v"])

    def test_antigravity_error_line(self):
        data = {"cwd": "/a", "error": "Request TIMED OUT for /a", "terminationReason": "error", "executionNum": 2}
        end, error = self.build("antigravity", "turn_end", data)
        self.assertEqual((end["terminationReason"], end["executionNum"]), ("error", 2))
        self.assertEqual((error["kind"], error["error_class"]), ("error", "timeout"))
        self.assertNotIn("TIMED", json.dumps(error))
        self.assertEqual(len(self.build("antigravity", "turn_end", {"cwd": "/a", "error": ""})), 1)
        self.assertEqual(len(self.build("antigravity", "turn_start", data)), 1)
        self.assertEqual(len(self.build("claude", "turn_end", data)), 1)

    def test_classify_error(self):
        cases = {
            "deadline": "timeout",
            "HTTP 429": "rate_limit",
            "Access Denied": "permission",
            "DNS failure": "network",
            "aborted": "cancelled",
            "boom": "other",
            "connect timeout": "timeout",
        }
        for text, expected in cases.items():
            self.assertEqual(signal.classify_error(text), expected, text)


class PrivacyTest(unittest.TestCase):
    def test_kinds(self):
        samples = {
            "드라이브 경로": "D:" + "\\work",
            "UNC 경로": "\\\\" + "server\\share",
            "세션 ID": "-".join(("1234abcd", "12ab", "34cd", "56ef", "123456abcdef")),
            "이메일": "someone" + "@" + "mail.co",
            "토큰": "sk-" + "a1" * 12,
            "사용자명": "by fakeperson today",
        }
        with mock.patch("getpass.getuser", return_value="fakeperson"):
            for kind, text in samples.items():
                found = privacy.find(text)
                self.assertIn(kind, found)
                self.assertNotIn(text, found)
            self.assertEqual(privacy.find(signal_store.encode(record(NOW))), [])

    def test_unknown_user(self):
        with mock.patch("getpass.getuser", side_effect=OSError):
            self.assertEqual(privacy.find("by fakeperson"), [])


class StateTest(TempEnv):
    def write(self, text: str):
        paths.state_file().parent.mkdir(parents=True, exist_ok=True)
        paths.state_file().write_text(text, encoding="utf-8")

    def test_missing_ensure_new(self):
        self.assertIsNone(state.read_salt())
        self.assertFalse(paths.state_file().exists())
        self.assertTrue(state.ensure_salt())
        first = state.read_salt()
        self.assertRegex(first, r"^[0-9a-f]{32}$")
        self.assertFalse(state.ensure_salt())
        self.assertEqual(state.read_salt(), first)
        state.new_salt()
        self.assertNotEqual(state.read_salt(), first)
        self.assertEqual([p.name for p in paths.local_dir().iterdir()], ["state.json"])

    def test_other_keys_stay(self):
        self.write('\ufeff{"pause": true, "salt": "short"}')
        self.assertIsNone(state.read_salt())
        self.assertTrue(state.ensure_salt())
        state.new_salt()
        self.assertTrue(json.loads(paths.state_file().read_text(encoding="utf-8"))["pause"])

    def test_broken_file(self):
        for text in ("{", "[]", '{"salt": 3}'):
            self.write(text)
            self.assertIsNone(state.read_salt())
            self.assertEqual(paths.state_file().read_text(encoding="utf-8"), text)
        self.assertTrue(state.ensure_salt())


class StoreTest(TempEnv):
    def raw(self, text: str, agent: str = "claude"):
        paths.signals_dir().mkdir(parents=True, exist_ok=True)
        with open(paths.signal_file(agent), "ab") as stream:
            stream.write(text.encode("utf-8"))

    def test_append_and_read_skips_bad_lines(self):
        self.assertEqual(list(signal_store.read("claude")), [])
        signal_store.append("claude", [])
        self.assertFalse(paths.signals_dir().exists())
        good = record(NOW)
        signal_store.append("claude", [good])
        missing = {key: value for key, value in good.items() if key != "proj"}
        for bad in ("{broken\n", "[]\n", "\n", json.dumps(good | {"v": 2}) + "\n", json.dumps(missing) + "\n",
                    json.dumps(good | {"ts": "yesterday"}) + "\n", json.dumps(good | {"kind": ["x"]}) + "\n"):
            self.raw(bad)
        self.assertEqual(list(signal_store.read("claude")), [good])

    def test_prune_60_days(self):
        old, edge = record(NOW - timedelta(days=60, seconds=1)), record(NOW - timedelta(days=60))
        for agent in paths.AGENTS:
            signal_store.append(agent, [old, edge])
        self.raw("{broken\n")
        self.assertEqual(signal_store.prune(NOW), 3)
        self.assertEqual(list(signal_store.read("claude")), [edge])
        self.assertIn(b"{broken", paths.signal_file("claude").read_bytes())
        self.assertEqual(signal_store.prune(NOW), 0)
        self.assertEqual(sorted(p.suffix for p in paths.signals_dir().iterdir()), [".jsonl"] * 3)

    def test_prune_without_files_or_when_locked(self):
        self.assertEqual(signal_store.prune(NOW), 0)
        signal_store.append("claude", [record(NOW - timedelta(days=90))])
        with mock.patch("os.replace", side_effect=PermissionError):
            self.assertEqual(signal_store.prune(NOW), 0)
        self.assertEqual([p.name for p in paths.signals_dir().iterdir()], ["signals.claude.jsonl"])

    def test_prune_and_append_share_lock_no_loss(self):
        from wisp.core import lock

        old = record(NOW - timedelta(days=90))
        fresh = record(NOW)
        signal_store.append("claude", [old])
        # 잠금이 잡혀 있는 동안 prune은 건너뛰어 경합으로 새 신호를 덮어쓰지 않는다.
        with lock.held(paths.signal_lock_file("claude")):
            self.assertEqual(signal_store.prune(NOW), 0)
        signal_store.append("claude", [fresh])
        self.assertEqual(signal_store.prune(NOW), 1)
        self.assertEqual(list(signal_store.read("claude")), [fresh])

    def test_wipe_succeeds_while_signal_lock_is_held(self):
        from wisp.core import datastore, lock

        signal_store.append("claude", [record(NOW)])
        with lock.held(paths.signal_lock_file("claude")):
            _, errors = datastore.wipe()
        self.assertEqual(errors, [])
        self.assertFalse(paths.signal_file("claude").exists())

    def test_aggregate(self):
        base = NOW - timedelta(days=1)
        at = lambda seconds, kind, **extra: record(base + timedelta(seconds=seconds), kind, **extra)
        signal_store.append("claude", [
            record(NOW - timedelta(days=15), "error"),  # 14일 밖
            at(0, "turn_start", permission_mode="default"),
            at(10, "turn_start"),  # turn_end 없는 도구 사이 발동: 미집계
            at(20, "turn_end"),
            at(50, "turn_start"),  # 30초: quick_retry
            at(51, "turn_start"),  # 첫 turn_start만 센다
            at(60, "turn_end"),
            at(91, "turn_start"),  # 31초: 미집계
            at(92, "error", error_class="timeout"),
            at(93, "error", error_class="timeout"),
            at(94, "error", error_class="other"),
            at(95, "turn_end", proj="00000000"),
            at(96, "turn_start", terminationReason=["x"]),  # 다른 proj의 turn_end는 무관
        ])
        result = signal_store.aggregate("claude", now=NOW)
        day = base.date().isoformat()
        self.assertEqual(result["daily"], [
            {"date": day, "proj": "00000000", "turn_start": 0, "turn_end": 1, "error": 0, "quick_retry": 0},
            {"date": day, "proj": "ab12cd34", "turn_start": 6, "turn_end": 2, "error": 3, "quick_retry": 1},
        ])
        self.assertEqual(result["repeated_errors"], [{"date": day, "proj": "ab12cd34", "count": 3}])
        self.assertEqual(result["fields"], {
            "permission_mode": {"default": 1},
            "terminationReason": {},
            "error_class": {"timeout": 2, "other": 1},
        })
        self.assertEqual((result["agent"], result["days"]), ("claude", 14))
        self.assertEqual(signal_store.aggregate("codex", now=NOW)["daily"], [])


if __name__ == "__main__":
    unittest.main()
