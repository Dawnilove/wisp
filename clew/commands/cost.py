"""`clew cost`: 에이전트마다 매 턴 고정 비용(관리 구간 · 스킬/에이전트 description)을 보인다."""

import argparse
import sys

from clew.core import cost
from clew.core.profile_repo import GitError


def _print_description_costs(desc_costs: list[dict], detail: bool) -> None:
    total_skills = sum(item["skill_count"] for item in desc_costs)
    total_agents = sum(item["agent_count"] for item in desc_costs)
    total_bytes = sum(item["skill_bytes"] + item["agent_bytes"] for item in desc_costs)
    total_tokens = sum(item["skill_tokens"] + item["agent_tokens"] for item in desc_costs)
    if total_skills + total_agents == 0:
        if detail:
            print("스킬·에이전트 description: 없음 (스킬 0개 · 에이전트 0개)")
        return
    print(
        f"스킬·에이전트 description: 스킬 {total_skills}개 · 에이전트 {total_agents}개"
        f" · {total_bytes}바이트 ≈ {total_tokens}토큰"
    )
    for item in desc_costs:
        if not detail and item["skill_count"] + item["agent_count"] == 0:
            continue
        print(
            f"  {item['agent']}: 스킬 {item['skill_count']}개"
            f"({item['skill_bytes']}바이트 ≈ {item['skill_tokens']}토큰)"
            f" · 에이전트 {item['agent_count']}개"
            f"({item['agent_bytes']}바이트 ≈ {item['agent_tokens']}토큰)"
        )
        if detail:
            for entry in item["skills"]:
                print(f"    [skill] {entry['name']}: {entry['bytes']}바이트 ≈ {entry['tokens']}토큰")
            for entry in item["agents"]:
                print(f"    [agent] {entry['name']}: {entry['bytes']}바이트 ≈ {entry['tokens']}토큰")


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew cost")
    parser.add_argument("--detail", action="store_true", help="스킬 · 에이전트별 description 내역까지 보인다")
    args = parser.parse_args(argv)
    try:
        costs = cost.turn_costs()
    except FileNotFoundError as error:
        print(f"cost 실패: 파일이 없다 ({error.filename}). `clew init`을 먼저 실행한다.", file=sys.stderr)
        return 1
    except (OSError, ValueError, RecursionError, GitError) as error:
        print(f"cost 실패: {error}", file=sys.stderr)
        return 1
    for item in costs:
        mark = "" if item["synced"] else " (sync 전)"
        print(
            f"{item['agent']}: 관리 구간 {item['region_bytes']}바이트 ≈ {item['region_tokens']}토큰"
            f" · 파일 전체 {item['file_bytes']}바이트 ≈ {item['file_tokens']}토큰{mark}"
        )
    total = sum(item["region_tokens"] for item in costs)
    print(f"합계 (관리 구간): 약 {total}토큰/턴 (근사: ASCII 4자 = 1토큰, 그 밖 1자 = 1토큰)")
    desc_costs = [cost.skill_description_cost(item["agent"]) for item in costs]
    _print_description_costs(desc_costs, detail=args.detail)
    for line in cost.size_warnings(costs):
        print(line)
    return 0
