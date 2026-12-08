"""`wisp approve <id>`: 미리보기 → 확인 → 적용 · 커밋 · sync."""

import argparse
import sys

from wisp.commands.init import confirm_human
from wisp.commands.pending import count, prune_signals, start
from wisp.core import approval, lock, pending, proposal
from wisp.core.profile_repo import GitError


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp approve")
    parser.add_argument("id")
    args = parser.parse_args(argv)
    if not start():
        return 1
    try:
        with lock.held():
            # 저장된 preview는 읽지 않는다. 승인은 payload를 적용하므로 보여 주는 것도 payload에서 만든다.
            payload = pending.load(args.id).get("payload")
            preview = proposal.render_preview(payload)
            print(preview)
            if not confirm_human(f"wisp approve {args.id}", preview):
                print("취소했다. 바꾼 것이 없다.")
                return 1
            prune_signals()
            changed = approval.approve(args.id, payload)
    except lock.Busy as error:
        print(error, file=sys.stderr)
        return 1
    except approval.CommittedNotSynced as error:
        # 승인은 끝났다. 다시 `approve`하지 않게 실패와 다른 문구를 쓴다.
        # 카운터는 커밋 수를 센다. 반영은 `sync`로 다시 한다.
        count("approve")
        print(error, file=sys.stderr)
        return 1
    except FileNotFoundError as error:
        print(f"없는 id이거나 파일이 없다: {error.filename}", file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError, GitError) as error:
        print(f"approve 실패: {error}", file=sys.stderr)
        if "index.lock" in str(error):
            print("profile의 다른 git 작업이 끝난 뒤 다시 실행한다.", file=sys.stderr)
        return 1
    count("approve")
    for path in changed:
        print(f"반영: {path}")
    if not changed:
        print("커밋했다. 바뀐 에이전트 파일은 없다.")
    return 0
