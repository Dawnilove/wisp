"""규칙 수명: `rule_use.json`(규칙 ID · 날짜뿐), 60일 미사용 · 중복 후보."""

import difflib
import itertools
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from clew.core import paths, pending
from clew.core.rules import committed_rules, parse_rule

UNUSED_DAYS = 60
MIN_EVOLVE_DAYS = 3
DUP_RATIO = 0.9

_PUNCTUATION = str.maketrans("", "", ".,!?;:")
_ID_TIME = "%Y%m%dT%H%M%SZ"


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _load(now: datetime) -> tuple[list[str], dict]:
    """(최근 60일의 evolve 날짜, 규칙 ID → 마지막 사용 날짜). 없거나 깨지면 빈 값, 읽기 실패는 OSError."""
    try:
        data = json.loads(paths.rule_use_file().read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or data.get("v") != 1:
        return [], {}
    days, used = data.get("evolve_days"), data.get("used")
    oldest = now.date() - timedelta(days=UNUSED_DAYS)
    recent = sorted({d for d in (days if isinstance(days, list) else []) if (_date(d) or date.min) >= oldest})
    used = used if isinstance(used, dict) else {}
    return recent, {rule: day for rule, day in used.items() if _date(day)}


def record(used: list[str], now: datetime | None = None) -> int:
    """오늘을 evolve 일자에, 커밋된 규칙의 사용 날짜를 오늘로 남긴다. 기록한 규칙 수."""
    now = now or datetime.now(timezone.utc)
    today = now.date().isoformat()
    committed = {Path(name).stem for name, _ in committed_rules()}
    days, stored = _load(now)
    found = committed.intersection(used)
    kept = {rule: day for rule, day in stored.items() if rule in committed}
    kept.update(dict.fromkeys(sorted(found), today))
    data = {"v": 1, "evolve_days": sorted({*days, today}), "used": kept}
    pending.replace_json(paths.rule_use_file(), data)
    return len(found)


def _is_unused(rule_id: str, last_used: str | None, now: datetime) -> bool:
    try:
        created = datetime.strptime(rule_id[:16], _ID_TIME).replace(tzinfo=timezone.utc)
    except ValueError:
        return False  # 만든 시각을 모르면 미사용이라고 하지 않는다.
    limit = timedelta(days=UNUSED_DAYS)
    return now - created > limit and (last_used is None or now.date() - _date(last_used) > limit)


def _normalized(body: str) -> str:
    return " ".join(body.lower().translate(_PUNCTUATION).split())


def _duplicates(rules: list[tuple[str, set, str]]) -> list[list]:
    # shortcut: 규칙 n개면 n²/2회 비교다. 수백 건까지만 쓴다.
    found = []
    for (first, agents, a), (second, others, b) in itertools.combinations(rules, 2):
        if not agents & others:
            continue
        matcher = difflib.SequenceMatcher(None, a, b)
        # 앞의 두 값은 ratio의 상한이다. 먼 쌍은 비싼 계산 없이 뺀다.
        if (matcher.real_quick_ratio() >= DUP_RATIO and matcher.quick_ratio() >= DUP_RATIO
                and (ratio := matcher.ratio()) >= DUP_RATIO):
            found.append([first, second, round(ratio, 2)])
    return found


def candidates(now: datetime | None = None) -> dict:
    """정리 후보. 최근 `/evolve`가 3일 미만이면 미사용은 판정하지 않는다."""
    now = now or datetime.now(timezone.utc)
    rules = []
    for name, text in committed_rules():  # ID 오름차순
        try:
            agents, body = parse_rule(text)
        except ValueError:
            continue  # 깨진 규칙은 `clew sync`가 알린다.
        rules.append((Path(name).stem, set(agents), _normalized(body)))
    days, used = _load(now)
    judged = len(days) >= MIN_EVOLVE_DAYS
    unused = [rule for rule, _, _ in rules if judged and _is_unused(rule, used.get(rule), now)]
    return {"judged": judged, "evolve_days": len(days), "unused": unused, "duplicates": _duplicates(rules)}


def use_summary() -> tuple[int, int]:
    """(사용 기록이 있는 규칙 수, 최근 60일 evolve 일수)."""
    days, used = _load(datetime.now(timezone.utc))
    return len(used), len(days)
