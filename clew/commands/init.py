"""`clew init`: 미리보기 → 승인 → 설치 (원칙 6)."""

import argparse
import sys
from pathlib import Path

from clew.commands.confirm_window import DEFAULT_TIMEOUT_S, ask_in_window
from clew.commands.doctor import print_other_hooks
from clew.core import adapters, datastore, doctor, install, legacy, profile_repo, state, sync
from clew.core.atomic import display_path
from clew.core.paths import AGENTS, ORCA_ROLES, agent_global_file, profile_dir, runtime_file, state_file
from clew.core.status import collection_text


def confirm(assume_yes: bool) -> bool:
    if assume_yes:
        return True
    try:
        return input("진행할까? [y/N] ").strip().lower() == "y"
    except EOFError:
        return False


def _announce_window() -> None:
    print(f"확인 창을 열었다. 사람이 최대 {DEFAULT_TIMEOUT_S}초 안에 `승인` 또는 `취소`를 누른다.", file=sys.stderr)


def confirm_human(title: str, body: str) -> bool:
    """사람의 확인: 대화형 터미널의 `y` 또는 확인 창의 `승인`. 파이프의 `y`는 받지 않는다.

    에이전트가 파이프로 대신 승인하지 못하게 한다.
    """
    # isatty를 먼저 본다. 닫히지 않는 파이프에서 input()이 영원히 기다리지 않게 한다.
    if not sys.stdin.isatty():
        _announce_window()
        answer = ask_in_window(title, body)
        if answer is None:
            print("대화형 터미널이 아니라 진행하지 않는다. 사람이 PowerShell · cmd에서 직접 실행한다.")
        return bool(answer)
    try:
        return input("진행할까? [y/N] ").strip().lower() == "y"
    except EOFError:  # Windows의 `NUL`은 isatty가 참이라 여기서 막는다.
        return False


def ask_consent(notice: str) -> str | None:
    """`yes` · `no`. 사람의 답을 받지 못했으면(창을 못 열었다 · 취소 · EOF) None."""
    # 에이전트가 파이프로 대신 동의하지 못하게 한다 (E5). isatty를 먼저 봐서 input()에서 멈추지 않는다.
    if not sys.stdin.isatty():
        _announce_window()
        # 창의 `취소`는 기록하지 않으므로 거부 기록 방법을 창 본문에 적는다.
        answer = ask_in_window("clew 수집 동의", f"{notice}\n\n거부 기록: `clew privacy consent --no`")
        if answer is None:
            print("대화형 터미널이 아니라 동의를 기록하지 않는다. "
                  "사람이 PowerShell · cmd에서 `clew privacy consent`를 직접 실행한다.")
        # 창의 `취소`는 거부 기록이 아니라 "답 없음"이다. 기록을 바꾸지 않는다.
        return "yes" if answer else None
    try:
        answer = input("동의할까? [y/N] ")
    except EOFError:  # Windows의 `NUL`은 isatty가 참이라 여기서 막는다.
        return None
    return "yes" if answer.strip().lower() == "y" else "no"


def record_consent(value: str) -> None:
    state.set_consent(value)
    print(f"동의: {datastore.consent_text()}")
    print(f"수집: {collection_text()}")


def _offer_consent(assume_yes: bool) -> None:
    if state.read_consent() is not None:
        return
    # `--yes`는 설치 승인이지 수집 동의가 아니다 (J13).
    if assume_yes:
        print("수집은 꺼져 있다. 켜기: clew privacy consent")
        return
    notice = datastore.consent_notice()
    print(notice)
    value = ask_consent(notice)
    if value is None:
        print("수집은 꺼져 있다. 켜기: clew privacy consent")
        return
    try:
        record_consent(value)
    except OSError as error:
        # 설치는 끝났다. 설치 실패로 바꾸지 않는다.
        print(f"동의를 기록하지 못했다: {error}. 다시 하기: clew privacy consent", file=sys.stderr)


def _names(text: str) -> list[str]:
    return [name for name in text.replace(",", " ").split() if name]


def _print_extras(agents: list[str], with_extras: list[str], without_extras: list[str]) -> None:
    """선택 기능 줄. 승인 전이라 `profile.json`은 쓰지 않고 지금 상태에서 계산만 한다."""
    wanted = profile_repo.next_extras(with_extras, without_extras)
    language = install.profile_language()
    installed, skipped = install.split_extras(wanted, agents, language)
    if with_extras or without_extras:
        print(f"  * 선택 기능 변경: profile.json의 extras = [{', '.join(wanted)}]")
    for name in installed:
        print(f"  - 선택 기능 {name} ({_extra_target(name, agents)})")
    for name, reason in skipped:
        if not install.is_quiet_skip(name, agents, language):
            print(f"  - 선택 기능 {name}: 건너뜀 ({reason})")
    for name in without_extras:
        print(f"  - 선택 기능 {name}: 끈다 ({'clew 훅 항목' if name in adapters.EXTRA_HOOKS else 'clew 표시가 있는 파일'}을 지운다)")


def _extra_target(name: str, agents: list[str]) -> str:
    """미리보기에 보일 쓰기 대상 (원칙 6)."""
    hook = adapters.EXTRA_HOOKS.get(name)
    if hook:
        note = adapters.EXTRA_COST_NOTES.get(name)
        return f"{hook.agent} {hook.event} 훅" + (f". {note}" if note else "")
    if name == "codex-rules":
        return f"{adapters.rules_target()}. 확인만 더하는 규칙 4개"
    if name == "clew-sh":
        return "관리 구간(`<!-- BEGIN CLEW -->`)에 초압축 `clew-sh` MCP 규칙 5줄 추가"
    return ", ".join(f"{install.agent_def_folder(agent)}에 정의 {len(install.agent_def_names(agent))}개" for agent in agents)


def _parse_role_overrides(items: list[str]) -> dict[str, str]:
    """`--role "역할=값"` 목록을 파싱하고 검증한다."""
    parsed: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"--role 형식은 '역할=값'이어야 한다: {item}")
        role, value = item.split("=", 1)
        parsed[role.strip()] = value.strip()
    if parsed:
        profile_repo.check_orca_roles(parsed)
    return parsed


def _plan_orca_roles(
    main_agent: str | None, overrides: dict[str, str], agents: list[str],
) -> dict[str, str] | None:
    if main_agent is None and not overrides:
        return None
    if main_agent is not None:
        roles = profile_repo.build_roles_for_main(main_agent, agents)
    elif (profile_dir() / "profile.json").exists():
        existing = (profile_repo.read_profile().get("orca") or {}).get("roles") or {}
        roles = dict(existing)
    else:
        roles = {}
    roles.update(overrides)
    return profile_repo.check_orca_roles(roles)


def _print_roles(roles: dict[str, str], header: str) -> None:
    print(header)
    for role in ORCA_ROLES:
        if role in roles:
            print(f"    - {role}: {roles[role]}")


def _adjust_roles_interactively(roles: dict[str, str]) -> dict[str, str]:
    """대화형 터미널에서 5개 역할 배정표를 선택적으로 세부 조정한다."""
    try:
        answer = input("배정표를 세부 조정할까? [y/N] ").strip().lower()
    except EOFError:
        return roles
    if answer != "y":
        return roles
    updated = dict(roles)
    print("각 역할의 새 값을 입력한다 (그대로 두려면 Enter).")
    for role in ORCA_ROLES:
        current = updated.get(role, "")
        while True:
            try:
                raw = input(f"  {role} [{current}]: ")
            except EOFError:
                return updated
            value = raw.strip()
            if not value:
                break
            try:
                profile_repo.check_orca_roles({role: value})
            except ValueError as error:
                print(f"  잘못된 값: {error}", file=sys.stderr)
                continue
            updated[role] = value
            break
    _print_roles(updated, "조정된 orca 역할 배정표:")
    return updated


def _print_preview(
    agents: list[str], added: list[str], orca: bool = False, vault: str | None = None,
    with_extras: list[str] = (), without_extras: list[str] = (),
    orca_roles: dict[str, str] | None = None,
) -> None:
    print("clew가 아래를 만들거나 바꾼다.")
    if orca or vault:
        print("  * orca 설정 변경: profile.json의 orca 키" + (f" (vault = {vault})" if vault else ""))
    if orca_roles:
        _print_roles(orca_roles, "  * orca 역할 배정표 (profile.json의 orca.roles):")
    _print_extras(agents, list(with_extras), list(without_extras))
    print(f"  - {profile_dir()} (로컬 git)")
    print(f"  - {runtime_file()}")
    print(f"  - {state_file()} (신호의 프로젝트 해시용 salt)")
    print(f"  - {install.shim_file()}")
    print(f"  - {install.run_file()}")
    print(f"  - 사용자 PATH에 {install.shim_file().parent} 추가")
    for agent in agents:
        print(f"  - {display_path(agent_global_file(agent))} (CLEW 관리 구간만)")
    for path, _ in install.hook_targets(agents):
        print(f"  - {display_path(path)} (clew 훅 항목만)")
    for folder, _ in install.skill_targets(agents):
        print(f"  - {display_path(folder)} (evolve 스킬)")
    if vault:
        print(f"  - {display_path(Path(vault) / 'AGENTS.md')} (CLEW 관리 구간만)")
    if added:
        print(f"  agents에 추가: {', '.join(added)}")
    if not agents:
        print("  (설정 폴더가 있는 에이전트가 없다)")
    print("Orca Claude 채팅은 새로 시작하는 세션부터 훅이 돈다 (Orca가 `~/.claude` 설정을 복사한다)")


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew init")
    parser.add_argument("--yes", action="store_true", help="묻지 않고 진행한다")
    parser.add_argument("--orca", action="store_true", help="profile.json에 orca 키를 켠다 (전역 파일에 Orca 협업 조각)")
    parser.add_argument("--orca-vault", metavar="경로", help="Orca 볼트 폴더. `--orca`를 포함한다")
    parser.add_argument("--main-agent", choices=AGENTS,
                        help="멀티 에이전트 메인 에이전트. `--orca`를 포함하고 5개 역할 배정표를 자동 작성한다")
    parser.add_argument("--role", dest="role_overrides", action="append", default=[], metavar="역할=값",
                        help="orca.roles의 특정 역할을 덮어쓴다 (예: --role \"화면 검증=Codex\"). 여러 번 써도 된다")
    parser.add_argument("--with", dest="with_extras", type=_names, action="extend", default=[], metavar="이름,…",
                        help=f"선택 기능을 켠다 ({', '.join(adapters.EXTRA_NAMES)}). 여러 번 써도 된다")
    parser.add_argument("--without", dest="without_extras", type=_names, action="extend", default=[], metavar="이름,…",
                        help="선택 기능을 끈다 (훅 항목을 지운다). 여러 번 써도 된다")
    args = parser.parse_args(argv)

    problem = doctor.python_problem() or doctor.git_problem()
    if problem:
        print(f"설치를 시작하지 않는다: {problem}", file=sys.stderr)
        return 1
    legacy_files = legacy.find_legacy(args.orca_vault)
    if legacy_files:
        print(legacy.format_error(legacy_files), file=sys.stderr)
        return 1
    warnings: list[str] = []
    try:
        if args.orca_vault is not None:
            profile_repo.check_vault_dir(args.orca_vault)  # 미리보기 · 승인 전에 거부한다
        role_overrides = _parse_role_overrides(args.role_overrides)
        profile_repo.check_extra_names(args.with_extras + args.without_extras)
        if set(args.with_extras) & set(args.without_extras):
            raise ValueError("--with와 --without에 같은 이름이 있다")
        agents, added = install.planned_agents()
        planned_roles = _plan_orca_roles(args.main_agent, role_overrides, agents)
        orca_enabled = args.orca or args.main_agent is not None or bool(role_overrides)
        _print_preview(agents, added, orca_enabled, args.orca_vault, args.with_extras, args.without_extras, planned_roles)
        if args.main_agent is not None and not args.yes and sys.stdin.isatty() and planned_roles is not None:
            planned_roles = _adjust_roles_interactively(planned_roles)
        if not confirm(args.yes):
            print("취소했다. 바꾼 것이 없다.")
            return 1
        changed, _ = install.install(
            agents, orca_enabled, args.orca_vault, args.with_extras, args.without_extras, warnings=warnings
        )
        if planned_roles is not None:
            profile_repo.set_orca_roles(planned_roles)
            for path in sync.sync_all():
                if path not in changed:
                    changed.append(path)
        for path in changed:
            print(f"썼다: {path}")
        for warning in warnings:
            print(f"경고: {warning}")
        if args.orca_vault is not None:
            print("안내: 볼트 안의 Claude도 이 양식을 받게 하려면 볼트 `CLAUDE.md`에 `@AGENTS.md` 한 줄을 직접 넣는다 (clew는 그 파일을 쓰지 않는다).")
            print("안내: 백업 `.AGENTS.md.clew-bak`이 볼트 안에 생긴다. 볼트가 git · 동기화 폴더면 `.*.clew-bak`을 무시 목록에 넣는다.")
        if planned_roles is not None:
            print("배정표는 ~/.clew/profile/profile.json의 orca.roles 또는 `clew init --main-agent ... --role ...`로 언제든 바꿀 수 있다.")
    except (OSError, ValueError, RuntimeError) as error:
        for warning in warnings:
            print(f"경고: {warning}")
        print(f"설치 실패: {error}", file=sys.stderr)
        print("원인을 고친 뒤 `clew init`을 다시 실행한다 (다시 실행해도 결과는 같다).", file=sys.stderr)
        return 1

    try:
        install.add_to_path()
        print("설치 끝. 새 터미널에서 `clew doctor`를 실행한다.")
    except OSError as error:
        # `py -3 -m clew`는 저장소 밖에서 import가 안 된다. shim 전체 경로를 알려 준다.
        print(f"PATH에 추가하지 못했다: {error}")
        print(f'이렇게 실행한다: "{install.shim_file()}" doctor')
    try:
        user_path = install.read_user_path()[0]
    except OSError:
        user_path = None
    shadow = install.shadowing_clew_command(user_path)
    if shadow is not None:
        print(f"경고: PATH 앞쪽에 다른 clew 명령이 있다: {shadow} (새 터미널에서 이 명령이 먼저 실행될 수 있다)")
    print_other_hooks()
    _offer_consent(args.yes)
    if state.read_pause():
        print("주의: 수집이 멈춤 상태다. 다시 켜기: clew privacy resume")
    return 0
