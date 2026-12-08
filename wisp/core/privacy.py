"""저장 직전 개인정보 검사. 찾은 종류 이름만 돌려준다 (값은 돌려주지 않는다)."""

import getpass
import re

from wisp.core import guard

_EXTRA = (
    ("드라이브 경로", re.compile(r"[A-Za-z]:[\\/]")),
    ("UNC 경로", re.compile(r"\\\\[^\\\s]+\\")),
    ("세션 ID", re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)),
)


def _os_users() -> list[str]:
    try:
        return [getpass.getuser()]
    except (OSError, KeyError, ImportError):
        return []


def find(text: str) -> list[str]:
    """빈 목록이면 통과다."""
    kinds = [finding.kind for finding in guard.scan(text, users=_os_users())]
    kinds += [kind for kind, pattern in _EXTRA if pattern.search(text)]
    return list(dict.fromkeys(kinds))
