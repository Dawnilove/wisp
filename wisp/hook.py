"""`python -m wisp.hook <agent> <kind>` 진입점 (wheel 설치용). 예외를 삼키고 0으로 끝낸다."""

import os
import sys


def main() -> None:
    try:
        from wisp.core.hook import main as run_hook

        run_hook(sys.argv[1:])
    except BaseException:
        pass  # 훅은 에이전트를 막지 않는다
    os._exit(0)


if __name__ == "__main__":
    main()
