"""설치 · 제거 순서: runtime.json, clew.cmd shim, 사용자 PATH, 훅 엔트리, 스킬, 관리 구간."""

import ast
import os
import re
import shlex
import sys
from pathlib import Path

from clew.core import adapters, agent_defs, lock, packs, profile_repo, settings_edit, state, sync
from clew.core.adapters import repo_root
from clew.core.atomic import backup_path, check_writable, dedupe_paths, dedupe_plans, is_link, keep_copy, write_atomic
from clew.core.paths import (
    AGENTS, PROFILE_SETTINGS_MAX_BYTES, agent_global_file, file_backup_dir, is_safe_profile_settings,
    orca_profile_targets, profile_dir, runtime_file, clew_dir,
)
from clew.core.region import RegionError, apply_region
from clew.core.render import render
from clew.core.rules import committed_rules
from clew.core.runtime import read_runtime, save_runtime

_SETTINGS_NAMES = {"claude": "settings.json", "codex": "hooks.json", "antigravity": "hooks.json"}


def settings_file(agent: str) -> Path:
    """훅을 등록하는 설정 파일. 전역 지시 파일과 같은 폴더다."""
    return agent_global_file(agent).with_name(_SETTINGS_NAMES[agent])


def detect_agents() -> list[str]:
    """설정 폴더가 있는 에이전트 (J6)."""
    return [a for a in AGENTS if agent_global_file(a).parent.is_dir()]


def planned_agents() -> tuple[list[str], list[str]]:
    """(설치할 에이전트, 기존 profile에 새로 더할 에이전트). 있는 목록은 빼지 않는다."""
    check_repo_path()  # `init`이 처음 부르는 함수다. 미리보기 · 승인 전에 거부한다.
    detected = detect_agents()
    if not (profile_dir() / "profile.json").exists():
        return detected, []
    profile = profile_repo.read_profile()
    current = profile["agents"]
    skip = set(current) | set(profile.get("removed_agents", []))
    added = [a for a in detected if a not in skip]
    return current + added, added


# --- runtime.json -------------------------------------------------------------


def _same_dir(a: str, b: str) -> bool:
    return os.path.normcase(a.rstrip("\\/")) == os.path.normcase(b.rstrip("\\/"))


def write_runtime() -> None:
    # 다시 설치해도 PATH 추가 기록을 잃지 않는다.
    save_runtime(read_runtime() | {"python": sys.executable})


# --- 대상 목록 ------------------------------------------------------------------


def hook_targets(agents) -> list[tuple[Path, str]]:
    """(설정 파일, 에이전트)."""
    return [(settings_file(a), a) for a in agents]


def skill_targets(agents) -> list[tuple[Path, str]]:
    """(스킬 폴더, 에이전트)."""
    return [(adapters.skill_target(a), a) for a in agents]


# --- shim · PATH --------------------------------------------------------------


def shim_file() -> Path:
    return clew_dir() / "bin" / ("clew.cmd" if os.name == "nt" else "clew")


def run_file() -> Path:
    """shim이 부르는 UTF-8 스크립트. 저장소 경로(한글 가능)는 배치가 아니라 여기에 둔다."""
    return shim_file().with_name("run.py")


_SHIM_MARK = "rem clew-shim"
_POSIX_SHIM_MARK = "# clew-shim"
_RUN_MARK = "# clew-run"
_SHIM_TAIL = '-P -X utf8 "%~dp0run.py" %* && ((goto) 2>nul & cmd /c exit 0) || ((goto) 2>nul & cmd /c exit 1)'
_POSIX_SHIM_TAIL = '-P -X utf8 -m clew "$@"'


def _python_batch_command(python: str) -> str:
    """배치에 넣을 python 실행 경로. 비-ASCII이면 %LOCALAPPDATA% · %USERPROFILE% 접두사 치환을 시도한다."""
    if not python.isascii():
        norm_py = os.path.normcase(os.path.normpath(python))
        for var in ("LOCALAPPDATA", "USERPROFILE"):
            base = os.environ.get(var)
            if not base:
                continue
            norm_base = os.path.normcase(os.path.normpath(base)).rstrip("\\/")
            if norm_py.startswith(norm_base + os.sep):
                tail = os.path.normpath(python)[len(norm_base):]
                candidate = f"%{var}%{tail.replace('%', '%%')}"
                if candidate.isascii():
                    return f'"{candidate}"'
    return '"' + python.replace("%", "%%") + '"'


def posix_shim_text(python: str, root: Path | None = None) -> str:
    """POSIX 셸 shim (LF). 저장소 경로를 PYTHONPATH에 넣고 `-P -X utf8 -m clew "$@"`를 실행한다."""
    repo = repo_root() if root is None else root
    return (
        "#!/bin/sh\n"
        f"{_POSIX_SHIM_MARK}\n"
        f"PYTHONPATH={shlex.quote(str(repo))} exec {shlex.quote(python)} {_POSIX_SHIM_TAIL}\n"
    )


def shim_text(python: str, has_py_launcher: bool) -> str:
    """ASCII 배치(Windows) 또는 POSIX 셸 shim. Windows에서 python 경로가 비 ASCII이면 ValueError."""
    if os.name != "nt":
        return posix_shim_text(python)
    # `py -3`이 우선이다. Python을 올려도 끊기지 않는다 (위험 5).
    command = "py -3" if has_py_launcher else _python_batch_command(python)
    # `clew uninstall`은 실행 중인 이 파일을 지운다. `(goto)`는 배치 문맥을 버려서 cmd가 파일을 다시 읽지 않는다.
    # 종료 코드는 성공 0 · 실패 1로 줄어든다. `(goto)` 뒤에는 원래 코드를 읽을 수 없다.
    # -P: 스크립트 폴더 · 현재 폴더의 `clew/` 패키지가 sys.path에 들어가지 않게 한다.
    run = f"{command} {_SHIM_TAIL}"
    text = "\r\n".join(["@echo off", _SHIM_MARK, "setlocal", run]) + "\r\n"
    if not text.isascii():
        raise ValueError(
            f"python 경로에 ASCII가 아닌 글자가 있고 `py` 실행기도 없다: {python}\n"
            "ASCII 경로에 Python을 설치하거나 py 실행기를 설치한 뒤 다시 실행한다"
        )
    return text


def run_py_text(root: Path) -> str:
    """저장소를 sys.path 맨 앞에 넣고 `-m clew`와 같게 실행한다 (argv[0]도 `-m`처럼 __main__.py 경로)."""
    return (
        f"{_RUN_MARK}\n"
        "import runpy\nimport sys\n\n"
        f"sys.path.insert(0, {str(root)!r})\n"
        'runpy.run_module("clew", run_name="__main__", alter_sys=True)\n'
    )


_SHIM_CMD_RE = re.compile(r'^(py -3|"[^"\r\n]+") ' + re.escape(_SHIM_TAIL) + r'$')
_POSIX_SHEBANGS = ("#!/bin/sh", "#!/usr/bin/env sh", "#!/usr/bin/env python3")


def is_clew_shim(path: Path) -> bool:
    """링크가 아니고, 현재 또는 이전 판의 clew가 생성하는 Windows(`clew.cmd`) · POSIX(`clew`) shim과 같으면 True."""
    if is_link(path) or is_link(path.parent):
        return False
    try:
        raw = path.read_bytes()
    except OSError:
        return False
    if raw.endswith(b"\r\n"):
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError:
            return False
        lines = text[:-2].split("\r\n")
        if len(lines) == 4 and lines[:3] == ["@echo off", _SHIM_MARK, "setlocal"]:
            return bool(_SHIM_CMD_RE.fullmatch(lines[3]))
        if len(lines) == 3 and lines[:2] == ["@echo off", "setlocal"]:
            return bool(_SHIM_CMD_RE.fullmatch(lines[2]))
        return False
    if raw.endswith(b"\n") and b"\r" not in raw:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return False
        lines = text[:-1].split("\n")
        if len(lines) == 3 and lines[0] in _POSIX_SHEBANGS and lines[1] == _POSIX_SHIM_MARK:
            return lines[2].endswith(_POSIX_SHIM_TAIL) and "exec " in lines[2]
    return False


def is_clew_run_py(path: Path) -> bool:
    """링크가 아니고, 현재 또는 이전 판의 clew가 생성하는 `run.py` 전체 내용과 정확히 같으면 True."""
    if is_link(path) or is_link(path.parent):
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    prefix_new = f"{_RUN_MARK}\nimport runpy\nimport sys\n\nsys.path.insert(0, "
    prefix_old = "import runpy\nimport sys\n\nsys.path.insert(0, "
    suffix = ')\nrunpy.run_module("clew", run_name="__main__", alter_sys=True)\n'
    for prefix in (prefix_new, prefix_old):
        if text.startswith(prefix) and text.endswith(suffix):
            literal = text[len(prefix):-len(suffix)]
            try:
                value = ast.literal_eval(literal)
            except (SyntaxError, ValueError):
                return False
            return isinstance(value, str) and literal == repr(value)
    return False


def _check_shim_ownership() -> None:
    if is_link(shim_file().parent):
        raise ValueError(f"shim 폴더가 링크 · 정션이다: {shim_file().parent}")
    if os.path.lexists(shim_file()) and not is_clew_shim(shim_file()):
        raise ValueError(f"clew가 생성한 내용과 다르거나 링크인 기존 파일이 있다: {shim_file()}")
    if os.path.lexists(run_file()) and not is_clew_run_py(run_file()):
        raise ValueError(f"clew가 생성한 내용과 다르거나 링크인 기존 파일이 있다: {run_file()}")


def shadowing_clew_command(user_path: str | None = None) -> Path | None:
    """PATH에서 clew shim 폴더보다 앞쪽에 다른 `clew` 실행 파일이 있으면 그 경로."""
    shim_dir = str(shim_file().parent)
    sep = ";" if os.name == "nt" else ":"
    parts = [p for p in os.environ.get("PATH", "").split(sep) if p]
    if user_path:
        parts += [p for p in user_path.split(sep) if p]
    exts = (".cmd", ".exe", ".bat", ".com") if os.name == "nt" else ("",)
    seen: set[str] = set()
    for folder in parts:
        if _same_dir(folder, shim_dir):
            break
        key = os.path.normcase(folder.rstrip("\\/"))
        if key in seen:
            continue
        seen.add(key)
        base = Path(os.path.expandvars(folder))
        if not base.is_dir():
            continue
        for ext in exts:
            candidate = base / f"clew{ext}"
            if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
                return candidate
    return None


def _shim_files() -> tuple[bytes, bytes]:
    """(shim, run.py). Windows에서 python 경로 때문에 배치를 ASCII로 못 쓰면 ValueError."""
    if os.name != "nt":
        return posix_shim_text(sys.executable, repo_root()).encode("utf-8"), run_py_text(repo_root()).encode("utf-8")
    batch = shim_text(sys.executable, adapters.py_works())
    return batch.encode("ascii"), run_py_text(repo_root()).encode("utf-8")


def write_shim(files: tuple[bytes, bytes] | None = None) -> Path:
    """`files`는 `_shim_files()`의 결과. `install()`이 미리 만들어 넘겨 프로브를 1번만 돌린다."""
    batch, script = files or _shim_files()
    write_atomic(run_file(), script, backup=False)
    write_atomic(shim_file(), batch, backup=False)
    if os.name != "nt":
        os.chmod(shim_file(), 0o755)
    return shim_file()


def remove_shim(warnings: list[str] | None = None) -> list[tuple[Path, bytes]]:
    """지운 (파일, 내용). 다음 단계가 실패하면 호출자가 `restore_shim`으로 되돌린다.

    잠겨 지우지 못할 수 있는 `run.py`를 먼저 지운다. 실패하면 이미 지운 파일을 되돌리고 OSError를 올린다
    (`clew.cmd` · `run.py`가 남아 같은 `clew uninstall`로 다시 실행한다)."""
    if is_link(shim_file().parent):
        if warnings is not None:
            warnings.append(f"{shim_file().parent}: 링크 · 정션 폴더라 shim을 지우지 않았다")
        return []
    removed: list[tuple[Path, bytes]] = []
    try:
        for path, check in ((run_file(), is_clew_run_py), (shim_file(), is_clew_shim)):
            if not os.path.lexists(path):
                continue
            if not check(path):
                if warnings is not None:
                    warnings.append(f"{path}: clew가 생성한 내용과 다르거나 링크라 남겼다")
                continue
            data = path.read_bytes()
            path.unlink()
            removed.append((path, data))
    except OSError:
        restore_shim(removed)
        raise
    folder = shim_file().parent
    if folder.is_dir() and not is_link(folder) and not any(folder.iterdir()):
        folder.rmdir()
    return removed


def restore_shim(removed: list[tuple[Path, bytes]]) -> None:
    for path, data in removed:
        write_atomic(path, data, backup=False)
        if os.name != "nt" and path == shim_file():
            os.chmod(path, 0o755)


def path_with(value: str, directory: str) -> str:
    """PATH 값 끝에 폴더를 붙인다. 이미 있으면 그대로. path_without과 정확히 짝이다."""
    sep = ";" if os.name == "nt" else ":"
    if any(_same_dir(part, directory) for part in value.split(sep)):
        return value
    return f"{value}{sep}{directory}" if value else directory


def path_without(value: str, directory: str) -> str:
    sep = ";" if os.name == "nt" else ":"
    return sep.join(p for p in value.split(sep) if not _same_dir(p, directory))


def posix_path_hint() -> str:
    """POSIX에서 `~/.clew/bin`이 PATH에 없을 때 출력할 안내 문자열."""
    return (
        f"안내: {shim_file().parent}이 PATH에 없다. 셸 설정(~/.zshrc 또는 ~/.bashrc)에 다음 줄을 추가한다:\n"
        '  export PATH="$HOME/.clew/bin:$PATH"'
    )


def read_user_path() -> tuple[str, int]:
    """HKCU 사용자 PATH의 (값, 레지스트리 타입). POSIX에서는 현재 프로세스 PATH를 돌려준다."""
    if os.name != "nt":
        return os.environ.get("PATH", ""), 0
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            return winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ


def write_user_path(value: str, kind: int) -> None:
    """빈 값이면 `Path` 값 자체를 지운다 (원래 없던 PC에 빈 값을 남기지 않는다). POSIX에서는 no-op."""
    if os.name != "nt":
        return
    import ctypes
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        if value:
            winreg.SetValueEx(key, "Path", 0, kind, value)
        else:
            winreg.DeleteValue(key, "Path")
    # 새로 여는 터미널이 바뀐 PATH를 읽게 알린다 (WM_SETTINGCHANGE).
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 1000, None)


def _change_user_path(change) -> bool:
    value, kind = read_user_path()
    new = change(value, str(shim_file().parent))
    if new == value:
        return False
    write_user_path(new, kind)
    return True


def add_to_path() -> bool:
    if os.name != "nt":
        directory = str(shim_file().parent)
        parts = os.environ.get("PATH", "").split(":")
        if not any(_same_dir(part, directory) for part in parts if part):
            print(posix_path_hint())
        return False
    if not _change_user_path(path_with):
        return False
    save_runtime(read_runtime() | {"path_added": True})
    return True


def remove_from_path() -> bool:
    """clew가 추가한 기록이 있을 때만 지운다. 사용자가 직접 넣은 항목은 남긴다. POSIX에서는 no-op."""
    if os.name != "nt":
        return False
    return bool(read_runtime().get("path_added")) and _change_user_path(path_without)


# --- 설치 ----------------------------------------------------------------------


def check_repo_path() -> None:
    """훅 command는 저장소 경로와 python 경로를 따옴표 안에 넣는다. 셸이 바꾸는 글자가 있으면 ValueError."""
    for label, value in (("저장소", str(repo_root())), ("python", sys.executable)):
        # backtick = Git Bash 명령 치환, “ ” „ = PowerShell 큰따옴표, ! = cmd 지연 확장
        found = " ".join(c for c in '%$"`!“”„' if c in value)
        if found:
            raise ValueError(
                f"{label} 경로에 {found} 글자가 있다: {value}\n"
                "훅 command를 실행하는 셸이 이 글자를 바꾼다. 이 글자가 없는 경로로 옮긴 뒤 다시 실행한다"
            )


def _check_instruction_files(agents: list[str]) -> None:
    """`sync_all`이 실패할 조건을 profile을 만들기 전에 확인한다 (`plan_sync`는 profile이 있어야 돈다)."""
    exists = (profile_dir() / "profile.json").exists()
    profile = profile_repo.read_profile() if exists else {}
    language = profile.get("language", "ko")
    rules = committed_rules() if (profile_dir() / ".git").is_dir() else []
    planned: list[tuple[Path, bytes]] = []
    for agent in agents:
        path = agent_global_file(agent)
        check_writable(path)
        try:
            data = apply_region(path.read_bytes() if path.exists() else b"", render(agent, language, rules, profile))
        except RegionError as error:
            raise RegionError(f"{path}: {error}") from None
        planned.append((path, data))
    dedupe_plans(planned)


def clew_entries() -> list[tuple[Path, str, str | None]]:
    """지금 설정 파일에 있는 clew 훅 엔트리 (파일, 이벤트, kind). `uninstall` 미리보기용이다. 읽기만 한다."""
    events = tuple(dict.fromkeys([e for rows in adapters.HOOKS.values() for e, _ in rows]
                                 + [hook.event for hook in adapters.EXTRA_HOOKS.values()]))
    return [
        (path, event, settings_edit.hook_kind(command))
        for path, agent in hook_targets(AGENTS)
        for event, command in settings_edit.event_commands(path, agent, events)
        if settings_edit.is_clew(command)
    ]


def profile_language() -> str:
    """profile의 언어. profile이 없거나 읽지 못하면 기본값 `ko`."""
    try:
        return profile_repo.read_profile().get("language", "ko")
    except (OSError, ValueError, RecursionError):
        return "ko"


def _skip(name: str, agents: list[str], language: str) -> tuple[str, str] | None:
    """(코드, 문구). 코드는 `no-agent` · `user-file` · `language` · `user-hook`. 건너뛰지 않으면 None."""
    if name == "codex-rules":
        if "codex" not in agents:
            return "no-agent", "codex가 설치 대상이 아니다"
        if adapters.rules_status(adapters.rules_target()) == "user":
            return "user-file", f"clew가 만든 파일이 아닌 같은 이름의 파일이 있다 ({adapters.rules_target()})"
        return None
    hook = adapters.EXTRA_HOOKS.get(name)
    if hook is None:
        return None
    if hook.agent not in agents:
        return "no-agent", f"{hook.agent}가 설치 대상이 아니다"
    if name == "reply-guard" and language != "ko":
        return "language", f"언어 {language}은 지원하지 않는다"
    for _, command in settings_edit.event_commands(settings_file(hook.agent), hook.agent, (hook.event,)):
        if hook.marker in command and not settings_edit.is_clew(command):
            return "user-hook", f"같은 기능의 사용자 훅이 있다 ({hook.event})"
    return None


def extra_skip_reason(name: str, agents: list[str], language: str) -> str | None:
    """선택 기능을 설치하지 않는 이유. 설치와 `doctor`가 같이 쓴다. 이유가 없으면 None.

    `agents`는 파일마다 건너뛴다 (`agent_def_conflicts`). 기능 전체를 건너뛰는 이유가 없다."""
    skip = _skip(name, agents, language)
    return skip[1] if skip else None


def split_extras(extras: list[str], agents: list[str], language: str) -> tuple[list[str], list[tuple[str, str]]]:
    """(설치할 선택 기능, [(건너뛰는 선택 기능, 이유)])."""
    reasons = [(name, extra_skip_reason(name, agents, language)) for name in extras]
    return [n for n, r in reasons if r is None], [(n, r) for n, r in reasons if r]


def _extra_rows(agent: str, installed: list[str]) -> list[settings_edit.Row]:
    return [
        settings_edit.Row(hook.event, adapters.hook_command(agent, hook.kind), hook.matcher, hook.timeout)
        for name in installed
        if (hook := adapters.EXTRA_HOOKS.get(name)) and hook.agent == agent
    ]


def agent_def_folder(agent: str) -> Path:
    return Path.home().joinpath(*agent_defs.TARGET_DIRS[agent])


def agent_def_names(agent: str) -> list[str]:
    """에이전트가 받는 정의 파일 이름."""
    return list(agent_defs.render_all(agent))


def agent_def_conflicts(agents: list[str]) -> list[Path]:
    """설치하면 건너뛸 파일: 같은 이름의 비-clew 파일. 설치와 `doctor`가 같이 쓴다."""
    return [
        folder / name
        for agent in agents
        for folder in [agent_def_folder(agent)]
        for name in agent_def_names(agent)
        if (folder / name).exists() and not agent_defs.is_clew_agent_file(folder / name)
    ]


def agent_def_missing(agents: list[str]) -> list[Path]:
    """`clew init`이 쓰게 될 정의 파일 (없는 것. 비-clew 파일은 건너뛰므로 넣지 않는다)."""
    return [
        folder / name
        for agent in agents
        for folder in [agent_def_folder(agent)]
        for name in agent_def_names(agent)
        if not (folder / name).exists()
    ]


def clew_files() -> list[Path]:
    """지금 있는 clew 소유 파일 (Codex 규칙 · 에이전트 정의). `uninstall` 미리보기용이다. 읽기만 한다."""
    found = [adapters.rules_target()] if adapters.rules_status(adapters.rules_target()) == "clew" else []
    for agent in AGENTS:
        found += [
            agent_def_folder(agent) / name for name in agent_def_names(agent)
            if agent_defs.is_clew_agent_file(agent_def_folder(agent) / name)
        ]
    return found


def _plan_extra_files(agents: list[str], installed: list[str], language: str):
    """(쓸 규칙 파일, (에이전트 정의 폴더, 렌더 결과) 목록). 렌더 오류는 쓰기 전에 ValueError로 나온다."""
    rules = None
    if "codex-rules" in installed:
        data = adapters.plan_rules(adapters.rules_target())
        rules = (adapters.rules_target(), data) if data is not None else None
    defs = [(agent_def_folder(a), agent_defs.render_all(a, language)) for a in agents] if "agents" in installed else []
    return rules, defs


def _plan_hooks(agents: list[str], extras: list[str]) -> list[tuple[Path, bytes]]:
    """`extras`는 설치할 선택 기능. 목록에 없는 선택 훅 엔트리는 지운다."""
    desired: list[tuple[Path, bytes]] = []
    plans: list[tuple[Path, bytes]] = []
    for path, agent in hook_targets(agents):
        rows = [settings_edit.Row(event, adapters.hook_command(agent, kind)) for event, kind in adapters.HOOKS[agent]]
        data = settings_edit.plan_install(path, agent, rows + _extra_rows(agent, extras))
        if data is not None:
            desired.append((path, data))
            plans.append((path, data))
        elif path.is_file():
            desired.append((path, path.read_bytes()))
    dedupe_plans(desired)
    return dedupe_plans(plans)


def _plan_skills(agents: list[str]) -> tuple[list[tuple[Path, bytes]], list[str]]:
    desired: list[tuple[Path, bytes]] = []
    warnings: list[str] = []
    for folder, agent in skill_targets(agents):
        found = adapters.skill_desired(folder, agent)
        if found is None:
            warnings.append(f"{folder}: clew 것이 아닌 같은 이름의 스킬 폴더가 있어 건너뛰었다")
        else:
            desired += found
    unique = dedupe_plans(desired)
    plans = [(target, data) for target, data in unique if not target.is_file() or target.read_bytes() != data]
    return plans, warnings


def install(
    agents: list[str], orca: bool = False, orca_vault: str | None = None,
    with_extras: list[str] = (), without_extras: list[str] = (),
    warnings: list[str] | None = None,
) -> tuple[list[Path], list[str]]:
    """(바뀐 파일, 경고). PATH는 호출자가 따로 한다. `orca` · `orca_vault`는 `profile.json`의 `orca` 키를 쓴다.

    `with_extras` · `without_extras`는 승인 뒤 여기서 `profile.json`의 `extras`에 쓴다 (미리보기 · 승인 전에는 쓰지 않는다).
    실패할 수 있는 검사(shim 형식, 지시 파일, 설정 JSON, 쓰기 가능)를 모두 끝낸 뒤에 쓴다.
    """
    notes = warnings if warnings is not None else []
    if orca_vault is not None:
        profile_repo.check_vault_dir(orca_vault)  # profile을 만들기 전에 거부한다
    add = profile_repo.check_extra_names(list(with_extras))
    drop = profile_repo.check_extra_names(list(without_extras))
    _check_shim_ownership()
    shim = _shim_files()
    _check_instruction_files(agents)
    wanted, language = profile_repo.next_extras(add, drop), profile_language()
    installed, skipped = split_extras(wanted, agents, language)
    hooks = _plan_hooks(agents, installed)
    skills, skill_warnings = _plan_skills(agents)
    notes += skill_warnings
    notes += [f"{name}: {reason}. 건너뛰었다" for name, reason in skipped if not is_quiet_skip(name, agents, language)]
    rules, defs = _plan_extra_files(agents, installed, language)
    def_paths = [folder / name for folder, files in defs for name in files]
    for path in [runtime_file(), shim_file(), run_file(), *(path for path, _ in hooks + skills), *def_paths,
                 *([rules[0]] if rules else [])]:
        check_writable(path)

    profile_repo.init_profile(agents)
    profile_repo.merge_agents(agents)
    if orca or orca_vault is not None:
        profile_repo.set_orca(orca_vault)
    if add or drop:
        profile_repo.set_extras(add, drop)
    write_runtime()
    write_shim(shim)
    changed = sync.sync_all()
    state.ensure_salt()
    for path, data in hooks:
        write_atomic(path, data)
    for path, data in skills:
        _keep_user_copy(path, data, notes)
        write_atomic(path, data, backup=False)
    files = _write_extra_files(rules, defs, wanted, language, notes)
    return changed + [path for path, _ in hooks + skills] + files, notes


def is_quiet_skip(name: str, agents: list[str], language: str) -> bool:
    """기본으로 켜진 `codex-rules`가 codex 없는 PC에서 내는 경고는 소음이다. 사용자가 고른 것이 아니다. 문구가 아니라 코드로 판정한다."""
    skip = _skip(name, agents, language)
    return name == "codex-rules" and skip is not None and skip[0] == "no-agent"


_MADE_DIRS = "made_dirs"


def _record_new_dirs(folders: list[Path]) -> None:
    """파일을 쓰기 전에, 없는 폴더를 clew가 만든 것으로 기록한다. 제거 때 비어 있으면 지운다 (사용자가 미리 만든 빈 폴더는 남긴다)."""
    runtime = read_runtime()
    made = runtime.get(_MADE_DIRS)
    made = [x for x in made if isinstance(x, str)] if isinstance(made, list) else []
    new = [str(f) for f in folders if not f.exists() and str(f) not in made]
    if new:
        save_runtime(runtime | {_MADE_DIRS: made + new})


def _prune_made_dirs() -> None:
    """기록된 폴더 중 비어 있는 것을 지우고 기록에서 뺀다. 내용이 있거나 이미 없는 폴더는 기록에서 뺀다 (다시 설치하면 새로 기록한다)."""
    runtime = read_runtime()
    made = runtime.get(_MADE_DIRS)
    if not isinstance(made, list):
        return
    # 기록을 그대로 믿지 않는다: clew가 만들 수 있는 폴더만 지운다.
    ours = {adapters.rules_target().parent, *map(agent_def_folder, AGENTS)}
    kept = []
    for item in made:
        folder = Path(item) if isinstance(item, str) else None
        if folder not in ours or not folder.is_dir():
            continue
        try:
            if any(folder.iterdir()):
                kept.append(item)  # 사용자 파일이 들어 있다. 파일이 빠지면 다음 제거 때 지운다
            else:
                folder.rmdir()
        except OSError:
            kept.append(item)  # 다른 프로세스가 쓰는 중이다. 설치를 실패시키지 않는다
    if kept != made:
        rest = {k: v for k, v in runtime.items() if k != _MADE_DIRS}
        save_runtime(rest | {_MADE_DIRS: kept} if kept else rest)


def _write_extra_files(rules, defs, wanted: list[str], language: str, warnings: list[str]) -> list[Path]:
    """켠 파일을 쓰고 끈 파일의 clew 소유분을 지운다. 쓰거나 지운 경로."""
    changed: list[Path] = []
    _record_new_dirs(([rules[0].parent] if rules else []) + [folder for folder, files in defs if files])
    if rules:
        _keep_user_copy(rules[0], rules[1], warnings)
        write_atomic(rules[0], rules[1], backup=False)
        changed.append(rules[0])
    for folder, files in defs:
        _keep_agent_def_copies(folder, files, warnings)
        written, notes = agent_defs.install(folder, files)
        changed += [folder / name for name in written]
        warnings += notes
    if "codex-rules" not in wanted:
        changed += _remove_rules_file(warnings)
    if "agents" not in wanted:
        for agent in AGENTS:
            changed += _remove_agent_def_folder(agent, language, warnings)
    _prune_made_dirs()
    return changed


def _remove_rules_file(warnings: list[str]) -> list[Path]:
    _keep_rules_copy(warnings)
    return [adapters.rules_target()] if adapters.remove_rules(adapters.rules_target()) else []


def _remove_agent_def_folder(agent: str, language: str, warnings: list[str]) -> list[Path]:
    """한 에이전트 폴더의 clew 소유 정의 파일. 비-clew 파일은 남긴다."""
    folder = agent_def_folder(agent)
    _keep_agent_def_copies(folder, agent_defs.render_all(agent, language), warnings)
    return [folder / name for name in agent_defs.remove(folder, agent_def_names(agent))]


# --- 사용자 수정본 사본 (S20 높음 3) --------------------------------------------------
# 소유 표시를 남긴 채 사용자가 메모를 덧붙일 수 있다. 덮거나 지우기 전에 clew가 지금 쓸 내용과 다르면 사본을 남긴다.
# 사본 실패(OSError)는 호출자에게 올라가 그 파일을 덮거나 지우지 않는다.


def _keep_user_copy(path: Path, expected: bytes, warnings: list[str]) -> None:
    dest = keep_copy(path, expected, file_backup_dir())
    if dest is not None:
        warnings.append(f"{path}: clew가 쓸 내용과 달라 덮거나 지우기 전에 사본을 남겼다: {dest}")


def _keep_agent_def_copies(folder: Path, files: dict[str, str], warnings: list[str]) -> None:
    for name, text in files.items():
        if agent_defs.is_clew_agent_file(folder / name):
            _keep_user_copy(folder / name, text.encode("utf-8"), warnings)


def _keep_rules_copy(warnings: list[str]) -> None:
    if adapters.rules_status(adapters.rules_target()) == "clew":
        _keep_user_copy(adapters.rules_target(), adapters.rules_source().read_bytes(), warnings)


def _keep_skill_copies(folder: Path, agent: str, warnings: list[str]) -> None:
    if adapters.is_clew_skill(folder):
        for path, data in adapters.skill_desired(folder, agent) or []:
            _keep_user_copy(path, data, warnings)


# --- 제거 ----------------------------------------------------------------------


def _remove_hooks_and_skills(changed, warnings, errors) -> None:
    for path in dedupe_paths([path for path, _ in hook_targets(AGENTS)]):
        try:
            done, notes = settings_edit.uninstall_hooks(path)
        except (settings_edit.SettingsError, OSError, RecursionError) as error:
            errors.append(f"{path}: {error}")
            continue
        warnings += [f"{path}: {note}" for note in notes]
        if done:
            changed.append(path)
    seen_skills: set[str] = set()
    for folder, agent in skill_targets(AGENTS):
        key = os.path.normcase(folder.resolve())
        if key in seen_skills:
            continue
        seen_skills.add(key)
        try:
            _keep_skill_copies(folder, agent, warnings)
            if adapters.remove_skill(folder, agent):
                changed.append(folder)
                if folder.exists():
                    warnings.append(f"{folder}: clew가 넣지 않은 파일이 있어 폴더를 남겼다")
        except OSError as error:
            errors.append(f"{folder}: {error}")


def _remove_extra_files(changed, warnings, errors) -> None:
    """Codex 규칙과 에이전트 정의: 소유 표시가 있는 파일만 지운다. 파일마다 따로 처리한다."""
    try:
        changed += _remove_rules_file(warnings)
    except OSError as error:
        errors.append(f"{adapters.rules_target()}: {error}")
    language = profile_language()
    for agent in AGENTS:
        folder = agent_def_folder(agent)
        try:
            changed += _remove_agent_def_folder(agent, language, warnings)
        except OSError as error:
            errors.append(f"{folder}: {error}")
    try:
        _prune_made_dirs()
    except OSError as error:
        errors.append(str(error))


def _remove_orca_profile_hooks(changed, warnings, errors) -> None:
    """Orca 프로필 settings.json의 clew 훅. 실행 시점에 링크 · 원본 동일 파일을 다시 거른다.

    OSError(잠김 · 거부 · 하드링크)는 오류. 깨진 JSON은 경고다 (Orca가 다음에 다시 쓴다)."""
    for path in orca_profile_targets()[0]:
        # shortcut: 쓰기 직전 재검사뿐이라 파싱 시간 동안의 창이 남는다 (같은 사용자 권한이 필요한 공격). 핸들 기반 쓰기가 필요하면 그때 올린다
        if not is_safe_profile_settings(path):
            warnings.append(f"{path}: 확인한 뒤 링크로 바뀌어 건너뛴다")
            continue
        try:
            if path.stat().st_size > PROFILE_SETTINGS_MAX_BYTES:
                warnings.append(f"너무 커서 건드리지 않는다: {path}")
                continue
            done, notes = settings_edit.uninstall_hooks(path, backup=False)
        except (settings_edit.SettingsError, RecursionError) as error:
            warnings.append(f"{path}: {error}")
            continue
        except OSError as error:
            errors.append(f"{path}: {error}")
            continue
        warnings += [f"{path}: {note}" for note in notes]
        if done:
            changed.append(path)


def _remove_regions(changed, warnings, errors) -> None:
    try:
        changed += sync.remove_all(warnings)
    except sync.RemoveError as error:
        changed += error.changed
        errors.append(str(error))


def _remove_packs(changed, warnings, errors) -> None:
    try:
        changed += packs.remove_all(warnings)
    except (OSError, ValueError, lock.Busy) as error:
        errors.append(str(error))


def _remove_command(warnings: list[str], errors: list[str]) -> None:
    """백업 정리 뒤 shim · PATH · 설치 기록을 지운다. 백업 삭제가 실패하면 PATH · shim을 남긴다."""
    runtime = read_runtime()
    # 볼트 파일은 현재 profile이 아니라 sync가 남긴 기록으로 찾는다 (경로를 바꿨거나 `orca` 키를 지웠어도 정리된다).
    instructions = [agent_global_file(a) for a in AGENTS] + sync.recorded_vaults()
    for path in instructions:
        try:
            sync.delete_if_created(path)  # 백업을 지우기 전에 판정한다.
        except OSError as error:
            errors.append(f"{path}: {error}")
    # 백업은 설정의 env 값까지 담은 사본이다. 제거가 끝나면 남길 이유가 없다.
    for path in instructions + [path for path, _ in hook_targets(AGENTS)]:
        bak = backup_path(path)
        try:
            bak.unlink(missing_ok=True)
        except OSError as error:
            errors.append(f"{bak}: {error}")
    if errors:
        return
    # shim(run.py 먼저)을 지운 뒤 PATH를 뺀다. 어느 쪽이 실패해도 shim · PATH가 남아 같은 명령으로 다시 실행한다.
    removed = remove_shim(warnings)
    try:
        if not remove_from_path() and os.name == "nt":
            value, directory = read_user_path()[0], str(shim_file().parent)
            if path_without(value, directory) != value:
                warnings.append(f"PATH의 {directory}는 clew가 추가한 기록이 없어 남겼다")
    except OSError:
        restore_shim(removed)
        raise
    if runtime:
        runtime.pop("path_added", None)
        runtime.pop("vault_files", None)
        runtime.pop(_MADE_DIRS, None)
        save_runtime(runtime)


def uninstall() -> tuple[list[Path], list[str], list[str]]:
    """(바뀐 파일, 경고, 오류). `profile/`은 남긴다 (J7).

    파일마다 따로 처리한다. 오류가 있으면 shim · PATH를 남긴다. 사용자가 고친 뒤 다시 실행한다.
    """
    changed: list[Path] = []
    warnings: list[str] = []
    errors: list[str] = []
    if runtime_file().exists() and not read_runtime():
        warnings.append(f"{runtime_file()}을 읽지 못했다. PATH 항목은 직접 확인한다")
    try:
        state.set_pause(True)  # 훅이 남아도 수집하지 않게 먼저 멈춘다. `init`은 풀지 않는다.
    except (OSError, ValueError) as error:
        warnings.append(f"수집을 멈추지 못했다: {error}")
    _remove_hooks_and_skills(changed, warnings, errors)
    _remove_extra_files(changed, warnings, errors)
    _remove_orca_profile_hooks(changed, warnings, errors)
    _remove_regions(changed, warnings, errors)
    _remove_packs(changed, warnings, errors)
    if not errors:
        try:
            _remove_command(warnings, errors)
        except OSError as error:
            errors.append(str(error))
    return changed, warnings, errors
