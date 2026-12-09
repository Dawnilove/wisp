"""`clew mcp print <카탈로그>`: 출력 전용 MCP 설정 조각 생성 (설정 파일 읽기·쓰기 0곳)."""

import argparse
import sys
from pathlib import Path

from clew.core import mcp


def _print_catalog(args: argparse.Namespace) -> int:
    servers = mcp.load_catalog(Path(args.catalog))
    print(mcp.render_catalog(servers, agent=args.agent))
    return 0


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew mcp")
    actions = parser.add_subparsers(dest="action", required=True)
    cmd_print = actions.add_parser(
        "print",
        help=".mcp.json 카탈로그를 검사해 에이전트별 설정 조각을 출력한다 (파일 쓰기 없음)",
    )
    cmd_print.add_argument("catalog", help="읽을 .mcp.json 카탈로그 파일 경로")
    cmd_print.add_argument(
        "--agent",
        choices=mcp.AGENTS,
        default=None,
        help="특정 에이전트 조각만 출력 (미지정 시 3종 모두 출력)",
    )
    cmd_print.set_defaults(handler=_print_catalog)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except mcp.McpError as error:
        print(f"mcp print 실패: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"mcp print 실패: {error}", file=sys.stderr)
        return 1
