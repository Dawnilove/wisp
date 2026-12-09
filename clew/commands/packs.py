"""`clew packs [install | remove <name>]`: 외부 스킬 팩."""

import argparse
import sys

from clew.commands.init import confirm, confirm_human
from clew.core import lock, packs
from clew.core.atomic import display_path
from clew.core.profile_repo import GitError


def _version(pack: dict) -> str:
    return pack["commit"][:7] if "commit" in pack else "local"


def _list() -> int:
    manifest = packs.load_manifest()
    manifest_names = {pack["name"] for pack in manifest}
    for pack in manifest:
        states = {packs.state(pack, folder) for folder in packs.targets(pack)} or {"없음"}
        summary = states.pop() if len(states) == 1 else "일부"
        print(f"{pack['name']}  {pack['license']}  {_version(pack)}  {','.join(pack['agents'])}  {summary}")
    folders, _ = packs.all_installed_folders()
    externals: dict[str, str] = {}
    for folder in folders:
        if folder.name.startswith("."):
            continue
        mark = packs._read_mark(folder)
        name = mark.get("name")
        if not isinstance(name, str) or not name or name in manifest_names or name in externals:
            continue
        commit = mark.get("commit")
        version = commit[:7] if isinstance(commit, str) and commit else "local"
        externals[name] = version
    for name, version in sorted(externals.items()):
        print(f"{name}  external  {version}  -  설치됨 (외부)")
    if not manifest and not externals:
        print("등록된 팩이 없다")
    return 0


def _install(name: str, assume_yes: bool, subpath: str | None = None) -> int:
    pack = next((p for p in packs.load_manifest() if p["name"] == name), None)
    external = False
    if pack is None:
        if "/" not in name:
            print(f"없는 팩이다: {name}", file=sys.stderr)
            return 1
        if assume_yes:
            print("매니페스트 밖 외부 저장소는 --yes를 쓸 수 없다. 사람이 직접 확인한다.", file=sys.stderr)
            return 1
        pack = packs.resolve_github_pack(name, subpath=subpath)
        external = True
    elif subpath is not None:
        print("--path는 외부 GitHub 저장소(<owner/repo>)에서만 쓸 수 있다.", file=sys.stderr)
        return 1
    if external:
        print("경고: 매니페스트 밖 외부 저장소 — 출처와 SHA를 직접 확인한다")
    for field in ("name", "description", "source", "commit", "license"):
        print(f"{field}: {pack.get(field, '(저장소 커밋)')}")
    if "path" in pack:
        print(f"path: {pack['path']}")
    target_lines = [f"  {display_path(folder)} ({packs.state(pack, folder)})" for folder in packs.targets(pack)]
    for line in target_lines:
        print(line)
    warnings: list[str] = []
    try:
        if external:
            result = _install_external(pack, target_lines, warnings)
            if result is None:
                return 1
        else:
            if not confirm(assume_yes):
                print("취소했다. 바꾼 것이 없다.")
                return 1
            result = packs.install(pack, warnings)
        for folder in result.installed:
            print(f"설치: {folder}")
    finally:
        for warning in warnings:
            print(f"경고: {warning}")
    if not result.installed and not result.up_to_date:
        return 1
    return 0


def _install_external(pack: dict, target_lines: list[str], warnings: list[str]) -> packs.InstallResult | None:
    """외부 팩은 임시 폴더에 먼저 받아 본문 요약을 보인 뒤, 사람이 승인한 그 본문만 설치한다. 거부하면 None."""
    with packs.stage_pack(pack, warnings) as stage:
        summary = packs.stage_summary(stage)
        for line in summary:
            print(line)
        body = "\n".join([
            "매니페스트 밖 외부 저장소 — 출처 · SHA · 본문을 직접 확인한다",
            f"name: {pack['name']}",
            f"source: {pack['source']}",
            f"commit: {pack['commit']}",
            *([f"path: {pack['path']}"] if "path" in pack else []),
            *summary,
            *target_lines,
        ])
        if not confirm_human("clew 외부 스킬 설치", body):
            print("취소했다. 바꾼 것이 없다.")
            return None
        return packs.install(pack, warnings, stage)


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
    parser = argparse.ArgumentParser(prog="clew packs")
    actions = parser.add_subparsers(dest="action")
    install_sub = actions.add_parser("install")
    install_sub.add_argument("name")
    install_sub.add_argument("--path", dest="subpath", default=None, help="외부 GitHub 저장소 안의 스킬 하위 폴더")
    install_sub.add_argument("--yes", action="store_true", help="묻지 않고 진행한다 (매니페스트 팩 전용)")
    remove_sub = actions.add_parser("remove")
    remove_sub.add_argument("name")
    remove_sub.add_argument("--yes", action="store_true", help="묻지 않고 진행한다")
    args = parser.parse_args(argv)
    try:
        if args.action is None:
            return _list()
        if args.action == "install":
            return _install(args.name, args.yes, args.subpath)
        return _remove(args.name, args.yes)
    except FileNotFoundError as error:
        print(f"packs 실패: {error} (profile이 없으면 `clew init`을 먼저 실행한다)", file=sys.stderr)
    except lock.Busy as error:
        print(error, file=sys.stderr)
    except (OSError, ValueError, GitError) as error:
        print(f"packs 실패: {error}", file=sys.stderr)
    return 1
