"""옛 이름(wisp) 설치 잔재 감지. 읽기만 하고 아무것도 쓰지 않는다."""

import re
from pathlib import Path

from clew.core.adapters import EXTRA_HOOKS, HOOKS, rules_target
from clew.core.atomic import display_path
from clew.core.paths import (
    AGENTS, PROFILE_SETTINGS_MAX_BYTES, agent_global_file, orca_profile_settings, profile_dir, vault_file,
)
from clew.core.profile_repo import read_profile
from clew.core.settings_edit import event_commands

_LEGACY_HOOK_RE = re.compile(r"""(?<![^\\/\s"'])wisp-hook\.py(?![\w.-])|(?<=\s)-m\s+wisp\.hook(?![\w.-])""")
_LEGACY_BEGIN_LINE = re.compile(rb"(?m)^(?:\xef\xbb\xbf)?(<!-- BEGIN WISP -->)[ \t]*(?=\r?$)")
_LEGACY_RULES_NAME = "wisp.rules"
_LEGACY_RULES_MARK = b"# wisp-rules"
_LEGACY_SKILL_MARK = b"<!-- wisp-skill -->"
_LEGACY_AGENT_MD_MARK = b"<!-- wisp-agent -->"
_LEGACY_AGENT_TOML_MARK = b"# wisp-agent"

INIT_MESSAGE = (
    "옛 이름(wisp) 설치가 남아 있다. 아래 둘 중 하나를 따른다.\n"
    "A. 옛 판을 아직 실행할 수 있으면 `wisp uninstall`을 실행한다.\n"
    "B. 코드가 이미 clew로 바뀌었으면 `git checkout 5727566^`로 옛 판을 되살린다. "
    "`wisp uninstall`을 실행한다. "
    "끝나면 `git checkout main`으로 돌아온다.\n"
    "또는 아래 항목을 직접 지운다:\n"
    "- 에이전트 설정의 `wisp-hook.py` 훅 항목\n"
    "- `CLAUDE.md` · `AGENTS.md` · `GEMINI.md`의 `<!-- BEGIN WISP -->`부터 `<!-- END WISP -->`까지\n"
    "- `~/.codex/rules/wisp.rules`\n"
    "- `<!-- wisp-skill -->`가 든 evolve 스킬 폴더\n"
    "- `wisp-agent` 표시가 든 에이전트 정의 파일"
)
DOCTOR_PROBLEM = "옛 이름(wisp) 설치가 남아 있다"
DOCTOR_FIX = "wisp uninstall (옛 판에서), 안 되면 `clew init`의 안내를 따른다"


def format_error(files: list[Path]) -> str:
    """발견한 옛 파일 목록과 안내 문구를 stderr 출력 형식으로 합친다."""
    return "\n".join([*(f"발견: {display_path(path)}" for path in files), INIT_MESSAGE])


class LegacyInstallError(ValueError):
    """옛 wisp 설치 잔재가 남아 있어 쓰기를 중단했다."""

    def __init__(self, files: list[Path]):
        self.files = list(files)
        super().__init__(format_error(self.files))


_ALL_EVENTS = tuple(
    dict.fromkeys([*(event for rows in HOOKS.values() for event, _ in rows), *(h.event for h in EXTRA_HOOKS.values())])
)


def _read_bounded(path: Path, max_bytes: int | None = None) -> bytes | None:
    limit = PROFILE_SETTINGS_MAX_BYTES if max_bytes is None else max_bytes
    try:
        if path.stat().st_size > limit:
            return None
        return path.read_bytes()
    except (OSError, ValueError):
        return None


def _has_legacy_hook(path: Path, agent: str, max_bytes: int | None = None) -> bool:
    if max_bytes is not None:
        try:
            if path.stat().st_size > max_bytes:
                return False
        except (OSError, ValueError):
            return False
    return any(_LEGACY_HOOK_RE.search(command) for _, command in event_commands(path, agent, _ALL_EVENTS))


def _has_legacy_marker(path: Path) -> bool:
    data = _read_bounded(path)
    return data is not None and _LEGACY_BEGIN_LINE.search(data) is not None


def _has_legacy_rules(path: Path) -> bool:
    data = _read_bounded(path)
    return data is not None and data.splitlines()[:1] == [_LEGACY_RULES_MARK]


def _has_legacy_skill(path: Path) -> bool:
    data = _read_bounded(path)
    return data is not None and _LEGACY_SKILL_MARK in data


def _has_legacy_agent_def(path: Path) -> bool:
    data = _read_bounded(path)
    if data is None:
        return False
    lines = data.splitlines()
    return bool(lines) and (
        lines[0].removeprefix(b"\xef\xbb\xbf") == _LEGACY_AGENT_TOML_MARK or lines[-1] == _LEGACY_AGENT_MD_MARK
    )


def _profile_vault_file() -> Path | None:
    if not (profile_dir() / "profile.json").is_file():
        return None
    try:
        return vault_file(read_profile())
    except (OSError, ValueError, RecursionError):
        return None


def find_legacy(vault: Path | str | None = None) -> list[Path]:
    """옛 wisp 설치 잔재가 있는 파일 경로 목록. 읽기만 수행한다."""
    from clew.core import install

    found: list[Path] = []
    for agent in AGENTS:
        path = install.settings_file(agent)
        if _has_legacy_hook(path, agent):
            found.append(path)
    for path in orca_profile_settings():
        if _has_legacy_hook(path, "claude", max_bytes=PROFILE_SETTINGS_MAX_BYTES):
            found.append(path)

    md_targets = [agent_global_file(agent) for agent in AGENTS]
    if vault is not None:
        md_targets.append(Path(vault) / "AGENTS.md")
    saved_vault = _profile_vault_file()
    if saved_vault is not None:
        md_targets.append(saved_vault)
    for path in md_targets:
        if _has_legacy_marker(path):
            found.append(path)

    legacy_rules = rules_target().with_name(_LEGACY_RULES_NAME)
    if _has_legacy_rules(legacy_rules):
        found.append(legacy_rules)

    for folder, _ in install.skill_targets(AGENTS):
        skill_file = folder / "SKILL.md"
        if _has_legacy_skill(skill_file):
            found.append(skill_file)

    for agent in AGENTS:
        folder = install.agent_def_folder(agent)
        for name in install.agent_def_names(agent):
            path = folder / name
            if _has_legacy_agent_def(path):
                found.append(path)

    return list(dict.fromkeys(found))
