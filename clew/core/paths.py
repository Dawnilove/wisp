"""경로 규칙. `Path.home()`은 호출할 때 읽는다 (시험이 HOME을 바꾼다)."""

import os
import sys
from pathlib import Path

from clew.core.atomic import is_link

AGENTS = ("claude", "codex", "antigravity")
NOTICE_AGENTS = ("claude",)  # 훅 알림을 쓰는 에이전트. 나머지는 폴백 (훅 알림 표시를 확인하지 못했다). 표시가 확인되면 한 줄 더한다
_PROFILES_FOLDER = "claude-profiles"
PROFILE_SETTINGS_MAX_BYTES = 5 * 1024 * 1024  # 이보다 큰 프로필 settings.json은 읽지 않는다 (메모리 · 시간 폭주 방지)
# 역할 5개는 core 협업 조각의 "역할 기본값"과 같은 이름이다. `orca.roles`의 키로만 쓴다.
ORCA_ROLES = ("총괄", "설계 · 조사", "구현", "리뷰 · 통합 검증", "화면 검증")

_GLOBAL_FILES = {
    "claude": (".claude", "CLAUDE.md"),
    "codex": (".codex", "AGENTS.md"),
    "antigravity": (".gemini", "config", "GEMINI.md"),
}


def clew_dir() -> Path:
    return Path.home() / ".clew"


def profile_dir() -> Path:
    return clew_dir() / "profile"


def pending_dir() -> Path:
    return clew_dir() / "pending"


def lock_file() -> Path:
    return clew_dir() / "clew.lock"


def runtime_file() -> Path:
    return clew_dir() / "runtime.json"


def pack_backup_dir() -> Path:
    return clew_dir() / "backup" / "packs"


def file_backup_dir() -> Path:
    """사용자가 고친 clew 설치 파일(evolve 스킬 · Codex 규칙 · 에이전트 정의)을 덮거나 지우기 전의 사본."""
    return clew_dir() / "backup" / "files"


def agent_global_file(agent: str) -> Path:
    """에이전트의 전역 지시 파일 (관리 구간 대상). 모르는 에이전트는 KeyError."""
    return Path.home().joinpath(*_GLOBAL_FILES[agent])


def vault_file(profile: dict) -> Path | None:
    """`profile.json`의 `orca.vault` 폴더 안 관리 구간 대상. 설정이 없으면 None."""
    vault = (profile.get("orca") or {}).get("vault")
    return Path(vault) / "AGENTS.md" if vault else None


def same_file(a: Path, b: Path) -> bool:
    """같은 경로인가 (심볼릭 링크 · 대소문자 · 끝 슬래시 차이를 푼다. Windows 기준). 없는 경로도 비교한다."""
    return os.path.normcase(a.resolve()) == os.path.normcase(b.resolve())


def vault_conflict(vault: Path) -> str | None:
    """볼트 폴더가 HOME이거나 볼트 파일이 에이전트 전역 파일과 같으면 이유. 계획 2개가 한 파일을 덮는 것을 막는다."""
    if same_file(vault, Path.home()):
        return "HOME 폴더는 볼트가 될 수 없다"
    for agent in AGENTS:
        if same_file(vault / "AGENTS.md", agent_global_file(agent)):
            return f"{vault / 'AGENTS.md'}는 {agent} 전역 파일과 같은 파일이다"
    return None


def local_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "clew"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "clew"
    xdg = os.environ.get("XDG_DATA_HOME")
    return (Path(xdg) if xdg else Path.home() / ".local" / "share") / "clew"


def signals_dir() -> Path:
    return local_dir() / "signals"


def signal_file(agent: str) -> Path:
    return signals_dir() / f"signals.{agent}.jsonl"


def signal_lock_file(agent: str) -> Path:
    return local_dir() / f"signals.{agent}.lock"


def state_file() -> Path:
    return local_dir() / "state.json"


def inbox_dir() -> Path:
    return pending_dir() / "inbox"


def notified_file(agent: str) -> Path:
    return local_dir() / f"notified.{agent}.json"


def stats_file() -> Path:
    return local_dir() / "stats.json"


def rule_use_file() -> Path:
    return local_dir() / "rule_use.json"


# --- Orca Claude 채팅 프로필 (Orca가 `~/.claude` 설정을 복사해 둔 곳) -----------------
# 여는 파일은 `settings.json`뿐이다. profile.json · settings-sync.json · .claude.json · .credentials.json은 열지 않는다.


def _profiles_root() -> Path | None:
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        return Path(appdata).joinpath("orca", _PROFILES_FOLDER) if appdata else None
    if sys.platform == "darwin":
        return Path.home().joinpath("Library", "Application Support", "orca", _PROFILES_FOLDER)
    xdg_config = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg_config) if xdg_config else Path.home() / ".config"
    return base.joinpath("orca", _PROFILES_FOLDER)


def orca_profile_settings() -> list[Path]:
    """Orca Claude 프로필(orca/claude-profiles/<id>/home)의 settings.json 중 있는 파일, 경로 순서."""
    root = _profiles_root()
    if root is None or not root.is_dir():
        return []
    return sorted(p for p in root.glob("*/*/settings.json") if p.parent.name == "home")


def extra_claude_settings() -> Path | None:
    """Orca 밖 `CLAUDE_CONFIG_DIR`의 settings.json. 읽기 전용 진단에만 쓴다."""
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    if not folder:
        return None
    path = Path(folder) / "settings.json"
    if not path.is_file() or Path(folder).resolve() == (Path.home() / ".claude").resolve():
        return None
    known = {p.resolve() for p in orca_profile_settings()}
    return None if path.resolve() in known else path


def is_safe_profile_settings(path: Path) -> bool:
    """쓰기 안전 여부. `claude-profiles` · `<id>` · `home` · 파일이 모두 링크(정션 포함)가 아니고,
    실제 위치가 `claude-profiles` 아래이며, `~/.claude/settings.json`과 다른 파일이다."""
    root = _profiles_root()
    if root is None or any(is_link(p) for p in (root, path.parent.parent, path.parent, path)):
        return False
    real = path.resolve()
    return real.is_relative_to(root.resolve()) and real != (Path.home() / ".claude" / "settings.json").resolve()


def orca_profile_targets() -> tuple[list[Path], list[Path]]:
    """(쓸 프로필 settings.json, 건너뛸 것). 판정은 `is_safe_profile_settings`."""
    write, skipped = [], []
    for path in orca_profile_settings():
        (write if is_safe_profile_settings(path) else skipped).append(path)
    return write, skipped
