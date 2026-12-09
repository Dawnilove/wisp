"""`clew project list|show|add|remove|path`: 프로젝트(레포)별 모듈형 규칙 관리."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from clew.commands.init import confirm_human
from clew.core import project_rules


def _resolve_cwd(raw: str | None) -> Path | None:
    return Path(raw) if raw is not None else None


def _cmd_list(args: argparse.Namespace) -> int:
    cwd = _resolve_cwd(args.cwd)
    names = project_rules.list_rules(cwd)
    if not names:
        print("등록된 프로젝트 규칙이 없다.")
        return 0
    approved = {name for name, _ in project_rules.approved_rules(cwd)}
    for name in names:
        # 직접 쓴 파일 · 변조 · 상한 초과는 주입되지 않는다. `clew project add`로 다시 승인한다.
        print(name if name in approved else f"{name} (미승인 · 주입 안 함)")
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    content = project_rules.read_rule(args.name, _resolve_cwd(args.cwd))
    print(content, end="" if content.endswith("\n") else "\n")
    return 0


def _cmd_add(args: argparse.Namespace) -> int:
    cwd = _resolve_cwd(args.cwd)
    slug = project_rules.validate_slug(args.name)
    content = project_rules.validate_body(args.text)
    target = project_rules.project_rules_dir(cwd) / f"{slug}.md"

    preview = "\n".join([
        f"대상 경로: {target}",
        f"규칙 이름: {slug}",
        "내용:",
        content.rstrip("\n"),
    ])
    print("아래 프로젝트 규칙을 저장한다.")
    print(preview)
    if not confirm_human("clew 프로젝트 규칙 추가", preview):
        print("취소했다. 바꾼 것이 없다.")
        return 1
    saved = project_rules.add_rule(slug, content, cwd)
    print(f"저장했다: {saved}")
    return 0


def _cmd_remove(args: argparse.Namespace) -> int:
    cwd = _resolve_cwd(args.cwd)
    slug = project_rules.validate_slug(args.name)
    existing = project_rules.read_rule(slug, cwd)
    target = project_rules.project_rules_dir(cwd) / f"{slug}.md"

    preview = "\n".join([
        f"삭제 대상: {target}",
        f"규칙 이름: {slug}",
        "현재 내용:",
        existing.rstrip("\n"),
    ])
    print("아래 프로젝트 규칙을 삭제한다.")
    print(preview)
    if not confirm_human("clew 프로젝트 규칙 삭제", preview):
        print("취소했다. 바꾼 것이 없다.")
        return 1
    removed = project_rules.remove_rule(slug, cwd)
    print(f"삭제했다: {removed}")
    return 0


def _cmd_path(args: argparse.Namespace) -> int:
    print(project_rules.project_rules_dir(_resolve_cwd(args.cwd)))
    return 0


def _add_cwd_option(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--cwd",
        default=None,
        metavar="폴더",
        help="대상 프로젝트 폴더 경로 (기본: 현재 작업 폴더)",
    )


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew project")
    actions = parser.add_subparsers(dest="action", required=True)

    cmd_list = actions.add_parser("list", help="현재 프로젝트의 모듈형 규칙 목록을 출력한다")
    _add_cwd_option(cmd_list)
    cmd_list.set_defaults(handler=_cmd_list)

    cmd_show = actions.add_parser("show", help="지정한 프로젝트 규칙 본문을 출력한다")
    cmd_show.add_argument("name", help="규칙 이름 (영소문자 · 숫자 · 하이픈)")
    _add_cwd_option(cmd_show)
    cmd_show.set_defaults(handler=_cmd_show)

    cmd_add = actions.add_parser("add", help="프로젝트 규칙을 미리보기 · 사람 승인 후 저장한다")
    cmd_add.add_argument("name", help="규칙 이름 (영소문자 · 숫자 · 하이픈)")
    cmd_add.add_argument("text", help="규칙 본문")
    _add_cwd_option(cmd_add)
    cmd_add.set_defaults(handler=_cmd_add)

    cmd_remove = actions.add_parser("remove", help="프로젝트 규칙을 사람 승인 후 삭제한다")
    cmd_remove.add_argument("name", help="삭제할 규칙 이름")
    _add_cwd_option(cmd_remove)
    cmd_remove.set_defaults(handler=_cmd_remove)

    cmd_path = actions.add_parser("path", help="현재 프로젝트의 격리 규칙 폴더 경로를 출력한다")
    _add_cwd_option(cmd_path)
    cmd_path.set_defaults(handler=_cmd_path)

    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (FileNotFoundError, ValueError, OSError) as error:
        print(f"project {args.action} 실패: {error}", file=sys.stderr)
        return 1
