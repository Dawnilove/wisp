"""에이전트 훅 1회: stdin → 거르기 → 신호 append, 그 뒤 turn_start이면 알림 1줄. `state.json`을 쓰지 않는다."""

import io
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from typing import BinaryIO, Callable, TextIO

from clew.core import paths, privacy, signal, signal_store, state

BUDGET = 0.100  # 초. main() 진입 직후 perf_counter부터
MAX_STDIN = 1024 * 1024
NOTICE_RESERVE = 0.020  # 초. 신호 단계 뒤 남은 시간이 이보다 적으면 알림을 건너뛴다 (측정은 보고 참조)


def _read_within(stream: BinaryIO, seconds: float) -> bytes | None:
    """EOF까지 읽는다. 시간 안에 못 읽으면 None. 데몬 스레드라 EOF가 안 와도 종료를 막지 않는다."""
    result: list[bytes] = []

    def read() -> None:
        try:
            result.append(stream.read(MAX_STDIN + 1))
        except BaseException:
            pass  # 스레드의 예외는 stderr에 찍힌다. 훅은 출력하지 않는다

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    thread.join(max(0.0, seconds))
    return None if thread.is_alive() or not result else result[0]


def _collect(agent: str, kind: str, stdin: BinaryIO | None, now: datetime | None, deadline: float,
             clock: Callable[[], float]) -> None:
    """신호 단계. 수집이 꺼져 있으면 stdin을 읽지 않고 끝난다."""
    on, salt = state.collection()
    if not on or salt is None:
        return
    raw = _read_within(stdin or sys.stdin.buffer, deadline - clock())
    if raw is None or len(raw) > MAX_STDIN:
        return
    data = json.loads(raw)
    records = [
        record
        for record in signal.build(agent, kind, data, salt, now or datetime.now(timezone.utc))
        if not privacy.find(signal_store.encode(record))
    ]
    if clock() > deadline:
        return
    signal_store.append(agent, records)


EXTRA_KINDS = {"reply_guard": "reply-guard", "compact_handoff": "compact-handoff", "token_gate": "token-gate",
               "session_length": "session-length", "verify_gate": "verify-gate", "project_rules": "project-rules"}  # kind → `extras` 이름
EXTRA_AGENTS = {  # kind → 그 훅을 받는 에이전트. `adapters.EXTRA_HOOKS`와 같아야 한다 (시험이 대조한다)
    "reply_guard": ("claude",), "compact_handoff": ("claude",),
    "token_gate": ("claude", "codex", "antigravity"), "session_length": ("claude", "codex"),
    "verify_gate": ("claude",), "project_rules": ("claude",),
}
PER_AGENT_KINDS = tuple(kind for kind, agents in EXTRA_AGENTS.items() if agents != ("claude",))  # Claude 밖에서도 도는 선택 훅
EXTRA_STDIN_SECONDS = 5.0 # 선택 훅은 신호 예산(BUDGET)을 쓰지 않는다. 훅 timeout(10초)보다 짧게 기다린다


def _profile_extras() -> tuple[list[str], str]:
    """`profile.json`의 (extras, language). 읽지 못하면 ([], "ko") = 꺼짐. 매번 읽어 `--without`이 열린 세션에도 듣는다."""
    try:
        data = json.loads((paths.profile_dir() / "profile.json").read_text(encoding="utf-8-sig"))
        extras = data.get("extras", [])
        language = data.get("language", "ko")
        return (extras if isinstance(extras, list) else []), (language if isinstance(language, str) else "ko")
    except (OSError, ValueError, AttributeError, RecursionError):
        return [], "ko"


def _extra_name(agent: str, kind: str) -> str:
    """`extras` 이름. 토큰 관문 · 세션 길이만 에이전트마다 따로 켠다 (`token-gate-<agent>`)."""
    return f"{EXTRA_KINDS[kind]}-{agent}" if kind in PER_AGENT_KINDS else EXTRA_KINDS[kind]


def _run_extra(agent: str, kind: str, stdin: BinaryIO | None, out: TextIO | None) -> None:
    """선택 훅. 꺼져 있으면 stdin도 읽지 않고 출력 없이 끝낸다. 예외는 올린다 (clew-hook.py가 삼킨다)."""
    extras, language = _profile_extras()
    if _extra_name(agent, kind) not in extras:
        return
    data = _read_within(stdin or sys.stdin.buffer, EXTRA_STDIN_SECONDS)
    if data is None or len(data) > MAX_STDIN:
        return
    raw = data.decode("utf-8-sig", "replace")
    # 콘솔 코드 페이지와 무관하게 UTF-8로 쓴다. detach로 하위 스트림은 닫지 않는다.
    stream = out or io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="")
    try:
        if kind == "reply_guard":
            from clew.core.hooks import reply_guard

            reply_guard.main(raw, stream, enabled=True, language=language)
        elif kind == "token_gate":
            from clew.core.hooks import token_gate

            token_gate.main(agent, raw, stream)
        elif kind == "session_length":
            from clew.core.hooks import session_length

            session_length.main(raw, stream)
        elif kind == "verify_gate":
            from clew.core.hooks import verify_gate

            verify_gate.main(raw, stream, enabled=True, cwd=os.getcwd())
        elif kind == "project_rules":
            from clew.core import project_rules

            output = project_rules.run_hook(raw)
            if output:
                stream.write(output)
        else:
            from clew.core.hooks import compact_handoff

            compact_handoff.main(raw, stream, os.getcwd(), enabled=True)
        stream.flush()
    finally:
        if out is None:
            stream.detach()


def main(
    argv: list[str],
    stdin: BinaryIO | None = None,
    now: datetime | None = None,
    clock: Callable[[], float] = time.perf_counter,
    out: TextIO | None = None,
) -> None:
    """argv = [agent, kind]. 예외는 그대로 올린다 (잡는 것은 clew-hook.py)."""
    deadline = clock() + BUDGET
    if len(argv) == 2 and argv[0] in EXTRA_AGENTS.get(argv[1], ()):
        return _run_extra(argv[0], argv[1], stdin, out)
    if len(argv) != 2 or argv[0] not in paths.AGENTS or argv[1] not in signal.KINDS:
        return
    agent, kind = argv
    try:
        _collect(agent, kind, stdin, now, deadline, clock)
    finally:  # 디스크 가득 · 파일 잠금으로 신호 단계가 실패해도 알림은 나간다. 신호 단계 예외는 그 뒤에 올라간다
        _notify(agent, kind, now, deadline, clock, out)


def _notify(agent: str, kind: str, now: datetime | None, deadline: float, clock: Callable[[], float],
            out: TextIO | None) -> None:
    """알림 단계. turn_start이고 알림 대상 에이전트이며 시간이 남았을 때만 1줄 쓴다."""
    if kind != "turn_start" or agent not in paths.NOTICE_AGENTS or deadline - clock() < NOTICE_RESERVE:
        return
    from clew.core import notice  # 알림 대상이 아닌 이벤트의 기동 시간을 늘리지 않는다

    line = notice.notice_line(agent, now)
    if line:
        stream = out or sys.stdout
        stream.write(line + "\n")
        stream.flush()  # clew-hook.py가 os._exit(0)로 끝내므로 flush가 없으면 출력이 사라진다
