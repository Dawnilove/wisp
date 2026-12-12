"""Claude Stop 훅의 로직: 마지막 답이 영어 위주면 한국어로 다시 쓰게 막는다 (`language`가 `ko`이고 `enabled`일 때만).

판정(`decide`)은 순수 함수다. 파일 읽기 · 출력은 `main`이 한다. 실패는 모두 통과(fail-open)다.
"""

import json
import re
from pathlib import Path
from typing import TextIO

MIN_ENGLISH_WORDS = 4  # 이보다 짧은 영어 덩어리는 문장이 아니라 이름 · 꼬리표다
MAX_HANGUL_SHARE = 0.2  # 글자 중 한글 비율이 이보다 낮으면 영어로 읽는다
# shortcut: 기록의 끝부분만 읽는다. 한 턴이 이보다 길면(거대한 도구 출력) 중간부터 검사한다. 실제 턴이 넘으면 올린다.
TAIL_BYTES = 4 * 1024 * 1024
REASON_QUOTE = 80

# JS `\b`는 한글을 낱말 글자로 보지 않는다. re.ASCII로 같은 경계를 만든다.
_LATIN_WORD = re.compile(r"\b[A-Za-z]{2,}\b", re.ASCII)
_HANGUL = re.compile(r"[가-힣]")
_BOT_CWD = re.compile(r"[\\/]\.orca[\\/]bots[\\/]", re.IGNORECASE)

_FENCED = re.compile(r"```[\s\S]*?```")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_QUOTE = re.compile(r"^\s*>.*$", re.MULTILINE)
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_PATH = re.compile(r"\S*[\\/]\S*")
_FILE_NAME = re.compile(r"\S+\.[A-Za-z0-9]{1,5}\b", re.ASCII)
_ISSUE_REF = re.compile(r"#\d+")


def strip_allowed(text: str) -> str:
    """영어로 남아도 되는 부분(코드 · 인용 · 링크 · 경로 · 파일 이름)을 지운다."""
    for pattern in (_FENCED, _INLINE_CODE, _QUOTE, _LINK, _URL):
        text = pattern.sub(" ", text)
    text = _PATH.sub(lambda m: m.group(0) if _HANGUL.search(m.group(0)) else " ", text)  # "확인/검토"는 경로가 아니다
    return _ISSUE_REF.sub(" ", _FILE_NAME.sub(" ", text))


def is_mostly_english(text: str) -> bool:
    prose = strip_allowed(text)
    words = _LATIN_WORD.findall(prose)
    if len(words) < MIN_ENGLISH_WORDS:
        return False
    hangul = len(_HANGUL.findall(prose))
    latin = sum(len(word) for word in words)
    return hangul / (hangul + latin) < MAX_HANGUL_SHARE


def _is_user_prompt(entry: dict) -> bool:
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    content = (entry.get("message") or {}).get("content")
    return isinstance(content, str) or (
        isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "text" for c in content)
    )


def _is_turn_boundary(entry: dict) -> bool:
    # 알림 · 다른 세션의 메시지는 user가 아니라 queued_command로 온다. 턴 끝에는 stop_hook_summary가 쓰인다.
    # 이 경계가 없으면 알림으로 시작한 턴이 옛 영어 줄을 매번 다시 검사한다.
    attachment = entry.get("attachment")
    return (
        _is_user_prompt(entry)
        or (entry.get("type") == "attachment" and isinstance(attachment, dict) and attachment.get("type") == "queued_command")
        or (entry.get("type") == "system" and entry.get("subtype") == "stop_hook_summary")
    )


def current_turn_texts(transcript_lines: list[str]) -> list[str]:
    """마지막 경계 뒤에 어시스턴트가 쓴 글 덩어리들."""
    entries = []
    for line in transcript_lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # 끝부분만 읽어 잘린 첫 줄도 여기서 건너뛴다
        if isinstance(entry, dict):
            entries.append(entry)
    start = max((i + 1 for i, e in enumerate(entries) if _is_turn_boundary(e)), default=0)
    texts: list[str] = []
    for entry in entries[start:]:
        if entry.get("type") != "assistant" or entry.get("isSidechain"):
            continue
        content = (entry.get("message") or {}).get("content")
        for part in content if isinstance(content, list) else []:
            if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                texts.append(part["text"])
    return texts


def decide(payload: dict, transcript_lines: list[str], enabled: bool = True, language: str = "ko") -> dict | None:
    """막아야 하면 Claude Stop 훅 출력(dict), 아니면 None. 마지막 답만 검사한다 (도구 사이 진행 안내는 제외)."""
    if not enabled or language != "ko":
        return None
    if payload.get("stop_hook_active"):  # 다시 쓴 답을 막으면 무한 반복한다
        return None
    if _BOT_CWD.search(str(payload.get("cwd") or "")):  # 사람이 없는 Orca 봇 실행
        return None
    texts = current_turn_texts(transcript_lines)
    if not texts or not is_mostly_english(texts[-1]):
        return None
    answer = texts[-1]
    return {
        "decision": "block",
        "reason": (
            "이번 턴의 마지막 답이 영어였다. 사과 1줄을 쓰고, 그 답을 한국어로 다시 써라. "
            "코드·명령·파일 이름·인용한 공개 글(이슈·PR 원문)은 영어 그대로 둔다. "
            f'영어였던 글의 시작: "{answer.strip()[:REASON_QUOTE]}"'
        ),
    }


def read_tail_lines(path: str | Path, max_bytes: int = TAIL_BYTES) -> list[str]:
    """파일 끝 `max_bytes`를 줄로 돌려준다. 잘린 첫 줄은 JSON 해석에서 걸러진다."""
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - max_bytes))
        return f.read().decode("utf-8", errors="replace").split("\n")


def main(raw: str, out: TextIO, *, enabled: bool, language: str) -> None:
    """stdin 문자열 → 막을 때만 JSON 1개를 `out`에 쓴다. 입력 · 기록 오류는 모두 통과다."""
    if not enabled or language != "ko":
        return
    try:
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict) or not payload.get("transcript_path"):
            return
        lines = read_tail_lines(payload["transcript_path"])
    except (ValueError, OSError, TypeError):
        return  # 읽지 못한 기록이 답을 막아서는 안 된다
    result = decide(payload, lines, enabled, language)
    if result:
        out.write(json.dumps(result, ensure_ascii=False))
        out.flush()  # clew-hook.py가 os._exit(0)로 끝내므로 flush가 없으면 출력이 사라진다
