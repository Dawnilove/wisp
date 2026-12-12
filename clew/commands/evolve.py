"""`clew evolve --prepare | --submit <파일> | --auto`: 규칙 진화 보조·자동 제안 명령."""

import argparse
import sys
from pathlib import Path

from clew.commands.pending import prune_signals, start
from clew.core import evolve, lock, pending
from clew.core.paths import AGENTS
from clew.core.profile_repo import GitError


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew evolve")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true", help="지시문과 입력을 출력한다")
    mode.add_argument("--submit", metavar="파일", help="pending/inbox/의 제출 파일을 저장한다")
    mode.add_argument("--auto", action="store_true", help="최근 14일 로컬 신호에서 규칙 제안을 자동 생성한다")
    parser.add_argument("--agent", choices=AGENTS)
    args = parser.parse_args(argv)
    if not args.auto and not args.agent:
        parser.error("--prepare / --submit에는 --agent가 필요하다.")
    if not start():
        return 1
    prune_signals()
    try:
        if args.auto:
            with lock.held():
                pending.cleanup()
                agents = [args.agent] if args.agent else None
                print("\n".join(evolve.auto_propose(agents=agents)))
        else:
            pending.cleanup()
            if args.prepare:
                print(evolve.prepare(args.agent))
            else:
                print("\n".join(evolve.submit(Path(args.submit), args.agent)))
    except lock.Busy as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, ValueError, GitError) as error:
        print(f"evolve 실패: {error}", file=sys.stderr)
        return 1
    return 0
