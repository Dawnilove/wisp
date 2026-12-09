"""훅 시험. `clew-hook.py`는 subprocess로 임시 HOME · LOCALAPPDATA에서만 실행한다."""

import io
import json
import subprocess
import sys
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

from clew.core import hook, paths, privacy, signal_store, state

from tests.test_signal import NOW, TempEnv

SCRIPT = Path(__file__).resolve().parents[1] / "clew-hook.py"


def sample(index: int = 0) -> dict:
    """에이전트 3종의 훅 입력 키를 모두 담는다 (Codex 키는 문서 기준)."""
    return {
        "session_id": str(uuid.UUID(int=index + 1)),
        "transcript_path": "D:" + f"\\fake\\transcript-{index}.jsonl",
        "cwd": "D:" + f"\\fake\\secretproj-{index}",
        "hook_event_name": "Stop",
        "permission_mode": "default",
        "prompt": f"rawprompt-{index}",
        "last_assistant_message": f"rawanswer-{index}",
        "terminationReason": "model_stop",
        "executionNum": index,
        "error": f"permission denied: rawerror-{index}",
    }


def stream(data: object) -> io.BytesIO:
    return io.BytesIO(json.dumps(data).encode("utf-8"))


def run_main(argv, data=None, clock=lambda: 0.0, stdin=None):
    hook.main(argv, stdin or stream(sample() if data is None else data), NOW, clock)


def ready() -> None:
    """수집할 수 있는 상태: salt가 있고 동의가 예."""
    state.ensure_salt()
    state.set_consent("yes")


class HookTest(TempEnv):
    def setUp(self):
        super().setUp()
        ready()

    def lines(self, agent: str) -> list[str]:
        try:
            return paths.signal_file(agent).read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []

    def test_each_agent_writes_only_its_file(self):
        for agent in ("claude", "codex"):
            run_main([agent, "turn_end"])
            [line] = self.lines(agent)
            self.assertEqual(json.loads(line)["agent"], agent)
        self.assertEqual(self.lines("antigravity"), [])
        run_main(["antigravity", "turn_start"])
        self.assertEqual([len(self.lines(agent)) for agent in paths.AGENTS], [1, 1, 1])

    def test_no_raw_text_in_100_samples(self):
        for index in range(100):
            run_main([paths.AGENTS[index % 3], ("turn_start", "turn_end")[index % 2]], sample(index))
        written = [line for agent in paths.AGENTS for line in self.lines(agent)]
        self.assertGreaterEqual(len(written), 100)
        for line in written:
            self.assertEqual(privacy.find(line), [], line)
        blob = "\n".join(written)
        for needle in ("secretproj", "fake", "transcript", "rawprompt", "rawanswer", "rawerror", "00000000-0000"):
            self.assertNotIn(needle, blob)

    def test_privacy_hit_drops_only_that_line(self):
        with mock.patch("getpass.getuser", return_value="fakeperson"):
            run_main(["antigravity", "turn_end"], sample() | {"terminationReason": "fakeperson"})
        self.assertEqual([json.loads(line)["kind"] for line in self.lines("antigravity")], ["error"])

    def test_state_and_pending_untouched(self):
        pending = paths.pending_dir()
        pending.mkdir(parents=True)
        (pending / "a.json").write_bytes(b'{"v":1}')

        def snapshot():
            files = [paths.state_file(), *pending.rglob("*")]
            return {path: path.read_bytes() for path in files}

        before = snapshot()
        run_main(["antigravity", "turn_end"])
        self.assertEqual(snapshot(), before)
        self.assertEqual(len(self.lines("antigravity")), 2)

    def test_paused_writes_nothing_until_resume(self):
        state.set_pause(True)
        unread = stream(sample())
        run_main(["claude", "turn_start"], stdin=unread)
        self.assertEqual((self.lines("claude"), unread.tell()), ([], 0))
        paths.state_file().write_bytes(b"{broken")  # 깨진 상태 파일도 멈춤이다
        run_main(["claude", "turn_start"])
        self.assertEqual(self.lines("claude"), [])
        ready()  # 깨진 파일을 다시 쓰면 동의도 새로 받아야 한다
        state.set_pause(False)
        run_main(["claude", "turn_start"])
        self.assertEqual(len(self.lines("claude")), 1)

    def test_without_consent_writes_nothing(self):
        for consent in (None, "no"):
            with self.subTest(consent=consent):
                paths.state_file().unlink()
                state.ensure_salt()
                if consent:
                    state.set_consent(consent)
                unread = stream(sample())
                run_main(["claude", "turn_start"], stdin=unread)
                self.assertEqual((self.lines("claude"), unread.tell()), ([], 0))
        state.set_consent("yes")
        run_main(["claude", "turn_start"])
        self.assertEqual(len(self.lines("claude")), 1)

    def test_collecting_reads_state_once(self):
        with mock.patch.object(state, "_load", wraps=state._load) as load:
            self.assertTrue(state.collecting())
        self.assertEqual(load.call_count, 1)

    def test_hook_opens_state_once(self):
        real_open = io.open
        opened = []

        def spy(file, *args, **kwargs):
            if Path(file) == paths.state_file():
                opened.append(file)
            return real_open(file, *args, **kwargs)

        with mock.patch("io.open", spy):
            run_main(["claude", "turn_start"])
        self.assertEqual((len(opened), len(self.lines("claude"))), (1, 1))

    def test_over_budget_writes_nothing(self):
        ticks = iter([0.0, 0.0, hook.BUDGET + 0.001])
        run_main(["claude", "turn_start"], clock=lambda: next(ticks, hook.BUDGET + 0.001))  # 알림 단계의 시계 읽기는 여분
        self.assertEqual(self.lines("claude"), [])

    def test_stdin_without_eof_is_abandoned(self):
        release = threading.Event()
        self.addCleanup(release.set)

        class Stuck(io.RawIOBase):
            def read(self, size=-1):
                release.wait(5)
                return b"{}"

        run_main(["claude", "turn_start"], stdin=Stuck())
        self.assertFalse(release.is_set())
        self.assertEqual(self.lines("claude"), [])

    def test_oversized_stdin_and_bad_argv(self):
        run_main(["claude", "turn_start"], sample() | {"prompt": "x" * hook.MAX_STDIN})
        for argv in ([], ["claude"], ["claude", "error"], ["nope", "turn_end"], ["claude", "turn_end", "x"]):
            run_main(argv)
        self.assertFalse(paths.signals_dir().exists())


class ScriptTest(TempEnv):
    """결함이 있어도 exit 0 · 출력 0."""

    def run_hook(self, args: list[str], stdin: bytes):
        done = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPT), *args], input=stdin, capture_output=True, timeout=30
        )
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""), args)

    def test_success(self):
        ready()
        self.run_hook(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        self.assertEqual(len(list(signal_store.read("claude"))), 1)

    def test_without_consent_is_silent(self):
        state.ensure_salt()
        for case, prepare in (
            ("미기록", lambda: None),
            ("no", lambda: state.set_consent("no")),
            ("깨진 state.json", lambda: paths.state_file().write_bytes(b"{broken")),
        ):
            with self.subTest(case=case):
                prepare()
                self.run_hook(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
                self.assertFalse(paths.signals_dir().exists())

    def test_paused_is_silent(self):
        ready()
        state.set_pause(True)
        self.run_hook(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        self.assertFalse(paths.signals_dir().exists())

    def test_bad_input_and_arguments(self):
        ready()
        for stdin in (b"", b"{broken", b"\xff\xfe\x00", b"[1]", b"[" * 100_000):
            self.run_hook(["claude", "turn_start"], stdin)
        good = json.dumps(sample()).encode("utf-8")
        for args in ([], ["claude"], ["--help", "x"], ["claude", "turn_start", "extra"]):
            self.run_hook(args, good)
        self.assertFalse(paths.signals_dir().exists())

    def test_no_salt(self):
        state.set_consent("yes")
        self.run_hook(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))
        self.assertFalse(paths.signals_dir().exists())

    def test_write_error(self):
        ready()
        paths.signals_dir().write_bytes(b"")  # 폴더 자리에 파일 → mkdir 예외
        self.run_hook(["claude", "turn_start"], json.dumps(sample()).encode("utf-8"))

    def test_stdin_never_closed(self):
        ready()  # 동의가 없으면 stdin을 읽기 전에 끝나서 이 시험이 비게 된다
        process = subprocess.Popen(
            [sys.executable, str(SCRIPT), "claude", "turn_start"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            self.assertEqual(process.wait(timeout=30), 0)
            self.assertEqual((process.stdout.read(), process.stderr.read()), (b"", b""))
        finally:
            process.kill()
            for pipe in (process.stdin, process.stdout, process.stderr):
                pipe.close()


if __name__ == "__main__":
    unittest.main()
