"""`clew mcp print|apply|remove <카탈로그>`: MCP 설정 조각 출력 및 공식 CLI 위임 적용 · 제거."""

import argparse
import sys
from pathlib import Path

from clew.commands.init import confirm_human
from clew.core import mcp


def _print_catalog(args: argparse.Namespace) -> int:
    servers = mcp.load_catalog(Path(args.catalog))
    print(mcp.render_catalog(servers, agent=args.agent))
    return 0


def _apply_catalog(args: argparse.Namespace) -> int:
    servers = mcp.load_catalog(Path(args.catalog))
    warnings: list[str] = []
    commands = mcp.build_apply_commands(servers, agent=args.agent, warnings=warnings)
    return _run_official(args, commands, warnings, "clew MCP 공식 CLI 적용")


def _remove_catalog(args: argparse.Namespace) -> int:
    servers = mcp.load_catalog(Path(args.catalog), check_secrets=False)
    warnings: list[str] = []
    commands = mcp.build_remove_commands(servers, agent=args.agent, warnings=warnings)
    return _run_official(args, commands, warnings, "clew MCP 공식 CLI 제거")


def _run_official(args: argparse.Namespace, commands: list[list[str]], warnings: list[str], title: str) -> int:
    """명령을 미리 보이고, `--dry-run`이 아니면 사람 승인 뒤 실행한다."""
    print("실행할 공식 CLI 명령:")
    for argv in commands:
        print(f"  - {mcp.format_command(argv)}")
    for warning in warnings:
        print(f"경고: {warning}")

    if not commands:
        print("실행할 명령이 없다.")
        return 0

    if args.dry_run:
        return 0

    body_lines = [f"카탈로그: {args.catalog}", "", "실행할 명령:"]
    body_lines.extend(f"- {mcp.format_command(argv)}" for argv in commands)
    if warnings:
        body_lines.append("")
        body_lines.extend(f"경고: {w}" for w in warnings)
    body = "\n".join(body_lines)

    if not confirm_human(title, body):
        print("취소했다. 실행한 명령이 없다.")
        return 1

    results = mcp.apply_catalog(commands)
    failed = 0
    for res in results:
        cmd_text = mcp.format_command(res.argv)
        if res.returncode == 0:
            print(f"성공: {cmd_text}")
        else:
            failed += 1
            detail = f" ({res.stderr.strip()})" if res.stderr.strip() else ""
            print(f"실패({res.returncode}): {cmd_text}{detail}", file=sys.stderr)
    return 0 if failed == 0 else 1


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

    cmd_apply = actions.add_parser(
        "apply",
        help=".mcp.json 카탈로그를 검사해 공식 CLI(claude/codex)로 적용한다 (사람 승인 필요)",
    )
    cmd_apply.add_argument("catalog", help="읽을 .mcp.json 카탈로그 파일 경로")
    cmd_apply.add_argument(
        "--agent",
        choices=mcp.APPLY_AGENTS,
        default=None,
        help="특정 에이전트만 적용 (미지정 시 claude, codex 모두 적용)",
    )
    cmd_apply.add_argument(
        "--dry-run",
        action="store_true",
        help="실행할 공식 CLI 명령만 출력하고 실행하지 않는다",
    )
    cmd_apply.set_defaults(handler=_apply_catalog)

    cmd_remove = actions.add_parser(
        "remove",
        help="카탈로그의 서버 이름을 공식 CLI(claude/codex)로 제거한다 (apply의 원복, 사람 승인 필요)",
    )
    cmd_remove.add_argument("catalog", help="apply에 쓴 .mcp.json 카탈로그 파일 경로")
    cmd_remove.add_argument(
        "--agent",
        choices=mcp.APPLY_AGENTS,
        default=None,
        help="특정 에이전트에서만 제거 (미지정 시 claude, codex 모두)",
    )
    cmd_remove.add_argument(
        "--dry-run",
        action="store_true",
        help="실행할 공식 CLI 명령만 출력하고 실행하지 않는다",
    )
    cmd_remove.set_defaults(handler=_remove_catalog)

    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except mcp.McpError as error:
        print(f"mcp {args.action} 실패: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"mcp {args.action} 실패: {error}", file=sys.stderr)
        return 1
