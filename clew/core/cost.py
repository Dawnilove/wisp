"""매 턴 컨텍스트에 실리는 관리 구간과 스킬 · 에이전트 description의 바이트 · 토큰 근사치와 크기 경고. 읽기만 한다."""

import json
import re
import tomllib
from math import ceil
from pathlib import Path

from clew.core import adapters, agent_defs, project_rules
from clew.core.atomic import is_link
from clew.core.paths import agent_global_file
from clew.core.profile_repo import read_profile
from clew.core.region import RegionError, region_body
from clew.core.render import render

WARN_BYTES = 18_000  # FILE_LIMIT의 75%
FILE_LIMIT = 24_000  # Antigravity는 파일 단위로 이 크기까지만 읽는다.
_MAX_DESC_FILE_BYTES = 1_048_576  # 1 MiB 초과 파일은 description 계측에서 건너뛴다.
_YAML_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]+\s*:")
_BLOCK_SCALAR_RE = re.compile(r"^([|>])([+-]?[1-9]?|[1-9]?[+-]?)(\s+#.*)?$")


def estimate_tokens(text: str) -> int:
    # 근사다 (측정으로 맞추지 않았다). 비교용이고 청구 계산에 쓰지 않는다.
    ascii_count = sum(char.isascii() for char in text)
    return ceil(ascii_count / 4) + len(text) - ascii_count


def _tokens(data: bytes) -> int:
    return estimate_tokens(data.decode("utf-8-sig", errors="replace"))


def turn_costs() -> list[dict]:
    """`profile.json`의 에이전트마다 1건. profile이 없으면 FileNotFoundError, 깨진 마커는 RegionError."""
    profile = read_profile()
    costs = []
    for agent in profile["agents"]:
        path = agent_global_file(agent)
        data = path.read_bytes() if path.exists() else b""
        try:
            region = region_body(data)
        except RegionError as error:
            raise RegionError(f"{path}: {error}") from None
        synced = region is not None
        if not synced:
            region = render(agent, profile.get("language", "ko"), profile=profile).encode("utf-8")
        costs.append({
            "agent": agent,
            "region_bytes": len(region),
            "region_tokens": _tokens(region),
            "file_bytes": len(data),
            "file_tokens": _tokens(data),
            "synced": synced,
        })
    return costs


def project_rules_cost(cwd: Path | None = None) -> dict:
    """`cwd` 프로젝트에서 SessionStart 훅이 실제로 주입할 승인 규칙의 개수 · 바이트 · 토큰."""
    try:
        rules = project_rules.approved_rules(cwd)
    except (OSError, ValueError):
        rules = []  # 훅도 오류면 아무것도 주입하지 않는다(fail-closed).
    texts = [text for _, text in rules]
    return {
        "count": len(rules),
        "bytes": sum(len(text.encode("utf-8")) for text in texts),
        "tokens": sum(estimate_tokens(text) for text in texts),
    }


def size_warnings(costs: list[dict]) -> list[str]:
    warnings = []
    for cost in costs:
        if cost["region_bytes"] > WARN_BYTES:
            warnings.append(
                f"경고: {cost['agent']} 관리 구간 {cost['region_bytes']}바이트가 18,000바이트(24,000의 75%)를 넘는다. "
                "정리: /evolve 또는 clew rollback"
            )
        if cost["agent"] == "antigravity" and cost["file_bytes"] > FILE_LIMIT:
            warnings.append(
                f"경고: antigravity 파일 전체 {cost['file_bytes']}바이트가 24,000바이트를 넘는다. 넘는 부분은 읽히지 않는다"
            )
    return warnings


def _read_text_safe(path: Path) -> str | None:
    """링크 · 크기 초과 · 읽기/UTF-8 오류 파일은 건너뛴다."""
    try:
        if is_link(path) or not path.is_file():
            return None
        if path.stat().st_size > _MAX_DESC_FILE_BYTES:
            return None
        return path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def _strip_inline_comment(value: str) -> str:
    idx = value.find(" #")
    return value[:idx].rstrip() if idx != -1 else value.rstrip()


def _parse_double_quoted(raw: str) -> str | None:
    escaped = False
    end = -1
    for i in range(1, len(raw)):
        ch = raw[i]
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == '"':
            end = i
            break
    if end == -1:
        return None
    tail = raw[end + 1 :].strip()
    if tail and not tail.startswith("#"):
        return None
    quoted = raw[: end + 1]
    try:
        parsed = json.loads(quoted)
    except ValueError:
        return None
    return parsed if isinstance(parsed, str) else None


def _parse_single_quoted(raw: str) -> str | None:
    i = 1
    chars: list[str] = []
    while i < len(raw):
        if raw[i] == "'":
            if i + 1 < len(raw) and raw[i + 1] == "'":
                chars.append("'")
                i += 2
                continue
            tail = raw[i + 1 :].strip()
            if tail and not tail.startswith("#"):
                return None
            return "".join(chars)
        chars.append(raw[i])
        i += 1
    return None


def _fold_block_lines(lines: list[str]) -> str:
    parts: list[str] = []
    paragraph: list[str] = []
    for line in lines:
        if not line.strip():
            if paragraph:
                parts.append(" ".join(paragraph))
                paragraph = []
            parts.append("")
        else:
            paragraph.append(line.strip())
    if paragraph:
        parts.append(" ".join(paragraph))
    return "\n".join(parts).strip()


def _extract_yaml_description(text: str) -> str | None:
    """YAML frontmatter(`---` ... `---`)에서 문자열 `description`을 꺼낸다. 깨진 YAML은 None."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines or lines[0].rstrip() != "---":
        return None
    close = next((i for i in range(1, len(lines)) if lines[i].rstrip() in ("---", "...")), None)
    if close is None:
        return None
    head = lines[1:close]

    description: str | None = None
    idx = 0
    while idx < len(head):
        line = head[idx]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            idx += 1
            continue
        if line[0] in (" ", "\t"):
            return None
        if not _YAML_KEY_RE.match(line):
            return None
        key, _, rest = line.partition(":")
        key = key.strip()
        raw = rest.strip()
        idx += 1

        if key != "description":
            while idx < len(head) and (not head[idx].strip() or head[idx][0] in (" ", "\t")):
                idx += 1
            continue

        block_match = _BLOCK_SCALAR_RE.match(raw)
        if block_match:
            style = block_match.group(1)
            block_lines: list[str] = []
            while idx < len(head) and (not head[idx].strip() or head[idx][0] in (" ", "\t")):
                block_lines.append(head[idx])
                idx += 1
            non_blank = [b for b in block_lines if b.strip()]
            if not non_blank:
                return None
            indent = min(len(b) - len(b.lstrip(" \t")) for b in non_blank)
            dedented = [b[indent:] if len(b) >= indent else "" for b in block_lines]
            value = "\n".join(dedented).strip() if style == "|" else _fold_block_lines(dedented)
            description = value or None
        elif raw.startswith('"'):
            joined = raw
            while _parse_double_quoted(joined) is None and idx < len(head) and (
                not head[idx].strip() or head[idx][0] in (" ", "\t")
            ):
                joined += " " + head[idx].strip()
                idx += 1
            parsed = _parse_double_quoted(joined)
            if parsed is None:
                return None
            description = parsed or None
        elif raw.startswith("'"):
            joined = raw
            while _parse_single_quoted(joined) is None and idx < len(head) and (
                not head[idx].strip() or head[idx][0] in (" ", "\t")
            ):
                joined += " " + head[idx].strip()
                idx += 1
            parsed = _parse_single_quoted(joined)
            if parsed is None:
                return None
            description = parsed or None
        elif raw == "":
            cont: list[str] = []
            while idx < len(head) and (not head[idx].strip() or head[idx][0] in (" ", "\t")):
                if head[idx].strip():
                    cont.append(head[idx].strip())
                idx += 1
            if not cont or cont[0].startswith("- ") or _YAML_KEY_RE.match(cont[0]):
                return None
            description = " ".join(cont)
        else:
            if raw[0] in "[{&*!%@`":
                return None
            parts = [_strip_inline_comment(raw)]
            while idx < len(head) and (not head[idx].strip() or head[idx][0] in (" ", "\t")):
                if head[idx].strip():
                    parts.append(_strip_inline_comment(head[idx].strip()))
                idx += 1
            description = " ".join(p for p in parts if p) or None

    return description if description and description.strip() else None


def _extract_toml_description(text: str) -> str | None:
    """TOML 파일에서 문자열 `description`을 꺼낸다. 깨진 TOML은 None."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    value = data.get("description")
    return value if isinstance(value, str) and value.strip() else None


def _desc_entry(name: str, description: str, path: Path) -> dict:
    return {
        "name": name,
        "bytes": len(description.encode("utf-8")),
        "tokens": estimate_tokens(description),
        "path": path,
    }


def _scan_skill_descriptions(agent: str) -> list[dict]:
    skills_dir = adapters.skill_target(agent).parent
    try:
        if is_link(skills_dir) or not skills_dir.is_dir():
            return []
        entries = sorted(skills_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    items: list[dict] = []
    for entry in entries:
        try:
            if is_link(entry) or not entry.is_dir():
                continue
        except OSError:
            continue
        skill_file = entry / "SKILL.md"
        text = _read_text_safe(skill_file)
        if text is None:
            continue
        desc = _extract_yaml_description(text)
        if desc is not None:
            items.append(_desc_entry(entry.name, desc, skill_file))
    return items


def _scan_agent_descriptions(agent: str) -> list[dict]:
    agents_dir = Path.home().joinpath(*agent_defs.TARGET_DIRS[agent])
    try:
        if is_link(agents_dir) or not agents_dir.is_dir():
            return []
        entries = sorted(agents_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return []
    items: list[dict] = []
    for entry in entries:
        suffix = entry.suffix.lower()
        if suffix not in (".md", ".toml"):
            continue
        text = _read_text_safe(entry)
        if text is None:
            continue
        desc = _extract_yaml_description(text) if suffix == ".md" else _extract_toml_description(text)
        if desc is not None:
            items.append(_desc_entry(entry.stem, desc, entry))
    return items


def skill_description_cost(agent: str) -> dict:
    """에이전트별 설치된 스킬(`SKILL.md`)과 하위 에이전트 정의의 `description` 바이트 · 토큰 합계."""
    skills = _scan_skill_descriptions(agent)
    agents = _scan_agent_descriptions(agent)
    return {
        "agent": agent,
        "skill_count": len(skills),
        "skill_bytes": sum(item["bytes"] for item in skills),
        "skill_tokens": sum(item["tokens"] for item in skills),
        "agent_count": len(agents),
        "agent_bytes": sum(item["bytes"] for item in agents),
        "agent_tokens": sum(item["tokens"] for item in agents),
        "skills": skills,
        "agents": agents,
    }
