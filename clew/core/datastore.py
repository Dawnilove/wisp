"""`clew privacy`의 `wipe` · `show` · 동의 문구 계산. 지우는 대상은 clew가 만든 수집 데이터다."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from clew.core import lifecycle, notice, paths, pending, signal_store, state, stats
from clew.core.atomic import is_link
from clew.core.status import collection_text, rule_count

_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_CONSENT = {"yes": "예", "no": "아니오"}


def _targets() -> list[tuple[str, list[tuple[tuple[Path, ...], Path, str]]]]:
    """[(대상 이름, [(링크면 안 되는 폴더들, 찾을 폴더, 파일 패턴)])]"""
    local, signals = paths.local_dir(), paths.signals_dir()
    queue, inbox = paths.pending_dir(), paths.inbox_dir()
    notified = [paths.notified_file(agent).name for agent in paths.AGENTS]
    stats_name, use_name = paths.stats_file().name, paths.rule_use_file().name
    return [
        ("신호", [((local, signals), signals, p) for p in ("signals.*.jsonl", "signals.*.jsonl.*.tmp")]),
        ("대기 제안", [
            ((queue,), queue, "*.json"),
            ((queue,), queue, "*.tmp"),
            ((queue, inbox), inbox, "*.json"),
        ]),
        ("알림 시각", [((local,), local, name) for name in notified]),
        # 쓰다 남은 `<이름>.<pid>.tmp`도 같은 데이터다.
        ("주간 카운터", [((local,), local, p) for p in (stats_name, stats_name + ".*.tmp")]),
        ("규칙 사용 기록", [((local,), local, p) for p in (use_name, use_name + ".*.tmp")]),
        ("볼트 인덱스", [((local,), local, p) for p in (
            "vault_index.sqlite3",
            "vault_index.sqlite3-journal",
            "vault_index.sqlite3-wal",
            "vault_index.sqlite3-shm",
        )]),
    ]


def _scan() -> tuple[list[tuple[str, list[Path]]], list[str]]:
    plan, linked = [], {}
    for name, sources in _targets():
        files: list[Path] = []
        for guards, folder, pattern in sources:
            # 링크 · 정션 너머는 clew의 데이터가 아닐 수 있다.
            bad = next((guard for guard in guards if is_link(guard)), None)
            if bad is not None:
                linked[bad] = f"링크 · 정션 폴더라 지우지 않았다: {bad}"
                continue
            files += sorted(path for path in folder.glob(pattern) if path.is_file())
        plan.append((name, files))
    return plan, list(linked.values())


def wipe_plan() -> list[tuple[str, list[Path]]]:
    return _scan()[0]


def wipe() -> tuple[list[tuple[str, int]], list[str]]:
    """([(대상 이름, 지운 수)], [오류 문장]). salt를 못 바꾸면 OSError이고 아무것도 지우지 않는다."""
    # 먼저 바꿔야 새로 뜨는 훅이 옛 salt로 쓰지 않는다.
    state.new_salt()
    plan, errors = _scan()
    removed = []
    for name, files in plan:
        count = 0
        for path in files:
            try:
                path.unlink()
                count += 1
            except FileNotFoundError:
                pass
            except OSError as error:
                errors.append(f"지우지 못했다: {path}: {error}")
        removed.append((name, count))
    return removed, errors


def _notified(agent: str) -> str:
    try:
        last = json.loads(paths.notified_file(agent).read_text(encoding="utf-8-sig"))["last"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return "없음"
    # 형식이 맞는 시각만 보인다. 파일에 다른 글이 있어도 화면에 옮기지 않는다.
    return last if isinstance(last, str) and _STAMP.fullmatch(last) else "없음"


def consent_notice() -> str:
    return "\n".join([
        "clew가 모으는 신호",
        "  - 필드: v · ts(시각) · agent · kind · proj(프로젝트 폴더의 salt 해시 8자)",
        "  - 에이전트에 따라: permission_mode · terminationReason · executionNum · error_class(오류 분류 이름)",
        f"  - 저장 위치: {paths.signals_dir()}",
        "  - 보존: 60일",
        "  - 저장하지 않는 것: 원문 · 경로 · 세션 ID",
        "동의가 예일 때만 수집한다. 동의해도 멈춤이면 수집하지 않는다 (clew privacy resume).",
    ])


def consent_text() -> str:
    consent = state.read_consent()
    return f"{_CONSENT[consent['value']]} ({consent['at']})" if consent else "미기록"


def show(now: datetime | None = None) -> list[str]:
    """원문 · salt 값 · 규칙 본문은 담지 않는다."""
    now = now or datetime.now(timezone.utc)
    lines = [
        f"수집: {collection_text()} · 동의: {consent_text()}"
        f" · salt: {'있음' if state.read_salt() else '없음'}"
    ]
    for agent in paths.AGENTS:
        count, first, last = signal_store.span(agent)
        lines.append(f"신호 {agent}: " + (f"{count}줄 ({first} ~ {last})" if count else "없음"))
    snoozed = sum(pending.is_snoozed(entry, now) for entry in pending.list_queue())
    lines.append(f"대기 제안: {notice.active_count(now)}건 (미룬 건 {snoozed})")
    lines += [f"알림 시각 {agent}: {_notified(agent)}" for agent in paths.AGENTS]
    try:
        [(week, counts)] = stats.read(1, now)
    except OSError:
        lines.append("주간 카운터: 읽지 못했다")
    else:
        lines.append(
            f"주간 카운터 {week}: 승인 {counts['approve']} · 거절 {counts['reject']} · 수정 {counts['edit']}"
        )
    used, days = lifecycle.use_summary()
    lines.append(f"규칙 사용 기록: 규칙 {used}개 · /evolve {days}일")
    lines.append(f"승인 규칙: {rule_count()}개 (wipe가 지우지 않는다)")
    lines.append(f"저장 위치: {paths.local_dir()} · {paths.pending_dir()}")
    return lines
