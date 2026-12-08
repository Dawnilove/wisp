"""M3 W-A: 알림 코어 (`notified` · `notice` · 빈도 제한 · 폴백 1줄). 임시 HOME에서만 실행한다."""

import ast
import inspect
import json
import os
import socket
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from tests.test_pending import NOW, QueueHome
from wisp.core import notice, notified, paths, pending

NETWORK = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "asyncio", "xmlrpc", "requests"}
TEXT_1 = "[wisp] 규칙 제안 1건 대기. 확인: wisp pending"


class NotifiedTest(QueueHome):
    INIT = False

    def put(self, agent: str, raw: bytes | str) -> Path:
        path = paths.notified_file(agent)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw if isinstance(raw, bytes) else raw.encode("utf-8"))
        return path

    def test_round_trip_and_format(self):
        notified.write_last("claude", NOW)
        data = json.loads(paths.notified_file("claude").read_text(encoding="utf-8"))
        self.assertEqual(data, {"v": 1, "last": "2026-12-04T08:00:00Z", "ids": []})
        self.assertEqual(notified.read_last("claude"), NOW)
        self.assertEqual(list(paths.notified_file("claude").parent.glob("*.tmp")), [])

    def test_agents_have_separate_files(self):
        notified.write_last("claude", NOW)
        self.assertIsNone(notified.read_last("codex"))
        notified.write_last("codex", NOW + timedelta(hours=1))
        self.assertEqual(notified.read_last("claude"), NOW)
        self.assertEqual(notified.read_last("codex"), NOW + timedelta(hours=1))

    def test_unreadable_is_none(self):
        self.assertIsNone(notified.read_last("claude"), "파일 없음")
        for raw in ("{깨짐", "[1]", '{"v": 2, "last": "2026-12-04T08:00:00Z"}', '{"v": 1, "last": "어제"}',
                    '{"v": 1}', b"\xff\xfe", '{"v": 1, "last": "2026-12-04T08:00:00Z", "x": "' + "a" * 5000 + '"}'):
            with self.subTest(raw=raw[:30]):
                self.put("claude", raw)
                self.assertIsNone(notified.read_last("claude"))
        self.put("claude", '{"v": 1, "last": "2026-12-04T08:00:00Z"}')
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("잠김")):
            self.assertIsNone(notified.read_last("claude"))

    def test_link_is_not_read_or_written(self):
        target = self.put("codex", '{"v": 1, "last": "2026-12-04T08:00:00Z"}')
        link = paths.notified_file("claude")
        try:
            os.symlink(target, link)
        except OSError:
            self.skipTest("이 환경에서는 링크를 만들 수 없다")
        self.assertIsNone(notified.read_last("claude"))
        with self.assertRaises(OSError):
            notified.write_last("claude", NOW)
        self.assertIn("2026-12-04T08:00:00Z", target.read_text(encoding="utf-8"), "링크 대상을 덮어쓰지 않는다")

    def test_unknown_agent_is_value_error(self):
        with self.assertRaises(ValueError):
            notified.read_last("gemini")
        with self.assertRaises(ValueError):
            notified.write_last("gemini", NOW)
        with self.assertRaises(ValueError):
            notice.notice_line("gemini", NOW)


class NoticeLineTest(QueueHome):
    INIT = False

    def test_text(self):
        self.assertEqual(notice.notice_text(1), TEXT_1)
        self.assertEqual(list(inspect.signature(notice.notice_text).parameters), ["count"], "죽은 language 인자가 없다")
        for bad in (0, -1):
            with self.assertRaises(ValueError):
                notice.notice_text(bad)

    def test_empty_writes_nothing(self):
        self.assertIsNone(notice.notice_line("claude", NOW))
        self.assertFalse(paths.notified_file("claude").exists())

    def test_second_call_is_silent_then_new_entry_notifies(self):
        self.queue(now=NOW)
        self.assertEqual(notice.notice_line("claude", NOW), TEXT_1)
        self.assertIsNone(notice.notice_line("claude", NOW))
        self.assertIsNone(notice.notice_line("claude", NOW + timedelta(minutes=5)))
        later = NOW + timedelta(hours=1)
        self.queue(now=later)
        self.assertEqual(notice.notice_line("claude", later), "[wisp] 규칙 제안 2건 대기. 확인: wisp pending")

    def test_remind_after_24_hours(self):
        self.queue(now=NOW)
        notice.notice_line("claude", NOW)
        self.assertIsNone(notice.notice_line("claude", NOW + notice.REMIND - timedelta(minutes=1)))
        self.assertEqual(notice.notice_line("claude", NOW + notice.REMIND), TEXT_1)

    def test_fewer_entries_stay_silent(self):
        first, second = self.queue(now=NOW), self.queue(now=NOW)
        notice.notice_line("claude", NOW)
        pending.delete(first)  # 승인 · 거절
        self.assertIsNone(notice.notice_line("claude", NOW + timedelta(hours=1)))
        pending.snooze(second, 1, NOW)  # 미룸으로 0건 → 알림 없음 · 파일 유지
        self.assertIsNone(notice.notice_line("claude", NOW + timedelta(hours=2)))
        self.assertEqual(notified.read_last("claude"), NOW)

    def test_broken_notified_notifies_once(self):
        self.queue(now=NOW)
        paths.notified_file("claude").parent.mkdir(parents=True, exist_ok=True)
        paths.notified_file("claude").write_text("{깨짐", encoding="utf-8")
        self.assertEqual(notice.notice_line("claude", NOW), TEXT_1)
        self.assertIsNone(notice.notice_line("claude", NOW))

    def test_write_failure_means_no_output(self):
        self.queue(now=NOW)
        with mock.patch.object(pending.os, "replace", side_effect=PermissionError("잠김")), \
                mock.patch.object(pending.time, "sleep"):
            self.assertIsNone(notice.notice_line("claude", NOW))
        self.assertEqual(list(paths.local_dir().glob("*.tmp")), [])

    def test_future_last_is_clock_skew(self):
        self.queue(now=NOW - timedelta(days=3))
        for ahead in (timedelta(seconds=1), timedelta(hours=12), timedelta(days=2)):
            with self.subTest(ahead=ahead):
                notified.write_last("claude", NOW + ahead)
                self.assertEqual(notice.notice_line("claude", NOW), TEXT_1, "now보다 미래인 last는 무효다")
                self.assertEqual(notified.read_last("claude"), NOW)

    def test_same_second_entry_is_not_missed_and_old_one_not_repeated(self):
        first = self.queue(now=NOW)
        self.assertEqual(notice.notice_line("claude", NOW), TEXT_1)
        second = self.queue(now=NOW)  # last와 같은 초에 생긴 새 건
        self.assertNotEqual(first, second)
        self.assertEqual(notice.notice_line("claude", NOW), "[wisp] 규칙 제안 2건 대기. 확인: wisp pending")
        self.assertIsNone(notice.notice_line("claude", NOW), "이미 알린 건은 다시 알리지 않는다")
        self.assertIsNone(notice.notice_line("claude", NOW + timedelta(minutes=5)))

    def test_old_format_file_without_ids_still_works(self):
        self.queue(now=NOW - timedelta(hours=1))
        paths.notified_file("claude").parent.mkdir(parents=True, exist_ok=True)
        paths.notified_file("claude").write_text('{"v": 1, "last": "2026-12-04T08:00:00Z"}', encoding="utf-8")
        self.assertIsNone(notice.notice_line("claude", NOW + timedelta(minutes=1)), "옛 건은 시각으로 거른다")
        self.queue(now=NOW + timedelta(minutes=2))
        self.assertEqual(notice.notice_line("claude", NOW + timedelta(minutes=3)), "[wisp] 규칙 제안 2건 대기. 확인: wisp pending")

    def test_no_pending_does_not_read_notified(self):
        with mock.patch.object(notified, "read", side_effect=AssertionError("읽지 않는다")), \
                mock.patch.object(notified, "read_last", side_effect=AssertionError("읽지 않는다")):
            self.assertIsNone(notice.notice_line("claude", NOW))

    def test_write_permission_error_does_not_sleep(self):
        self.queue(now=NOW)
        with mock.patch.object(notified.os, "replace", side_effect=PermissionError("잠김")), \
                mock.patch("time.sleep") as sleep:
            self.assertIsNone(notice.notice_line("claude", NOW))
        sleep.assert_not_called()
        self.assertEqual(list(paths.local_dir().glob("*.tmp")), [])

    def test_agents_notify_independently_and_non_notice_agent_computes(self):
        self.queue(now=NOW)
        self.assertEqual(notice.notice_line("claude", NOW), TEXT_1)
        self.assertNotIn("codex", paths.NOTICE_AGENTS)
        self.assertEqual(notice.notice_line("codex", NOW), TEXT_1)

    def test_concurrent_calls_may_repeat_once_and_file_stays_valid(self):
        self.queue(now=NOW)
        with mock.patch.object(notified, "read", return_value=notified.Seen(None, None)):  # 두 프로세스가 같은 상태를 본다
            lines = [notice.notice_line("claude", NOW), notice.notice_line("claude", NOW)]
        self.assertEqual(lines, [TEXT_1, TEXT_1])
        self.assertEqual(notified.read_last("claude"), NOW)
        self.assertIsNone(notice.notice_line("claude", NOW))


class FallbackAndLimitTest(QueueHome):
    INIT = False

    def test_fallback_line(self):
        self.assertIsNone(notice.fallback_line(NOW))
        self.queue(now=NOW)
        self.queue(now=NOW)
        files = sorted(self.tmp.rglob("*"))
        self.assertEqual(notice.fallback_line(NOW), "대기 제안 2건. 확인: wisp pending")
        self.assertEqual(sorted(self.tmp.rglob("*")), files, "파일을 쓰지 않는다")

    def test_fallback_ignores_notified(self):
        self.queue(now=NOW)
        notice.notice_line("claude", NOW)
        self.assertEqual(notice.fallback_line(NOW), "대기 제안 1건. 확인: wisp pending")

    def test_queue_read_limit(self):
        pending.pending_dir().mkdir(parents=True)
        for i in range(25):
            pid = f"20261204T0000{i:02d}Z-aaaaaa"
            data = {"v": 1, "id": pid, "created": "2026-12-04T08:00:00Z"}
            (pending.pending_dir() / f"{pid}.json").write_text(json.dumps(data), encoding="utf-8")
        real = Path.read_text
        calls = []

        def counting(path, *args, **kwargs):
            calls.append(path)
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", counting):
            self.assertEqual(notice.active_count(NOW), pending.CAP)
        self.assertEqual(len(calls), pending.CAP)
        self.assertEqual(len(pending.list_queue()), 25, "limit이 없으면 지금과 같다")

    def test_no_network(self):
        self.queue(now=NOW)
        with mock.patch.object(socket.socket, "connect", side_effect=AssertionError("네트워크")), \
                mock.patch.object(socket, "create_connection", side_effect=AssertionError("네트워크")):
            self.assertEqual(notice.notice_line("claude", NOW), TEXT_1)
            self.assertIsNotNone(notice.fallback_line(NOW))

    def test_no_network_imports(self):
        for module in (notice, notified):
            tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
            names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
            names += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
            self.assertEqual({name.split(".")[0] for name in names} & NETWORK, set())


if __name__ == "__main__":
    unittest.main()
