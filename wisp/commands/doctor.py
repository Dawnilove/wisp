"""`wisp doctor`: 문제 · 경고마다 고칠 명령을, 그 뒤에 에이전트별 훅 상태를 출력한다."""

import argparse

from wisp.core import doctor


def print_other_hooks() -> None:
    hooks = doctor.other_hooks()
    if hooks:
        print("안내: 아래 이벤트에 wisp 것이 아닌 훅이 있다. wisp는 고치지 않는다.")
        print("      같은 기능이면 직접 하나를 끈다.")
        for agent, event, command in hooks:
            print(f"  - {agent} {event}: {command}")


def run(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="wisp doctor").parse_args(argv)
    problems, warnings = doctor.diagnose()
    for label, rows in (("문제", problems), ("경고", warnings)):
        for reason, fix in rows:
            print(f"{label}: {reason}\n  고치는 명령: {fix}")
    if not problems:
        print("문제 없음")
    for line in doctor.hook_status():
        print(line)
    for line in doctor.notice_lines():
        print(line)
    for line in doctor.orca_profile_notices():
        print(line)
    print_other_hooks()
    return 1 if problems else 0
