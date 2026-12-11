"""에이전트별 어댑터 설치 표: 훅 이벤트 · command · 스킬 위치, 그리고 훅 · shim이 쓸 Python."""

import functools
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

HOOKS = {
    "claude": (("UserPromptSubmit", "turn_start"), ("Stop", "turn_end")),
    "codex": (("UserPromptSubmit", "turn_start"), ("Stop", "turn_end")),
    "antigravity": (("PreInvocation", "turn_start"), ("Stop", "turn_end")),
}


class ExtraHook(NamedTuple):
    """선택 훅 1개의 등록 위치. `kind`는 `clew-hook.py`가 알아본다."""

    agent: str
    event: str
    matcher: str | None
    kind: str
    timeout: int
    marker: str  # 같은 일을 하는 사용자 훅의 이름 조각 (중복 설치를 건너뛰는 판정)


# `profile.json`의 `extras`에 쓸 수 있는 이름. `reply-guard` · `compact-handoff` · `token-gate-*`는 훅, `agents` · `codex-rules`는 파일(에이전트 정의 · Codex 규칙)이다.
EXTRA_NAMES = ("reply-guard", "compact-handoff", "token-gate-claude", "token-gate-codex", "token-gate-antigravity",
               "session-length-claude", "session-length-codex", "verify-gate", "project-rules", "agents", "codex-rules",
               "clew-sh")
FILE_EXTRAS = ("agents", "codex-rules")
# `profile.json`에 `extras` 키가 없을 때의 기본값. 키가 있으면 (빈 목록이어도) 그 값만 쓴다. 끄면 `[]`가 남는다.
DEFAULT_EXTRAS = ("codex-rules",)
EXTRA_HOOKS = {
    "reply-guard": ExtraHook("claude", "Stop", None, "reply_guard", 10, "korean-reply-guard"),
    "compact-handoff": ExtraHook("claude", "SessionStart", "compact", "compact_handoff", 15, "read-handoff-after-compact"),
    # 선택 훅 1개는 에이전트 1개에 묶여 있어서 토큰 관문은 에이전트마다 따로 둔다. matcher는 각 에이전트의 도구 이름이다.
    "token-gate-claude": ExtraHook("claude", "PreToolUse", "Agent|Task|Bash|PowerShell", "token_gate", 10, "token-gate"),
    "token-gate-codex": ExtraHook("codex", "PreToolUse", "Agent|spawn_agent|Bash", "token_gate", 10, "token-gate"),
    "token-gate-antigravity": ExtraHook("antigravity", "PreToolUse", "run_command", "token_gate", 10, "token-gate"),
    # 사용자 입력 직전 이벤트. Antigravity는 훅 출력 형식을 확인하지 못해 두지 않는다.
    "session-length-claude": ExtraHook("claude", "UserPromptSubmit", None, "session_length", 10, "session-length"),
    "session-length-codex": ExtraHook("codex", "UserPromptSubmit", None, "session_length", 10, "session-length"),
    "verify-gate": ExtraHook("claude", "Stop", None, "verify_gate", 15, "clew-verify-gate"),
    "project-rules": ExtraHook("claude", "SessionStart", None, "project_rules", 10, "clew-project-rules"),
}
STATUS = {"claude": "검증됨", "codex": "미검증", "antigravity": "검증됨"}
# 에이전트 훅은 검증됐어도 이 선택 훅의 이벤트 이름 · 입력 모양 · 거부 JSON은 실제 에이전트에서 확인하지 못했다 (삭제하지 않는다)
UNVERIFIED_EXTRAS = ("token-gate-antigravity",)
# 켤 때 보이는 설치 미리보기가 덧붙일 비용 안내 (`commands/init.py`의 `_extra_target`이 쓴다)
EXTRA_COST_NOTES = {"token-gate-claude": "모든 셸 호출 직전에 훅 1회 실행 (파이썬 프로세스 1개)"}

_SKILL_MARK = b"<!-- clew-skill -->"
_SKILL_DIRS = {
    "claude": (".claude", "skills"),
    "codex": (".agents", "skills"),
    "antigravity": (".gemini", "config", "skills"),
}
# `install.cmd`의 PROBE와 같은 문자열이다 (시험이 대조한다).
PROBE = "import sys,struct;sys.exit(not(sys.version_info>=(3,11) and struct.calcsize('P')==8))"


def package_root() -> Path:
    return Path(__file__).resolve().parents[1]


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def is_checkout() -> bool:
    """git 체크아웃에서 실행 중인가 (저장소 루트에 `clew-hook.py`가 있다)."""
    return (repo_root() / "clew-hook.py").is_file()


def packs_root() -> Path:
    """팩 루트. git 체크아웃이면 `repo_root()/packs`, wheel 설치면 패키지 내 `_packs`를 우선한다."""
    checkout = repo_root() / "packs"
    bundled = package_root() / "_packs"
    primary, fallback = (checkout, bundled) if is_checkout() else (bundled, checkout)
    if (primary / "manifest.json").is_file():
        return primary
    if (fallback / "manifest.json").is_file():
        return fallback
    return checkout if checkout.is_dir() else primary


def runs(command: list[str]) -> bool:
    try:
        return subprocess.run(command, capture_output=True, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@functools.cache
def py_works() -> bool:
    """`py -3`이 3.11 이상 64비트를 실행하는가. `py`가 있어도 기본 Python이 낡았을 수 있다."""
    # -P: 현재 폴더의 가짜 struct.py가 실행되지 않게 한다.
    return shutil.which("py") is not None and runs(["py", "-3", "-P", "-c", PROBE])


def hook_command(agent: str, kind: str) -> str:
    """설정 파일에 적는 훅 command. 턴마다 도는 훅은 `py -3`보다 빨리 뜨는 절대 경로를 쓴다.

    설치할 때 1번 불러 설정 파일에 적는다.
    `sys.executable`은 같은 설치가 `runtime.json`에 쓰는 python이다. 파일의 옛 값(끊긴 경로)을 읽지 않는다.
    git 체크아웃이면 `clew-hook.py`를 쓰고, wheel 설치처럼 스크립트가 없으면 `-P -m clew.hook`을 쓴다.
    """
    if is_checkout():
        script = repo_root() / "clew-hook.py"
        return f'"{sys.executable}" -X utf8 "{script}" {agent} {kind}'
    return f'"{sys.executable}" -X utf8 -P -m clew.hook {agent} {kind}'


def skill_source(agent: str) -> Path:
    return package_root() / "adapters" / agent / "evolve"


def skill_target(agent: str) -> Path:
    return Path.home().joinpath(*_SKILL_DIRS[agent], "evolve")


def _skill_files(agent: str) -> list[Path]:
    """원본 폴더 기준 상대 경로. 소유 표시가 든 SKILL.md를 먼저 쓴다 (중간에 끊겨도 clew 것으로 남는다)."""
    source = skill_source(agent)
    files = [path.relative_to(source) for path in source.rglob("*") if path.is_file()]
    return sorted(files, key=lambda path: path.name != "SKILL.md")


def is_clew_skill(folder: Path) -> bool:
    try:
        return _SKILL_MARK in (folder / "SKILL.md").read_bytes()
    except OSError:
        return False


def skill_desired(folder: Path, agent: str) -> list[tuple[Path, bytes]] | None:
    """목표 (파일, 바이트) 전부. 같은 이름의 clew 것이 아닌 폴더가 있으면 None (건드리지 않는다)."""
    if folder.exists() and not is_clew_skill(folder):
        return None
    return [
        (folder / relative, (skill_source(agent) / relative).read_bytes())
        for relative in _skill_files(agent)
    ]


_RULES_MARK = b"# clew-rules"


def rules_source() -> Path:
    return package_root() / "adapters" / "codex" / "clew.rules"


def rules_target() -> Path:
    """`~/.codex/rules/clew.rules`. `~/.codex`는 Codex 전역 지시 파일과 같은 폴더다."""
    return Path.home().joinpath(".codex", "rules", "clew.rules")


def rules_status(target: Path) -> str:
    """`missing` · `clew`(첫 줄이 소유 표시) · `user`(표시 없는 같은 이름 파일. 읽지 못해도 사용자 것으로 본다)."""
    try:
        data = target.read_bytes()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "user"
    return "clew" if data.splitlines()[:1] == [_RULES_MARK] else "user"


def plan_rules(target: Path) -> bytes | None:
    """써야 할 바이트. 이미 같거나 사용자 파일이면 None."""
    data = rules_source().read_bytes()
    if rules_status(target) == "user" or (target.is_file() and target.read_bytes() == data):
        return None
    return data


def remove_rules(target: Path) -> bool:
    """소유 표시가 있는 파일만 지운다. 빈 폴더 정리는 호출자가 한다 (clew가 만든 폴더만 지운다)."""
    if rules_status(target) != "clew":
        return False
    target.unlink()
    return True


def remove_skill(folder: Path, agent: str) -> bool:
    """clew 표시가 있는 폴더에서 clew가 넣은 파일만 지운다. 사용자가 더한 파일은 남는다."""
    if not is_clew_skill(folder):
        return False
    files = _skill_files(agent)
    # SKILL.md를 마지막에 지운다. 중간에 실패해도 다음 실행이 clew 것으로 알아본다.
    for relative in reversed(files):
        (folder / relative).unlink(missing_ok=True)
    folders = {folder / relative.parent for relative in files} | {folder}
    for path in sorted(folders, key=lambda p: len(p.parts), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
    return True
