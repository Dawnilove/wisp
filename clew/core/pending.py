"""`~/.clew/pending/` 큐. 건마다 `<id>.json` 1개다."""

import json
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clew.core.paths import inbox_dir, pending_dir
from clew.core.rules import RULE_ID_RE, rules_dir

CAP = 20
EXPIRE_DAYS = 30
SNOOZE_MAX_DAYS = 30
TMP_STALE_S = 300
INBOX_STALE_S = 86400
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_RETRIES = 5
_RETRY_DELAY_S = 0.05


class QueueFull(ValueError):
    """큐에 자리가 없다."""


def _queued(proposal_id: str) -> Path:
    # id는 파일 경로가 된다. 형식 검사가 경로 탈출을 막는다.
    if not RULE_ID_RE.fullmatch(proposal_id):
        raise ValueError(f"제안 id 형식이 틀렸다: {proposal_id!r}")
    return pending_dir() / f"{proposal_id}.json"


def _files() -> list[Path]:
    return sorted((p for p in pending_dir().glob("*.json") if p.is_file()), key=lambda p: p.stem)


def _read(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("제안 파일의 최상위는 객체여야 한다.")
    return data


def _read_v1(path: Path) -> dict | None:
    """읽히고 v == 1이고 id가 파일 이름과 같은 건. 아니면 None."""
    try:
        data = _read(path)
    except (OSError, ValueError, RecursionError):
        return None
    return data if data.get("v") == 1 and data.get("id") == path.stem else None


def new_id(now: datetime | None = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    while True:
        proposal_id = f"{stamp}-{secrets.token_hex(3)}"
        if not _queued(proposal_id).exists() and not (rules_dir() / f"{proposal_id}.md").exists():
            return proposal_id


def count_queue() -> int:
    return len(_files())


def list_queue(limit: int | None = None) -> list[dict]:
    """`limit`이 있으면 정렬된 앞쪽 `limit`개 파일만 연다 (훅 경로의 읽기 상한)."""
    return [data for data in map(_read_v1, _files()[:limit]) if data]


def load(proposal_id: str) -> dict:
    return _read(_queued(proposal_id))


def load_for_reject(proposal_id: str) -> dict | None:
    """`load`와 같지만 파일이 있는데 읽을 수 없으면 None. 깨진 파일도 지울 수 있어야 한다."""
    path = _queued(proposal_id)  # id 형식이 틀리면 여기서 ValueError. 삭제 대상은 pending/ 바로 아래뿐이다.
    try:
        return _read(path)
    except (OSError, ValueError, RecursionError):
        if not path.is_file():
            raise
        return None


def write(proposal: dict) -> Path:
    target = _queued(proposal["id"])
    if not target.exists() and count_queue() >= CAP:
        raise QueueFull("큐 가득")
    replace_json(target, proposal)
    return target


def replace_json(target: Path, data: dict) -> None:
    """임시 파일(`<이름>.<pid>.tmp`)에 쓰고 교체한다."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for attempt in range(_RETRIES + 1):
            try:
                os.replace(temp, target)
                return
            except PermissionError:
                # Windows는 다른 프로세스가 읽는 파일을 바꾸지 못한다.
                if attempt == _RETRIES:
                    raise
                time.sleep(_RETRY_DELAY_S)
    finally:
        temp.unlink(missing_ok=True)


def parse_time(value: object) -> datetime | None:
    """`TIME_FORMAT` 문자열 → UTC 시각. 형식이 틀리면 None."""
    try:
        return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def is_snoozed(entry: dict, now: datetime) -> bool:
    until = parse_time(entry.get("snoozed_until"))
    return until is not None and until > now


def snooze(proposal_id: str, days: int, now: datetime | None = None) -> str:
    """`snoozed_until`을 지금 + days일로 바꾼다. 돌려주는 값은 그 시각 문자열이다."""
    if not 1 <= days <= SNOOZE_MAX_DAYS:
        raise ValueError(f"days는 1 ~ {SNOOZE_MAX_DAYS}이어야 한다: {days}")
    entry = load(proposal_id)
    if entry.get("v") != 1 or entry.get("id") != proposal_id:
        raise ValueError("제안 파일의 v 또는 id가 틀렸다.")
    until = ((now or datetime.now(timezone.utc)) + timedelta(days=days)).strftime(TIME_FORMAT)
    write({**entry, "snoozed_until": until})
    return until


def delete(proposal_id: str) -> None:
    _queued(proposal_id).unlink(missing_ok=True)


def _remove(path: Path) -> int:
    try:
        path.unlink()
    except OSError:
        return 0  # 다른 프로세스가 잡고 있거나 이미 지웠다. 다음 정리가 다시 본다.
    return 1


def _is_stale(path: Path, now: datetime, seconds: int) -> bool:
    try:
        return now.timestamp() - path.stat().st_mtime > seconds
    except OSError:
        return False


def _is_expired(path: Path, now: datetime) -> bool:
    data = _read_v1(path)  # v != 1은 건드리지 않는다.
    if not data:
        return False
    created = parse_time(data.get("created"))
    return created is not None and now - created > timedelta(days=EXPIRE_DAYS)


def cleanup(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    return {
        "expired": sum(_remove(p) for p in _files() if _is_expired(p, now)),
        "tmp": sum(_remove(p) for p in pending_dir().glob("*.json.*.tmp") if _is_stale(p, now, TMP_STALE_S)),
        "inbox": sum(_remove(p) for p in inbox_dir().glob("*.json") if _is_stale(p, now, INBOX_STALE_S)),
    }
