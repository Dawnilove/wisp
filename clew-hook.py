import os

try:
    from clew.hook import main

    main()
except BaseException:
    pass  # 훅은 에이전트를 막지 않는다
os._exit(0)
