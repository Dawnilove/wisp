"""`wisp privacy pause | resume | consent | show | wipe`."""

import argparse
import sys

from wisp.commands.init import ask_consent, confirm, record_consent
from wisp.core import datastore, state
from wisp.core.status import collection_text


def _pause(args: argparse.Namespace) -> int:
    state.set_pause(True)
    print("수집 멈춤. 다시 켜기: wisp privacy resume")
    return 0


def _resume(args: argparse.Namespace) -> int:
    state.set_pause(False)
    print(f"수집: {collection_text()}")
    return 0


def _consent(args: argparse.Namespace) -> int:
    notice = datastore.consent_notice()
    print(notice)
    value = "no" if args.no else ask_consent(notice)
    if value is None:
        print("취소했다. 바꾼 것이 없다.")
        return 1
    record_consent(value)
    return 0


def _show(args: argparse.Namespace) -> int:
    print("\n".join(datastore.show()))
    return 0


def _wipe(args: argparse.Namespace) -> int:
    print("지울 파일 수")
    for name, files in datastore.wipe_plan():
        print(f"  {name}: {len(files)}개")
    if not confirm(args.yes):
        print("취소했다. 바꾼 것이 없다.")
        return 1
    removed, errors = datastore.wipe()
    for name, count in removed:
        print(f"지움: {name} {count}개")
    print("salt: 새 값으로 바꿨다")
    print("남김: profile/ · consent · pause")
    for message in errors:
        print(message, file=sys.stderr)
    return 1 if errors else 0


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="wisp privacy")
    actions = parser.add_subparsers(dest="action", required=True)
    for name, handler in (("pause", _pause), ("resume", _resume), ("show", _show)):
        actions.add_parser(name).set_defaults(handler=handler)
    consent = actions.add_parser("consent")
    consent.add_argument("--no", action="store_true", help="거부를 기록한다")
    consent.set_defaults(handler=_consent)
    wipe = actions.add_parser("wipe")
    wipe.add_argument("--yes", action="store_true", help="묻지 않고 지운다")
    wipe.set_defaults(handler=_wipe)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except OSError as error:
        print(f"privacy {args.action} 실패: {error}", file=sys.stderr)
        return 1
