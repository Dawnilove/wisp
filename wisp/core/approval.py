"""승인 적용: 검증 → 적용 → 커밋 → 큐 삭제 → sync."""

import json
import re
import unicodedata
from pathlib import Path

from wisp.core import privacy
from wisp.core.atomic import is_link
from wisp.core.paths import pending_dir, profile_dir
from wisp.core.profile_repo import GitError, run_git
from wisp.core.region import has_marker
from wisp.core.rules import RULE_FILE_RE, RULE_ID_RE, parse_rule, rules_dir
from wisp.core.sync import sync_all

APPROVAL_SUBJECT = "wisp approve "
MAX_TEXT_CHARS = 4000  # 규칙은 3개 에이전트의 매 턴 컨텍스트에 실린다.
MAX_QUEUED_BYTES = 64 * 1024
_OPS = ("append", "replace", "remove")
# 방향 제어 문자는 확인 화면의 글 순서를 바꿔 보이게 한다.
_BIDI = re.compile(f"[{chr(0x202A)}-{chr(0x202E)}{chr(0x2066)}-{chr(0x2069)}]")


class ApprovalError(ValueError):
    """제안이 승인 검증을 통과하지 못했다."""


class CommittedNotSynced(ValueError):
    """승인은 커밋됐지만 에이전트 파일에 반영하지 못했다. 원인을 고치고 `wisp sync`를 실행한다."""


def _target_path(target: object) -> Path:
    if not isinstance(target, str) or not RULE_FILE_RE.fullmatch(target):
        raise ApprovalError(f"payload.target은 `rules/<규칙 ID>.md`여야 한다: {target!r}")
    path = profile_dir() / target
    if any(is_link(p) for p in (profile_dir(), rules_dir(), path)):
        raise ApprovalError("링크 · 정션을 거치는 대상은 쓰지 않는다.")
    if path.resolve().parent != profile_dir().resolve() / "rules":
        raise ApprovalError("대상이 profile/rules/ 밖이다.")
    return path


def _rule_text(text: object) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ApprovalError("payload.text가 비었다.")
    if len(text) > MAX_TEXT_CHARS:
        raise ApprovalError(f"payload.text가 {MAX_TEXT_CHARS}자를 넘는다.")
    if has_marker(text):
        raise ApprovalError("payload.text에 관리 구간 마커 문자열이 있다.")
    text = text.replace("\r\n", "\n")
    if any(unicodedata.category(char) == "Cc" and char not in "\n\t" for char in text):
        raise ApprovalError("payload.text에 제어 문자가 있다.")
    if _BIDI.search(text):
        raise ApprovalError("payload.text에 방향 제어 문자가 있다.")
    return text.strip("\n")


def _plan_change(proposal_id: str, proposal: object) -> tuple[str, Path, bytes | None]:
    """(op, 대상 파일, 새 바이트). 새 바이트가 None이면 삭제다."""
    if not isinstance(proposal, dict) or proposal.get("v") != 1 or proposal.get("id") != proposal_id:
        raise ApprovalError("제안 파일의 v 또는 id가 틀렸다.")
    payload = proposal.get("payload")
    if not isinstance(payload, dict):
        raise ApprovalError("payload가 없다.")
    op = payload.get("op")
    if op not in _OPS or proposal.get("kind") != op:
        raise ApprovalError("kind와 payload.op는 같고 append · replace · remove 중 하나여야 한다.")
    path = _target_path(payload.get("target"))
    if op == "remove":
        return op, path, None
    if op == "append":
        if path.stem != proposal_id:
            raise ApprovalError("append의 새 규칙 ID는 제안 id여야 한다.")
        head = "agents: all"
    else:
        # 작업 폴더의 파일은 승인 전일 수 있다. 머리는 커밋(= 승인)한 것에서 읽는다.
        try:
            old = run_git("show", f"HEAD:rules/{path.name}").removeprefix("﻿")
        except GitError:
            raise ApprovalError("replace 대상이 없다.") from None
        parse_rule(old)  # 머리가 깨진 파일에 머리를 이어 붙이지 않는다.
        head = old.split("\n", 1)[0].rstrip()
    return op, path, f"{head}\n\n{_rule_text(payload.get('text'))}\n".encode()


def _check_target_exists(op: str, path: Path) -> None:
    if op == "append" and path.exists():
        raise ApprovalError("append 대상이 이미 있다.")
    if op == "remove":
        # 작업 폴더의 파일은 승인 전일 수 있다. 커밋(= 승인)한 규칙만 지운다.
        try:
            run_git("cat-file", "-e", f"HEAD:rules/{path.name}")
        except GitError:
            raise ApprovalError("remove 대상이 없다.") from None


def _put(path: Path, data: bytes | None) -> None:
    if data is None:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def _commit(proposal_id: str, op: str, path: Path, new: bytes | None) -> None:
    """규칙 파일을 바꾸고 커밋한다. 실패하면 파일을 되돌린다."""
    relative = f"rules/{path.name}"
    old = path.read_bytes() if path.exists() else None
    try:
        _put(path, new)
        run_git("add", "-A", "--", relative)
        run_git("commit", "-q", "-m", f"{APPROVAL_SUBJECT}{proposal_id} ({op})", "--", relative)
    except BaseException:
        _put(path, old)
        try:
            run_git("reset", "-q", "--", relative)
        except GitError:
            pass  # 원래 오류를 올린다. 인덱스는 다음 `git add`가 덮어쓴다.
        raise


def sync_committed() -> list[Path]:
    """커밋한 뒤의 sync. 실패하면 CommittedNotSynced."""
    try:
        return sync_all()
    except (OSError, ValueError, GitError) as error:
        raise CommittedNotSynced(f"커밋됨 · 반영 실패: {error} (고친 뒤 `wisp sync`)") from error


def approve(proposal_id: str, shown_payload: dict | None = None) -> list[Path]:
    """`pending/<id>.json` 1건을 적용한다. 바뀐 에이전트 파일을 돌려준다.

    `shown_payload`는 사용자가 확인한 payload다. 다시 읽은 값이 다르면 거부한다.
    커밋이 실패하면 규칙 파일을 되돌리고 큐를 남긴다. sync는 부르지 않는다.
    커밋 뒤 sync가 실패하면 CommittedNotSynced를 올린다.
    """
    if not RULE_ID_RE.fullmatch(proposal_id):
        raise ApprovalError(f"제안 id 형식이 틀렸다: {proposal_id!r}")
    queued = pending_dir() / f"{proposal_id}.json"
    if queued.stat().st_size > MAX_QUEUED_BYTES:
        raise ApprovalError(f"제안 파일이 {MAX_QUEUED_BYTES}바이트를 넘는다.")
    proposal = json.loads(queued.read_text(encoding="utf-8-sig"))
    op, path, new = _plan_change(proposal_id, proposal)
    if shown_payload is not None and proposal["payload"] != shown_payload:
        raise ApprovalError("확인하는 동안 제안 파일이 바뀌었다. 다시 `approve`해서 확인한다.")
    # 에이전트가 `pending/`에 직접 쓰면 제출 검사를 거치지 않는다.
    found = privacy.find(f"{proposal.get('summary', '')}\n{proposal['payload'].get('text') or ''}")
    if found:
        raise ApprovalError(f"개인정보: {', '.join(found)}")
    # 저장소가 없으면 여기서 멈춘다 (파일을 만지기 전).
    last_subject = run_git("log", "-1", "--format=%s").strip()
    # 커밋 뒤 · 큐 삭제 전에 죽었던 건이다. 다시 커밋하지 않고 큐만 지운다.
    committed = last_subject == f"{APPROVAL_SUBJECT}{proposal_id} ({op})" and new == (
        path.read_bytes() if path.exists() else None
    )
    if not committed:
        _check_target_exists(op, path)
        _commit(proposal_id, op, path, new)
    try:
        queued.unlink(missing_ok=True)
    finally:
        # 커밋은 끝났다. 큐 삭제가 실패해도 규칙은 에이전트 파일에 반영한다.
        changed = sync_committed()
    return changed
