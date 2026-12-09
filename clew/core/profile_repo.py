"""`~/.clew/profile/` 저장소: 만들기, 설정 읽기, git 실행."""

import json
import os
import subprocess
from pathlib import Path

from clew.core.adapters import DEFAULT_EXTRAS, EXTRA_NAMES, repo_root
from clew.core.atomic import is_link, write_atomic
from clew.core.paths import AGENTS, ORCA_ROLES, profile_dir, vault_conflict, clew_dir
from clew.core.region import has_marker

_VAULT_MAX = 500
_ROLE_MAX = 80
_AGENT_LABELS = {
    "claude": "Claude",
    "codex": "Codex",
    "antigravity": "Antigravity",
}

# 개인 값이 아닌 고정값. 이 저장소에만 로컬로 쓴다. 줄바꿈 변환과 서명 창은 끈다.
# 사용자의 전역 git 설정이 커밋 · revert를 바꾸지 못하게 덮어쓴다.
_LOCAL_CONFIG = {
    "user.name": "clew",
    "user.email": "clew@localhost",
    "core.autocrlf": "false",
    "commit.gpgsign": "false",
    "revert.reference": "false",  # true면 rollback이 되돌린 커밋을 못 찾는다.
    "core.hooksPath": ".git/clew-no-hooks",  # 없는 폴더 = 전역 · 템플릿 훅을 실행하지 않는다.
}


class GitError(RuntimeError):
    """git 실행 실패."""


def git_at(folder: Path, *args: str, timeout: int = 30) -> str:
    """`folder`에서 git을 실행한다. 실패 · 시간 초과 · 실행 불가는 GitError."""
    # git 훅 안에서 불리면 GIT_DIR 등이 다른 저장소를 가리킨다.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"  # 인증을 물으며 멈추지 않는다.
    try:
        done = subprocess.run(
            ["git", "-C", str(folder), *args],
            env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GitError(f"git을 실행하지 못했다: {error}") from None
    if done.returncode:
        command = list(args)
        while command[:1] == ["-c"]:  # `-c 키=값` 설정 대신 하위 명령 이름을 보인다.
            command = command[2:]
        raise GitError(f"git {command[0] if command else ''} 실패:{(done.stderr or done.stdout).strip()}")
    return done.stdout


def _git(*args: str) -> str:
    return git_at(profile_dir(), *args)


def run_git(*args: str) -> str:
    """profile 저장소에서 git을 실행한다."""
    # `.git`이 없으면 git은 상위 폴더의 저장소를 잡는다 (HOME이 저장소인 사용자).
    if not (profile_dir() / ".git").is_dir():
        raise GitError("profile 저장소가 없다. `clew init`을 먼저 실행한다.")
    return _git(*args)


def init_profile(agents: list[str]) -> None:
    """profile을 만든다. 여러 번 불러도 기존 `profile.json`과 커밋은 남는다."""
    unknown = set(agents) - set(AGENTS)
    if unknown:
        raise ValueError(f"알 수 없는 에이전트: {sorted(unknown)}")
    root = profile_dir()
    (root / "rules").mkdir(parents=True, exist_ok=True)
    settings = root / "profile.json"
    if not settings.exists():
        data = {"language": "ko", "agents": list(agents)}
        write_atomic(settings, _encode_profile(data), backup=False)
    if not (root / ".git").is_dir():
        _git("init", "-q")
    for key, value in _LOCAL_CONFIG.items():
        run_git("config", "--local", key, value)
    try:
        run_git("rev-parse", "--verify", "-q", "HEAD")
    except GitError:
        run_git("add", "-f", "--", "profile.json")  # -f: 전역 excludesFile이 무시해도 넣는다.
        run_git("commit", "-q", "-m", "clew init", "--", "profile.json")


def read_profile() -> dict:
    """`profile.json`. 없으면 FileNotFoundError, 형식이 틀리면 ValueError."""
    return _parse_profile((profile_dir() / "profile.json").read_text(encoding="utf-8-sig"))


def _parse_profile(text: str) -> dict:
    data = json.loads(text.removeprefix("﻿"))  # `git show` 결과에는 utf-8-sig 처리가 없다
    if not isinstance(data, dict):
        raise ValueError("profile.json의 최상위는 객체여야 한다.")
    agents = data.get("agents")
    if not isinstance(agents, list) or any(agent not in AGENTS for agent in agents):
        raise ValueError(f"profile.json의 agents는 {list(AGENTS)}의 목록이어야 한다.")
    removed = data.get("removed_agents", [])
    if not isinstance(removed, list) or any(agent not in AGENTS for agent in removed):
        raise ValueError(f"profile.json의 removed_agents는 {list(AGENTS)}의 목록이어야 한다.")
    if not isinstance(data.get("language", "ko"), str):
        raise ValueError("profile.json의 language는 문자열이어야 한다.")
    if "orca" in data:
        _check_orca(data["orca"])
    return data


def _text_problem(name: str, value: object, limit: int, minimum: int = 1) -> str | None:
    if not isinstance(value, str) or not minimum <= len(value) <= limit or not value.isprintable():
        return f"profile.json의 {name}은 출력 가능한 글자 {minimum} ~ {limit}자 문자열이어야 한다."
    if has_marker(value):
        return f"profile.json의 {name}에 관리 구간 마커 문자열이 있다."
    return None


def _check_orca(orca: object) -> None:
    """`orca` 키 검사. 오타를 숨기지 않으려고 모르는 하위 키 · 역할은 거부한다. 폴더 존재는 보지 않는다."""
    if not isinstance(orca, dict) or not set(orca) <= {"vault", "roles"}:
        raise ValueError("profile.json의 orca는 vault · roles만 가진 객체여야 한다.")
    if "vault" in orca:
        problem = _text_problem("orca.vault", orca["vault"], _VAULT_MAX)
        if problem or not Path(orca["vault"]).is_absolute():
            raise ValueError(problem or "profile.json의 orca.vault는 절대 경로여야 한다.")
        conflict = vault_conflict(Path(orca["vault"]))
        if conflict:
            raise ValueError(f"profile.json의 orca.vault: {conflict}")
    roles = orca.get("roles", {})
    if not isinstance(roles, dict) or not set(roles) <= set(ORCA_ROLES):
        raise ValueError(f"profile.json의 orca.roles의 역할은 {list(ORCA_ROLES)} 중 하나여야 한다.")
    for role, value in roles.items():
        problem = _text_problem(f"orca.roles.{role}", value, _ROLE_MAX)
        if problem:
            raise ValueError(problem)


def check_vault_dir(text: str) -> str:
    """볼트 폴더 검사 (`init` 입구와 sync의 쓰기 직전). 통과한 경로를 돌려주고 아니면 ValueError.

    절대 경로 · 있는 폴더 · 드라이브 루트 아님 · 폴더와 `AGENTS.md`가 링크가 아님 · 저장소와 `~/.clew` 밖."""
    path = Path(text)
    if not path.is_absolute():
        raise ValueError(f"볼트 경로는 절대 경로여야 한다: {text}")
    if not path.is_dir():
        raise ValueError(f"볼트 폴더가 없다: {text}")
    if path.parent == path:
        raise ValueError(f"드라이브 루트는 볼트가 될 수 없다: {text}")
    if is_link(path) or is_link(path / "AGENTS.md"):
        raise ValueError(f"링크(정션 포함)인 볼트 폴더 · AGENTS.md는 쓰지 않는다: {text}")
    conflict = vault_conflict(path)
    if conflict:
        raise ValueError(conflict)
    real = path.resolve()
    for root in (repo_root(), clew_dir()):
        if real.is_relative_to(root.resolve()):
            raise ValueError(f"clew 저장소 · ~/.clew 아래는 볼트가 될 수 없다: {text}")
    return text


def _profile_uncommitted() -> bool:
    """`profile.json`에 커밋되지 않은 변경(작업 트리 또는 인덱스)이 있으면 True."""
    return bool(run_git("status", "--porcelain", "--", "profile.json").strip())


def _encode_profile(data: dict) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _dirty_error() -> GitError:
    folder = profile_dir()
    return GitError(
        "profile.json에 커밋되지 않은 변경이 있다. 내용은 "
        f'`git -C "{folder}" diff HEAD -- profile.json`로 본다. 남기려면 '
        f'`git -C "{folder}" commit -q -m "profile.json fix" -- profile.json`, 버리려면 '
        f'`git -C "{folder}" checkout HEAD -- profile.json`을 실행한 뒤 다시 실행한다.'
    )


def _commit_written(message: str) -> None:
    run_git("add", "-f", "--", "profile.json")
    run_git("commit", "-q", "-m", message, "--", "profile.json")


def _update_profile(change) -> bool:
    """`change(data)`는 data를 고치고 커밋 메시지를 돌려준다 (바꿀 것이 없으면 None). 바꿔 커밋했으면 True.

    미커밋 변경(staged 포함)이 있으면 HEAD 내용에 이번 변경을 적용한 결과와 비교한다. 같으면 중단된 clew의
    쓰기로 보고 커밋한다. 다르면 사용자 내용을 덮거나 reset하지 않고 복구 명령을 안내하며 중단한다."""
    path = profile_dir() / "profile.json"
    if _profile_uncommitted():
        data = _parse_profile(run_git("show", "HEAD:profile.json"))
        message = change(data)
        if message is None:
            return False
        if not path.is_file() or path.read_bytes() != _encode_profile(data):
            raise _dirty_error()
        _commit_written(message)
        return True
    data = read_profile()
    message = change(data)
    if message is None:
        return False
    previous = path.read_bytes()
    write_atomic(path, _encode_profile(data), backup=False)
    try:
        _commit_written(message)
    except GitError:  # 커밋 실패 시 이번 변경만 원복한다.
        write_atomic(path, previous, backup=False)
        try:
            run_git("reset", "-q", "--", "profile.json")
        except GitError:
            pass
        raise
    return True


def set_orca(vault: str | None) -> bool:
    """`orca` 키를 켜고(없으면 `{}`) `vault`를 쓴 뒤 커밋한다. 바뀌었으면 True, 같으면 False."""
    checked = check_vault_dir(vault) if vault is not None else None

    def change(data: dict) -> str | None:
        orca = dict(data.get("orca") or {})
        if checked is not None:
            orca["vault"] = checked
        if "orca" in data and data["orca"] == orca:
            return None
        _check_orca(orca)
        data["orca"] = orca
        return "clew init: orca 설정"

    return _update_profile(change)


def build_roles_for_main(main_agent: str, available_agents: list[str] | tuple[str, ...]) -> dict[str, str]:
    """메인 에이전트와 설치된 에이전트 목록으로 `ORCA_ROLES` 5개 역할 배정표를 만든다."""
    if main_agent not in AGENTS:
        raise ValueError(f"알 수 없는 메인 에이전트: {main_agent} (가능: {', '.join(AGENTS)})")
    unknown = set(available_agents) - set(AGENTS)
    if unknown:
        raise ValueError(f"알 수 없는 에이전트: {sorted(unknown)}")

    present = set(available_agents) | {main_agent}
    main_label = _AGENT_LABELS[main_agent]

    def chain(order: tuple[str, ...]) -> str:
        return " → ".join(_AGENT_LABELS[a] for a in order if a in present)

    def first_in(order: tuple[str, ...]) -> str | None:
        for agent in order:
            if agent in present:
                return _AGENT_LABELS[agent]
        return None

    if main_agent == "claude":
        design_helper = first_in(("antigravity", "codex"))
        design = f"{main_label} → {design_helper}" if design_helper else main_label
        impl_helper = first_in(("codex", "antigravity"))
        impl = f"{main_label} → {impl_helper}" if impl_helper else main_label
        review_others = [_AGENT_LABELS[a] for a in ("antigravity", "codex") if a in present]
        screen = first_in(("antigravity", "codex", "claude")) or main_label
    elif main_agent == "antigravity":
        design_helper = first_in(("claude", "codex"))
        design = f"{main_label} → {design_helper}" if design_helper else main_label
        impl = chain(("antigravity", "codex", "claude"))
        review_others = [_AGENT_LABELS[a] for a in ("claude", "codex") if a in present]
        screen = chain(("antigravity", "codex"))
    else:  # codex
        design_helper = first_in(("claude", "antigravity"))
        design = f"{main_label} → {design_helper}" if design_helper else main_label
        impl_helper = first_in(("claude", "antigravity"))
        impl = f"{main_label} → {impl_helper}" if impl_helper else main_label
        review_others = [_AGENT_LABELS[a] for a in ("claude", "antigravity") if a in present]
        screen = chain(("antigravity", "codex"))

    if len(review_others) >= 2:
        review = f"{' 또는 '.join(review_others)} (구현자 외)"
    elif len(review_others) == 1:
        review = f"{review_others[0]} (구현자 외)"
    else:
        review = main_label

    roles = {
        "총괄": main_label,
        "설계 · 조사": design,
        "구현": impl,
        "리뷰 · 통합 검증": review,
        "화면 검증": screen,
    }
    _check_orca({"roles": roles})
    return roles


def check_orca_roles(roles: dict[str, str]) -> dict[str, str]:
    """`orca.roles` 입구 검사. 키 · 값 형식이 틀리면 ValueError."""
    _check_orca({"roles": roles})
    return {role: roles[role] for role in ORCA_ROLES if role in roles}


def set_orca_roles(roles: dict[str, str]) -> bool:
    """`orca.roles`를 검증 · 갱신하고 로컬 git에 커밋한다 (`orca` 키가 없으면 만든다). 바뀌었으면 True."""
    checked = check_orca_roles(roles)

    def change(data: dict) -> str | None:
        orca = dict(data.get("orca") or {})
        if checked:
            orca["roles"] = checked
        else:
            orca.pop("roles", None)
        if "orca" in data and data["orca"] == orca:
            return None
        _check_orca(orca)
        data["orca"] = orca
        return "clew init: orca 역할 설정"

    return _update_profile(change)


def extras_of(data: dict) -> tuple[list[str], list[str]]:
    """`extras` 값의 (아는 이름, 모르는 것). 형식이 틀려도 오류를 올리지 않는다 (새 판이 쓴 이름을 옛 코드가 읽어도 명령이 멈추지 않게).

    키가 없으면 기본값(`DEFAULT_EXTRAS`)이다. 키가 있으면 빈 목록이어도 그 값이다 (끈 상태)."""
    value = data.get("extras", list(DEFAULT_EXTRAS))
    items = value if isinstance(value, list) else []
    known = list(dict.fromkeys(x for x in items if isinstance(x, str) and x in EXTRA_NAMES))
    return known, [x for x in items if x not in known] + ([] if isinstance(value, list) else [value])


def check_extra_names(names: list[str]) -> list[str]:
    """`--with` · `--without` 입구 검사. 모르는 이름은 ValueError."""
    unknown = [name for name in names if name not in EXTRA_NAMES]
    if unknown:
        raise ValueError(f"알 수 없는 선택 기능: {', '.join(unknown)} (가능: {', '.join(EXTRA_NAMES)})")
    return names


def read_extras() -> list[str]:
    """저장된 선택 기능 중 아는 이름. profile이 없으면 기본값 (새 profile은 `extras` 키 없이 시작한다)."""
    return extras_of(read_profile())[0] if (profile_dir() / "profile.json").exists() else list(DEFAULT_EXTRAS)


def next_extras(add: list[str], drop: list[str]) -> list[str]:
    """`add`를 켜고 `drop`을 끈 뒤의 선택 기능. 쓰지 않는다."""
    return _next_extras(read_extras(), add, drop)


def _next_extras(current: list[str], add: list[str], drop: list[str]) -> list[str]:
    return [x for x in current if x not in drop] + [x for x in dict.fromkeys(add) if x not in current and x not in drop]


def set_extras(add: list[str], drop: list[str]) -> bool:
    """`extras`를 고치고 커밋한다. 바뀌었으면 True. 모르는 이름은 그대로 둔다."""

    def change(data: dict) -> str | None:
        known, unknown = extras_of(data)
        new = _next_extras(known, add, drop)
        if new == known:
            return None
        if isinstance(data.get("extras"), list):  # 모르는 이름 보존
            new += [x for x in data["extras"] if x in unknown]
        data["extras"] = new
        return f"clew init: extras {', '.join(new) or '없음'}"

    return _update_profile(change)


def merge_agents(found: list[str]) -> list[str]:
    """`agents` 끝에 없는 것만 더하고 커밋한다. 더한 목록. 빼지 않는다.
    사용자가 뺀 에이전트(`removed_agents`)는 설정 폴더가 있어도 되살리지 않는다."""
    unknown = set(found) - set(AGENTS)
    if unknown:
        raise ValueError(f"알 수 없는 에이전트: {sorted(unknown)}")
    added: list[str] = []

    def change(data: dict) -> str | None:
        skip = set(data["agents"]) | set(data.get("removed_agents", []))
        added[:] = [agent for agent in dict.fromkeys(found) if agent not in skip]
        if not added:
            return None
        data["agents"] += added
        return f"clew init: agents 추가 {', '.join(added)}"

    _update_profile(change)
    return added
