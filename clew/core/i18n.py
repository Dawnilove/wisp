"""CLI 출력 언어 판별 · 번역 헬퍼 (`CLEW_LANG` 환경변수 > `profile.json` `language` > 기본 `ko`)."""

import os

from clew.core import profile_repo

_SUPPORTED = ("ko", "en")


def current_lang() -> str:
    """현재 CLI 출력 언어 (`"ko"` 또는 `"en"`).

    1. `CLEW_LANG` 환경변수가 `"en"` 또는 `"ko"`이면 우선 사용.
    2. 아니면 `profile.json`의 `language`를 읽고(파일 없음 · 오류 시 `"ko"` 폴백),
       `"en"`이면 `"en"`, 그 외 `"ko"`.
    """
    env = os.environ.get("CLEW_LANG", "").strip().lower()
    if env in _SUPPORTED:
        return env
    try:
        lang = profile_repo.read_profile().get("language", "ko")
    except (OSError, ValueError, RecursionError):
        return "ko"
    return "en" if isinstance(lang, str) and lang.strip().lower() == "en" else "ko"


def is_en() -> bool:
    """현재 CLI 출력 언어가 영문(`"en"`)이면 True."""
    return current_lang() == "en"


def t(ko: str, en: str) -> str:
    """현재 언어에 맞춰 한국어 또는 영문 문자열을 돌려준다."""
    return en if current_lang() == "en" else ko
