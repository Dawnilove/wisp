"""`clew doctor`: 문제 · 경고마다 고칠 명령을, 그 뒤에 에이전트별 훅 상태를 출력한다."""

import argparse
import re

from clew.core import doctor
from clew.core.i18n import is_en

_HOOK_STATUS_RE = re.compile(r"^(?P<agent>\S+): 훅 (?P<inst>설치됨|없음) · (?P<ver>검증됨|미검증)$")
_PATH_HOOK_RE = re.compile(r"^(?P<path>.+): 훅 (?P<state>설치됨|없음|읽지 못함)(?P<tail> \(정보: Orca가 동기화하지 않는다\))?$")
_NOTICE_RE = re.compile(r"^(?P<agent>\S+): 알림 (?P<how>훅 알림|폴백) · 훅 (?P<fired>.+)$")
_NOTICE_ERR_RE = re.compile(r"^(?P<agent>\S+): 훅 상태를 읽지 못했다: (?P<err>.+)$")
_PENDING_RE = re.compile(r"^대기 제안 (?P<count>\d+)건$")
_PENDING_ERR_RE = re.compile(r"^대기 제안: 확인하지 못했다: (?P<err>.+)$")
_UNAPPROVED_RULES_RE = re.compile(r"^미승인 프로젝트 규칙 (?P<count>\d+)개가 주입되지 않는다$")

_STATE_EN = {
    "설치됨": "installed",
    "없음": "missing",
    "꺼짐": "off",
    "읽지 못함": "unreadable",
    "검증됨": "verified",
    "미검증": "unverified",
}
_FIRED_EN = {
    "발동": "fired",
    "미발동": "not fired",
    "미검증": "unverified",
    "알 수 없음 (수집 꺼짐)": "unknown (collection off)",
}
_EXACT_REASON_EN = {
    "profile 저장소가 없다": "profile repository not found",
    "profile.json이 없다": "profile.json not found",
    "state.json에 salt가 없다 (훅이 신호를 모두 버린다)": "salt missing in state.json (hooks drop all signals)",
    "동의 기록이 없어 수집하지 않는다": "collection disabled (consent not recorded)",
    "수집이 멈춰 있다": "collection is paused",
    "60일 지난 신호가 있다": "signals older than 60 days exist",
    "git을 실행하지 못했다": "failed to run git",
    "runtime.json이 없다": "runtime.json not found",
    "runtime.json을 읽지 못했다": "failed to read runtime.json",
    "runtime.json에 python 경로가 없다": "python path missing in runtime.json",
}
_EXACT_FIX_EN = {
    "clew pending (큐 명령이 시작할 때 지운다)": "clew pending (queue commands prune old signals on start)",
    "/evolve 또는 clew rollback": "/evolve or clew rollback",
    "clew uninstall을 다시 실행한다": "run `clew uninstall` again",
    "install.cmd를 다시 실행한다": "run install.cmd again",
    "clew project list로 확인 후 clew project add로 다시 승인한다": "check with `clew project list` and re-approve with `clew project add`",
}


def _translate_reason_en(reason: str) -> str:
    if reason in _EXACT_REASON_EN:
        return _EXACT_REASON_EN[reason]
    if reason.startswith("관리 구간이 최신이 아니다: "):
        return "managed block is out of date: " + reason.removeprefix("관리 구간이 최신이 아니다: ")
    if reason.endswith(": clew 훅 항목이 없다"):
        return reason.removesuffix(": clew 훅 항목이 없다") + ": clew hook entry missing"
    if reason.startswith("profile.json이 깨졌다: "):
        return "profile.json is corrupted: " + reason.removeprefix("profile.json이 깨졌다: ")
    if reason.startswith("profile.json 형식이 틀렸다: "):
        return "invalid profile.json format: " + reason.removeprefix("profile.json 형식이 틀렸다: ")
    if m := _UNAPPROVED_RULES_RE.match(reason):
        count = int(m.group("count"))
        noun = "rule is" if count == 1 else "rules are"
        return f"{count} unapproved project {noun} not injected"
    return reason


def _translate_fix_en(fix: str) -> str:
    return _EXACT_FIX_EN.get(fix, fix)


def _translate_hook_line_en(line: str) -> str:
    if m := _HOOK_STATUS_RE.match(line):
        return f"{m.group('agent')}: hooks {_STATE_EN[m.group('inst')]} · {_STATE_EN[m.group('ver')]}"
    if line.startswith("  폴백: "):
        return "  Fallback: check pending proposals with `clew pending`. Codex requires approving hook trust via `/hooks`."
    if line.startswith("claude: 선택 훅 "):
        rest = line.removeprefix("claude: 선택 훅 ")
        for ko, en in (("설치됨", "installed"), ("없음", "missing"), ("꺼짐", "off"), ("건너뜀", "skipped"), ("(미검증)", "(unverified)")):
            rest = rest.replace(ko, en)
        return "claude: optional hooks " + rest
    if line.startswith("선택 파일 "):
        rest = line.removeprefix("선택 파일 ")
        for ko, en in (("설치됨", "installed"), ("없음", "missing"), ("꺼짐", "off"), ("건너뜀", "skipped")):
            rest = rest.replace(ko, en)
        return "optional files " + rest
    if m := _PATH_HOOK_RE.match(line):
        tail = " (info: not synced by Orca)" if m.group("tail") else ""
        return f"{m.group('path')}: hooks {_STATE_EN[m.group('state')]}{tail}"
    return line


def _translate_notice_line_en(line: str) -> str:
    if m := _NOTICE_RE.match(line):
        how = "hook" if m.group("how") == "훅 알림" else "fallback"
        fired = _FIRED_EN.get(m.group("fired"), m.group("fired"))
        return f"{m.group('agent')}: notice {how} · hook {fired}"
    if m := _NOTICE_ERR_RE.match(line):
        return f"{m.group('agent')}: failed to read hook status: {m.group('err')}"
    if m := _PENDING_RE.match(line):
        return f"Pending proposals: {m.group('count')}"
    if m := _PENDING_ERR_RE.match(line):
        return f"Pending proposals: failed to check: {m.group('err')}"
    return line


def _translate_orca_notice_en(line: str) -> str:
    if line.startswith("안내: 아직 clew 훅이 없는 Orca 프로필이 있다: "):
        return "Note: Orca profiles without clew hooks yet: " + line.removeprefix("안내: 아직 clew 훅이 없는 Orca 프로필이 있다: ")
    if line == "      Orca 세션을 새로 시작한다.":
        return "      Start a new Orca session."
    return line


def print_other_hooks() -> None:
    hooks = doctor.other_hooks()
    if hooks:
        if is_en():
            print("Note: Non-clew hooks exist on the events below. clew will not modify them.")
            print("      Disable one manually if they duplicate functionality.")
        else:
            print("안내: 아래 이벤트에 clew 것이 아닌 훅이 있다. clew는 고치지 않는다.")
            print("      같은 기능이면 직접 하나를 끈다.")
        for agent, event, command in hooks:
            print(f"  - {agent} {event}: {command}")


def run(argv: list[str]) -> int:
    argparse.ArgumentParser(prog="clew doctor").parse_args(argv)
    en = is_en()
    problems, warnings = doctor.diagnose()
    if en:
        for label, rows in (("Issue", problems), ("Warning", warnings)):
            for reason, fix in rows:
                print(f"{label}: {_translate_reason_en(reason)}\n  Fix: {_translate_fix_en(fix)}")
        if not problems:
            print("No issues")
        for line in doctor.hook_status():
            print(_translate_hook_line_en(line))
        for line in doctor.notice_lines():
            print(_translate_notice_line_en(line))
        for line in doctor.orca_profile_notices():
            print(_translate_orca_notice_en(line))
    else:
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
