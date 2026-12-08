"""`wisp uninstall`: 훅 키 · 관리 구간 · shim · PATH 항목을 뺀다. profile은 남긴다."""

import argparse
import sys

from wisp.commands.init import confirm
from wisp.core import install, packs, state, sync
from wisp.core.atomic import dedupe_paths, display_path
from wisp.core.paths import AGENTS, agent_global_file, orca_profile_targets, pack_backup_dir, profile_dir


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp uninstall")
    parser.add_argument("--yes", action="store_true", help="묻지 않고 진행한다")
    args = parser.parse_args(argv)

    print("wisp 훅 항목, evolve 스킬, WISP 관리 구간, wisp.cmd, run.py, 사용자 PATH의 wisp 폴더, .wisp-bak 백업을 지운다. "
          "수집을 멈춤으로 둔다.")
    for path, event, kind in install.wisp_entries():
        print(f"  - {display_path(path)} ({event} 훅 {kind})")
    for path in install.wisp_files():
        print(f"  - {display_path(path)} (wisp 표시가 있는 파일: Codex 규칙 · 에이전트 정의)")
    for path in dedupe_paths([agent_global_file(a) for a in AGENTS if agent_global_file(a).exists()]):
        print(f"  - {display_path(path)} (WISP 관리 구간만 지움)")
    for path in sync.recorded_vaults():
        print(f"  - {display_path(path)} (볼트: WISP 관리 구간만 지움)")
    pack_folders, pack_errors = packs.all_installed_folders()
    for path in pack_folders:
        print(f"  - {display_path(path)} (설치된 팩)")
    for error in pack_errors:
        print(f"  - (설치된 팩 확인 실패: {error})")
    write, skipped = orca_profile_targets()
    for path in write:
        print(f"  - {path} (Orca 프로필: wisp 훅 항목만, 백업 없음)")
    for path in skipped:
        print(f"  - {path} (Orca 프로필: 건너뛴다 (링크이거나 폴더가 링크이거나 ~/.claude/settings.json과 같은 파일))")
    print(f"남긴다: {profile_dir()} · {pack_backup_dir().parent} (팩 · 사용자가 고친 설치 파일의 사본)")
    if not confirm(args.yes):
        print("취소했다. 바꾼 것이 없다.")
        return 1
    changed, warnings, errors = install.uninstall()
    for path in changed:
        print(f"고쳤다: {path}")
    for warning in warnings:
        print(f"경고: {warning}")
    for error in errors:
        print(f"오류: {error}", file=sys.stderr)
    if errors:
        if install.shim_file().exists():
            print("wisp 명령은 남겼다. 위 파일을 고친 뒤 `wisp uninstall`을 다시 실행한다.", file=sys.stderr)
        else:
            print("wisp 명령은 이미 제거됐다. 위 파일은 직접 확인한다.", file=sys.stderr)
        if state.read_pause():
            print("수집은 멈춤으로 두었다. 다시 켜려면: wisp privacy resume", file=sys.stderr)
        else:
            print("수집을 멈추지 못했다.", file=sys.stderr)
        return 1
    print("제거 끝.")
    return 0
