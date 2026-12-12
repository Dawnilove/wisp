"""`%LOCALAPPDATA%\\clew\\state.json`: `salt` · `pause` · `consent`. 훅은 읽기만 한다."""

import json
import os
import re
import secrets
from datetime import datetime, timezone

from clew.core import paths
from clew.core.signal import TS_FORMAT

CONSENT_VALUES = ("yes", "no")
_SALT = re.compile(r"[0-9a-fA-F]{32}")
_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _load() -> dict | None:
    """파일이 없으면 {}, 있는데 깨졌으면 None. 읽기 오류(OSError)는 올린다."""
    try:
        data = json.loads(paths.state_file().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _load_or_empty() -> dict:
    try:
        return _load() or {}
    except OSError:
        return {}


def _load_for_write() -> dict:
    # 읽지 못한 멈춤을 수집 켜짐으로 바꾸지 않는다.
    data = _load()
    return {"pause": True} if data is None else data


def _write(data: dict) -> None:
    target = paths.state_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def _valid(salt: object) -> bool:
    return isinstance(salt, str) and _SALT.fullmatch(salt) is not None


def read_salt() -> str | None:
    salt = _load_or_empty().get("salt")
    return salt if _valid(salt) else None


def ensure_salt() -> bool:
    """salt가 없거나 형식이 틀릴 때만 쓴다. 읽기 오류(OSError)는 올린다 (덮어쓰지 않는다)."""
    data = _load_for_write()
    if _valid(data.get("salt")):
        return False
    _write(data | {"salt": secrets.token_hex(16)})
    return True


def new_salt() -> None:
    _write(_load_for_write() | {"salt": secrets.token_hex(16)})


def read_pause() -> bool:
    try:
        data = _load()
    except OSError:
        return True
    return data is None or data.get("pause", False) is not False


def set_pause(on: bool) -> None:
    _write(_load_for_write() | {"pause": bool(on)})


def read_consent() -> dict | None:
    return _consent_in(_load_or_empty())


def _consent_in(data: dict) -> dict | None:
    consent = data.get("consent")
    if not isinstance(consent, dict) or consent.get("value") not in CONSENT_VALUES:
        return None
    at = consent.get("at")
    if not isinstance(at, str) or not _STAMP.fullmatch(at):
        return None
    return {"value": consent["value"], "at": at}


def set_consent(value: str, now: datetime | None = None) -> None:
    if value not in CONSENT_VALUES:
        raise ValueError(f"consent는 {' · '.join(CONSENT_VALUES)} 중 하나여야 한다.")
    at = (now or datetime.now(timezone.utc)).strftime(TS_FORMAT)
    _write(_load_for_write() | {"consent": {"value": value, "at": at}})


def collection() -> tuple[bool, str | None]:
    """(수집 여부, salt). 훅 시간 예산 때문에 파일을 1번만 읽는다."""
    data = _load_or_empty()  # 못 읽거나 깨졌으면 {} → 동의 없음 → 수집하지 않는다
    consent = _consent_in(data)
    on = consent is not None and consent["value"] == "yes" and data.get("pause", False) is False
    if not on:
        return False, None
    salt = data.get("salt")
    return True, salt if _valid(salt) else None


def collecting() -> bool:
    return collection()[0]
