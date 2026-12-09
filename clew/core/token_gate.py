"""토큰 절약 관문 (선택 훅 `token-gate-*`): 도구 호출 1건을 보고 막을지 정한다.

판정 함수는 값만 돌려주고 입출력을 하지 않는다. 막는 것은 둘이다:
- 거부 목록의 모델(하위 에이전트 호출의 `model`, 워커 시작의 `--model`)
- 오래 기다리는 `sleep` (전면 실행). 기다림마다 지금까지의 대화를 다시 읽는 비용이 든다
근거: `docs/토큰_소모_분석/report.pdf` (가중 비용의 47.9%가 Cache Read).
"""

import json
import re
from typing import NamedTuple, TextIO

# shortcut: 정책값을 상수로 둔다. 사용자별로 바꿔야 하면 `profile.json`에서 읽게 올린다.
DENY_MODELS = ("fable",)
SLEEP_DENY_SECONDS = 30

# 에이전트마다 하위 에이전트를 부르는 도구 이름이 다르다 (`adapters.py`의 matcher와 같아야 한다. 시험이 대조한다)
_SPAWN_TOOLS = ("Agent", "Task", "spawn_agent")
_UNIT_SECONDS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
_SHELLS = ("bash", "sh", "zsh", "dash", "ksh", "pwsh", "powershell", "cmd")
_WRAPPERS = ("time", "nohup", "command", "exec", "builtin", "sudo", "env", "nice")
# 명령 앞에 붙어도 명령 자체는 뒤 단어다
_KEYWORDS = ("!", "{", "then", "do", "else", "if", "elif", "while", "until")
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_SHELL_C = re.compile(r"[-/](?:[a-z]*c|command)", re.IGNORECASE)
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([^\s'\"<>;&|()]+)\1")
_SLEEP_VALUE = re.compile(r"(\+?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?|\+?inf(?:inity)?)([smhd]?)", re.IGNORECASE)
_PS_FLAG = re.compile(r"--?(?P<name>[a-z]+)(?:[:=](?P<value>.*))?", re.IGNORECASE)
_SEPARATORS = ";&|()`"
# 거부 안내에서 에이전트마다 다른 말 (배경 실행 · Monitor는 Claude에만 있다)
_ALTERNATIVE_MODEL = {"claude": "sonnet이나 haiku"}
_ALTERNATIVE_WAIT = {
    "claude": "배경 실행(run_in_background)이나 완료 알림(Monitor)을 쓰고, 그래도 필요하면 30초 미만으로 나눈다.",
}


class Call(NamedTuple):
    command: str | None
    model: str | None  # 하위 에이전트 호출의 model
    background: bool  # 배경 실행이면 기다림이 대화를 붙잡지 않는다
    agent: str = "claude"


def parse(agent: str, data: object) -> Call | None:
    """훅 입력 → Call. 모르는 모양이면 None (막지 않는다)."""
    if not isinstance(data, dict):
        return None
    if agent == "antigravity":
        call = data.get("toolCall")
        if not isinstance(call, dict) or call.get("name") != "run_command":
            return None
        args = call.get("args")
        command = args.get("CommandLine") if isinstance(args, dict) else None
        return Call(command if isinstance(command, str) else None, None, False, agent)
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command, model = tool_input.get("command"), tool_input.get("model")
    return Call(
        command if isinstance(command, str) else None,
        model if isinstance(model, str) and data.get("tool_name") in _SPAWN_TOOLS else None,
        tool_input.get("run_in_background") is True,
        agent,
    )


def _skip_heredocs(text: str, i: int, delimiters: list[str]) -> int:
    """heredoc 본문(끝 표시 줄까지)을 건너뛴 위치."""
    for delimiter in delimiters:
        while i < len(text):
            end = text.find("\n", i)
            end = len(text) if end < 0 else end
            line, i = text[i:end], end + 1
            if line.strip() == delimiter:
                break
    return i


def _commands(text: str) -> list[tuple[list[str], bool]]:
    """셸 글 → 명령마다 (단어 목록, 배경 여부). 따옴표는 벗기고, 주석 · heredoc 본문은 버린다.

    배경 = 홑 `&`로 끝나는 목록(`a && b &`)이나 그룹(`(a; b) &`)에 든 명령. `&&` · `&>` · `>&`는 배경이 아니다.
    shortcut: 변수 · 확장 · 백슬래시 이스케이프는 풀지 않는다. 필요해지면 셸 파서를 쓴다.
    """
    commands: list[tuple[list[str], bool]] = []
    list_start, group_starts = 0, []  # 현재 목록(`;` · 줄바꿈 · `&`로 나뉨)의 첫 명령 위치 / 열린 `(` 앞의 위치
    words: list[str] = []
    word: str | None = None  # None = 열린 단어 없음 (빈 따옴표 ""도 단어를 연다)
    heredocs: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char in "'\"":
            end, chunk = i + 1, []
            while end < len(text) and text[end] != char:
                if char == '"' and text[end] == "\\" and text[end + 1:end + 2] in ('"', "\\"):
                    end += 1
                chunk.append(text[end])
                end += 1
            word, i = (word or "") + "".join(chunk), end + 1
        elif char == "#" and word is None:
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif char == "<" and not text.startswith("<<<", i) and (heredoc := _HEREDOC.match(text, i)):
            heredocs.append(heredoc[2])
            i = heredoc.end()
        elif char.isspace() or char in _SEPARATORS:
            if word is not None:
                words.append(word)
                word = None
            if words and (char == "\n" or char in _SEPARATORS):
                commands.append((words, False))
                words = []
            if char in ";\n":
                list_start = len(commands)
            elif char == "(":
                group_starts.append(list_start)
                list_start = len(commands)
            elif char == ")" and group_starts:
                list_start = group_starts.pop()
            elif char == "&" and text[i + 1:i + 2] not in ("&", ">") and text[i - 1:i] not in ("&", ">", "<"):
                commands[list_start:] = [(w, True) for w, _ in commands[list_start:]]
                list_start = len(commands)
            i += 1
            if char == "\n" and heredocs:
                i, heredocs = _skip_heredocs(text, i, heredocs), []
        else:
            word, i = (word or "") + char, i + 1
    if word is not None:
        words.append(word)
    if words:
        commands.append((words, False))
    return commands


def _strip_prefix(words: list[str]) -> tuple[list[str], float]:
    """명령 앞의 변수 지정 · 예약어 · 감싸는 명령(timeout, env …)을 떼고 (실제 명령부터, `timeout` 제한 초)를 돌려준다.

    제한이 없으면 inf. shortcut: 감싸는 명령의 옵션 값(`sudo -u x`, `timeout -s KILL`)은 모른다. 놓침이 잦으면 옵션 표를 둔다.
    """
    limit = float("inf")
    while words:
        head = words[0].lower()
        if head in _KEYWORDS or _ASSIGNMENT.match(head):
            words = words[1:]
        elif head in _WRAPPERS or (head == "timeout" and (words[1:2] or [""])[0].lower() != "/t"):
            words = words[1:]
            while words and words[0].startswith("-"):
                words = words[1:]
            if head == "timeout" and words:
                limit = min(limit, _to_seconds(words[0]) or float("inf"))
                words = words[1:]  # 제한 시간
        else:
            break
    return words, limit


def _to_seconds(text: str) -> float | None:
    match = _SLEEP_VALUE.fullmatch(text)
    return float(match[1]) * _UNIT_SECONDS[match[2].lower()] if match else None


def _sleep_seconds(args: list[str]) -> float:
    """`sleep` · `Start-Sleep` 인자의 합 (GNU는 인자를 더한다). 모르는 인자는 0."""
    total, i = 0.0, 0
    while i < len(args):
        arg, i = args[i], i + 1
        if flag := _PS_FLAG.fullmatch(arg):
            name = flag["name"].lower()
            scale = 0.001 if name == "ms" or "milliseconds".startswith(name) else 1 if "seconds".startswith(name) else None
            value = flag["value"]
            if value is None and scale is not None and i < len(args):
                value, i = args[i], i + 1
            if scale is not None and (seconds := _to_seconds(value or "")) is not None:
                total += seconds * scale
        elif (seconds := _to_seconds(arg)) is not None:
            total += seconds
    return total


def _worker_models(args: list[str]) -> list[str]:
    models = []
    for i, arg in enumerate(args):
        flag, equals, value = arg.partition("=")
        if flag.lower() == "--model":
            models.append(value if equals else (args[i + 1] if i + 1 < len(args) else ""))
    return models


def _shell_inner(args: list[str]) -> str | None:
    """`bash -lc "…"` · `pwsh -Command …`가 실행하는 글."""
    for i, arg in enumerate(args):
        if _SHELL_C.fullmatch(arg):
            return " ".join(args[i + 1:])
    return None


def _scan(command: str, depth: int = 0) -> tuple[float, list[str]]:
    """명령 글 → (sleep 초 합계, 워커 시작의 --model 값들). 명령 위치의 단어만 본다.

    shortcut: `sleep $N`, `python -c "time.sleep(60)"`, `[Threading.Thread]::Sleep`은 못 잡는다 (정적 분석 한계).
    """
    seconds, models = 0.0, []
    for raw_words, background in _commands(command):
        words, limit = _strip_prefix(raw_words)
        if not words:
            continue
        name = re.split(r"[\\/]", words[0])[-1].lower().removesuffix(".exe")
        args = words[1:]
        if name in _SHELLS and depth < 5 and (inner := _shell_inner(args)):
            inner_seconds, inner_models = _scan(inner, depth + 1)
            seconds, models = seconds + (0 if background else min(inner_seconds, limit)), models + inner_models
        elif not background and name in ("sleep", "start-sleep"):  # 배경 명령의 sleep은 대화를 붙잡지 않는다
            # shortcut: `||` · if/else · case의 서로 다른 분기 sleep도 더한다 (실제로는 하나만 돈다). 오탐이 잦으면 분기를 구분한다.
            seconds += min(_sleep_seconds(args), limit)
        elif not background and name == "timeout" and len(args) > 1 and args[0].lower() == "/t":
            seconds += _to_seconds(args[1]) or 0
        elif name.startswith("orca") and any(arg.lower() == "worker-start" for arg in args):
            models += _worker_models(args)
    return seconds, models


def _denied_model(model: str) -> str | None:
    """이름 조각이 구분자 경계에 있을 때만 (`affable-1`은 통과). `[1m]` · `@버전` · 쉼표 뒤 접미사는 먼저 뗀다."""
    for part in model.lower().split(","):
        name = re.sub(r"[\[@].*", "", part)
        if found := next((n for n in DENY_MODELS if re.search(rf"(^|[-_./:]){re.escape(n)}($|[-_./:])", name)), None):
            return found
    return None


def decide(call: Call) -> str | None:
    """거부 사유(모델에게 보여 줄 한국어 1~2문장). 통과면 None."""
    other = _ALTERNATIVE_MODEL.get(call.agent, "거부 목록에 없는 모델")
    if call.model and (name := _denied_model(call.model)):
        return f"토큰 절약 관문: 모델 {name}은 쓰지 않는다. {other}로 지정해 다시 부른다."
    if call.command:
        seconds, models = _scan(call.command)
        if name := next(filter(None, map(_denied_model, models)), None):
            return f"토큰 절약 관문: 워커 모델 {name}은 쓰지 않는다. --model을 {other}로 바꿔 다시 시작한다."
        if not call.background and seconds >= SLEEP_DENY_SECONDS:
            return (
                f"토큰 절약 관문: {seconds:g}초 sleep은 막는다. 기다림마다 대화 전체를 다시 읽는다. "
                + _ALTERNATIVE_WAIT.get(call.agent, "30초 미만으로 나눈다.")
            )
    return None


def deny_output(agent: str, reason: str) -> str:
    """에이전트가 읽는 거부 JSON. Claude · Codex는 hookSpecificOutput, Antigravity는 decision."""
    if agent == "antigravity":
        return json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False)
    return json.dumps(
        {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                "permissionDecisionReason": reason}},
        ensure_ascii=False,
    )


def main(agent: str, raw: str, out: TextIO) -> None:
    """훅 입력 JSON 1개를 판정한다. 통과 · 알 수 없는 입력은 아무것도 쓰지 않는다 (막지 않는다)."""
    try:  # 어떤 입력에도 훅이 예외로 죽지 않는다 (죽으면 도구 호출을 막지 않고 통과한다)
        call = parse(agent, json.loads(raw))
        reason = decide(call) if call else None
    except Exception:  # noqa: BLE001
        return
    if reason:
        out.write(deny_output(agent, reason))
