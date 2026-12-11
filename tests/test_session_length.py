"""세션 길이 알림: 구간 판정 · 1구간 1회 · 나쁜 입력 · 설치 · 하위 프로세스.

임시 폴더 · 임시 HOME만 쓴다. 에이전트는 실행하지 않는다.
"""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clew.core import adapters, install, session_length, settings_edit
from tests.test_extras import ExtrasHome

SCRIPT = Path(__file__).resolve().parents[1] / "clew-hook.py"
AGENTS = ("claude", "codex")
WARN, STEP = session_length.WARN_BYTES, session_length.STEP_BYTES
COOLDOWN = session_length.COOLDOWN_SECONDS


class TempFiles(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        patch = mock.patch("tempfile.gettempdir", return_value=str(self.root))  # 상태 파일을 임시 폴더에 가둔다
        patch.start()
        self.addCleanup(patch.stop)
        self.transcript = self.root / "t.jsonl"
        clock = mock.patch.object(session_length.time, "time", return_value=1_000_000.0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def grow(self, size: int) -> None:
        with self.transcript.open("wb") as f:
            f.truncate(size)  # 희소 파일. 내용을 쓰지 않는다

    def run_main(self, payload: object) -> str:
        out = io.StringIO()
        session_length.main(payload if isinstance(payload, str) else json.dumps(payload), out)
        return out.getvalue()

    def prompt(self, session: str = "s1") -> str:
        return self.run_main({"transcript_path": str(self.transcript), "session_id": session})


class Zones(unittest.TestCase):
    def test_zone_boundaries(self):
        cases = [(0, 0), (WARN - 1, 0), (WARN, 1), (WARN + STEP - 1, 1), (WARN + STEP, 2), (WARN + 3 * STEP, 4)]
        for size, expected in cases:
            self.assertEqual(session_length.zone(size), expected, size)

    def test_message_is_one_korean_line_without_agent_only_names(self):
        text = session_length.message(1_800_000)
        self.assertIn("1.8MB", text)
        self.assertNotIn("\n", text)
        self.assertNotIn("Monitor", text)
        self.assertIn("HANDOFF.md", text)
        self.assertIn("HANDOFF.compact.md", text)
        self.assertIn("orca agent send", text)


class Notice(TempFiles):
    def test_below_threshold_is_silent(self):
        self.grow(WARN - 1)
        self.assertEqual(self.prompt(), "")

    def test_first_crossing_prints_one_line_then_same_zone_is_silent(self):
        self.grow(WARN + 10)
        first = self.prompt()
        self.assertEqual(first.count("\n"), 1)
        self.assertIn("세션 기록이", first)
        self.assertEqual(self.prompt(), "")
        self.grow(WARN + STEP - 1)
        self.assertEqual(self.prompt(), "")

    def test_one_more_step_prints_again(self):
        self.grow(WARN)
        self.assertNotEqual(self.prompt(), "")
        self.grow(WARN + STEP)
        self.clock.return_value += COOLDOWN
        self.assertNotEqual(self.prompt(), "")
        self.assertEqual(self.prompt(), "")

    def test_higher_zone_is_silent_during_cooldown_then_notifies(self):
        self.grow(WARN)
        self.assertNotEqual(self.prompt(), "")
        self.grow(WARN + STEP)
        self.clock.return_value += COOLDOWN - 1
        self.assertEqual(self.prompt(), "")
        self.clock.return_value += 1
        self.assertNotEqual(self.prompt(), "")

    def test_old_single_number_state_file_is_still_read(self):
        state = session_length._state_file("s1")
        state.write_text("1", encoding="ascii")
        self.grow(WARN)
        self.assertEqual(self.prompt(), "")  # 같은 구간
        self.grow(WARN + STEP)
        self.assertNotEqual(self.prompt(), "")  # 시각이 없으면 쿨다운도 없다
        self.assertEqual(state.read_text(encoding="ascii"), "2 1000000")

    def test_sessions_are_tracked_separately_and_id_falls_back_to_file_name(self):
        self.grow(WARN)
        self.assertNotEqual(self.prompt("a"), "")
        self.assertNotEqual(self.prompt("b"), "")
        no_id = {"transcript_path": str(self.transcript)}
        self.assertNotEqual(self.run_main(no_id), "")
        self.assertEqual(self.run_main(no_id), "")

    def test_huge_size_does_not_read_the_file(self):
        self.grow(100_000_000)  # 100MB (희소 파일)
        self.assertIn("100.0MB", self.prompt())

    def test_unwritable_state_still_prints_and_never_raises(self):
        self.grow(WARN)
        with mock.patch("pathlib.Path.write_text", side_effect=OSError("읽기 전용")):
            self.assertNotEqual(self.prompt(), "")


class BadInput(TempFiles):
    def test_bad_input_is_silent(self):
        self.grow(WARN * 2)
        payloads = [
            "", "not json", "[]", "null", "5", "[" * 5000, "﻿" + json.dumps({"transcript_path": str(self.transcript)}),
            {}, {"transcript_path": None}, {"transcript_path": 5}, {"transcript_path": ""}, {"transcript_path": ["x"]},
            {"transcript_path": str(self.root / "없음.jsonl")}, {"transcript_path": "a\0b"},
            {"transcript_path": str(self.root)},  # 폴더
            {"transcript_path": str(self.transcript), "session_id": 7},  # 잘못된 id 타입은 파일 이름으로 대신한다 (출력 있음)
        ]
        for payload in payloads[:-1]:
            self.assertEqual(self.run_main(payload), "", repr(payload)[:40])
        self.assertNotEqual(self.run_main(payloads[-1]), "")


class Install(ExtrasHome):
    def kinds_of(self, agent: str) -> list[str]:
        commands = settings_edit.event_commands(install.settings_file(agent), agent, ("UserPromptSubmit",))
        return [settings_edit.hook_kind(command) for _, command in commands if settings_edit.is_clew(command)]

    def test_table_has_claude_and_codex_only(self):
        names = {n for n in adapters.EXTRA_NAMES if n.startswith("session-length")}
        self.assertEqual(names, {"session-length-claude", "session-length-codex"})
        for agent in AGENTS:
            hook = adapters.EXTRA_HOOKS[f"session-length-{agent}"]
            self.assertEqual((hook.agent, hook.event, hook.kind), (agent, "UserPromptSubmit", "session_length"))
        self.assertNotIn("session-length-antigravity", adapters.EXTRA_HOOKS)

    def test_each_agent_toggles_independently(self):
        self.home.joinpath(".codex").mkdir()
        for agent in AGENTS:
            self.assertEqual(self.kinds_of(agent).count("session_length"), 0, agent)
            self.init("--with", f"session-length-{agent}")
            self.assertEqual(self.kinds_of(agent).count("session_length"), 1, agent)
        self.init("--without", "session-length-codex")
        self.assertEqual([self.kinds_of(a).count("session_length") for a in AGENTS], [1, 0])
        self.init("--without", "session-length-claude")
        self.assertEqual(self.kinds_of("claude").count("session_length"), 0)


class Subprocess(ExtrasHome):
    def run_hook(self, agent: str, payload: bytes) -> subprocess.CompletedProcess:
        env = {**os.environ, "TMP": str(self.home), "TEMP": str(self.home), "TMPDIR": str(self.home)}
        return subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), agent, "session_length"],
                              input=payload, capture_output=True, env=env, timeout=30)

    def set_extras(self, *names: str) -> None:
        self.profile.parent.mkdir(parents=True, exist_ok=True)
        self.profile.write_text(json.dumps({"language": "ko", "agents": ["claude"], "extras": list(names)}), encoding="utf-8")

    def test_prints_once_only_for_enabled_agent_and_survives_garbage(self):
        transcript = self.home / "t.jsonl"
        with transcript.open("wb") as f:
            f.truncate(WARN + 5)
        payload = json.dumps({"transcript_path": str(transcript), "session_id": "sub"}).encode()
        self.set_extras("session-length-claude")
        first = self.run_hook("claude", payload)
        self.assertEqual((first.returncode, first.stderr), (0, b""))
        self.assertIn("세션 기록이", first.stdout.decode("utf-8"))
        self.assertEqual(self.run_hook("claude", payload).stdout, b"")  # 같은 구간
        self.assertEqual(self.run_hook("codex", payload).stdout, b"")  # 켜지 않은 에이전트
        for junk in (b"", b"{not json", b"\xff\xfe\x00"):
            done = self.run_hook("claude", junk)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""), junk)
        self.set_extras()
        self.assertEqual(self.run_hook("claude", payload.replace(b"sub", b"off")).stdout, b"")

    def test_antigravity_is_not_a_target(self):
        self.set_extras("session-length-claude")
        self.assertEqual(self.run_hook("antigravity", b"{}").stdout, b"")


if __name__ == "__main__":
    unittest.main()
