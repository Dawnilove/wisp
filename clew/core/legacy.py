"""옛 이름(wisp) 설치 잔재 감지. 읽기만 하고 아무것도 쓰지 않는다."""

import re
from pathlib import Path

from clew.core.adapters import EXTRA_HOOKS, HOOKS, rules_target
from clew.core.install import settings_file
from clew.core.paths import (
    AGENTS, PROFILE_SETTINGS_MAX_BYTES, agent_global_file, orca_profile_settings, profile_dir, vault_file,
)
from clew.core.profile_repo import read_profile
from clew.core.settings_edit import event_commands

_LEGACY_HOOK_RE = re.compile(r"""(?<![^\\/\s"'])wisp-hook\.py(?![\w.-])|(?<=\s)-m\s+wisp\.hook(?![\w.-])""")
_LEGACY_BEGIN_LINE = re.compile(rb"(?m)^(?:\xef\xbb\xbf)?(<!-- BEGIN WISP -->)[ \t]*(?=\r?$)")
_LEGACY_RULES_NAME = "wisp.rules"
_LEGACY_RULES_MARK = b"# wisp-rules"

INIT_MESSAGE = "옛 이름(wisp) 설치가 남아 있다. 옛 판에서 `wisp uninstall`을 먼저 실행한다 (README의 '기존 wisp에서 옮기기' 참고)"
DOCTOR_PROBLEM = "옛 이름(wisp) 설치가 남아 있다"
DOCTOR_FIX = "wisp uninstall (옛 판에서)"

_ALL_EVENTS = tuple(
    dict.fromkeys([*(event for rows in HOOKS.values() for event, _ in rows), *(h.event for h in EXTRA_HOOKS.values())])
)


def _has_legacy_hook(path: Path, agent: str, max_bytes: int | None = None) -> bool:
    if max_bytes is not None:
        try:
            if path.stat().st_size > max_bytes:
                return False
        except OSError:
            return False
    return any(_LEGACY_HOOK_RE.search(command) for _, command in event_commands(path, agent, _ALL_EVENTS))


def _has_legacy_marker(path: Path) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return _LEGACY_BEGIN_LINE.search(data) is not None


def _has_legacy_rules(path: Path) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return data.splitlines()[:1] == [_LEGACY_RULES_MARK]


def _profile_vault_file() -> Path | None:
    if not (profile_dir() / "profile.json").is_file():
        return None
    try:
        return vault_file(read_profile())
    except (OSError, ValueError, RecursionError):
        return None


def find_legacy(vault: Path | str | None = None) -> list[Path]:
    """옛 wisp 설치 잔재가 있는 파일 경로 목록. 읽기만 수행한다."""
    found: list[Path] = []
    for agent in AGENTS:
        path = settings_file(agent)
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

    return list(dict.fromkeys(found))
