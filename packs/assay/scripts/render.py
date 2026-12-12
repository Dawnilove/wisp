"""assay L4 결정론 렌더 CLI: aggregated_claims.jsonl에서만 보고 블록을 생성한다."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import json
from pathlib import Path


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


def _escape_inline(text: str) -> str:
    return text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


def render_markdown(aggregated: list[dict], evidences: list[dict], checks: list[dict]) -> str:
    ev_by_id = {str(e["evidence_id"]): e for e in evidences if e.get("evidence_id")}
    chk_by_id = {str(c["check_id"]): c for c in checks if c.get("check_id")}

    lines = [
        "## 검증 결과 요약 (assay 결정론 보고 블록)",
        "",
        "| 주장 ID | 등급 | 상태 | 근거 · 검사 | 비고 |",
        "|---|---|---|---|---|",
    ]
    for row in sorted(aggregated, key=lambda r: str(r.get("claim_id", ""))):
        cid = _escape_cell(str(row.get("claim_id", "")))
        risk = _escape_cell(str(row.get("risk_tier", "")))
        status = _escape_cell(str(row.get("status", "")))
        refs = list(row.get("evidence_ids") or []) + list(row.get("check_ids") or [])
        ref_text = _escape_cell(", ".join(refs) if refs else "-")
        note = _escape_cell(str(row.get("unverified_reason") or row.get("evidence_tier") or "-"))
        lines.append(f"| {cid} | {risk} | `{status}` | {ref_text} | {note} |")

    lines.append("")
    for row in sorted(aggregated, key=lambda r: str(r.get("claim_id", ""))):
        cid = _escape_inline(str(row.get("claim_id", "")))
        status = str(row.get("status", ""))
        text = _escape_inline(str(row.get("text", "")))
        ev_refs = [eid for eid in (row.get("evidence_ids") or []) if eid in ev_by_id]
        chk_refs = [kid for kid in (row.get("check_ids") or []) if kid in chk_by_id]
        tags = ", ".join(ev_refs + chk_refs)
        if status == "confirmed":
            lines.append(f"- **{cid}** [`confirmed`]: {text} [{tags}]")
        elif status == "verified_computation":
            lines.append(f"- **{cid}** [`verified_computation`]: 계산 검증됨 ({tags}, 문헌 근거 없음) — {text}")
        elif status == "supported":
            tier = row.get("evidence_tier", "")
            lines.append(f"- **{cid}** [`supported`]: 근거 있음 ({tier}, {tags}) — {text}")
        elif status == "tentative_preprint":
            lines.append(f"- **{cid}** [`tentative_preprint`]: 참고 근거(프리프린트, {tags}) — {text}")
        elif status == "sanity_checked":
            lines.append(f"- **{cid}** [`sanity_checked`]: 반례 없음 ({tags}) — {text}")
        elif status == "rejected":
            lines.append(f"- **{cid}** [`rejected`]: 기각 ({row.get('unverified_reason', '-')}) — {text}")
        elif status == "미확정":
            lines.append(f"- **{cid}** [`미확정`]: 단일 모델 또는 재조회 미완료 — {text}")
        else:
            lines.append(f"- **{cid}** [`미확인`]: {row.get('unverified_reason', 'UNKNOWN')} — {text}")

    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="assay L4 결정론 렌더 CLI")
    parser.add_argument("--aggregated", required=True)
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--checks", required=True)
    parser.add_argument("--format", default="md", choices=("md",))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        aggregated = load_jsonl(Path(args.aggregated))
        evidences = load_jsonl(Path(args.evidence))
        checks = load_jsonl(Path(args.checks))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    sys.stdout.write(render_markdown(aggregated, evidences, checks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
