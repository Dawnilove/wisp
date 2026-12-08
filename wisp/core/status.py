"""`wisp status` 한 줄 계산. 네트워크 모듈을 import하지 않는다 (M3 ②)."""

from datetime import datetime

from wisp.core import notice, rules, signal_store, state
from wisp.core.paths import AGENTS
from wisp.core.profile_repo import GitError


def rule_count() -> int | str:
    """승인 규칙 수. profile이 없으면 0, git이 실패하면 "?"."""
    try:
        return rules.count_rules()
    except GitError:
        return "?"


def collection_text() -> str:
    """`켜짐` 또는 `꺼짐 (<이유>)`. 이유 순서는 고치는 순서다 (동의 → 멈춤)."""
    consent = state.read_consent()
    reasons = []
    if consent is None:
        reasons.append("동의 미기록")
    elif consent["value"] == "no":
        reasons.append("동의 아니오")
    if state.read_pause():
        reasons.append("멈춤")
    return f"꺼짐 ({' · '.join(reasons)})" if reasons else "켜짐"


def status_line(now: datetime | None = None) -> str:
    stamps = [stamp for agent in AGENTS if (stamp := signal_store.span(agent)[2])]
    line = (
        f"wisp: 제안 {notice.active_count(now)}건 · 승인 규칙 {rule_count()}개"
        f" · 마지막 신호 {max(stamps, default='없음')}"
    )
    collection = collection_text()
    return line if collection == "켜짐" else f"{line} · 수집 {collection}"
