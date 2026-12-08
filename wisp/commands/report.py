"""`wisp report [--weeks N]`: 주간 교정 · 승인 수와 매 턴 고정 토큰."""

import argparse
import sys

from wisp.core import cost, stats


def _line(week: str, counts: dict) -> str:
    rejected, edited = counts["reject"], counts["edit"]
    return (
        f"wisp 주간 보고 {week}: 교정 {rejected + edited}건 (거절 {rejected} · 수정 {edited})"
        f" · 승인 {counts['approve']}건"
    )


def _token_part() -> str:
    # 토큰은 덧붙이는 값이다. 계산이 실패해도 보고는 낸다.
    try:
        total = sum(row["region_tokens"] for row in cost.turn_costs())
    except (OSError, ValueError, RuntimeError):
        return ""
    return f" · 매 턴 고정 약 {total}토큰"


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp report")
    parser.add_argument("--weeks", type=int, default=1, choices=range(1, stats.WEEKS_KEPT + 1), metavar="N")
    args = parser.parse_args(argv)
    try:
        rows = stats.read(args.weeks)
    except OSError as error:
        print(f"경고: 주간 카운터를 읽지 못했다: {error}", file=sys.stderr)
        rows = stats.zero(args.weeks)
    current, *earlier = rows
    print(_line(*current) + _token_part())
    for row in earlier:
        print(_line(*row))
    return 0
