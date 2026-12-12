"""`clew lens`: 작업 도메인별 스킬 프리셋 저장 · 전환 (`.clew-disabled-skills`와 100% 호환)."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from clew.commands.init import confirm
from clew.core import adapters, lock
from clew.core.atomic import is_link, write_atomic
from clew.core.paths import AGENTS, clew_dir

DISABLED_SKILLS = ".clew-disabled-skills"
_LENS_NAME = re.compile(r"^[A-Za-z0-9._-]{1,40}$")

BUILTIN_LENSES: dict[str, list[str]] = {
    "core": ["evolve", "spec", "anvil", "ship", "handoff"],
    "web": ["evolve", "spec", "anvil", "ship", "clash", "stageshow", "anatomy"],
    "research": ["evolve", "assay", "stem", "folio", "recall", "harvest", "graphify"],
    "embedded": ["evolve", "spec", "anvil", "wire", "stem", "anatomy", "ship"],
    "all": ["*"],
}


def lenses_file() -> Path:
    return clew_dir() / "lenses.json"


def _load_custom() -> dict[str, list[str]]:
    path = lenses_file()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, list[str]] = {}
    for k, v in data.items():
        if isinstance(k, str) and _LENS_NAME.fullmatch(k) and isinstance(v, list):
            out[k] = [str(x) for x in v if isinstance(x, str)]
    return out


def all_lenses() -> dict[str, list[str]]:
    return {**BUILTIN_LENSES, **_load_custom()}


def _skill_roots() -> list[Path]:
    seen: set[str] = set()
    roots: list[Path] = []
    for agent in AGENTS:
        root = adapters.skill_target(agent).parent
        key = os.path.normcase(root.resolve()) if root.exists() else os.path.normcase(str(root))
        if key not in seen:
            seen.add(key)
            roots.append(root)
    return roots


def _scan_skills() -> tuple[set[str], list[tuple[Path, str, bool]]]:
    """(현재 활성 스킬 이름 집합, [(root, skill_name, enabled), ...])."""
    active: set[str] = set()
    entries: list[tuple[Path, str, bool]] = []
    for root in _skill_roots():
        if not root.is_dir():
            continue
        for sub, enabled in ((root, True), (root / DISABLED_SKILLS, False)):
            if not sub.is_dir():
                continue
            for child in sorted(sub.iterdir()):
                if child.name.startswith(".") or not child.is_dir() or is_link(child):
                    continue
                if not (child / "SKILL.md").is_file():
                    continue
                entries.append((root, child.name, enabled))
                if enabled:
                    active.add(child.name)
    return active, entries


def _plan_switch(keep: list[str]) -> list[tuple[Path, str, bool]]:
    """변경이 필요한 (root, skill_name, target_enabled) 목록."""
    keep_all = "*" in keep
    keep_set = set(keep) | {"evolve"}
    _, entries = _scan_skills()
    moves: list[tuple[Path, str, bool]] = []
    for root, name, enabled in entries:
        want = True if keep_all else (name in keep_set)
        if want != enabled:
            moves.append((root, name, want))
    return moves


def _apply_switch(moves: list[tuple[Path, str, bool]]) -> int:
    changed = 0
    for root, name, want_enabled in moves:
        stash = root / DISABLED_SKILLS
        src = (stash / name) if want_enabled else (root / name)
        dst = (root / name) if want_enabled else (stash / name)
        if not src.exists() or dst.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)
        changed += 1
    return changed


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew lens")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="기본 및 사용자 저장 프리셋 목록 보기")
    p_save = sub.add_parser("save", help="현재 활성 스킬 구성을 프리셋으로 저장")
    p_save.add_argument("name", help="프리셋 이름")
    p_use = sub.add_parser("use", help="지정한 프리셋으로 활성 스킬 일괄 전환")
    p_use.add_argument("name", help="프리셋 이름")
    p_use.add_argument("--yes", action="store_true", help="묻지 않고 전환한다")
    args = parser.parse_args(argv)

    if args.action == "list":
        custom = _load_custom()
        for name, skills in all_lenses().items():
            tag = "사용자" if name in custom else "기본"
            print(f"{name:12s} [{tag}]  {', '.join(skills)}")
        return 0

    if args.action == "save":
        if not _LENS_NAME.fullmatch(args.name) or args.name == "all":
            print(f"허용되지 않는 프리셋 이름: {args.name}", file=sys.stderr)
            return 1
        active, _ = _scan_skills()
        custom = _load_custom()
        custom[args.name] = sorted(active)
        write_atomic(lenses_file(), (json.dumps(custom, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        print(f"저장함: {args.name} ({len(active)}개 스킬)")
        return 0

    lenses = all_lenses()
    if args.name not in lenses:
        print(f"알 수 없는 프리셋: {args.name} (`clew lens list`로 확인)", file=sys.stderr)
        return 1
    moves = _plan_switch(lenses[args.name])
    if not moves:
        print(f"이미 `{args.name}` 프리셋 상태다.")
        return 0
    print(f"프리셋 `{args.name}` 전환 예정 ({len(moves)}건):")
    for root, name, want in moves:
        verb = "켜기" if want else "끄기(보관)"
        print(f"  - [{verb}] {name} ({root})")
    if not confirm(args.yes):
        print("취소했다. 바꾼 것이 없다.")
        return 1
    with lock.held():
        changed = _apply_switch(moves)
    print(f"전환 끝: {changed}건 반영 (`clew lens use all`로 모두 복원)")
    return 0
