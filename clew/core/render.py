"""관리 구간 본문을 만든다. 순서: core 조각 → 에이전트 조각 → (`orca` 키가 있으면) Orca 조각 · 역할 줄 → 승인 규칙(ID 오름차순)."""

from pathlib import Path

from clew.core.paths import ORCA_ROLES, profile_dir
from clew.core.rules import committed_rules, parse_rule

CORE_FRAGMENTS = Path(__file__).parent / "fragments"
EXTRA_FRAGMENTS = Path(__file__).parent / "fragments_extra"
ADAPTERS = Path(__file__).parent.parent / "adapters"

LANGUAGE_NAMES = {"ko": "한국어", "en": "영어"}


def _fragments(folder: Path) -> list[str]:
    return [path.read_text(encoding="utf-8-sig").strip("\n") for path in sorted(folder.glob("*.md"))]


def _profile_rules(agent: str, rules: list[tuple[str, str]]) -> list[str]:
    bodies = []
    for name, text in rules:
        try:
            agents, body = parse_rule(text)
        except ValueError as error:
            raise ValueError(f"{profile_dir() / name}: {error}") from None
        if agent in agents:
            bodies.append(body)
    return bodies


def _orca_section(profile: dict) -> list[str]:
    """`orca` 키가 있을 때만 Orca 조각 + 역할 줄. 역할은 사용자가 쓴 키만 고정 순서로 렌더한다 (기본값과 비교하지 않는다)."""
    orca = profile.get("orca")
    if orca is None:
        return []
    text = "\n\n".join(_fragments(ADAPTERS / "orca"))
    roles = orca.get("roles") or {}
    if roles:
        values = "; ".join(f"{role} = {roles[role]}" for role in ORCA_ROLES if role in roles)
        text += f"\n- 사용자 역할 값 (core 기본값보다 앞, 프로젝트 `ROLES.md`보다 뒤): {values}"
    return [text]


def render_vault() -> str:
    """볼트 `AGENTS.md`의 관리 구간 본문. 볼트 양식만 넣는다 (core는 에이전트 전역 파일로 이미 받는다)."""
    return "\n\n".join(_fragments(ADAPTERS / "orca" / "vault")) + "\n"


def _clew_sh_section(profile: dict) -> list[str]:
    """`extras`에 `clew-sh`가 켜져 있을 때만 고속 셸 MCP 규칙 조각을 덧붙인다."""
    extras = profile.get("extras")
    if not isinstance(extras, list) or "clew-sh" not in extras:
        return []
    path = EXTRA_FRAGMENTS / "clew_sh.md"
    return [path.read_text(encoding="utf-8-sig").strip("\n")] if path.is_file() else []


def render(
    agent: str, language: str = "ko", rules: list[tuple[str, str]] | None = None, profile: dict | None = None,
) -> str:
    """같은 입력이면 같은 문자열을 돌려준다. `rules`가 없으면 `committed_rules()`를 읽는다.

    `profile`은 `orca` · `extras` 키를 읽는 데만 쓴다. 호출처(sync · install · cost)가 같은 dict를 넘긴다."""
    prof = profile or {}
    parts = _fragments(CORE_FRAGMENTS) + _fragments(ADAPTERS / agent) + _clew_sh_section(prof) + _orca_section(prof)
    fixed = "\n\n".join(parts)
    fixed = fixed.replace("{language}", LANGUAGE_NAMES.get(language, language))
    bodies = _profile_rules(agent, committed_rules() if rules is None else rules)
    if bodies:
        return "\n\n".join([fixed, "## 승인한 개인 규칙", *bodies]) + "\n"
    return fixed + "\n"
