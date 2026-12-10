"""설정 JSON의 텍스트 수준 편집. 재직렬화하지 않아 건드리지 않은 바이트가 그대로 남는다.

되돌림 규칙(상태 파일 없이 원본 바이트를 복원한다):
- 새로 만든 키는 `json.dumps` 기본 모양으로 쓴다. 안이 clew 것뿐이고 모양이 같으면 키째 지운다.
- 원래 비어 있던 `{}` · `[]`에는 앞뒤 공백 1칸을 붙여 넣는다. 사용자의 빈 키는 남는다.
- 다른 프로그램이 설정을 다시 정렬해 모양이 달라져도, 최상위 `clew-hook` 키는 안이 전부 빈 배열이면 키째 지운다.
shortcut: 최상위 `clew-hook` 말고 다시 정렬된 키(`hooks` 아래 빈 이벤트)는 빈 배열이 남을 수 있다. 문제가 되면 설치 기록을 둔다.
"""

import json
import re
from dataclasses import dataclass, field
from json.decoder import scanstring
from pathlib import Path
from typing import NamedTuple

from clew.core.atomic import backup_path, write_atomic

TOKEN = "clew-hook"
# 진입 파일 이름(`clew-hook.py`) 또는 모듈 실행(`-m clew.hook`) 전체만 clew 것이다.
# 부분 문자열로 판정하면 `my-clew-hooks/` · `clew.hook2` 같은 사용자 훅을 지운다.
_ENTRY = re.compile(r"""(?<![^\\/\s"'])clew-hook\.py(?![\w.-])|(?<=\s)-m\s+clew\.hook(?![\w.-])""")
_KIND = re.compile(r"""(?:(?<![^\\/\s"'])clew-hook\.py"?|(?<=\s)-m\s+clew\.hook)\s+\w+\s+(\w+)""")
_CREATED = b"{}\n"  # clew가 없던 설정 파일을 만들 때의 시작 모양
_SCOPES = ("hooks", TOKEN)  # 이 최상위 키 밖은 읽지도 고치지도 않는다.
_BOM = b"\xef\xbb\xbf"
_WS = " \t\r\n"


class Row(NamedTuple):
    """설치할 훅 1개. `plan_install`은 (event, command) 2칸 튜플도 받는다."""

    event: str
    command: str
    matcher: str | None = None
    timeout: int = 10


class SettingsError(ValueError):
    """설정 파일이 깨졌거나 예상한 모양이 아니다. 원본은 바꾸지 않았다."""


@dataclass
class _Node:
    start: int
    end: int
    value: object
    items: list["_Item"] = field(default_factory=list)


@dataclass
class _Item:
    start: int  # 객체는 키의 시작, 배열은 값의 시작
    key: str | None
    node: _Node

    @property
    def end(self) -> int:
        return self.node.end


def _skip(text: str, i: int) -> int:
    while i < len(text) and text[i] in _WS:
        i += 1
    return i


def _parse(text: str, i: int = 0) -> _Node:
    """이미 유효성을 확인한 JSON을 위치 정보와 함께 읽는다."""
    start = i = _skip(text, i)
    if text[i] not in "{[":
        value, end = json.JSONDecoder().raw_decode(text, i)
        return _Node(start, end, value)
    is_object = text[i] == "{"
    items: list[_Item] = []
    i = _skip(text, i + 1)
    while text[i] not in "}]":
        item_start, key = i, None
        if is_object:
            key, i = scanstring(text, i + 1)
            i = _skip(text, i) + 1  # ':'
        node = _parse(text, i)
        items.append(_Item(item_start, key, node))
        i = _skip(text, node.end)
        if text[i] == ",":
            i = _skip(text, i + 1)
    value = {x.key: x.node.value for x in items} if is_object else [x.node.value for x in items]
    return _Node(start, i + 1, value, items)


def _load(text: str) -> _Node:
    try:
        data = json.loads(text)
    except ValueError as error:
        raise SettingsError(f"JSON이 깨졌다: {error}") from error
    if not isinstance(data, dict):
        raise SettingsError("최상위 값이 객체가 아니다")
    return _parse(text)


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _insert(text: str, node: _Node, snippet: str) -> str:
    if not node.items:
        at = node.start + 1
        return f"{text[:at]} {snippet} {text[at:]}"
    last = node.items[-1]
    before = text[: last.start]
    gap = before[len(before.rstrip(_WS)) :] or " "
    return f"{text[:last.end]},{gap}{snippet}{text[last.end:]}"


def is_clew(command: str) -> bool:
    return _ENTRY.search(command) is not None


def hook_entry(
    agent: str, event: str, command: str, matcher: str | None = None, timeout: int = 10
) -> tuple[list[str], dict]:
    """에이전트별 (배열 경로, 배열에 넣을 원소)."""
    if not is_clew(command):  # 나중에 지울 수 없는 엔트리는 넣지 않는다.
        raise SettingsError(f"command에 {TOKEN}.py 또는 -m clew.hook이 없다")
    hook = {"type": "command", "command": command, "timeout": timeout}
    if agent in ("antigravity", "codex"):  # Codex는 PowerShell -Command로 훅을 띄워, 따옴표 시작 command가 구문 오류가 된다.
        hook["command"] = f'cmd /c "{command}"'
    element = {"hooks": [hook]} if matcher is None else {"matcher": matcher, "hooks": [hook]}
    if agent == "antigravity":  # matcher가 없는 이벤트는 평면, 있는 이벤트(PreToolUse)는 중첩이 아니면 무시된다.
        return [TOKEN, event], hook if matcher is None else element
    return ["hooks", event], element


def add_hook(
    text: str, agent: str, event: str, command: str, matcher: str | None = None, timeout: int = 10
) -> str:
    """이벤트 배열 끝에 clew 엔트리를 넣는다. 같은 엔트리가 있으면 그대로 둔다."""
    path, element = hook_entry(agent, event, command, matcher, timeout)
    node = _load(text)
    for depth, key in enumerate(path):
        if not isinstance(node.value, dict):
            raise SettingsError(f"객체가 아니다: {'.'.join(path[:depth])}")
        found = [x for x in node.items if x.key == key]
        if not found:
            value: object = [element]
            for inner in reversed(path[depth + 1 :]):
                value = {inner: value}
            return _insert(text, node, f"{_dump(key)}: {_dump(value)}")
        node = found[-1].node
    if not isinstance(node.value, list):
        raise SettingsError(f"배열이 아니다: {'.'.join(path)}")
    return text if element in node.value else _insert(text, node, _dump(element))


def _only_clew(value: object) -> bool:
    if isinstance(value, dict):
        if isinstance(value.get("command"), str):
            return is_clew(value["command"])
        if isinstance(value.get("hooks"), list):
            return _only_clew(value["hooks"])
        value = list(value.values())
    return isinstance(value, list) and bool(value) and all(map(_only_clew, value))


def _find_removable(text: str, node: _Node, items: list[_Item]) -> tuple[_Node, int] | None:
    for item in items:
        # 배열 원소는 항상 지운다. 키는 우리가 만든 모양일 때만 지운다.
        if _only_clew(item.node.value) and (
            item.key is None
            or text[item.start : item.end] == f"{_dump(item.key)}: {_dump(item.node.value)}"
        ):
            return node, node.items.index(item)
        found = _find_removable(text, item.node, item.node.items)
        if found:
            return found
    return None


def _find_hollow(root: _Node) -> tuple[_Node, int] | None:
    """다시 정렬되어 모양이 달라진 최상위 `clew-hook` 키. 안이 전부 빈 배열이면 키째 지운다."""
    for index, item in enumerate(root.items):
        value = item.node.value
        if item.key == TOKEN and isinstance(value, dict) and value and all(v == [] for v in value.values()):
            return root, index
    return None


def _delete(text: str, node: _Node, index: int) -> str:
    items = node.items
    start, end = items[index].start, items[index].end
    if len(items) == 1:
        if text[node.start + 1 : start] == " " and text[end] == " ":
            start, end = start - 1, end + 1
    elif index < len(items) - 1:
        end = items[index + 1].start
    else:
        start = items[index - 1].end
    return text[:start] + text[end:]


def remove_hooks(text: str) -> tuple[str, list[str]]:
    """clew 엔트리만 지운다. (새 텍스트, 경고 목록)을 돌려준다."""
    warnings: list[str] = []
    while True:
        root = _load(text)
        found = _find_removable(text, root, [x for x in root.items if x.key in _SCOPES]) or _find_hollow(root)
        if not found:
            return text, warnings
        node, index = found
        item = node.items[index]
        if item.key is None and not all(_only_clew(x.node.value) for x in node.items[index + 1 :]):
            warnings.append("clew 항목 뒤에 다른 항목이 있다. clew 항목만 제거했다")
        text = _delete(text, node, index)


def _read(path: Path) -> tuple[bytes, str]:
    raw = path.read_bytes()
    bom = _BOM if raw.startswith(_BOM) else b""
    try:
        return bom, raw[len(bom) :].decode("utf-8")
    except UnicodeDecodeError as error:
        raise SettingsError(f"UTF-8이 아니다: {path}") from error


def _encode(bom: bytes, text: str) -> bytes:
    _load(text)  # 편집 결과가 깨졌으면 쓰지 않는다.
    return bom + text.encode("utf-8")


def _commands(value: object):
    if isinstance(value, dict):
        if isinstance(value.get("command"), str):
            yield value["command"]
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _commands(item)


def _clew_command_count(text: str) -> int:
    data = json.loads(text)
    return sum(is_clew(command) for scope in _SCOPES for command in _commands(data.get(scope)))


def hook_kind(command: str) -> str | None:
    """clew command의 `kind` (`... clew-hook.py" claude turn_end` · `... -m clew.hook claude turn_end` → `turn_end`)."""
    found = _KIND.search(command)
    return found.group(1) if found else None


def event_commands(path: Path, agent: str, events: tuple[str, ...]) -> list[tuple[str, str]]:
    """설정 파일에서 `events`에 걸린 (이벤트, command). 못 읽으면 빈 목록. 읽기만 한다."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return []
        # Antigravity는 최상위가 훅 묶음 이름이고, 나머지는 "hooks" 아래다.
        groups = data.values() if agent == "antigravity" else [data.get("hooks")]
        return [
            (event, command)
            for group in groups
            if isinstance(group, dict)
            for event in events
            for command in _commands(group.get(event))
        ]
    except (OSError, ValueError, RecursionError):
        return []  # 안내용이다. 깨진 설정은 편집할 때 오류가 난다.


def plan_install(path: Path, agent: str, rows: list[Row | tuple[str, str]]) -> bytes | None:
    """`rows`와 같은 clew 엔트리만 남긴 새 바이트. 바꿀 것이 없으면 None. 쓰지 않는다."""
    wanted = list(dict.fromkeys(Row(*row) for row in rows))

    def add_all(text: str) -> str:
        for row in wanted:
            text = add_hook(text, agent, *row)
        return text

    try:
        bom, text = _read(path) if path.exists() else (b"", _CREATED.decode())
        new = add_all(text)
        # 행이 모두 있고 clew command 수가 행 수와 같을 때만 그대로 둔다. 남는 것이 있으면(끈 선택 훅,
        # 바뀐 Python · 저장소 경로) 지우고 다시 넣는다.
        if new == text and _clew_command_count(text) == len(wanted):
            return None
        return _encode(bom, add_all(remove_hooks(text)[0]))
    except SettingsError as error:
        raise SettingsError(f"{path}: {error}") from None


def _made_by_clew(path: Path) -> bool:
    """`{}`만 남은 파일을 지워도 되는가. 사용자의 원본이 그 모양이었으면 남긴다."""
    backup = backup_path(path)
    return not path.is_symlink() and not (backup.exists() and backup.read_bytes() == _CREATED)


def uninstall_hooks(path: Path, backup: bool = True) -> tuple[bool, list[str]]:
    """파일에서 clew 엔트리를 지운다. (바꿨는지, 경고 목록). 파일이 없으면 아무것도 안 한다.

    `backup=False`(Orca 프로필)는 백업을 만들지 않고, `{}`만 남아도 파일을 지우지 않는다."""
    if not path.exists():
        return False, []
    bom, text = _read(path)
    new, warnings = remove_hooks(text)
    if new == text:
        return False, warnings
    data = _encode(bom, new)
    if data == _CREATED and backup and _made_by_clew(path):
        path.unlink()
    else:
        write_atomic(path, data, backup=backup)
    return True, warnings
