"""`wisp edit <id>`: 본문 수정 → 미리보기 → 확인 → 승인."""

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from wisp.commands.init import confirm_human
from wisp.commands.pending import count, prune_signals, start
from wisp.core import approval, lock, pending, proposal
from wisp.core.profile_repo import GitError

_TOO_FAST_S = 1.0


class EditorError(ValueError):
    """편집기에서 수정한 본문을 받지 못했다."""


def editor_command() -> list[str]:
    """`%EDITOR%`를 나눈 목록. 없거나 비면 메모장."""
    # posix=False: Windows 경로의 `\`를 지우지 않는다. 대신 바깥 따옴표가 남으므로 벗긴다.
    tokens = shlex.split(os.environ.get("EDITOR", ""), posix=False)
    return [t[1:-1] if len(t) > 1 and t[0] == t[-1] and t[0] in "\"'" else t for t in tokens] or ["notepad"]


def run_editor(command: list[str], path: Path) -> int:
    """편집기 프로세스가 끝날 때까지 기다린다."""
    return subprocess.run([*command, str(path)]).returncode


def _edit_in_editor(original: str) -> str:
    handle, name = tempfile.mkstemp(prefix="wisp-edit-", suffix=".md")
    path = Path(name)
    try:
        with open(handle, "w", encoding="utf-8") as stream:
            stream.write(original)
        before = path.stat().st_mtime_ns
        started = time.monotonic()
        try:
            code = run_editor(editor_command(), path)
        except (OSError, ValueError):
            code = None
        elapsed = time.monotonic() - started
        if code != 0:
            raise EditorError("편집기를 열지 못했다. `--text`를 쓴다")
        untouched = path.stat().st_mtime_ns == before
        if untouched and elapsed <= _TOO_FAST_S:
            raise EditorError(
                "편집기가 바로 끝났다. 창을 닫을 때까지 기다리는 편집기를 `EDITOR`로 정하거나 `--text`를 쓴다")
        return path.read_text(encoding="utf-8-sig")
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            print(f"경고: 임시 파일을 지우지 못했다: {path} ({error})", file=sys.stderr)


def _load_editable(proposal_id: str) -> tuple[dict, str]:
    """(큐 건, 지금 본문). 편집기를 열기 전에 고칠 수 없는 건을 거른다."""
    entry = pending.load(proposal_id)
    # 안쪽 id가 다르면 `pending.write`가 다른 큐 파일을 덮어쓴다.
    if entry.get("id") != proposal_id:
        raise ValueError("제안 파일의 id가 틀렸다")
    if entry.get("kind") == "remove":
        raise ValueError("remove 제안은 고칠 본문이 없다")
    payload = entry.get("payload")
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str):
        raise ValueError("제안 파일의 형식이 틀렸다")
    return entry, text


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp edit")
    parser.add_argument("id")
    parser.add_argument("--text", help="편집기 대신 쓸 새 본문")
    args = parser.parse_args(argv)
    if not start():
        return 1
    try:
        # 편집기 대기까지 잠근다. 그사이 승인 · 거절된 건을 `pending.write`가 되살리지 않게 한다.
        with lock.held():
            entry, original = _load_editable(args.id)
            text = args.text if args.text is not None else _edit_in_editor(original)
            # 끝 줄바꿈만 다른 것은 수정이 아니다 (편집기 · `--text` 같은 기준).
            if text.strip("\n") == original.strip("\n"):
                raise EditorError("바뀐 내용이 없다")
            revised = proposal.revise(entry, text)
            preview = proposal.render_preview(revised["payload"])
            print(preview)
            if not confirm_human(f"wisp edit {args.id}", preview):
                print("취소했다. 바꾼 것이 없다.")
                return 1
            prune_signals()
            # 승인이 실패해도 사용자의 수정이 큐에 남게 먼저 쓴다.
            pending.write(revised)
            changed = approval.approve(args.id, revised["payload"])
    except (approval.CommittedNotSynced, EditorError, lock.Busy) as error:
        print(error, file=sys.stderr)
        return 1
    except FileNotFoundError as error:
        print(f"없는 id이거나 파일이 없다: {error.filename}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError, GitError) as error:
        print(f"edit 실패: {error}", file=sys.stderr)
        if "index.lock" in str(error):
            print("profile의 다른 git 작업이 끝난 뒤 다시 실행한다.", file=sys.stderr)
        return 1
    count("edit")
    for path in changed:
        print(f"반영: {path}")
    print(f"수정 승인: {args.id}")
    return 0
