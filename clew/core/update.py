"""저장소를 업스트림으로 fast-forward 한다. `~/.clew` · 에이전트 설정은 읽지도 쓰지도 않는다."""

import re

from clew.core.adapters import repo_root
from clew.core.profile_repo import GitError, git_at

_FRAGMENT = re.compile(r"clew/core/fragments/|clew/adapters/[^/]+/(?:vault/)?[^/]+\.md$")
_SKILL = re.compile(r"clew/adapters/[^/]+/evolve/|clew/adapters/codex/clew\.rules$|clew/agents/")
_FETCH_TIMEOUT = 120


class UpdateError(ValueError):
    """갱신하지 않는다. 이유가 메시지다."""


def _require(reason: str, root, *args: str, timeout: int = 30) -> str:
    try:
        return git_at(root, *args, timeout=timeout).strip()
    except GitError as error:
        raise UpdateError(f"{reason} ({error})") from None


def check() -> dict:
    """검사 → fetch → 미리보기 값. 최신이면 `old == new`. 작업 폴더와 브랜치는 바꾸지 않는다."""
    root = repo_root()
    # `.git`이 없으면 git은 상위 폴더의 저장소를 잡는다.
    if not (root / ".git").exists():
        raise UpdateError(
            f"git 저장소가 아니다: {root} "
            "(패키지로 설치했다면 `uv tool upgrade clew` 또는 `pipx upgrade clew`로 갱신한다)"
        )
    branch = _require("브랜치에 있지 않다 (detached HEAD)", root, "symbolic-ref", "-q", "HEAD")
    if _require("작업 폴더 상태를 읽지 못했다", root, "status", "--porcelain", "--untracked-files=no"):
        raise UpdateError(f"추적 파일에 커밋하지 않은 변경이 있다: {root}")
    _require("업스트림이 없다", root, "rev-parse", "--verify", "-q", "@{u}")
    _require("fetch 실패", root, "fetch", "--quiet", timeout=_FETCH_TIMEOUT)
    old = _require("HEAD를 읽지 못했다", root, "rev-parse", "HEAD")
    new = _require("업스트림을 읽지 못했다", root, "rev-parse", "@{u}")
    info = {
        "root": root, "branch": branch, "old": old, "new": new,
        "log": [], "stat": "", "fragments": False, "skills": False,
    }
    if old == new:
        return info
    _require("fast-forward가 아니다 (로컬 커밋이 있다)", root, "merge-base", "--is-ancestor", old, new)
    names = _require(
        "변경 목록을 읽지 못했다", root, "diff", "--name-only", "--no-renames", "-z", old, new
    ).split("\0")
    info["log"] = _require("기록을 읽지 못했다", root, "log", "--oneline", f"{old}..{new}").splitlines()
    info["stat"] = _require("변경 통계를 읽지 못했다", root, "diff", "--stat", old, new)
    info["fragments"] = any(_FRAGMENT.match(name) for name in names)
    info["skills"] = any(_SKILL.match(name) for name in names)
    return info


def apply(info: dict) -> None:
    root = info["root"]
    # 확인을 기다리는 동안 브랜치나 HEAD가 바뀌었으면 미리보기와 다른 곳에 합치게 된다.
    if "branch" in info and _require("브랜치에 있지 않다 (detached HEAD)", root, "symbolic-ref", "-q", "HEAD") != info["branch"]:
        raise UpdateError("미리보기 뒤에 브랜치가 바뀌었다. `clew update`를 다시 실행한다")
    if _require("HEAD를 읽지 못했다", root, "rev-parse", "HEAD") != info["old"]:
        raise UpdateError("미리보기 뒤에 HEAD가 바뀌었다. `clew update`를 다시 실행한다")
    # `@{u}`가 아니라 미리보기에서 보인 커밋을 합친다. 무시 파일 덮어쓰기를 막는다.
    _require("merge 실패", root, "merge", "--ff-only", "--no-overwrite-ignore", "--quiet", info["new"])
