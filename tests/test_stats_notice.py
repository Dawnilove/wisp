"""M4-a: 주간 카운터 · 알림 모듈 스텁."""

import ast
import json
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from tests.test_pending import NOW, QueueHome
from wisp.core import notice, paths, pending, stats

NETWORK = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "asyncio", "xmlrpc", "requests"}
ZERO = {"approve": 0, "reject": 0, "edit": 0}


class StatsTest(QueueHome):
    INIT = False

    def stored_weeks(self) -> dict:
        data = json.loads(paths.stats_file().read_text(encoding="utf-8"))
        self.assertEqual(data["v"], 1)
        return data["weeks"]

    def test_week_is_iso_week(self):
        self.assertEqual(stats.week_of(NOW), "2026-W49")
        self.assertEqual(stats.week_of(NOW.replace(year=2027, month=1, day=1)), "2026-W53")

    def test_format_and_read(self):
        stats.bump("edit", NOW - timedelta(weeks=1))
        stats.bump("approve", NOW)
        stats.bump("approve", NOW)
        self.assertEqual(self.stored_weeks()["2026-W49"], {**ZERO, "approve": 2})
        self.assertEqual(stats.read(3, NOW), [
            ("2026-W49", {**ZERO, "approve": 2}),
            ("2026-W48", {**ZERO, "edit": 1}),
            ("2026-W47", ZERO),
        ])
        self.assertEqual(list(paths.stats_file().parent.glob("*.tmp")), [])

    def test_keeps_twelve_weeks(self):
        for back in range(14, -1, -1):
            stats.bump("reject", NOW - timedelta(weeks=back))
        weeks = self.stored_weeks()
        self.assertEqual(len(weeks), stats.WEEKS_KEPT)
        self.assertIn(stats.week_of(NOW - timedelta(weeks=11)), weeks)
        self.assertNotIn(stats.week_of(NOW - timedelta(weeks=12)), weeks)

    def test_broken_file_is_empty(self):
        paths.stats_file().parent.mkdir(parents=True)
        for raw in (b"{", b"\xff", b"[]", b'{"v": 2}', b'{"v": 1, "weeks": []}', b"[" * 60000,
                    b'{"v": 1, "weeks": {"2026-W49": {"approve": true, "reject": -1, "edit": "3"}}}'):
            with self.subTest(raw=raw[:30]):
                paths.stats_file().write_bytes(raw)
                self.assertEqual(stats.read(1, NOW), [("2026-W49", ZERO)])
                stats.bump("edit", NOW)
                self.assertEqual(stats.read(1, NOW)[0][1], {**ZERO, "edit": 1})

    def test_io_errors_are_raised(self):
        with self.assertRaises(ValueError):
            stats.bump("later", NOW)
        stats.bump("edit", NOW)
        saved = paths.stats_file().read_bytes()
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("잠김")):
            with self.assertRaises(OSError):
                stats.bump("edit", NOW)
        self.assertEqual(paths.stats_file().read_bytes(), saved, "읽지 못한 파일을 덮어쓰지 않는다")
        with mock.patch.object(pending.os, "replace", side_effect=PermissionError("잠김")), \
                mock.patch.object(pending.time, "sleep"):
            with self.assertRaises(OSError):
                stats.bump("edit", NOW)
        self.assertEqual(list(paths.stats_file().parent.glob("*.tmp")), [])


class NoticeTest(QueueHome):
    INIT = False

    def test_empty(self):
        self.assertEqual(notice.active_count(NOW), 0)
        self.assertIsNone(notice.notice_line("claude", NOW))

    def test_text_and_count_write_nothing(self):
        # notice_line의 빈도 제한 시험은 tests/test_notice.py에 있다.
        self.assertEqual(notice.notice_text(2), "[wisp] 규칙 제안 2건 대기. 확인: wisp pending")
        self.queue(now=NOW)
        self.queue(now=NOW, snoozed_until=None)
        files = sorted(self.tmp.rglob("*"))
        self.assertEqual(notice.active_count(NOW), 2)
        self.assertEqual(sorted(self.tmp.rglob("*")), files)

    def test_active_count_filters(self):
        # 앞의 3건만 센다.
        self.queue(now=NOW, snoozed_until="내일")
        self.queue(now=NOW, snoozed_until=NOW.strftime(pending.TIME_FORMAT))
        self.queue(now=NOW - timedelta(days=30))
        self.queue(now=NOW - timedelta(days=31))
        self.queue(now=NOW, created="깨짐")
        self.queue(now=NOW, v=2)
        self.queue(now=NOW, snoozed_until="2027-01-01T00:00:00Z")
        self.assertEqual(notice.active_count(NOW), 3)

    def test_no_network_imports(self):
        for module in (notice, stats):
            tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
            names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
            names += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
            self.assertEqual({name.split(".")[0] for name in names} & NETWORK, set())


if __name__ == "__main__":
    unittest.main()
