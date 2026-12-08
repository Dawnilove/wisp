"""대기 제안 알림. 네트워크 모듈을 import하지 않는다. 파일 쓰기는 `notified`만 한다."""

from datetime import datetime, timedelta, timezone

from wisp.core import notified, paths, pending

REMIND = timedelta(hours=24)  # 새 건이 없어도 이만큼 지나면 다시 알린다
_TEMPLATE = "[wisp] 규칙 제안 {count}건 대기. 확인: wisp pending"  # 문구는 여기 한 곳이다


def _active(now: datetime) -> dict[str, datetime]:
    """만료되지 않았고 미루지 않은 건의 {id: 생성 시각}. 큐는 CAP개 파일까지만 연다."""
    oldest = now - timedelta(days=pending.EXPIRE_DAYS)
    result = {}
    for entry in pending.list_queue(limit=pending.CAP):
        created = pending.parse_time(entry.get("created"))
        if created is not None and created >= oldest and not pending.is_snoozed(entry, now):
            result[entry["id"]] = created
    return result


def active_count(now: datetime | None = None) -> int:
    """만료되지 않았고 미루지 않은 대기 건수."""
    return len(_active(now or datetime.now(timezone.utc)))


def notice_text(count: int) -> str:
    # shortcut: 한국어 문구뿐이다. 다른 언어가 필요해지면 profile.json의 언어를 캐시로 읽는 인자를 그때 더한다.
    if count < 1:
        raise ValueError(f"대기 건수는 1 이상이어야 한다: {count}")
    return _TEMPLATE.format(count=count)


def _has_new(active: dict[str, datetime], seen: notified.Seen) -> bool:
    if seen.ids is not None:
        return not active.keys() <= seen.ids  # 시각이 아니라 id로 본다: 같은 초에 생긴 건도 놓치지 않는다
    return any(c > seen.last for c in active.values())  # 옛 형식 파일: 다음 알림부터 ids가 쓰인다


def notice_line(agent: str, now: datetime | None = None) -> str | None:
    """새 건이 생겼거나 REMIND가 지났을 때만 문구를 돌려준다. 알 수 없는 agent는 ValueError."""
    if agent not in paths.AGENTS:
        raise ValueError(f"알 수 없는 에이전트: {agent!r}")
    now = now or datetime.now(timezone.utc)
    active = _active(now)
    if not active:
        return None  # 대기가 없으면 notified 파일을 읽지 않는다
    seen = notified.read(agent)
    if seen.last is not None and seen.last > now:
        seen = notified.Seen(None, None)  # 미래 시각은 시계 이상이다
    if not (seen.last is None or _has_new(active, seen) or now - seen.last >= REMIND):
        return None
    try:
        notified.write_last(agent, now, active)  # 쓰지 못한 채 출력하면 매 턴 반복한다
    except OSError:
        return None
    return notice_text(len(active))


def fallback_line(now: datetime | None = None) -> str | None:
    """훅 알림이 없는 에이전트용 폴백 1줄 (`wisp pending|status|sync|doctor` 끝). 파일을 쓰지 않는다."""
    count = active_count(now)
    return f"대기 제안 {count}건. 확인: wisp pending" if count > 0 else None
