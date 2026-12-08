"""`wisp evolve --prepare | --submit <파일>`: `/evolve` 스킬이 부르는 보조 명령."""

import argparse
import sys
from pathlib import Path

from wisp.commands.pending import prune_signals, start
from wisp.core import evolve, pending
from wisp.core.paths import AGENTS
from wisp.core.profile_repo import GitError


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp evolve")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true", help="지시문과 입력을 출력한다")
    mode.add_argument("--submit", metavar="파일", help="pending/inbox/의 제출 파일을 저장한다")
    parser.add_argument("--agent", required=True, choices=AGENTS)
    args = parser.parse_args(argv)
    if not start():
        return 1
    prune_signals()
    try:
        pending.cleanup()
        if args.prepare:
            print(evolve.prepare(args.agent))
        else:
            print("\n".join(evolve.submit(Path(args.submit), args.agent)))
    except (OSError, ValueError, GitError) as error:
        print(f"evolve 실패: {error}", file=sys.stderr)
        return 1
    return 0
