"""`wisp later <id>`: 제안의 알림을 N일 미룬다."""

import argparse
import sys

from wisp.commands.pending import prune_signals, start
from wisp.core import lock, pending


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp later")
    parser.add_argument("id")
    parser.add_argument("--days", type=int, default=1, choices=range(1, pending.SNOOZE_MAX_DAYS + 1),
                        metavar="N", help=f"1 ~ {pending.SNOOZE_MAX_DAYS} (기본 1)")
    args = parser.parse_args(argv)
    if not start():
        return 1
    try:
        # 잠금 밖이면 snooze의 읽기 ~ 쓰기 사이에 승인 · 거절한 제안을 되살린다.
        with lock.held():
            prune_signals()
            until = pending.snooze(args.id, args.days)
    except lock.Busy as error:
        print(error, file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"없는 id다: {args.id}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError) as error:
        print(f"later 실패: {error}", file=sys.stderr)
        return 1
    print(f"나중에: {args.id} ({until}까지 알림 · status 건수에서 뺀다)")
    return 0
