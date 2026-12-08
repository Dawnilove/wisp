"""`/evolve`의 두 단계: 에이전트에게 줄 입력 준비, 제출한 제안 저장. LLM은 부르지 않는다."""

import json
import secrets
from datetime import datetime
from pathlib import Path

from wisp.core import cost, lifecycle, pending, proposal, signal_store
from wisp.core.paths import inbox_dir
from wisp.core.profile_repo import GitError
from wisp.core.rules import committed_rules, parse_rule

_INSTRUCTIONS = Path(__file__).with_name("evolve_instructions.md")


def _current_rules() -> list[dict]:
    rules = []
    for name, text in committed_rules():
        try:
            agents, body = parse_rule(text)
        except ValueError:
            continue  # 깨진 규칙은 제안 대상이 아니다. `wisp sync`가 알린다.
        rules.append({"id": Path(name).stem, "agents": list(agents), "text": body})
    return rules


def _over_budget() -> list[str]:
    try:
        return [item["agent"] for item in cost.turn_costs() if cost.size_warnings([item])]
    except (OSError, ValueError, GitError):
        return []  # 크기 계산 실패가 제안을 막지 않는다. `wisp doctor`가 원인을 알린다.


def prepare(agent: str, now: datetime | None = None) -> str:
    if pending.count_queue() >= pending.CAP:
        return f"큐 가득: 대기 {pending.count_queue()}건. `wisp pending`으로 보고 approve 또는 reject한 뒤 다시 실행한다."
    inbox_dir().mkdir(parents=True, exist_ok=True)
    instructions = _INSTRUCTIONS.read_text(encoding="utf-8-sig")
    instructions = instructions.replace("{agent}", agent)
    instructions = instructions.replace("{inbox}", str(inbox_dir() / f"{secrets.token_hex(8)}.json"))
    data = {
        "signals": signal_store.aggregate(agent, now=now),
        "rules": _current_rules(),
        "cleanup": lifecycle.candidates(now) | {"over_budget": _over_budget()},
    }
    return f"{instructions.rstrip()}\n\n## 입력\n\n{json.dumps(data, ensure_ascii=False, indent=1)}"


def submit(path: Path, agent: str, now: datetime | None = None) -> list[str]:
    """건마다 저장 · 거부 1줄. 파일 전체가 틀리면 `proposal.SubmitError`."""
    lines = []
    write_failed = False
    items, used = proposal.read_submission(path)
    for number, item in enumerate(items, 1):
        try:
            built = proposal.build(item, agent, now)
            pending.write(built)
        except ValueError as error:
            lines.append(f"거부: {number} {error}")
        except OSError:
            write_failed = True
            lines.append(f"거부: {number} 쓰기 실패")
        else:
            lines.append(f"저장: {built['id']} {built['summary']}")
    if not write_failed:  # 보수적으로: 저장이 실패한 제출은 사용 기록도 남기지 않는다.
        try:
            lines.append(f"사용 기록: 규칙 {lifecycle.record(used, now)}개")
        except (OSError, ValueError, GitError) as error:
            lines.append(f"경고: 사용 기록을 쓰지 못했다: {error}")  # 저장한 제안의 결과는 알려야 한다.
    lines.append(f"대기 {pending.count_queue()}건")
    return lines
