"""에이전트 설정 파일 해시 스냅샷 및 clew 밖 외부 변경 감지 (`clew doctor --watch`)."""

import hashlib
import json
from pathlib import Path

from clew.core.atomic import is_link, write_atomic
from clew.core.paths import AGENTS, agent_global_file, clew_dir

_MAX_HASH_BYTES = 5 * 1024 * 1024


def snapshot_file() -> Path:
    return clew_dir() / "snapshots.json"


def tracked_paths() -> list[Path]:
    home = Path.home()
    candidates = [
        *[agent_global_file(a) for a in AGENTS],
        home / ".claude" / "settings.json",
        home / ".codex" / "hooks.json",
        home / ".codex" / "config.toml",
        home / ".gemini" / "config" / "hooks.json",
    ]
    return candidates


def _file_digest(path: Path) -> str | None:
    if not path.is_file() or is_link(path):
        return None
    try:
        if path.stat().st_size > _MAX_HASH_BYTES:
            return "oversized"
        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return None


def capture() -> dict[str, str]:
    out: dict[str, str] = {}
    for path in tracked_paths():
        digest = _file_digest(path)
        if digest is not None:
            out[str(path)] = digest
    return out


def save_snapshot() -> dict[str, str]:
    snap = capture()
    write_atomic(snapshot_file(), (json.dumps({"v": 1, "files": snap}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return snap


def diff_snapshot() -> tuple[bool, list[tuple[str, str]]]:
    """(스냅샷 존재 여부, [(상태, 경로), ...]). 비밀값 내용은 절대 읽거나 출력하지 않는다."""
    path = snapshot_file()
    if not path.is_file():
        return False, []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        old = data.get("files") if isinstance(data, dict) else None
        if not isinstance(old, dict):
            return False, []
    except (OSError, ValueError):
        return False, []

    cur = capture()
    changes: list[tuple[str, str]] = []
    for p in sorted(set(old) | set(cur)):
        if p not in old:
            changes.append(("추가됨", p))
        elif p not in cur:
            changes.append(("사라짐", p))
        elif old[p] != cur[p]:
            changes.append(("바뀜", p))
    return True, changes
