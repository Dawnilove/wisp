"""`wisp status`: 제안 건수 · 승인 규칙 수 · 마지막 신호 · 수집 상태 1줄. 읽기만 한다."""

import argparse
import sys

from wisp.core import status


def run(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="wisp status").parse_args(argv)
    try:
        line = status.status_line()
    except (OSError, ValueError, RecursionError) as error:
        print(f"status 실패: {error}", file=sys.stderr)
        return 1
    print(line)
    return 0
