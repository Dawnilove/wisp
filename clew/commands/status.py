"""`clew status`: 제안 건수 · 승인 규칙 수 · 마지막 신호 · 수집 상태 1줄. 읽기만 한다."""

import argparse
import re
import sys

from clew.core import status
from clew.core.i18n import is_en, t

_STATUS_RE = re.compile(
    r"^clew: 제안 (?P<pending>\S+)건 · 승인 규칙 (?P<rules>\S+)개 · 마지막 신호 (?P<last>.+?)"
    r"(?: · 수집 꺼짐 \((?P<reasons>[^)]+)\))?$"
)
_REASON_EN = {
    "동의 미기록": "consent not recorded",
    "동의 아니오": "consent declined",
    "멈춤": "paused",
}


def _format_en(line: str) -> str:
    match = _STATUS_RE.match(line)
    if not match:
        return line
    pending = match.group("pending")
    rules = match.group("rules")
    last = "none" if match.group("last") == "없음" else match.group("last")
    out = f"clew: {pending} pending · {rules} rules · last signal {last}"
    reasons = match.group("reasons")
    if reasons:
        translated = " · ".join(_REASON_EN.get(part, part) for part in reasons.split(" · "))
        out += f" · collection off ({translated})"
    return out


def run(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="clew status").parse_args(argv)
    try:
        line = status.status_line()
    except (OSError, ValueError, RecursionError) as error:
        print(t(f"status 실패: {error}", f"status failed: {error}"), file=sys.stderr)
        return 1
    print(_format_en(line) if is_en() else line)
    return 0
