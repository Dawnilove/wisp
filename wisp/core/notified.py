"""`notified.<agent>.json`: 에이전트별 마지막 알림 시각과 그때 알린 제안 id. 네트워크 모듈을 import하지 않는다.

형식 `{"v": 1, "last": "YYYY-MM-DDTHH:MM:SSZ", "ids": [제안 id, ...]}`. `ids`가 없는 옛 파일도 읽는다.
세션 ID · 경로 · 프롬프트는 쓰지 않는다.
"""

import json
import os
from datetime import datetime
from typing import NamedTuple

from wisp.core import paths, pending
from wisp.core.atomic import is_link

MAX_BYTES = 4096  # 이보다 큰 파일은 깨진 것으로 본다 (훅 경로의 읽기 상한)


class Seen(NamedTuple):
    last: datetime | None  # 마지막 알림 시각
    ids: frozenset[str] | None  # 그때 알린 제안 id. 옛 형식 파일이면 None


def _file(agent: str):
    if agent not in paths.AGENTS:
        raise ValueError(f"알 수 없는 에이전트: {agent!r}")
    return paths.notified_file(agent)


def read(agent: str) -> Seen:
    """파일이 없거나 읽을 수 없거나 형식이 틀리면 `Seen(None, None)`. 알 수 없는 agent만 ValueError."""
    path = _file(agent)
    try:
        if is_link(path) or path.stat().st_size > MAX_BYTES:
            return Seen(None, None)
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return Seen(None, None)
    if not isinstance(data, dict) or data.get("v") != 1:
        return Seen(None, None)
    raw = data.get("ids")
    ids = frozenset(raw) if isinstance(raw, list) and all(isinstance(i, str) for i in raw) else None
    return Seen(pending.parse_time(data.get("last")), ids)


def read_last(agent: str) -> datetime | None:
    """마지막 알림 시각(UTC)만."""
    return read(agent).last


def write_last(agent: str, now: datetime, ids=()) -> None:
    """`last`와 알린 id를 쓴다. 실패는 OSError. 링크 파일은 쓰지 않는다.

    훅 경로의 쓰기다. 교체를 한 번만 시도하고 잠들지 않는다 (`pending.replace_json`은 최대 약 250ms 재시도한다).
    """
    path = _file(agent)
    if is_link(path):
        raise OSError(f"알림 시각 파일이 링크라 쓰지 않는다: {path}")
    data = {"v": 1, "last": now.strftime(pending.TIME_FORMAT), "ids": sorted(ids)}
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
