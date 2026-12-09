"""최근 승인 1건을 `git revert` 하고 sync 한다."""

import re
from pathlib import Path

from clew.core.approval import APPROVAL_SUBJECT, LEGACY_APPROVAL_SUBJECT, sync_committed
from clew.core.paths import profile_dir
from clew.core.profile_repo import GitError, run_git

_REVERTED_RE = re.compile(r"This reverts commit ([0-9a-f]{40,64})")
_IN_PROGRESS = ("REVERT_HEAD", "MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply")


def _git_dir() -> Path:
    raw = Path(run_git("rev-parse", "--git-dir").strip())
    return raw if raw.is_absolute() else profile_dir() / raw


class NothingToRollback(ValueError):
    """되돌릴 승인이 없다."""


def last_approval() -> tuple[str, str]:
    """아직 되돌리지 않은 가장 최근 승인의 (해시, 제목)."""
    reverted: set[str] = set()
    for entry in run_git("log", "--format=%H%n%B%x00").split("\0"):
        commit, _, message = entry.strip().partition("\n")
        reverted.update(_REVERTED_RE.findall(message))
        subject = message.split("\n", 1)[0]
        if subject.startswith((APPROVAL_SUBJECT, LEGACY_APPROVAL_SUBJECT)) and commit not in reverted:
            return commit, subject
    raise NothingToRollback("되돌릴 승인이 없다.")


def rollback(approval: tuple[str, str] | None = None) -> tuple[str, list[Path]]:
    """(되돌린 승인의 제목, 바뀐 에이전트 파일).

    `approval`은 사용자에게 보여 준 (해시, 제목)이다. 없으면 최근 승인을 찾는다.
    revert 커밋 뒤 sync가 실패하면 CommittedNotSynced를 올린다.
    """
    git_dir = _git_dir()
    if any((git_dir / name).exists() for name in _IN_PROGRESS):
        raise GitError("profile 저장소에 진행 중인 git 작업이 있다. 먼저 정리한 뒤 다시 실행한다.")
    commit, subject = approval or last_approval()
    try:
        run_git("revert", "--no-edit", commit)
    except GitError:
        if (git_dir / "REVERT_HEAD").exists():
            try:
                run_git("revert", "--abort")
            except GitError:
                pass
        raise
    return subject, sync_committed()
