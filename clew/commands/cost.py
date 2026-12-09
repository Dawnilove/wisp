"""`clew cost`: 에이전트마다 매 턴 고정 비용(관리 구간 · 스킬/에이전트 description)을 보인다."""

import argparse
import re
import sys
from pathlib import Path

from clew.core import cost
from clew.core.i18n import is_en, t
from clew.core.profile_repo import GitError

_REGION_WARN_RE = re.compile(
    r"^경고: (?P<agent>\S+) 관리 구간 (?P<bytes>\d+)바이트가 18,000바이트\(24,000의 75%\)를 넘는다\."
)
_FILE_WARN_RE = re.compile(
    r"^경고: (?P<agent>\S+) 파일 전체 (?P<bytes>\d+)바이트가 24,000바이트를 넘는다\."
)


def _format_warning_en(line: str) -> str:
    if m := _REGION_WARN_RE.match(line):
        return (
            f"Warning: {m.group('agent')} managed block is {m.group('bytes')} bytes, "
            "exceeding 18,000 bytes (75% of 24,000). Clean up: /evolve or clew rollback"
        )
    if m := _FILE_WARN_RE.match(line):
        return (
            f"Warning: {m.group('agent')} full file is {m.group('bytes')} bytes, "
            "exceeding 24,000 bytes. Content past the limit is not read."
        )
    return line


def _print_description_costs(desc_costs: list[dict], detail: bool, en: bool) -> None:
    total_skills = sum(item["skill_count"] for item in desc_costs)
    total_agents = sum(item["agent_count"] for item in desc_costs)
    total_bytes = sum(item["skill_bytes"] + item["agent_bytes"] for item in desc_costs)
    total_tokens = sum(item["skill_tokens"] + item["agent_tokens"] for item in desc_costs)
    if total_skills + total_agents == 0:
        if detail:
            print(
                "Skill/agent descriptions: none (0 skills · 0 agents)"
                if en else
                "스킬·에이전트 description: 없음 (스킬 0개 · 에이전트 0개)"
            )
        return
    if en:
        print(
            f"Skill/agent descriptions: {total_skills} skills · {total_agents} agents"
            f" · {total_bytes} bytes ≈ {total_tokens} tokens"
        )
    else:
        print(
            f"스킬·에이전트 description: 스킬 {total_skills}개 · 에이전트 {total_agents}개"
            f" · {total_bytes}바이트 ≈ {total_tokens}토큰"
        )
    for item in desc_costs:
        if not detail and item["skill_count"] + item["agent_count"] == 0:
            continue
        if en:
            print(
                f"  {item['agent']}: {item['skill_count']} skills"
                f" ({item['skill_bytes']} bytes ≈ {item['skill_tokens']} tokens)"
                f" · {item['agent_count']} agents"
                f" ({item['agent_bytes']} bytes ≈ {item['agent_tokens']} tokens)"
            )
        else:
            print(
                f"  {item['agent']}: 스킬 {item['skill_count']}개"
                f"({item['skill_bytes']}바이트 ≈ {item['skill_tokens']}토큰)"
                f" · 에이전트 {item['agent_count']}개"
                f"({item['agent_bytes']}바이트 ≈ {item['agent_tokens']}토큰)"
            )
        if detail:
            for entry in item["skills"]:
                print(
                    f"    [skill] {entry['name']}: {entry['bytes']} bytes ≈ {entry['tokens']} tokens"
                    if en else
                    f"    [skill] {entry['name']}: {entry['bytes']}바이트 ≈ {entry['tokens']}토큰"
                )
            for entry in item["agents"]:
                print(
                    f"    [agent] {entry['name']}: {entry['bytes']} bytes ≈ {entry['tokens']} tokens"
                    if en else
                    f"    [agent] {entry['name']}: {entry['bytes']}바이트 ≈ {entry['tokens']}토큰"
                )


def run(argv: list[str]) -> int:
    en = is_en()
    parser = argparse.ArgumentParser(prog="clew cost")
    parser.add_argument(
        "--detail",
        action="store_true",
        help=t(
            "스킬 · 에이전트별 description 내역까지 보인다",
            "Show per-skill and per-agent description breakdown",
        ),
    )
    args = parser.parse_args(argv)
    try:
        costs = cost.turn_costs()
    except FileNotFoundError as error:
        print(
            t(
                f"cost 실패: 파일이 없다 ({error.filename}). `clew init`을 먼저 실행한다.",
                f"cost failed: file not found ({error.filename}). Run `clew init` first.",
            ),
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, RecursionError, GitError) as error:
        print(t(f"cost 실패: {error}", f"cost failed: {error}"), file=sys.stderr)
        return 1
    for item in costs:
        if en:
            mark = "" if item["synced"] else " (not synced)"
            print(
                f"{item['agent']}: managed block {item['region_bytes']} bytes ≈ {item['region_tokens']} tokens"
                f" · full file {item['file_bytes']} bytes ≈ {item['file_tokens']} tokens{mark}"
            )
        else:
            mark = "" if item["synced"] else " (sync 전)"
            print(
                f"{item['agent']}: 관리 구간 {item['region_bytes']}바이트 ≈ {item['region_tokens']}토큰"
                f" · 파일 전체 {item['file_bytes']}바이트 ≈ {item['file_tokens']}토큰{mark}"
            )
    total = sum(item["region_tokens"] for item in costs)
    # KS-U2: cl100k 실측 대비 한국어 본문은 약 -22% 과소추정이었다.
    if en:
        print(
            f"Total (managed block): ~{total} tokens/turn (approx: 4 ASCII chars = 1 token, other 1 char = 1 token;"
            " Korean text may read ~20% lower than a real BPE tokenizer; measured against tiktoken cl100k_base)"
        )
    else:
        print(
            f"합계 (관리 구간): 약 {total}토큰/턴 (근사: ASCII 4자 = 1토큰, 그 밖 1자 = 1토큰."
            " 한국어는 실제 BPE 토크나이저보다 약 20% 낮게 나올 수 있다 · tiktoken cl100k_base 기준)"
        )
    rules_cost = cost.project_rules_cost(Path.cwd())
    if rules_cost["count"]:
        print(
            f"Project rules (current folder, SessionStart): {rules_cost['count']} rules"
            f" · {rules_cost['bytes']} bytes ≈ {rules_cost['tokens']} tokens"
            if en else
            f"프로젝트 규칙 (현재 폴더, SessionStart): {rules_cost['count']}개"
            f" · {rules_cost['bytes']}바이트 ≈ {rules_cost['tokens']}토큰"
        )
    desc_costs = [cost.skill_description_cost(item["agent"]) for item in costs]
    _print_description_costs(desc_costs, detail=args.detail, en=en)
    for line in cost.size_warnings(costs):
        print(_format_warning_en(line) if en else line)
    return 0
