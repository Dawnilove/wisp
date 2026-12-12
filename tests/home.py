"""시험 공통: 임시 HOME 격리. 실제 HOME · 에이전트 설정 · %LOCALAPPDATA%에 쓰지 않게 한다."""

import contextlib
import os
import unittest
from pathlib import Path
from unittest import mock


def isolate_home(case: unittest.TestCase, home: Path, local: Path) -> None:
    """환경 변수를 임시 폴더로 바꾼다. 시험이 끝나면 patch.dict가 원래 값을 되살린다."""
    env = mock.patch.dict(os.environ, {
        "HOME": str(home), "USERPROFILE": str(home),
        "XDG_CONFIG_HOME": str(home), "XDG_DATA_HOME": str(local), "LOCALAPPDATA": str(local),
        "APPDATA": str(home / "AppData" / "Roaming"),  # 실제 Orca 프로필을 읽거나 쓰지 않게 한다.
        "CLEW_NO_WINDOW": "1",  # 시험이 진짜 확인 창을 띄우지 않게 한다 (하위 프로세스도 물려받는다).
    })
    env.start()
    case.addCleanup(env.stop)
    # 시험을 돌리는 세션의 값이 남으면 실제 Orca 프로필 · Codex 설정을 읽고 쓴다.
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        os.environ.pop(name, None)
    assert Path.home() == home, "임시 HOME이 아니면 시험을 멈춘다"


@contextlib.contextmanager
def human_yes(argv: list[str]):
    """approve · reject · edit · rollback의 옛 `--yes`를 '대화형 터미널의 사람이 y를 입력함'으로 바꾼다.

    그 밖의 명령 · 인자는 그대로 둔다. 취소를 시험하는 쪽은 `--yes`를 쓰지 않는다.
    """
    if not argv or argv[0] not in ("approve", "reject", "edit", "rollback") or "--yes" not in argv:
        yield argv
        return
    stdin = mock.Mock(isatty=mock.Mock(return_value=True))
    with mock.patch("builtins.input", return_value="y"), mock.patch("sys.stdin", stdin):
        yield [a for a in argv if a != "--yes"]
