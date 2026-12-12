"""`clew relay <agent>`: 한도 도달 · 에이전트 전환 시 비밀값 마스킹된 인계 바통 터치 프롬프트 생성."""

import argparse
import subprocess
import sys
from pathlib import Path

from clew.core import guard, project_rules
from clew.core.atomic import write_atomic
from clew.core.paths import AGENTS, clew_dir

_MAX_HANDOFF_CHARS = 4000


def _git_output(cwd: Path, *args: str) -> str:
    try:
        done = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        return done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _sanitize_lines(text: str) -> tuple[str, int]:
    """guard.scan()에 걸린 줄은 ***로 가려 비밀값·개인 경로 유출을 막는다."""
    lines = text.splitlines()
    findings = guard.scan(text, [])
    bad_lines = {f.line for f in findings}
    if not bad_lines:
        return text, 0
    cleaned = [
        "[clew relay: 비밀값/개인경로 마스킹됨 ***]" if (idx + 1) in bad_lines else line
        for idx, line in enumerate(lines)
    ]
    return "\n".join(cleaned), len(bad_lines)


def build_relay_prompt(target_agent: str, cwd: Path) -> tuple[str, int]:
    parts: list[str] = [
        f"# clew relay → {target_agent}",
        f"작업 폴더: `{cwd.name}` (이전 에이전트에서 이어받음)",
        "",
    ]
    handoff = cwd / "HANDOFF.md"
    if handoff.is_file():
        body = handoff.read_text(encoding="utf-8-sig", errors="replace")[:_MAX_HANDOFF_CHARS]
        parts += ["## HANDOFF.md 요약", body.strip(), ""]
    else:
        parts += ["## HANDOFF.md", "(없음 — git 변경과 최근 커밋을 기준으로 이어받는다)", ""]

    status = _git_output(cwd, "status", "--short")
    diff_stat = _git_output(cwd, "diff", "--stat")
    last_log = _git_output(cwd, "log", "-3", "--oneline")
    if last_log:
        parts += ["## 최근 커밋", "```text", last_log, "```", ""]
    if status:
        parts += ["## git status", "```text", status, "```", ""]
    if diff_stat:
        parts += ["## git diff --stat", "```text", diff_stat, "```", ""]

    try:
        proj_rules = project_rules.approved_rules(cwd)
    except (OSError, ValueError):
        proj_rules = []
    if proj_rules:
        parts.append("## 승인된 프로젝트 규칙")
        for name, rule_text in proj_rules:
            parts.append(f"### {name}\n{rule_text.strip()}")
        parts.append("")

    parts.append("위 인계 상태를 기준으로 다음 작업을 바로 이어서 진행해 주세요.")
    raw = "\n".join(parts).rstrip() + "\n"
    return _sanitize_lines(raw)


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew relay")
    parser.add_argument("agent", choices=AGENTS, help="이어받을 대상 에이전트")
    parser.add_argument("--cwd", help="대상 프로젝트 폴더 (기본: 현재 폴더)")
    parser.add_argument("--out", help="추가로 저장할 파일 경로")
    args = parser.parse_args(argv)

    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd().resolve()
    if not cwd.is_dir():
        print(f"폴더를 찾지 못했다: {cwd}", file=sys.stderr)
        return 1

    prompt, masked = build_relay_prompt(args.agent, cwd)
    relay_file = clew_dir() / "relay" / f"latest-{args.agent}.md"
    write_atomic(relay_file, prompt.encode("utf-8"))
    if args.out:
        write_atomic(Path(args.out), prompt.encode("utf-8"))

    print(prompt, end="")
    note = f" (민감 줄 {masked}건 *** 마스킹됨)" if masked else ""
    print(f"\n저장함: {relay_file}{note}", file=sys.stderr)
    return 0
