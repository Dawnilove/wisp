import os
import sys

try:
    from wisp.core.hook import main
    main(sys.argv[1:])
except BaseException:
    pass  # 훅은 에이전트를 막지 않는다
os._exit(0)
