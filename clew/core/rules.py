"""승인 규칙의 형식: 파일 이름 = 규칙 ID, 첫 줄 = `agents:`, 빈 줄, 본문."""

import re
from pathlib import Path

from clew.core.paths import AGENTS, profile_dir
from clew.core.profile_repo import run_git

# `$`는 끝의 개행을 허용하므로 쓸 때는 항상 fullmatch다.
RULE_ID_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}")
RULE_FILE_RE = re.compile(rf"rules/{RULE_ID_RE.pattern}\.md")  # profile 폴더 기준 상대 경로


def rules_dir() -> Path:
    return profile_dir() / "rules"


def parse_rule(text: str) -> tuple[tuple[str, ...], str]:
    """(적용 에이전트, 본문). `agents: all`이면 모든 에이전트다."""
    lines = text.removeprefix("﻿").replace("\r\n", "\n").split("\n")
    key, colon, value = lines[0].partition(":")
    if key.strip() != "agents" or not colon or len(lines) < 2 or lines[1].strip():
        raise ValueError("규칙 파일 형식이 틀렸다: 첫 줄 `agents: ...`, 둘째 줄 빈 줄.")
    names = tuple(name.strip() for name in value.split(","))
    if names == ("all",):
        names = AGENTS
    elif not set(names) <= set(AGENTS):
        raise ValueError(f"알 수 없는 에이전트: {value.strip()}")
    return names, "\n".join(lines[2:]).strip("\n")


def _committed_names() -> list[str]:
    # 작업 폴더의 파일은 승인 전일 수 있다. 커밋(= 승인)한 것만 규칙이다.
    if not profile_dir().exists():
        return []
    listed = run_git("ls-tree", "-z", "--name-only", "HEAD", "--", "rules/").split("\0")
    return sorted(name for name in listed if RULE_FILE_RE.fullmatch(name))


def committed_rules() -> list[tuple[str, str]]:
    """`HEAD`의 규칙 (상대 경로, 내용), ID 오름차순. profile이 없으면 빈 목록."""
    rules = []
    # shortcut: 규칙 1건당 git 1회. 수백 건이 되면 `git cat-file --batch`로 바꾼다.
    for name in _committed_names():
        text = run_git("show", f"HEAD:{name}")
        if "�" in text:  # run_git은 깨진 바이트를 U+FFFD로 바꾼다.
            raise ValueError(f"{profile_dir() / name}: UTF-8이 아니다.")
        rules.append((name, text))
    return rules


def count_rules() -> int:
    """승인 규칙 수 = `HEAD`의 `profile/rules/<규칙 ID>.md` 수. core의 핵심 규칙은 세지 않는다."""
    return len(_committed_names())
