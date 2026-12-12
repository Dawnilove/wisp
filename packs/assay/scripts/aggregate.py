"""assay L3 집계 CLI: 7절 비대칭 사전식 순서로 주장별 출력 상태를 결정해 원자적으로 기록한다."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import json
import os
from pathlib import Path

TIER_RANK = {"direct_verified": 3, "venue_inferred": 2, "preprint_or_unverified": 1}


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def atomic_write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = ("\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records) + ("\n" if records else "")).encode("utf-8")
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(temp, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _ev_tokens(ev: dict) -> set[str]:
    """독립 출처 판정용 공유 키(저자 · DOI · version_links · 철회 공지 ID)."""
    tokens: set[str] = set()
    for author in ev.get("authors") or []:
        norm = str(author).strip().lower()
        if norm:
            tokens.add(f"author:{norm}")
    doi = str((ev.get("identifiers") or {}).get("doi") or "").strip().lower()
    if doi:
        tokens.add(f"doi:{doi}")
    for link in ev.get("version_links") or []:
        if isinstance(link, dict) and link.get("doi"):
            tokens.add(f"doi:{str(link['doi']).strip().lower()}")
    for notice in ev.get("update_notices") or []:
        if isinstance(notice, dict) and notice.get("retraction_doi"):
            tokens.add(f"notice:{str(notice['retraction_doi']).strip().lower()}")
    return tokens


def count_independent_evidences(evs: list[dict]) -> int:
    """연결 요소(Union-Find)로 입력 순서와 무관하게 독립 출처 수를 계산한다."""
    n = len(evs)
    if n == 0:
        return 0
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    token_owner: dict[str, int] = {}
    for idx, ev in enumerate(evs):
        for tok in _ev_tokens(ev):
            if tok in token_owner:
                union(idx, token_owner[tok])
            else:
                token_owner[tok] = idx

    return len({find(i) for i in range(n)})


def has_heterogeneous_reviews(claim: dict) -> bool:
    """반대 리뷰가 없고, 서로 다른 (session_id, model_family/agent) 통과 리뷰가 2개 이상인지 검사한다."""
    reviews = claim.get("reviews") or []
    passed_by_session: dict[str, str] = {}
    for rev in reviews:
        if not isinstance(rev, dict):
            continue
        verdict = str(rev.get("verdict") or "").strip().lower()
        if verdict != "pass":
            return False  # 반대/미통과 리뷰가 1건이라도 있으면 불가
        sid = str(rev.get("session_id") or "").strip()
        identity = str(rev.get("model_family") or rev.get("reviewer_agent") or "").strip().lower()
        if sid and identity:
            passed_by_session[sid] = identity
    return len(passed_by_session) >= 2 and len(set(passed_by_session.values())) >= 2


def is_eligible_evidence(ev: dict, claim_type: str, risk_tier: str) -> bool:
    if ev.get("existence_status") != "verified":
        return False
    status = ev.get("retraction_status")
    if status in ("retracted", "pulled"):
        return False
    if risk_tier == "T3" and status in ("concern", "unknown_no_doi"):
        return False
    if ev.get("read_scope") == "metadata_only" and claim_type != "existence":
        return False
    return True


def aggregate_claim(
    claim: dict,
    ev_by_id: dict[str, dict],
    chk_by_id: dict[str, dict],
    vio_by_id: dict[str, list[dict]],
) -> dict:
    cid = str(claim["claim_id"])
    risk_tier = str(claim.get("risk_tier", "T1"))
    claim_type = str(claim.get("claim_type", "qualitative_mechanism"))
    ev_ids = list(claim.get("evidence_ids") or [])
    chk_ids = list(claim.get("check_ids") or [])

    def _out(status: str, reason: str = "", tier: str = "") -> dict:
        row = {
            "claim_id": cid,
            "text": claim.get("text", ""),
            "risk_tier": risk_tier,
            "status": status,
            "evidence_ids": ev_ids,
            "check_ids": chk_ids,
        }
        if reason:
            row["unverified_reason"] = reason
        if tier:
            row["evidence_tier"] = tier
        return row

    # 누락된 E/C 참조 또는 check.claim_id 불일치 거부
    if any(eid not in ev_by_id for eid in ev_ids):
        return _out("미확인", reason="MISSING_EVIDENCE_REF")
    if any(kid not in chk_by_id for kid in chk_ids):
        return _out("미확인", reason="MISSING_CHECK_REF")
    if any(chk_by_id[kid].get("claim_id") != cid for kid in chk_ids):
        return _out("미확인", reason="CHECK_CLAIM_MISMATCH")

    linked_evs = [ev_by_id[eid] for eid in ev_ids]
    linked_chks = [chk_by_id[kid] for kid in chk_ids]

    # 주장 + 연결된 모든 E/C ID의 gate 위반 전파 (B1 수정)
    all_violations: list[dict] = list(vio_by_id.get(cid, []))
    for eid in ev_ids:
        all_violations.extend(vio_by_id.get(eid, []))
    for kid in chk_ids:
        all_violations.extend(vio_by_id.get(kid, []))

    # 1. C-fail 또는 H2 철회 → 즉시 rejected
    if any(c.get("result") == "fail" for c in linked_chks):
        return _out("rejected", reason="C_FAIL")
    if any(v.get("gate") == "H2" for v in all_violations):
        return _out("rejected", reason="RETRACTED_EVIDENCE")
    if any(ev.get("retraction_status") in ("retracted", "pulled") for ev in linked_evs):
        return _out("rejected", reason="RETRACTED_EVIDENCE")

    # 게이트 위반 처리
    if any(v.get("code") == "T3_REVERIFY_REQUIRED" for v in all_violations):
        return _out("미확정", reason="provisional_single_model")
    if all_violations:
        return _out("미확인", reason=all_violations[0].get("code", "GATE_VIOLATION"))

    eligible_evs = [ev for ev in linked_evs if is_eligible_evidence(ev, claim_type, risk_tier)]
    supporting_evs = [ev for ev in eligible_evs if ev.get("stance") == "supports"]
    refuting_evs = [ev for ev in eligible_evs if ev.get("stance") == "refutes"]

    # 2. 상반 근거 충돌 또는 반박 단독
    if supporting_evs and refuting_evs:
        return _out("미확인", reason="CONFLICT_UNRESOLVED")
    if refuting_evs and not supporting_evs:
        return _out("rejected", reason="REFUTED_BY_EVIDENCE")

    has_t1_pass = any(c.get("tier", 0) >= 1 and c.get("result") == "pass" for c in linked_chks)
    has_t0_sanity = any(c.get("tier") == 0 and c.get("result") == "sanity_checked" for c in linked_chks)
    best_tier = max(
        (str(ev.get("peer_review_tier", "preprint_or_unverified")) for ev in supporting_evs),
        key=lambda t: TIER_RANK.get(t, 0),
        default="",
    )
    required_filled = bool(str(claim.get("assumptions", "")).strip() and str(claim.get("validity_regime", "")).strip())

    # 3. Tier 1 C-pass + 지지 자격 E
    if has_t1_pass and supporting_evs:
        if risk_tier == "T3":
            indep = count_independent_evidences(supporting_evs)
            if indep >= 2 and has_heterogeneous_reviews(claim) and required_filled and best_tier != "preprint_or_unverified":
                return _out("confirmed", tier=best_tier)
            return _out("미확정", reason="provisional_single_model", tier=best_tier)
        if required_filled:
            return _out("confirmed", tier=best_tier)
        return _out("supported", tier=best_tier)

    # 4. Tier 1 C-pass 단독 (E = 0)
    if has_t1_pass and not supporting_evs:
        if risk_tier == "T3":
            return _out("미확정", reason="provisional_single_model")
        return _out("verified_computation")

    # 5. 지지 자격 E만 있음
    if supporting_evs:
        if best_tier in ("direct_verified", "venue_inferred"):
            return _out("supported", tier=best_tier)
        return _out("tentative_preprint", tier=best_tier)

    # 6. Tier 0 통과만 (E = 0)
    if has_t0_sanity:
        return _out("sanity_checked")

    # 7. 근거 0
    return _out("미확인", reason="NO_LITERATURE")


def aggregate_all(evidences: list[dict], claims: list[dict], checks: list[dict], gate_result: dict) -> tuple[list[dict], dict]:
    ev_by_id = {str(e["evidence_id"]): e for e in evidences if e.get("evidence_id")}
    chk_by_id = {str(c["check_id"]): c for c in checks if c.get("check_id")}
    vio_by_id: dict[str, list[dict]] = {}
    for v in gate_result.get("violations") or []:
        key = str(v.get("claim_id", ""))
        vio_by_id.setdefault(key, []).append(v)

    results: list[dict] = []
    counts: dict[str, int] = {}
    for claim in sorted(claims, key=lambda c: str(c.get("claim_id", ""))):
        row = aggregate_claim(claim, ev_by_id, chk_by_id, vio_by_id)
        results.append(row)
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return results, counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="assay L3 비대칭 사전식 집계 CLI")
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--claims", required=True)
    parser.add_argument("--checks", required=True)
    parser.add_argument("--gate-result", required=True)
    parser.add_argument("--out", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        evidences = load_jsonl(Path(args.evidence))
        claims = load_jsonl(Path(args.claims))
        checks = load_jsonl(Path(args.checks))
        gate_result = json.loads(Path(args.gate_result).read_text(encoding="utf-8"))
        rows, counts = aggregate_all(evidences, claims, checks, gate_result)
        atomic_write_jsonl(Path(args.out), rows)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(counts, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
