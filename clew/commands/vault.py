"""`clew vault search <질의> [--limit N] [--no-sync]` · `clew vault reindex`: 볼트 읽기 전용 검색."""

from __future__ import annotations

import argparse
import sqlite3
import sys

from clew.core import vault_search


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("1 이상의 정수여야 한다.")
    return parsed


def _search(args: argparse.Namespace) -> int:
    query = " ".join(args.query).strip()
    if not query:
        print("검색 질의가 비어 있다.", file=sys.stderr)
        return 1
    hits = vault_search.search(query, limit=args.limit, sync=not args.no_sync)
    if not hits:
        print(f"검색 결과 없음: {query}")
        return 0
    for hit in hits:
        print(f"{hit.rel_path}  {hit.title}")
        if hit.snippet:
            print(f"  {hit.snippet}")
    return 0


def _reindex(_args: argparse.Namespace) -> int:
    stats = vault_search.reindex()
    print(f"볼트 인덱스를 다시 만들었다: {stats.total}개 문서")
    return 0


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew vault")
    actions = parser.add_subparsers(dest="action", required=True)

    cmd_search = actions.add_parser(
        "search",
        help="볼트(wiki · project · archive) 문서를 증분 인덱싱 후 검색한다",
    )
    cmd_search.add_argument("query", nargs="+", help="검색 질의")
    cmd_search.add_argument(
        "--limit",
        type=_positive_int,
        default=10,
        help="최대 출력 결과 수 (기본 10)",
    )
    cmd_search.add_argument(
        "--no-sync",
        action="store_true",
        help="볼트 스캔 없이 기존 인덱스만 검색한다 (인덱스가 없으면 처음 1번은 만든다)",
    )
    cmd_search.set_defaults(handler=_search)

    cmd_reindex = actions.add_parser(
        "reindex",
        help="볼트 파생 인덱스를 강제로 처음부터 다시 만든다",
    )
    cmd_reindex.set_defaults(handler=_reindex)

    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except FileNotFoundError as error:
        print(
            f"vault {args.action} 실패: {error} (profile이 없으면 `clew init`을 먼저 실행한다)",
            file=sys.stderr,
        )
        return 1
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"vault {args.action} 실패: {error}", file=sys.stderr)
        return 1
