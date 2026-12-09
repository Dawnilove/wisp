"""`clew cost`: 에이전트마다 매 턴 고정 비용(관리 구간)을 보인다."""

import argparse
import sys

from clew.core import cost
from clew.core.profile_repo import GitError


def run(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="clew cost").parse_args(argv)
    try:
        costs = cost.turn_costs()
    except FileNotFoundError as error:
        print(f"cost 실패: 파일이 없다 ({error.filename}). `clew init`을 먼저 실행한다.", file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError, GitError) as error:
        print(f"cost 실패: {error}", file=sys.stderr)
        return 1
    for item in costs:
        mark = "" if item["synced"] else " (sync 전)"
        print(
            f"{item['agent']}: 관리 구간 {item['region_bytes']}바이트 ≈ {item['region_tokens']}토큰"
            f" · 파일 전체 {item['file_bytes']}바이트 ≈ {item['file_tokens']}토큰{mark}"
        )
    total = sum(item["region_tokens"] for item in costs)
    print(f"합계 (관리 구간): 약 {total}토큰/턴 (근사: ASCII 4자 = 1토큰, 그 밖 1자 = 1토큰)")
    for line in cost.size_warnings(costs):
        print(line)
    return 0
