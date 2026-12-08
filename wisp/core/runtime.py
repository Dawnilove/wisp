"""`~/.wisp/runtime.json`: wisp가 설치할 때 남기는 기록 (python 경로, PATH 추가 여부, 볼트 파일 목록)."""

import json

from wisp.core.atomic import write_atomic
from wisp.core.paths import runtime_file


def read_runtime() -> dict:
    """없거나 깨졌으면 빈 dict."""
    try:
        data = json.loads(runtime_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def save_runtime(data: dict) -> None:
    text = json.dumps(data, ensure_ascii=False) + "\n"
    write_atomic(runtime_file(), text.encode("utf-8"), backup=False)
