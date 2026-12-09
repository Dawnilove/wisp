"""에이전트 정의 원본(`clew/agents/*.md`) 1벌을 Claude · Antigravity · Codex 형식으로 렌더하고, 파일 단위로 설치 · 제거한다.

홈 폴더를 직접 쓰지 않는다. 대상 폴더는 호출자가 넘긴다 (`TARGET_DIRS`는 홈 기준 상대 경로 안내).
"""

import json
from dataclasses import dataclass
from pathlib import Path

from clew.core.atomic import write_atomic
from clew.core.render import LANGUAGE_NAMES

SOURCES = Path(__file__).parent.parent / "agents"
AGENTS = ("claude", "codex", "antigravity")
# 홈 기준 상대 경로. Codex · Antigravity가 이 폴더를 읽는지는 확인하지 못했다 (옛 설치 스크립트가 쓰던 위치).
TARGET_DIRS = {
    "claude": (".claude", "agents"),
    "codex": (".codex", "agents"),
    "antigravity": (".gemini", "config", "agents"),
}
_SUFFIX = {"claude": ".md", "antigravity": ".md", "codex": ".toml"}
_MARK_MD = "<!-- clew-agent -->"
_MARK_TOML = "# clew-agent"

# 등급 → 에이전트별 값. 실제 모델 이름은 여기에만 둔다 (원본 본문 · 설명에 쓰지 않는다).
_CLAUDE_MODEL = {"light": ("haiku", None), "design": ("opus", "high"), "review": ("opus", "high"), "build": ("inherit", "medium")}
_ANTIGRAVITY_MODEL = {"light": "flash", "design": "pro", "review": "pro", "build": "pro"}
_CODEX_EFFORT = {"light": "low", "design": "high", "review": "high", "build": "medium"}
# 등급 → 읽기 · 실행 · 편집 도구. Claude의 build는 `tools`를 생략한다 (= 전부).
_CLAUDE_TOOLS = {"light": "Read, Glob, Grep", "design": "Read, Glob, Grep", "review": "Read, Glob, Grep, Bash, PowerShell", "build": None}
_ANTIGRAVITY_READ = ("view_file", "list_dir", "find_by_name", "grep_search")
_ANTIGRAVITY_TOOLS = {
    "light": _ANTIGRAVITY_READ,
    "design": _ANTIGRAVITY_READ,
    "review": _ANTIGRAVITY_READ + ("run_command",),
    "build": _ANTIGRAVITY_READ + ("write_to_file", "replace_file_content", "multi_replace_file_content", "run_command"),
}
_EDIT_TOOL = {
    "claude": "Edit 또는 Write 도구",
    "antigravity": "`replace_file_content` 또는 `write_to_file`",
    "codex": "`apply_patch`",
}


@dataclass(frozen=True)
class AgentSource:
    name: str
    description: str
    tier: str
    body: str


def _parse_source(text: str) -> AgentSource:
    """`---` 머리의 `key: value` 줄 3개(name · description · tier) + 본문. 머리는 한 줄 값만 안다."""
    _, head, body = text.replace("\r\n", "\n").split("---\n", 2)
    meta = dict(line.split(": ", 1) for line in head.splitlines() if line)
    source = AgentSource(meta["name"], meta["description"], meta["tier"], body.strip("\n") + "\n")
    if source.tier not in _CLAUDE_MODEL:
        raise ValueError(f"{source.name}: 모르는 등급 {source.tier!r}")
    # 설명은 Claude · Antigravity 머리에 따옴표 없이 들어간다. YAML이 다르게 읽는 모양을 막는다.
    if ": " in source.description or " #" in source.description or source.description[0] in "\"'[{&*!|>%@`-":
        raise ValueError(f"{source.name}: 설명이 YAML 한 줄 값으로 안전하지 않다")
    return source


def load_sources(folder: Path = SOURCES) -> list[AgentSource]:
    return [_parse_source(path.read_text(encoding="utf-8-sig")) for path in sorted(folder.glob("*.md"))]


def _body(source: AgentSource, agent: str, language: str) -> str:
    text = source.body.replace("{language}", LANGUAGE_NAMES.get(language, language)).replace("{edit_tool}", _EDIT_TOOL[agent])
    if "{" in text:  # 남은 자리표시는 원본 오타다.
        raise ValueError(f"{source.name}: 채워지지 않은 자리표시가 있다")
    return text


def _render_claude(source: AgentSource, language: str) -> str:
    model, effort = _CLAUDE_MODEL[source.tier]
    head = [f"name: {source.name}", f"description: {source.description}", f"model: {model}"]
    if effort:
        head.append(f"effort: {effort}")
    if _CLAUDE_TOOLS[source.tier]:
        head.append(f"tools: {_CLAUDE_TOOLS[source.tier]}")
    return "---\n" + "\n".join(head) + "\n---\n\n" + _body(source, "claude", language) + _MARK_MD + "\n"


def _render_antigravity(source: AgentSource, language: str) -> str:
    head = [f"name: {source.name}", f"description: {source.description}", "tools:"]
    head += [f"  - {tool}" for tool in _ANTIGRAVITY_TOOLS[source.tier]]
    head += ["subagent: true", "mainAgent: false", f"model: {_ANTIGRAVITY_MODEL[source.tier]}"]
    return "---\n" + "\n".join(head) + "\n---\n\n" + _body(source, "antigravity", language) + _MARK_MD + "\n"


def _render_codex(source: AgentSource, language: str) -> str:
    body = _body(source, "codex", language)
    if "'''" in body:  # 리터럴 문자열은 이스케이프가 없어 이 3글자로만 끝난다.
        raise ValueError(f"{source.name}: 본문에 ''' 가 있어 TOML 리터럴 문자열로 쓸 수 없다")
    return (
        f"{_MARK_TOML}\n"
        f"name = {json.dumps(source.name, ensure_ascii=False)}\n"
        f"description = {json.dumps(source.description, ensure_ascii=False)}\n"
        f'model_reasoning_effort = "{_CODEX_EFFORT[source.tier]}"\n'
        f"developer_instructions = '''\n{body}'''\n"
    )


_RENDERERS = {"claude": _render_claude, "antigravity": _render_antigravity, "codex": _render_codex}


def render(source: AgentSource, agent: str, language: str = "ko") -> str:
    """같은 입력이면 같은 문자열을 돌려준다."""
    return _RENDERERS[agent](source, language)


def render_all(agent: str, language: str = "ko", sources: list[AgentSource] | None = None) -> dict[str, str]:
    """파일 이름 → 내용. 호출자가 `TARGET_DIRS[agent]` 폴더에 넘겨 `install`한다."""
    return {s.name + _SUFFIX[agent]: render(s, agent, language) for s in (load_sources() if sources is None else sources)}


def is_clew_agent_file(path: Path) -> bool:
    """소유 표시 줄(md는 끝, toml은 첫 줄)이 있는 파일만 clew 것이다. 읽지 못하면 사용자 것으로 본다."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    return bool(lines) and (lines[0] == _MARK_TOML or lines[-1] == _MARK_MD)


def install(folder: Path, files: dict[str, str]) -> tuple[list[str], list[str]]:
    """(쓴 파일 이름, 경고). 같은 이름의 비-clew 파일은 경고하고 건너뛴다. 내용이 같으면 다시 쓰지 않는다."""
    written, warnings = [], []
    for name, text in files.items():
        path = folder / name
        if path.exists() and not is_clew_agent_file(path):
            warnings.append(f"{path}: clew가 만든 파일이 아니라 건너뛴다. 지우고 다시 설치하면 clew 정의로 바뀐다.")
        elif not path.is_file() or path.read_text(encoding="utf-8") != text:
            write_atomic(path, text.encode("utf-8"), backup=False)  # LF 그대로 쓴다 (Windows 기본 줄바꿈 변환을 피한다).
            written.append(name)
    return written, warnings


def remove(folder: Path, names: list[str]) -> list[str]:
    """소유 표시가 있는 파일만 지운다. 지운 파일 이름을 돌려준다. 빈 폴더는 남긴다."""
    removed = []
    for name in names:
        path = folder / name
        if path.is_file() and is_clew_agent_file(path):
            path.unlink()
            removed.append(name)
    return removed
