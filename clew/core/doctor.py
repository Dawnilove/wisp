"""진단: Python · runtime.json · git, clew 훅 설치 상태, 같은 이벤트의 비-clew 훅 안내."""

import json
import shutil
import struct
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clew.core import cost, guard, legacy, lifecycle, notice, project_rules, rules, signal_store, state
from clew.core.adapters import EXTRA_HOOKS, FILE_EXTRAS, HOOKS, PROBE, STATUS, UNVERIFIED_EXTRAS, repo_root, rules_status, rules_target, runs
from clew.core.install import agent_def_conflicts, agent_def_missing, extra_skip_reason, profile_language, settings_file
from clew.core.paths import (
    AGENTS, NOTICE_AGENTS, PROFILE_SETTINGS_MAX_BYTES, agent_global_file, extra_claude_settings, orca_profile_settings, profile_dir,
    runtime_file, vault_file,
)
from clew.core.profile_repo import GitError, extras_of, read_profile
from clew.core.region import BEGIN, END, RegionError, apply_region
from clew.core.settings_edit import event_commands, hook_kind, is_clew
from clew.core.signal import TS_FORMAT
from clew.core.sync import plan_sync

_SIGNAL_DAYS = 60
# clew가 훅을 등록하는 턴 경계 이벤트. 켠 선택 훅의 이벤트는 `_events()`가 더한다.
_EVENTS = tuple(dict.fromkeys(event for rows in HOOKS.values() for event, _ in rows))
_FALLBACK = "  폴백: `clew pending`으로 대기 제안을 확인한다. Codex는 `/hooks`로 훅 신뢰를 승인해야 돈다."


def repair_command() -> str:
    installer = repo_root() / "install.cmd"
    return f'"{installer}"' if installer.is_file() else "clew init"


def python_problem() -> str | None:
    """지금 실행 중인 Python이 최소 조건(3.11, 64비트)을 어기면 이유."""
    if sys.version_info < (3, 11):
        return "Python 3.11 이상이 필요하다"
    if struct.calcsize("P") * 8 != 64:
        return "64비트 Python이 필요하다 (지금은 32비트)"
    return None


def runtime_problem() -> str | None:
    """runtime.json이 없거나, 깨졌거나, 가리키는 Python이 실행되지 않으면 이유."""
    try:
        data = json.loads(runtime_file().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return "runtime.json이 없다"
    except (OSError, ValueError):
        return "runtime.json을 읽지 못했다"
    python = data.get("python") if isinstance(data, dict) else None
    if not isinstance(python, str) or not python:
        return "runtime.json에 python 경로가 없다"
    if not runs([python, "-P", "-c", PROBE]):
        return f"runtime.json의 Python이 실행되지 않거나 조건에 안 맞는다: {python}"
    return None


def git_problem() -> str | None:
    git = shutil.which("git")
    return None if git and runs([git, "--version"]) else "git을 실행하지 못했다"


_SECRET_KINDS = {"토큰", "개인키", "비밀 대입"}


def _shown(command: str) -> str:
    # 출력은 터미널과 에이전트 기록에 남는다. 비밀값만 가린다. 개인 경로는 자기 PC의 진단이라 보여야 고칠 수 있다.
    return "(비밀값 가림)" if any(f.kind in _SECRET_KINDS for f in guard.scan(command)) else command


def _extras() -> tuple[list[str], list[str]]:
    """profile의 (아는 선택 기능, 모르는 것). profile을 못 읽으면 둘 다 빈 목록 (그 문제는 `_profile`이 알린다)."""
    try:
        return extras_of(read_profile())
    except (OSError, ValueError, RecursionError):
        return [], []


def _events() -> tuple[str, ...]:
    """`other_hooks`가 보는 이벤트. 끈 선택 훅의 이벤트는 넣지 않는다."""
    extra = (EXTRA_HOOKS[name].event for name in _extras()[0] if name in EXTRA_HOOKS)
    return tuple(dict.fromkeys((*_EVENTS, *extra)))


def other_hooks() -> list[tuple[str, str, str]]:
    """clew가 쓸 이벤트에 이미 있는 비-clew 훅 (에이전트, 이벤트, command). 읽기만 한다."""
    events = _events()
    return [
        (agent, event, _shown(command))
        for agent in AGENTS
        for event, command in event_commands(settings_file(agent), agent, events)
        if not is_clew(command)
    ]


def _installed(path: Path, agent: str) -> str:
    """턴 경계 훅(`HOOKS`)이 모두 있으면 "설치됨". 이벤트만이 아니라 kind까지 맞춘다."""
    found = {(event, hook_kind(command)) for event, command in event_commands(path, agent, _EVENTS) if is_clew(command)}
    return "설치됨" if all(row in found for row in HOOKS[agent]) else "없음"


def extra_states() -> list[tuple[str, str]]:
    """(선택 훅 이름, 상태): 꺼짐 · 건너뜀 (이유) · 설치됨 · 없음. 건너뜀은 정보이고 문제가 아니다 (설치와 같은 판정 함수)."""
    enabled, agents, language = _extras()[0], _agents() or [], profile_language()
    states = []
    for name, hook in EXTRA_HOOKS.items():
        if name not in enabled:
            states.append((name, "꺼짐"))
        elif reason := extra_skip_reason(name, agents, language):
            states.append((name, f"건너뜀 ({reason})"))
        else:
            found = {
                (event, hook_kind(command))
                for event, command in event_commands(settings_file(hook.agent), hook.agent, (hook.event,))
                if is_clew(command)
            }
            states.append((name, "설치됨" if (hook.event, hook.kind) in found else "없음"))
    return states


def extra_file_states() -> list[tuple[str, str]]:
    """(선택 파일 이름, 상태): 꺼짐 · 건너뜀 (이유) · 설치됨 · 없음. 설치와 같은 판정 함수를 쓴다.

    codex 없는 PC의 `codex-rules`는 해당 없음이라 목록에 넣지 않는다 (기본 켬이 줄을 만들지 않게)."""
    enabled, agents, language = _extras()[0], _agents() or [], profile_language()
    states = []
    for name in FILE_EXTRAS:
        if name not in enabled:
            states.append((name, "꺼짐"))
        elif name == "codex-rules":
            reason = extra_skip_reason(name, agents, language)
            if reason and "codex" not in agents:
                continue
            states.append((name, f"건너뜀 ({reason})" if reason else ("설치됨" if rules_status(rules_target()) == "clew" else "없음")))
        else:
            kept, missing = agent_def_conflicts(agents), agent_def_missing(agents)
            states.append((name, "없음" if missing else f"설치됨 (건너뜀 {len(kept)}개: clew 것이 아닌 같은 이름)" if kept else "설치됨"))
    return states


def _claude_file_state(path: Path) -> str:
    """설치됨 · 없음 · 읽지 못함. 읽기만 한다."""
    try:
        if path.stat().st_size > PROFILE_SETTINGS_MAX_BYTES:
            return "읽지 못함"
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return "읽지 못함"
    return _installed(path, "claude") if isinstance(data, dict) else "읽지 못함"


def hook_status() -> list[str]:
    """에이전트와 Orca 프로필마다 clew 엔트리 상태 1줄. 미검증이면 폴백 안내를 붙인다."""
    lines = []
    for agent in AGENTS:
        lines.append(f"{agent}: 훅 {_installed(settings_file(agent), agent)} · {STATUS[agent]}")
        if STATUS[agent] == "미검증":
            lines.append(_FALLBACK)
    known, unknown = _extras()
    if unknown or any(name in EXTRA_HOOKS for name in known):
        lines.append("claude: 선택 훅 " + " · ".join(
            f"{name} {state}" + (" (미검증)" if name in UNVERIFIED_EXTRAS and state != "꺼짐" else "")  # 판정용 state 값은 그대로 둔다
            for name, state in extra_states()))
    files = extra_file_states()
    if any(state != "꺼짐" for _, state in files):
        lines.append("선택 파일 " + " · ".join(f"{name} {state}" for name, state in files))
    for path in orca_profile_settings():
        lines.append(f"{path}: 훅 {_claude_file_state(path)}")
    extra = extra_claude_settings()
    if extra:
        lines.append(f"{extra}: 훅 {_claude_file_state(extra)} (정보: Orca가 동기화하지 않는다)")
    return lines


def _hook_fired(agent: str) -> str:
    if STATUS[agent] == "미검증":
        return "미검증"
    if signal_store.span(agent)[0] > 0:
        return "발동"
    return "미발동" if state.collecting() else "알 수 없음 (수집 꺼짐)"


def notice_lines(now: datetime | None = None) -> list[str]:
    """에이전트마다 알림 방식 · 훅 발동 1줄 + 마지막에 대기 제안 건수 1줄. 읽기만 하고 오류를 올리지 않는다."""
    lines = []
    for agent in AGENTS:
        try:
            how = "훅 알림" if agent in NOTICE_AGENTS else "폴백"
            lines.append(f"{agent}: 알림 {how} · 훅 {_hook_fired(agent)}")
        except (OSError, ValueError) as error:
            lines.append(f"{agent}: 훅 상태를 읽지 못했다: {error}")
    try:
        lines.append(f"대기 제안 {notice.active_count(now)}건")
    except (OSError, ValueError) as error:
        lines.append(f"대기 제안: 확인하지 못했다: {error}")
    return lines


# --- 점검 표 (`clew doctor`의 점검 항목) ------------------------------------------------
# 점검 함수는 (이유, 고칠 명령) 목록을 돌려준다. 예외는 `_run`이 문제 1줄로 바꾼다.


def _environment() -> list[tuple[str, str]]:
    found = [
        (python_problem(), "winget install Python.Python.3.12"),
        (runtime_problem(), repair_command()),
        (git_problem(), "winget install Git.Git"),
    ]
    return [(problem, fix) for problem, fix in found if problem]


def _agents() -> list[str] | None:
    """profile의 에이전트. profile을 못 읽으면 None (그 문제는 `_profile`이 알린다)."""
    if not (profile_dir() / ".git").is_dir():
        return None
    try:
        return read_profile()["agents"]
    except (OSError, ValueError, RecursionError):
        return None


def _profile() -> list[tuple[str, str]]:
    if not (profile_dir() / ".git").is_dir():
        return [("profile 저장소가 없다", "clew init")]
    try:
        read_profile()
    except FileNotFoundError:
        return [("profile.json이 없다", "clew init")]
    except json.JSONDecodeError as error:
        folder = profile_dir()
        return [(
            f"profile.json이 깨졌다: {error}",
            f'먼저 `git -C "{folder}" diff HEAD -- profile.json`으로 확인한 뒤 `git -C "{folder}" checkout HEAD -- profile.json`',
        )]
    except (OSError, ValueError, RecursionError) as error:
        return [(
            f"profile.json 형식이 틀렸다: {error}",
            f"{profile_dir() / 'profile.json'}에서 오류가 가리키는 키를 고친다",
        )]
    return []


def _salt() -> list[tuple[str, str]]:
    if state.read_salt() is None:
        return [("state.json에 salt가 없다 (훅이 신호를 모두 버린다)", "clew init")]
    return []


def _hooks() -> list[tuple[str, str]]:
    return [
        (f"{agent}: clew 훅 항목이 없다", "clew init")
        for agent in _agents() or []
        if _installed(settings_file(agent), agent) == "없음"
    ]


def _extra_hooks() -> list[tuple[str, str]]:
    """켜 두었고 건너뛰지도 않는데 엔트리가 없는 선택 훅. 건너뜀은 문제가 아니다 (`hook_status`가 정보로 쓴다)."""
    return [(f"선택 훅 {name}이 없다", "clew init") for name, state in extra_states() if state == "없음"]


def _extra_files() -> list[tuple[str, str]]:
    """켜 두었고 건너뛰지도 않는데 파일이 없는 선택 기능. 건너뜀 · 해당 없음은 문제가 아니다 (`clew init`이 쓸 수 있을 때만 권고한다)."""
    return [(f"선택 기능 {name} 파일이 없다", "clew init") for name, state in extra_file_states() if state == "없음"]


def _unknown_extras() -> list[tuple[str, str]]:
    """새 판이 쓴 이름일 수 있어 무시하고 경고만 한다 (다른 명령을 막지 않는다)."""
    unknown = _extras()[1]
    if not unknown:
        return []
    return [(f"profile.json의 extras에 모르는 이름이 있어 무시한다: {', '.join(map(str, unknown))}", "clew update")]


def _orca_profiles() -> list[tuple[str, str]]:
    """`~/.claude`에서 제거했는데 Orca 프로필에 clew 훅이 남아 있으면 문제 1행. 읽지 못한 프로필은 건너뛴다."""
    if _claude_file_state(settings_file("claude")) != "없음":
        return []
    leftover = [p for p in orca_profile_settings() if _claude_file_state(p) == "설치됨"]
    if not leftover:
        return []
    files = ", ".join(str(p) for p in leftover)
    return [(f"Orca 프로필에 clew 훅이 남아 있다: {files}", "clew uninstall을 다시 실행한다")]


def orca_profile_notices() -> list[str]:
    """`~/.claude`에는 설치됐지만 아직 훅이 없는 Orca 프로필(새 세션 전 정상 상태) 안내."""
    if _claude_file_state(settings_file("claude")) != "설치됨":
        return []
    pending = [p for p in orca_profile_settings() if _claude_file_state(p) == "없음"]
    if not pending:
        return []
    files = ", ".join(str(p) for p in pending)
    return [
        f"안내: 아직 clew 훅이 없는 Orca 프로필이 있다: {files}",
        "      Orca 세션을 새로 시작한다.",
    ]


def _vault_path() -> Path | None:
    """profile에 설정된 볼트 파일. profile을 못 읽거나 설정이 없으면 None."""
    if _agents() is None:
        return None
    return vault_file(read_profile())


def _vault() -> list[tuple[str, str]]:
    """설정한 볼트 폴더가 없거나 접근할 수 없으면 1행. sync는 볼트만 건너뛰고 전역 파일은 그대로 쓴다."""
    path = _vault_path()
    if path is None or path.parent.is_dir():
        return []
    return [(f"볼트 폴더가 없다 (볼트 파일은 sync에서 건너뛴다): {path.parent}", "clew init --orca-vault <새 경로>")]


def _markers() -> list[tuple[str, str]]:
    found = []
    vault = _vault_path()
    for path in [agent_global_file(agent) for agent in _agents() or []] + ([vault] if vault else []):
        if not path.exists():
            continue
        try:
            apply_region(path.read_bytes(), "")  # sync와 같은 검사. 쓰지 않는다.
        except RegionError as error:
            fix = f"{path}에서 {BEGIN.decode()} · {END.decode()} 줄을 1쌍으로 고친 뒤 clew sync"
            found.append((f"{path}: {error}", fix))
    return found


def _stale_regions() -> list[tuple[str, str]]:
    if _agents() is None:
        return []
    try:
        plans = plan_sync()
    except RegionError:
        return []  # `_markers`가 문제로 알린다.
    if not plans:
        return []
    files = ", ".join(str(path) for path, _ in plans)
    return [(f"관리 구간이 최신이 아니다: {files}", "clew sync")]


def _old_signals() -> list[tuple[str, str]]:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=_SIGNAL_DAYS)).strftime(TS_FORMAT)
    for agent in AGENTS:
        first = signal_store.span(agent)[1]
        if first is not None and first < cutoff:
            return [(f"{_SIGNAL_DAYS}일 지난 신호가 있다", "clew pending (큐 명령이 시작할 때 지운다)")]
    return []


def _collection() -> list[tuple[str, str]]:
    rows = []
    # 동의 "아니오"는 사용자가 고른 값이라 경고하지 않는다.
    if state.read_consent() is None:
        rows.append(("동의 기록이 없어 수집하지 않는다", "clew privacy consent"))
    if state.read_pause():
        rows.append(("수집이 멈춰 있다", "clew privacy resume"))
    return rows


def _size() -> list[tuple[str, str]]:
    if _agents() is None:
        return []
    try:
        costs = cost.turn_costs()
    except RegionError:
        return []  # `_markers`가 문제로 알린다.
    return [(line.removeprefix("경고: "), "/evolve 또는 clew rollback") for line in cost.size_warnings(costs)]


def _cleanup() -> list[tuple[str, str]]:
    if _agents() is None:
        return []
    found = lifecycle.candidates()
    lines = [f"정리 후보: {rule} 60일 미사용" for rule in found["unused"]]
    lines += [f"정리 후보: {a} · {b} 중복 ({ratio:.2f})" for a, b, ratio in found["duplicates"]]
    # 승인 규칙이 없으면 정리할 것도 없다. 설치 직후 경고는 소음이다.
    if not found["judged"] and rules.count_rules():
        lines.append(f"정리 판정 보류: 최근 60일 /evolve {found['evolve_days']}일 (3일 미만)")
    return [(line, "/evolve") for line in lines]


def _unapproved_project_rules() -> list[tuple[str, str]]:
    unapproved = project_rules.unapproved_rules_summary()
    if not unapproved:
        return []
    return [(
        f"미승인 프로젝트 규칙 {len(unapproved)}개가 주입되지 않는다",
        "clew project list로 확인 후 clew project add로 다시 승인한다",
    )]


def _legacy() -> list[tuple[str, str]]:
    found = legacy.find_legacy()
    if not found:
        return []
    files = ", ".join(str(p) for p in found)
    return [(f"{legacy.DOCTOR_PROBLEM}: {files}", legacy.DOCTOR_FIX)]


# (점검 함수, 점검이 예외로 끝났을 때의 고칠 명령). 위에서부터 출력한다.
_PROBLEM_CHECKS = (
    (_environment, "install.cmd를 다시 실행한다"),
    (_profile, "clew init"),
    (_salt, "clew init"),
    (_hooks, "clew init"),
    (_extra_hooks, "clew init"),
    (_extra_files, "clew init"),
    (_orca_profiles, "clew uninstall"),
    (_vault, "clew init --orca-vault <새 경로>"),
    (_markers, "clew sync"),
    (_legacy, legacy.DOCTOR_FIX),
)
_WARNING_CHECKS = (
    (_unknown_extras, "clew update"),
    (_stale_regions, "clew sync"),
    (_old_signals, "clew pending"),
    (_collection, "clew privacy consent"),
    (_size, "clew cost"),
    (_cleanup, "/evolve"),
    (_unapproved_project_rules, "clew project list로 확인 후 clew project add로 다시 승인한다"),
)


def _run(checks) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(점검 결과, 점검 자체의 실패). 점검 1개가 실패해도 나머지를 계속한다."""
    rows, failures = [], []
    for run_check, fix in checks:
        try:
            rows += run_check()
        except (GitError, OSError, ValueError, RecursionError) as error:
            failures.append((f"점검 실패 ({run_check.__name__.lstrip('_')}): {error}", fix))
    return rows, failures


def check() -> list[tuple[str, str]]:
    """(문제, 고칠 명령) 목록. 비면 정상."""
    rows, failures = _run(_PROBLEM_CHECKS)
    return rows + failures


def warnings() -> list[tuple[str, str]]:
    """(경고, 고칠 명령) 목록."""
    return _run(_WARNING_CHECKS)[0]


def diagnose() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(문제, 경고). 경고 점검이 예외로 끝나면 문제다."""
    rows, failures = _run(_WARNING_CHECKS)
    return check() + failures, rows
