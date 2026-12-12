"""`clew rules audit`: 규칙 출처·3대 에이전트 반영(explain) + 신호 효과(impact) + 중복 점검 통합."""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from clew.core import signal_store
from clew.core.paths import AGENTS, agent_global_file, profile_dir
from clew.core.region import RegionError, region_body


def _agent_regions() -> dict[str, str]:
    regions: dict[str, str] = {}
    for agent in AGENTS:
        path = agent_global_file(agent)
        if not path.is_file():
            regions[agent] = ""
            continue
        try:
            body = region_body(path.read_bytes())
        except (OSError, RegionError):
            body = None
        regions[agent] = body.decode("utf-8", errors="replace") if body else ""
    return regions


def _impact_summary(created_at: datetime, days: int) -> str:
    """승인 시점 전후 `days`일간의 로컬 신호(턴 수 · 오류 건수) 비교."""
    before_start = created_at - timedelta(days=days)
    after_end = created_at + timedelta(days=days)
    b_turns = b_err = a_turns = a_err = 0
    for agent in AGENTS:
        try:
            rows = signal_store.read(agent)
        except OSError:
            continue
        for row in rows:
            ts_str = row.get("ts")
            if not isinstance(ts_str, str):
                continue
            try:
                ts = datetime.strptime(ts_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            is_err = bool(row.get("error")) or row.get("kind") == "error"
            if before_start <= ts < created_at:
                b_turns += 1
                b_err += int(is_err)
            elif created_at <= ts <= after_end:
                a_turns += 1
                a_err += int(is_err)
    if b_turns < 10 or a_turns < 10:
        return f"표본 부족 (전 {b_turns}턴 · 후 {a_turns}턴)"
    b_rate = (b_err / b_turns) * 100
    a_rate = (a_err / a_turns) * 100
    verdict = "개선" if a_rate < b_rate else ("유지" if a_rate == b_rate else "증가")
    return f"{verdict} (오류율 {b_rate:.1f}% → {a_rate:.1f}%, 전 {b_turns}턴 · 후 {a_turns}턴)"


def audit_rules(days: int = 7) -> list[dict]:
    rules_root = profile_dir() / "rules"
    if not rules_root.is_dir():
        return []
    regions = _agent_regions()
    seen_lines: dict[str, str] = {}
    rows: list[dict] = []
    for path in sorted(rules_root.glob("*.md")):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8-sig", errors="replace").strip()
        first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        synced_agents = [a for a, body in regions.items() if first_line and first_line in body]
        duplicates: list[str] = []
        for ln in text.splitlines():
            key = ln.strip()
            if len(key) < 8 or key.startswith("#"):
                continue
            if key in seen_lines and seen_lines[key] != path.name:
                duplicates.append(f"{seen_lines[key]}와 중복")
            else:
                seen_lines[key] = path.name
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        rows.append({
            "name": path.name,
            "synced_agents": synced_agents,
            "impact": _impact_summary(mtime, days),
            "duplicates": sorted(set(duplicates)),
        })
    return rows


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew rules")
    sub = parser.add_subparsers(dest="action", required=True)
    p_audit = sub.add_parser("audit", help="승인 규칙의 에이전트 반영(explain) · 신호 효과(impact) · 중복 점검")
    p_audit.add_argument("--days", type=int, default=7, help="승인 전후 비교 기간(일, 기본 7)")
    args = parser.parse_args(argv)

    if args.days < 1 or args.days > 90:
        print("--days는 1~90 사이여야 한다", file=sys.stderr)
        return 2
    rows = audit_rules(days=args.days)
    if not rows:
        print("승인된 규칙 파일이 없다 (`~/.clew/profile/rules/`).")
        return 0
    for row in rows:
        agents_str = ", ".join(row["synced_agents"]) or "미반영 (`clew sync` 필요)"
        print(f"- {row['name']}")
        print(f"    반영(explain): {agents_str}")
        print(f"    효과(impact):  {row['impact']}")
        if row["duplicates"]:
            print(f"    중복 후보:     {', '.join(row['duplicates'])}")
    return 0
