"""주간 카운터 `stats.json`. 승인 · 거절 · 수정 건수만 담는다."""

import json
from datetime import datetime, timedelta, timezone

from wisp.core import paths, pending

KINDS = ("approve", "reject", "edit")
WEEKS_KEPT = 12


def week_of(now: datetime) -> str:
    return now.strftime("%G-W%V")


def _recent(weeks: int, now: datetime | None) -> list[str]:
    """현재 주부터 과거로 weeks개."""
    now = now or datetime.now(timezone.utc)
    return [week_of(now - timedelta(weeks=back)) for back in range(weeks)]


def _load() -> dict:
    """주 → 카운터. 없거나 깨진 파일은 빈 값. 읽지 못하면 OSError (빈 값으로 덮어쓰지 않는다)."""
    try:
        data = json.loads(paths.stats_file().read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, ValueError, RecursionError):
        return {}
    weeks = data.get("weeks") if isinstance(data, dict) and data.get("v") == 1 else None
    return weeks if isinstance(weeks, dict) else {}


def _counts(week: object) -> dict:
    week = week if isinstance(week, dict) else {}
    # `type is int`: JSON의 true는 건수가 아니다.
    return {kind: week[kind] if type(week.get(kind)) is int and week[kind] >= 0 else 0 for kind in KINDS}


def bump(kind: str, now: datetime | None = None) -> None:
    """이번 주의 kind를 1 늘린다. 동시 실행은 마지막 쓰기가 이긴다. 실패는 OSError."""
    if kind not in KINDS:
        raise ValueError(f"모르는 카운터: {kind!r}")
    kept = _recent(WEEKS_KEPT, now)
    stored = _load()
    weeks = {week: _counts(stored[week]) for week in kept if week in stored}
    weeks.setdefault(kept[0], _counts(None))[kind] += 1
    pending.replace_json(paths.stats_file(), {"v": 1, "weeks": weeks})


def read(weeks: int = 1, now: datetime | None = None) -> list[tuple[str, dict]]:
    """[(주, 카운터)] 현재 주부터. 없는 주 · 깨진 파일은 0, 읽기 실패는 OSError."""
    stored = _load()
    return [(week, _counts(stored.get(week))) for week in _recent(weeks, now)]


def zero(weeks: int = 1, now: datetime | None = None) -> list[tuple[str, dict]]:
    """읽기 실패 때 보일 0 카운터 (읽기 실패는 경고만 내고 종료 코드는 그대로)."""
    return [(week, _counts(None)) for week in _recent(weeks, now)]
