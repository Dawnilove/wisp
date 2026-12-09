"""`clew reject <id>`: 제안을 큐에서 지운다. 커밋하지 않는다."""

import argparse
import sys

from clew.commands.init import confirm_human
from clew.commands.pending import count, prune_signals, shown, start
from clew.core import lock, pending


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew reject")
    parser.add_argument("id")
    args = parser.parse_args(argv)
    if not start():
        return 1
    try:
        with lock.held():
            entry = pending.load_for_reject(args.id)
            summary = "읽을 수 없는 제안 파일이다. 지운다." if entry is None else shown(entry, "summary")
            print(summary)
            if not confirm_human(f"clew reject {args.id}", summary):
                print("취소했다. 바꾼 것이 없다.")
                return 1
            prune_signals()
            pending.delete(args.id)
    except lock.Busy as error:
        print(error, file=sys.stderr)
        return 1
    except FileNotFoundError:
        print(f"없는 id다: {args.id}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"reject 실패: {error}", file=sys.stderr)
        return 1
    count("reject")
    print(f"거절: {args.id}")
    return 0
