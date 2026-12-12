"""선택 기능(extras) 판정 · 계획 · 파일 쓰기 · 제거 · 사용자 사본 보존."""

from pathlib import Path

from clew.core import adapters, agent_defs, profile_repo, settings_edit
from clew.core.atomic import keep_copy, write_atomic
from clew.core.paths import AGENTS, agent_global_file, file_backup_dir
from clew.core.runtime import read_runtime, save_runtime

_SETTINGS_NAMES = {"claude": "settings.json", "codex": "hooks.json", "antigravity": "hooks.json"}
_MADE_DIRS = "made_dirs"


def settings_file(agent: str) -> Path:
    """훅을 등록하는 설정 파일. 전역 지시 파일과 같은 폴더다."""
    return agent_global_file(agent).with_name(_SETTINGS_NAMES[agent])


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


def is_quiet_skip(name: str, agents: list[str], language: str) -> bool:
    """기본으로 켜진 `codex-rules`가 codex 없는 PC에서 내는 경고는 소음이다. 사용자가 고른 것이 아니다. 문구가 아니라 코드로 판정한다."""
    skip = _skip(name, agents, language)
    return name == "codex-rules" and skip is not None and skip[0] == "no-agent"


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
