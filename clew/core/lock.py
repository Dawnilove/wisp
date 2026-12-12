"""`~/.clew/clew.lock` OS 잠금. 큐 · profile을 바꾸는 사람 명령끼리 겹치지 않게 한다."""

import contextlib
import os
import sys
from collections.abc import Iterator
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

from clew.core.atomic import is_link
from clew.core.paths import lock_file


class Busy(RuntimeError):
    """다른 프로세스가 잠금을 잡고 있다.

    `OSError`의 하위가 아니다. 명령의 `except OSError`가 "실패"로 삼키지 않게 한다.
    """

    def __init__(self) -> None:
        super().__init__(
            "다른 clew 명령(approve · reject · edit · rollback · later · packs)이 진행 중이다. "
            "그 명령이 끝난 뒤 다시 실행한다.")


def _linked(path) -> OSError:
    return OSError(f"잠금 파일이 링크다: {path}\n이 파일을 지운 뒤 다시 실행한다.")


@contextlib.contextmanager
def held(path: Path | None = None) -> Iterator[None]:
    """잠금을 잡고 있는 구간. 기다리지 않는다. 이미 잡혀 있으면 `Busy`.

    `path`가 없으면 `~/.clew/clew.lock`을 쓴다. 부모 폴더가 없으면 만들지 않고 `FileNotFoundError`.
    잠금 파일이나 부모 폴더가 링크면 `OSError`.
    파일은 지우지 않는다 (지우면 다른 프로세스가 새 파일을 잡는 틈이 생긴다).
    프로세스가 죽으면 OS가 잠금을 푼다.
    """
    path = path or lock_file()
    if is_link(path.parent):
        # 정션 너머에 파일을 만들지 않는다. "지운다"는 안내는 폴더에는 위험해서 따로 쓴다.
        raise OSError(f"clew 폴더가 링크 · 정션이다: {path.parent}\n실제 폴더로 바꾼 뒤 다시 실행한다.")
    # Windows 바이트 범위 잠금은 강제 잠금이다. 링크면 다른 파일의 읽기를 막게 된다.
    if is_link(path):
        raise _linked(path)
    handle = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        if os.fstat(handle).st_nlink > 1:
            raise _linked(path)
        try:
            if sys.platform == "win32":
                msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (PermissionError, BlockingIOError):
            raise Busy() from None
        try:
            yield
        finally:
            if sys.platform == "win32":
                # 닫기만 하면 OS가 늦게 풀 수 있다. locking은 현재 위치부터 풀므로 0으로 돌린다.
                os.lseek(handle, 0, os.SEEK_SET)
                msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)
