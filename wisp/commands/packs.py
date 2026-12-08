"""`wisp packs [install | remove <name>]`: 외부 스킬 팩."""

import argparse
import sys

from wisp.commands.init import confirm
from wisp.core import lock, packs
from wisp.core.atomic import display_path
from wisp.core.profile_repo import GitError


def _version(pack: dict) -> str:
    return pack["commit"][:7] if "commit" in pack else "local"


def _list() -> int:
    manifest = packs.load_manifest()
    for pack in manifest:
        states = {packs.state(pack, folder) for folder in packs.targets(pack)} or {"없음"}
        summary = states.pop() if len(states) == 1 else "일부"
        print(f"{pack['name']}  {pack['license']}  {_version(pack)}  {','.join(pack['agents'])}  {summary}")
    if not manifest:
        print("등록된 팩이 없다")
    return 0


def _install(name: str, assume_yes: bool) -> int:
    pack = next((p for p in packs.load_manifest() if p["name"] == name), None)
    if pack is None:
        print(f"없는 팩이다: {name}", file=sys.stderr)
        return 1
    for field in ("name", "description", "source", "commit", "license"):
        print(f"{field}: {pack.get(field, '(저장소 커밋)')}")
    for folder in packs.targets(pack):
        print(f"  {display_path(folder)} ({packs.state(pack, folder)})")
    if not confirm(assume_yes):
        print("취소했다. 바꾼 것이 없다.")
        return 1
    warnings: list[str] = []
    try:
        result = packs.install(pack, warnings)
        for folder in result.installed:
            print(f"설치: {folder}")
    finally:
        for warning in warnings:
            print(f"경고: {warning}")
    if not result.installed and not result.up_to_date:
        return 1
    return 0


def _remove(name: str, assume_yes: bool) -> int:
    folders = packs.installed_folders(name)
    if not folders:
        print(f"지울 것이 없다: {name}", file=sys.stderr)
        return 1
    for folder in folders:
        print(f"지울 폴더: {display_path(folder)}")
    if not confirm(assume_yes):
        print("취소했다. 바꾼 것이 없다.")
        return 1
    warnings: list[str] = []
    try:
        removed = packs.remove(name, warnings)
        for folder in removed:
            print(f"지움: {folder}")
    finally:
        for warning in warnings:
            print(f"경고: {warning}")
    return 0 if removed else 1


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp packs")
    actions = parser.add_subparsers(dest="action")
    for action in ("install", "remove"):
        sub = actions.add_parser(action)
        sub.add_argument("name")
        sub.add_argument("--yes", action="store_true", help="묻지 않고 진행한다")
    args = parser.parse_args(argv)
    try:
        if args.action is None:
            return _list()
        return (_install if args.action == "install" else _remove)(args.name, args.yes)
    except FileNotFoundError as error:
        print(f"packs 실패: {error} (profile이 없으면 `wisp init`을 먼저 실행한다)", file=sys.stderr)
    except lock.Busy as error:
        print(error, file=sys.stderr)
    except (OSError, ValueError, GitError) as error:
        print(f"packs 실패: {error}", file=sys.stderr)
    return 1
