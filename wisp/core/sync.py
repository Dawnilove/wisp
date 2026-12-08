"""에이전트 전역 파일과 Orca 볼트 파일의 관리 구간을 쓰고 지운다.

볼트는 부가 대상이다. 볼트 파일을 쓸 수 없어도 전역 파일 3개의 sync를 막지 않는다 (경고 1줄).
볼트에 쓴 경로는 `runtime.json`의 `vault_files`에 남기고, 제거 · 경로 변경 · `orca` 키 삭제는 현재 profile이 아니라 이 기록을 본다.
"""

from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from wisp.core.atomic import backup_path, check_writable, dedupe_paths, dedupe_plans, write_atomic
from wisp.core.paths import AGENTS, agent_global_file, same_file, vault_file
from wisp.core.profile_repo import check_vault_dir, read_profile
from wisp.core.region import RegionError, apply_region, remove_region
from wisp.core.render import render, render_vault
from wisp.core.rules import committed_rules
from wisp.core.runtime import read_runtime, save_runtime

_RECORD_KEY = "vault_files"


class RemoveError(ValueError):
    """일부 파일의 관리 구간을 지우지 못했다. `changed`는 지운 파일이다."""

    def __init__(self, errors: list[str], changed: list[Path]):
        done = f" (다른 파일은 지웠다: {', '.join(map(str, changed))})" if changed else ""
        super().__init__("; ".join(errors) + done)
        self.changed = changed


class SyncPlan(NamedTuple):
    plans: list[tuple[Path, bytes]]  # 바뀔 (파일, 새 바이트). 옛 볼트의 구간 제거도 들어 있다
    warnings: list[str]
    record: list[str]  # 쓴 뒤 `runtime.json`에 남길 볼트 파일
    released: list[Path]  # 구간을 빼는 옛 볼트 파일. 쓴 뒤 뒷정리한다


def _desired(path: Path, change: Callable[[bytes], bytes]) -> tuple[Path, bytes, bytes]:
    """(경로, 기존 바이트, 목표 바이트)."""
    old = path.read_bytes() if path.exists() else b""
    try:
        new = change(old)
    except RegionError as error:
        raise RegionError(f"{path}: {error}") from None
    return path, old, new


def _plan(path: Path, change: Callable[[bytes], bytes]) -> tuple[Path, bytes] | None:
    """바뀔 때만 (경로, 새 바이트)."""
    _, old, new = _desired(path, change)
    return None if new == old else (path, new)


def recorded_vaults() -> list[Path]:
    """`runtime.json`에 기록된, wisp가 관리 구간을 쓴 볼트 파일."""
    value = read_runtime().get(_RECORD_KEY)
    paths = [Path(item) for item in value if isinstance(item, str)] if isinstance(value, list) else []
    # 기록이 깨졌거나 손으로 고쳐졌어도 볼트 파일이 아닌 것은 고치거나 지우지 않는다.
    return [path for path in paths if path.is_absolute() and path.name == "AGENTS.md"]


def _save_record(paths: list[str]) -> None:
    data = read_runtime()
    if data.get(_RECORD_KEY, []) == paths:
        return
    if paths:
        data[_RECORD_KEY] = paths
    else:
        data.pop(_RECORD_KEY, None)
    save_runtime(data)


def _plan_old_vault(old: Path) -> tuple[tuple[Path, bytes] | None, str | None]:
    """(구간 제거 계획, 경고). 경고가 있으면 기록을 남겨 다시 시도하게 한다."""
    if not old.parent.is_dir():
        return None, f"옛 볼트 폴더를 찾지 못했다 (관리 구간이 남아 있을 수 있다): {old.parent}"
    try:
        check_writable(old)
        return (_plan(old, remove_region) if old.exists() else None), None
    except (OSError, RegionError) as error:
        return None, f"옛 볼트 파일의 관리 구간을 지우지 못했다: {error}"


def _plan_vaults(profile: dict) -> SyncPlan:
    plans: list[tuple[Path, bytes]] = []
    warnings: list[str] = []
    record: list[str] = []
    released: list[Path] = []
    target = vault_file(profile)
    old_files = recorded_vaults()
    for old in old_files:
        if target and same_file(old, target):
            continue
        item, warning = _plan_old_vault(old)
        if warning:
            warnings.append(warning)
            record.append(str(old))
        elif item:
            plans.append(item)
            released.append(old)
    if target:
        was_recorded = any(same_file(old, target) for old in old_files)
        try:
            check_vault_dir(str(target.parent))  # init 뒤에 링크가 되었거나 profile.json을 손으로 고쳤을 수 있다
            check_writable(target)
            item = _plan(target, lambda old: apply_region(old, render_vault()))
        except (OSError, ValueError) as error:
            warnings.append(f"볼트를 건너뛴다 ({error}). 고치기: wisp init --orca-vault <새 경로>")
            if was_recorded:
                record.append(str(target))
        else:
            record.append(str(target))
            if item:
                plans.append(item)
    return SyncPlan(plans, warnings, record, released)


def plan() -> SyncPlan:
    """sync가 바꿀 계획. 쓰지 않는다. 변경 여부를 거르기 전에 모든 대상의 실제 경로와 목표 바이트를 비교한다."""
    profile = read_profile()
    language = profile.get("language", "ko")
    rules = committed_rules()
    agent_desired = [
        _desired(agent_global_file(agent), lambda old, b=render(agent, language, rules, profile): apply_region(old, b))
        for agent in profile["agents"]
    ]
    vaults = _plan_vaults(profile)
    # 볼트 목표 바이트도 포함해 변경분 필터 전에 충돌을 검사한다.
    target = vault_file(profile)
    vault_desired: list[tuple[Path, bytes]] = []
    if target and str(target) in vaults.record and target.parent.is_dir():
        try:
            _, _, vnew = _desired(target, lambda old: apply_region(old, render_vault()))
            vault_desired.append((target, vnew))
        except (OSError, RegionError):
            pass
    dedupe_plans([(path, new) for path, _, new in agent_desired] + vault_desired + vaults.plans)
    changed_agents = [(path, new) for path, old, new in agent_desired if new != old]
    return vaults._replace(plans=dedupe_plans(changed_agents + vaults.plans))


def plan_sync() -> list[tuple[Path, bytes]]:
    """sync가 바꿀 (파일, 새 바이트). 쓰지 않는다."""
    return plan().plans


def delete_if_created(path: Path) -> None:
    """wisp가 만든 지시 파일이 비었으면 지운다. 백업이 관리 구간뿐이면 wisp가 만든 파일이다."""
    backup = backup_path(path)
    if path.is_symlink() or not path.is_file() or path.read_bytes() or not backup.is_file():
        return
    saved = backup.read_bytes()
    if saved and not remove_region(saved):
        path.unlink()


def _release(path: Path) -> None:
    """구간을 뺀 파일의 뒷정리. 백업은 지우기 전에 판정한다."""
    delete_if_created(path)
    backup_path(path).unlink(missing_ok=True)


def sync_all() -> list[Path]:
    """profile의 에이전트와 볼트마다 관리 구간을 다시 쓴다. 바뀐 파일을 돌려준다."""
    # 모든 파일을 계산 · 검사한 뒤에 쓴다. 하나라도 쓸 수 없으면 아무 파일도 쓰지 않는다.
    found = plan()
    for path, _ in found.plans:
        check_writable(path)
    before = [str(path) for path in recorded_vaults()]
    # 기록을 먼저 넓힌다: 쓰는 도중 끊겨도 uninstall이 이 볼트를 찾는다.
    _save_record(list(dict.fromkeys(before + found.record)))
    for path, data in found.plans:
        write_atomic(path, data)
    _save_record(found.record)
    for path in found.released:
        try:
            _release(path)
        except OSError:
            pass  # 구간은 이미 뺐다. 빈 파일 · 백업이 남는 것은 해롭지 않다
    return [path for path, _ in found.plans]


def remove_all(warnings: list[str] | None = None) -> list[Path]:
    """모든 에이전트 파일과 기록된 볼트 파일에서 관리 구간을 뺀다. profile이 없어도 동작한다.

    제거는 파일마다 따로 한다. 깨진 파일 1개가 다른 파일의 제거를 막지 않는다.
    기록된 볼트 폴더를 못 찾으면 `warnings`에 쓴다 (드라이브가 없는 PC에서 제거가 영영 막히지 않게)."""
    changed: list[Path] = []
    errors: list[str] = []
    targets = [agent_global_file(agent) for agent in AGENTS]
    for old in recorded_vaults():
        if old.parent.is_dir():
            targets.append(old)
        elif warnings is not None:
            warnings.append(f"볼트 폴더를 찾지 못해 관리 구간을 지우지 못했다: {old}")
    for path in dedupe_paths(targets):
        try:
            item = _plan(path, remove_region)
            if item:
                write_atomic(*item)
                changed.append(path)
        except (ValueError, OSError) as error:
            errors.append(str(error))
    if errors:
        raise RemoveError(errors, changed)
    return changed
