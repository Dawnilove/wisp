"""`clew pending`: 대기 제안 목록과 미리보기. 큐 명령의 공통 시작 · 출력도 여기에 둔다."""

import argparse
import sys
from datetime import datetime, timezone

from clew.core import pending, proposal, signal_store, stats
from clew.core.i18n import t
from clew.core.paths import pending_dir, profile_dir
from clew.core.profile_repo import GitError

_FIELDS = ("id", "kind", "agent", "created", "summary")
NO_PROFILE = "profile 저장소가 없다. `clew init`을 먼저 실행한다."
_NO_PROFILE_EN = "Profile repository not found. Run `clew init` first."


def start() -> bool:
    """큐 명령의 공통 시작. profile 저장소가 없으면 안내하고 False."""
    if not (profile_dir() / ".git").is_dir():
        print(t(NO_PROFILE, _NO_PROFILE_EN), file=sys.stderr)
        return False
    return True


def prune_signals() -> None:
    """오래된 신호를 지운다. 잠그는 명령은 잠금을 잡은 뒤에 부른다."""
    try:
        signal_store.prune()
    except OSError as error:
        print(
            t(
                f"경고: 오래된 신호를 지우지 못했다: {error}",
                f"Warning: failed to prune old signals: {error}",
            ),
            file=sys.stderr,
        )


def shown(entry: dict, field: str) -> str:
    # 큐 파일은 에이전트도 쓸 수 있다. 터미널 제어 문자가 확인 화면을 속이지 못하게 한다.
    return "".join(ch if ch.isprintable() else "?" for ch in str(entry.get(field, "")))


def count(kind: str) -> None:
    """주간 카운터 +1. 실패해도 명령의 결과는 바꾸지 않는다."""
    try:
        stats.bump(kind)
    except OSError as error:
        print(
            t(
                f"경고: 주간 카운터를 쓰지 못했다: {error}",
                f"Warning: failed to update weekly counter: {error}",
            ),
            file=sys.stderr,
        )


def _line(entry: dict, now: datetime) -> str:
    line = "  ".join(shown(entry, field) for field in _FIELDS)
    if pending.is_snoozed(entry, now):
        until = shown(entry, "snoozed_until")
        line += t(f"  나중에 {until}", f"  snoozed until {until}")
    return line


def _show(proposal_id: str) -> int:
    try:
        entry = pending.load(proposal_id)
        preview = proposal.render_preview(entry.get("payload"))
    except FileNotFoundError:
        print(t(f"없는 id다: {proposal_id}", f"Unknown id: {proposal_id}"), file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError, GitError) as error:
        print(t(f"제안을 읽지 못했다: {error}", f"Failed to read proposal: {error}"), file=sys.stderr)
        return 1
    for field in _FIELDS:
        print(f"{field}: {shown(entry, field)}")
    print()
    print(preview)
    return 0


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew pending")
    parser.add_argument("--show", metavar="ID", help=t("제안 1건의 미리보기", "Preview a single proposal"))
    args = parser.parse_args(argv)
    if not start():
        return 1
    prune_signals()
    try:
        pending.cleanup()
        if args.show is not None:
            return _show(args.show)
        entries = pending.list_queue()
        now = datetime.now(timezone.utc)
        for entry in entries:
            print(_line(entry, now))
        unreadable = pending.count_queue() - len(entries)
    except OSError as error:
        print(t(f"pending 실패: {error}", f"pending failed: {error}"), file=sys.stderr)
        return 1
    if unreadable:
        print(
            t(
                f"읽지 못한 파일 {unreadable}개가 큐 자리를 차지한다: {pending_dir()}",
                f"{unreadable} unreadable file(s) occupy queue slots: {pending_dir()}",
            )
        )
    print(t(f"대기 {len(entries)}건", f"Pending: {len(entries)}"))
    return 0
