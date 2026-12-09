"""훅 stdin(dict) → 신호 줄. 허용 필드만 새 dict에 옮긴다 (원문은 버린다). 순수 함수만 둔다."""

import hashlib
import os
import re
from datetime import datetime, timezone

KINDS = ("turn_start", "turn_end")  # 훅 argv의 <kind>. "error"는 argv로 받지 않는다
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

_PERMISSION_MODES = ("default", "plan", "acceptEdits", "auto", "dontAsk", "bypassPermissions")
_REASON = re.compile(r"[A-Za-z_]{1,32}")
_ERROR_WORDS = (
    ("timeout", ("timeout", "timed out", "deadline")),
    ("rate_limit", ("rate limit", "quota", "429")),
    ("permission", ("permission", "denied", "forbidden", "401", "403")),
    ("network", ("network", "connect", "unreachable", "dns")),
    ("cancelled", ("cancel", "abort", "interrupt")),
)


def classify_error(text: str) -> str:
    lowered = text.lower()
    for category, words in _ERROR_WORDS:
        if any(word in lowered for word in words):
            return category
    return "other"


def _project_hash(salt: str, cwd: str) -> str:
    normalized = os.path.normcase(os.path.normpath(cwd))
    # surrogatepass: JSON의 짝 없는 서로게이트가 있어도 해시는 만든다.
    return hashlib.sha256((salt + normalized).encode("utf-8", "surrogatepass")).hexdigest()[:8]


def _optional_fields(agent: str, kind: str, data: dict) -> dict:
    fields = {}
    if agent != "antigravity":
        mode = data.get("permission_mode")
        if isinstance(mode, str) and mode in _PERMISSION_MODES:
            fields["permission_mode"] = mode
    elif kind == "turn_end":
        reason = data.get("terminationReason")
        if isinstance(reason, str) and _REASON.fullmatch(reason):
            fields["terminationReason"] = reason
        number = data.get("executionNum")
        if type(number) is int and 0 <= number <= 1_000_000:
            fields["executionNum"] = number
    return fields


def build(agent: str, kind: str, data: dict, salt: str, now: datetime) -> list[dict]:
    """신호 0 ~ 2건."""
    cwd = data.get("cwd") if isinstance(data, dict) else None
    if not isinstance(cwd, str) or not cwd:
        return []
    base = {
        "v": 1,
        "ts": now.astimezone(timezone.utc).strftime(TS_FORMAT),
        "agent": agent,
        "kind": kind,
        "proj": _project_hash(salt, cwd),
    }
    records = [base | _optional_fields(agent, kind, data)]
    error = data.get("error")
    if agent == "antigravity" and kind == "turn_end" and error:
        records.append(base | {"kind": "error", "error_class": classify_error(str(error))})
    return records
