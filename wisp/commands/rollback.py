"""`wisp rollback`: 확인을 받고 최근 승인 1건을 되돌린다 (원칙 6)."""

import argparse
import sys

from wisp.commands.init import confirm_human
from wisp.commands.pending import start
from wisp.core import lock
from wisp.core.approval import CommittedNotSynced
from wisp.core.profile_repo import GitError
from wisp.core.rollback import last_approval, rollback


def run(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="wisp rollback").parse_args(argv)
    # 잠금 전에 본다. profile이 없으면 잠금 파일을 만들지 않고 할 일을 알린다.
    if not start():
        return 1
    try:
        with lock.held():
            approval = last_approval()
            summary = f"되돌릴 승인: {approval[1]}"
            print(summary)
            if not confirm_human("wisp rollback", summary):
                print("취소했다. 바꾼 것이 없다.")
                return 1
            # 확인한 승인을 그대로 넘긴다. 사용자가 직접 git을 써도 본 것 = 되돌린 것이다.
            subject, changed = rollback(approval)
    except lock.Busy as error:
        print(error, file=sys.stderr)
        return 1
    except CommittedNotSynced as error:
        # 되돌림은 끝났다. 다시 `rollback`하면 그 앞의 승인까지 되돌린다.
        print(f"되돌림은 끝났다. 다시 `rollback`하지 않는다.\n{error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, GitError) as error:
        print(f"rollback 실패: {error}", file=sys.stderr)
        return 1
    print(f"되돌림: {subject}")
    for path in changed:
        print(f"갱신: {path}")
    return 0
