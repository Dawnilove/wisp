"""`clew update`: 미리보기 → 승인 → fast-forward → 새 코드로 sync (원칙 6)."""

import argparse
import subprocess
import sys
from pathlib import Path

from clew.commands.init import confirm
from clew.core import update


def _sync(root: Path, assume_yes: bool) -> bool:
    # 갱신된 코드로 렌더해야 하므로 새 프로세스에서 실행한다. sync가 자체 미리보기 · 확인을 한다.
    command = [sys.executable, "-m", "clew", "sync", *(["--yes"] if assume_yes else [])]
    sys.stdout.flush()
    try:
        return subprocess.run(command, cwd=root).returncode == 0
    except OSError:
        return False


def _update_gui(root: Path) -> bool:
    if sys.platform != "win32":
        print("안내: --with-gui(clew.exe 자동 내려받기)는 Windows 전용이다.")
        return True
    script = root / "tools" / "fetch_gui.py"
    if not script.is_file():
        print(f"GUI 내려받기 스크립트를 찾지 못했다: {script}", file=sys.stderr)
        return False
    sys.stdout.flush()
    try:
        return subprocess.run([sys.executable, str(script)], cwd=root).returncode == 0
    except OSError as error:
        print(f"GUI 내려받기 실패: {error}", file=sys.stderr)
        return False


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew update")
    parser.add_argument("--yes", action="store_true", help="묻지 않고 진행한다")
    parser.add_argument("--with-gui", action="store_true", help="Windows에서 바탕화면의 clew.exe도 최신 릴리스로 갱신한다")
    args = parser.parse_args(argv)
    try:
        info = update.check()
        if info["old"] == info["new"]:
            print("최신이다")
            if args.with_gui:
                return 0 if _update_gui(info["root"]) else 1
            return 0
        print("받는 커밋:")
        for line in info["log"]:
            print(f"  {line}")
        print(info["stat"])
        if info["fragments"]:
            print("관리 구간 조각이 바뀐다")
        if info["skills"]:
            print("스킬 원본이 바뀐다")
        if args.with_gui:
            print("바탕화면의 clew.exe도 최신 릴리스로 갱신한다")
        if not confirm(args.yes):
            print("취소했다. 바꾼 것이 없다.")
            return 1
        update.apply(info)
    except (update.UpdateError, OSError) as error:
        print(f"update 실패: {error}", file=sys.stderr)
        return 1
    synced = _sync(info["root"], args.yes)
    if not synced:
        print("코드는 갱신됨 · 반영 실패: clew sync를 실행한다", file=sys.stderr)
    gui_ok = _update_gui(info["root"]) if args.with_gui else True
    if info["skills"]:
        print("`clew init`을 다시 실행해 스킬을 갱신한다")
    print(f'되돌리기: git -C "{info["root"]}" reset --keep {info["old"]} 뒤 clew sync')
    return 0 if (synced and gui_ok) else 1
