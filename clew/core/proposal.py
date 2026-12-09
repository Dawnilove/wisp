"""제출 파일 읽기, 항목 검증, `preview` 생성."""

import difflib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from clew.core import pending, privacy
from clew.core.paths import inbox_dir
from clew.core.profile_repo import GitError, run_git
from clew.core.region import has_marker
from clew.core.rules import RULE_ID_RE, parse_rule

MAX_INBOX_BYTES = 64 * 1024
MAX_ITEMS = 20
MAX_SUMMARY = 120
MAX_TEXT = 4000
MAX_PREVIEW_BYTES = 32 * 1024  # 한글 `MAX_TEXT`자를 전부 바꾸는 diff는 약 24KB다.
MAX_USED = 200
OPS = ("append", "replace", "remove")
# 방향 제어 문자는 확인 화면의 글자 순서를 바꿔 승인 내용을 속인다.
_BIDI = frozenset(map(chr, (*range(0x202A, 0x202F), *range(0x2066, 0x206A))))
_TARGET_RE = re.compile(rf"rules/({RULE_ID_RE.pattern})\.md")
_WARNING = "! 경고: 본문에 제목(`#`) 줄 또는 \"핵심 규칙\" 문구가 있다. 핵심 규칙을 덮어쓰려는 내용인지 확인한다."


class SubmitError(ValueError):
    """제출 파일 전체가 틀렸다."""


def _has_control(text: str, allowed: str = "") -> bool:
    # Cs(짝 없는 대리 문자)는 UTF-8로 쓸 수 없다.
    return any(ch not in allowed and unicodedata.category(ch) in ("Cc", "Cs") for ch in text)


def read_submission(path: Path) -> tuple[list[dict], list[str]]:
    """(제안 항목, 사용한 규칙 ID). 읽은 제출 파일은 지운다. 커밋 여부는 보지 않는다."""
    resolved = path.resolve()
    if resolved.parent != inbox_dir().resolve() or resolved.suffix != ".json" or path.is_symlink():
        raise SubmitError("제출 파일은 pending/inbox/ 안의 *.json이어야 한다.")
    if not resolved.is_file():
        raise SubmitError("제출 파일이 없다.")
    try:
        if resolved.stat().st_size > MAX_INBOX_BYTES:
            raise SubmitError("제출 파일이 64KB를 넘는다.")
        try:
            data = json.loads(resolved.read_bytes().decode("utf-8-sig"))
        except (ValueError, RecursionError):
            raise SubmitError("제출 파일이 UTF-8 JSON이 아니다.") from None
    finally:
        resolved.unlink(missing_ok=True)
    items = data.get("proposals") if isinstance(data, dict) and data.get("v") == 1 else None
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise SubmitError(f'제출 파일은 {{"v": 1, "proposals": [0 ~ {MAX_ITEMS}개]}} 형식이어야 한다.')
    used = data.get("used", [])
    if not isinstance(used, list):
        raise SubmitError("제출 파일의 used는 목록이어야 한다.")
    return items, [x for x in used if isinstance(x, str) and RULE_ID_RE.fullmatch(x)][:MAX_USED]


def check_body(text: object, *, detailed: bool = False) -> str:
    """검사를 통과한 규칙 본문. `approval`과 `proposal`이 같이 쓴다."""
    problem = None
    if not isinstance(text, str) or not text.strip():
        problem = "비었다"
    else:
        text = text.replace("\r\n", "\n")
        if len(text) > MAX_TEXT:
            problem = f"{MAX_TEXT}자를 넘는다"
        elif _has_control(text, allowed="\n\t"):
            problem = "제어 문자가 있다"
        elif not _BIDI.isdisjoint(text):
            problem = "방향 제어 문자가 있다"
    if problem is not None:
        raise ValueError(f"text가 {problem}." if detailed else "text 오류")
    return text.strip("\n")


def _committed(rule_id: str) -> str:
    # 렌더와 같은 기준: 커밋(= 승인)한 것만 규칙이다.
    try:
        return run_git("show", f"HEAD:rules/{rule_id}.md")
    except GitError:
        raise ValueError("규칙 없음") from None


def _rule_body(rule_id: str) -> str:
    text = _committed(rule_id)
    try:
        return parse_rule(text)[1]
    except ValueError:
        return text.strip("\n")  # 머리가 깨진 규칙도 `remove`로 지울 수 있어야 한다.


def render_preview(payload: dict) -> str:
    """`payload`에서 변경 미리보기를 만든다. 큐 파일은 믿지 않으므로 여기서도 형식을 검사한다."""
    if not isinstance(payload, dict) or payload.get("op") not in OPS:
        raise ValueError("op 오류")
    target = payload.get("target")
    match = _TARGET_RE.fullmatch(target) if isinstance(target, str) else None
    if not match:
        raise ValueError("target 오류")
    op, rule_id = payload["op"], match[1]
    if op == "remove":
        old = _rule_body(rule_id).split("\n")
        return "\n".join([f"- 규칙 {rule_id} 삭제", *(f"- {line}" for line in old)])
    text = check_body(payload.get("text"))
    lines = text.split("\n")
    warn = "핵심 규칙" in text or any(line.lstrip().startswith("#") for line in lines)
    if op == "append":
        shown = [f"+ 새 규칙 {rule_id}", *(f"+ {line}" for line in lines)]
    else:
        shown = list(difflib.unified_diff(
            _rule_body(rule_id).split("\n"), lines, f"{target} (지금)", f"{target} (제안)", lineterm="",
        )) or ["(바뀌는 내용이 없다)"]
    return "\n".join([_WARNING, *shown] if warn else shown)


def _check_content(summary: object, text: str | None) -> None:
    checked = f"{summary}\n{text or ''}"
    found = privacy.find(checked)
    if found:
        raise ValueError(f"개인정보: {', '.join(dict.fromkeys(found))}")
    if has_marker(checked):
        raise ValueError("마커 문자열")


def _checked_preview(payload: dict) -> str:
    preview = render_preview(payload)
    if len(preview.encode("utf-8")) > MAX_PREVIEW_BYTES:
        raise ValueError("미리보기 32KB 초과")
    return preview


def revise(entry: dict, text: str) -> dict:
    """큐 건의 본문을 바꾼 사본. 검사는 `build`와 같다. 거부하면 ValueError(거부 이유)."""
    kind, payload = entry.get("kind"), entry.get("payload")
    if kind == "remove":
        raise ValueError("remove 제안은 고칠 본문이 없다")
    if (entry.get("v") != 1 or kind not in ("append", "replace")
            or not isinstance(payload, dict) or payload.get("op") != kind):
        raise ValueError("제안 파일의 형식이 틀렸다")
    payload = {**payload, "text": check_body(text)}
    _check_content(entry.get("summary"), payload["text"])
    return {**entry, "preview": _checked_preview(payload), "payload": payload}


def build(item: dict, agent: str, now: datetime | None = None) -> dict:
    """제출 항목 1개 → pending 건. 거부하면 ValueError(거부 이유)."""
    op = item.get("op") if isinstance(item, dict) else None
    if op not in OPS:
        raise ValueError("op 오류")
    summary = item.get("summary")
    if (not isinstance(summary, str) or not summary.strip() or len(summary) > MAX_SUMMARY
            or summary.splitlines() != [summary] or _has_control(summary)
            or not _BIDI.isdisjoint(summary)):
        raise ValueError("summary 오류")
    if op == "remove":
        if item.get("text") is not None:
            raise ValueError("text 오류")
        text = None
    else:
        text = check_body(item.get("text"))
    rule_id = None
    if op != "append":
        rule_id = item.get("rule")
        if not isinstance(rule_id, str) or not RULE_ID_RE.fullmatch(rule_id):
            raise ValueError("규칙 없음")
        _committed(rule_id)
    _check_content(summary, text)

    now = now or datetime.now(timezone.utc)
    proposal_id = pending.new_id(now)
    payload = {"target": f"rules/{rule_id or proposal_id}.md", "op": op}
    if text is not None:
        payload["text"] = text
    preview = _checked_preview(payload)
    return {
        "v": 1, "id": proposal_id, "created": now.strftime(pending.TIME_FORMAT), "agent": agent,
        "kind": op, "summary": summary, "preview": preview, "payload": payload,
    }
