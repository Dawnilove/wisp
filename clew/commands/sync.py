"""`clew sync`: 미리보기 → 승인 → 에이전트 전역 파일의 관리 구간을 다시 쓴다 (원칙 6)."""

import argparse
import difflib
import sys
from pathlib import Path

from clew.commands.init import confirm
from clew.core import notice
from clew.core.atomic import display_path
from clew.core.legacy import LegacyInstallError
from clew.core.profile_repo import GitError
from clew.core.sync import plan, sync_all


def _preview(path: Path, new: bytes) -> str:
    old = path.read_bytes() if path.exists() else b""
    return "\n".join(difflib.unified_diff(
        old.decode("utf-8").splitlines(), new.decode("utf-8").splitlines(),
        fromfile=str(path), tofile=str(path), lineterm="",
    ))


def run(argv: list[str]) -> int:
    code = _sync(argv)
    try:
        line = notice.fallback_line()
    except OSError:
        line = None  # 폴백 안내는 sync 결과를 바꾸지 않는다
    if line:
        print(line)
    return code


def _sync(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew sync")
    parser.add_argument("--yes", action="store_true", help="묻지 않고 진행한다")
    args = parser.parse_args(argv)
    try:
        found = plan()
        for warning in found.warnings:
            print(f"경고: {warning}")
        plans = found.plans
        if not plans:
            print("바뀐 파일이 없다.")
            return 0
        for path, new in plans:
            print(f"바꾼다: {display_path(path)}")
            print(_preview(path, new))
        if not confirm(args.yes):
            print("취소했다. 바꾼 것이 없다.")
            return 1
        # 확인을 기다리는 동안의 사용자 편집을 덮지 않게 지금 파일에서 다시 계산한다.
        changed = sync_all()
    except LegacyInstallError as error:
        print(error, file=sys.stderr)
        return 1
    except FileNotFoundError as error:
        print(f"sync 실패: 파일이 없다 ({error.filename}). `clew init`을 먼저 실행한다.", file=sys.stderr)
        return 1
    except (OSError, ValueError, GitError) as error:
        print(f"sync 실패: {error}", file=sys.stderr)
        return 1
    for path in changed:
        print(f"갱신: {path}")
    return 0
