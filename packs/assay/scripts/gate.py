"""assay L2 결정론 하드 게이트 CLI (H1 스키마 · H2 철회 · H3 숫자+단위 · H4 claim_type · H5 위험 · H6 출처 · H7 자격)."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

REFERENCES_DIR = Path(__file__).resolve().parent.parent / "references"
TIER_ORDER = {"T1": 1, "T2": 2, "T3": 3}
RETRACTION_SEVERITY = {"retracted": 4, "pulled": 4, "concern": 3, "correction": 2, "reinstated": 1, "clear": 0}
LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"}
UNIT_TOKENS = r"(?:rad/s|mV|kV|V|mA|kA|A|mW|kW|MW|W|kN|N|kPa|MPa|GPa|Pa|°C|K|kHz|MHz|GHz|Hz|mm|cm|km|m|mg|g|kg|ms|us|s|%)"
NUM_UNIT_RE = re.compile(rf"(?<![A-Za-z0-9_])(-?\d+(?:\.\d+)?)\s*({UNIT_TOKENS})?(?![A-Za-z0-9_/])", re.IGNORECASE)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records: list[dict] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        item = json.loads(stripped)
        if not isinstance(item, dict):
            raise ValueError(f"{path.name}:{lineno}: JSON 객체가 아니다")
        records.append(item)
    return records


def normalize_doi(raw: str) -> str:
    text = unquote((raw or "").strip()).lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return text.strip()


def normalize_text(text: str) -> str:
    """TeX 기호 · 합자 · 하이픈 줄바꿈을 정규화해 H3·H6 대조에 쓴다."""
    out = text or ""
    for lig, rep in LIGATURES.items():
        out = out.replace(lig, rep)
    out = re.sub(r"-\s*\n\s*", "", out)
    out = re.sub(r"\\(?:mathrm|text|rm|bf)\{([^}]*)\}", r"\1", out)
    out = re.sub(r"\\[,;! ]", " ", out)
    out = re.sub(r"<[^>]+>", " ", out)  # JATS/HTML 태그 제거
    out = out.replace("$", "").replace("{", "").replace("}", "")
    out = re.sub(r"\s+", " ", out).strip().lower()
    return out


def _check_type(value: object, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return type(value) is int
    if expected == "number":
        return type(value) in (int, float) and math.isfinite(value)
    if expected == "boolean":
        return type(value) is bool
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return False


def validate_record_schema(record: dict, schema: dict, record_id: str) -> list[dict]:
    """H1: stdlib 전용 스키마 검증."""
    violations: list[dict] = []
    for req_key in schema.get("required", []):
        if req_key not in record or record[req_key] is None:
            violations.append({
                "claim_id": record_id,
                "gate": "H1",
                "code": "SCHEMA_MISSING_FIELD",
                "detail": f"{schema['title']}: 필수 필드 누락 ({req_key})",
            })
    props = schema.get("properties", {})
    for key, value in record.items():
        spec = props.get(key)
        if spec is None or value is None:
            continue
        if not _check_type(value, spec["type"]):
            violations.append({
                "claim_id": record_id,
                "gate": "H1",
                "code": "SCHEMA_TYPE_MISMATCH",
                "detail": f"{schema['title']}.{key}: 기대 타입 {spec['type']}",
            })
            continue
        if "enum" in spec and value not in spec["enum"]:
            violations.append({
                "claim_id": record_id,
                "gate": "H1",
                "code": "SCHEMA_ENUM_MISMATCH",
                "detail": f"{schema['title']}.{key}: 허용 외 값 ({value})",
            })
        if "min_length" in spec and isinstance(value, str) and len(value) < spec["min_length"]:
            violations.append({
                "claim_id": record_id,
                "gate": "H1",
                "code": "SCHEMA_MIN_LENGTH",
                "detail": f"{schema['title']}.{key}: 최소 길이 미달",
            })
        if "pattern" in spec and isinstance(value, str) and not re.search(spec["pattern"], value):
            violations.append({
                "claim_id": record_id,
                "gate": "H1",
                "code": "SCHEMA_PATTERN_MISMATCH",
                "detail": f"{schema['title']}.{key}: 패턴 불일치",
            })
        if "item_type" in spec and isinstance(value, list):
            if any(not _check_type(item, spec["item_type"]) for item in value):
                violations.append({
                    "claim_id": record_id,
                    "gate": "H1",
                    "code": "SCHEMA_ITEM_TYPE_MISMATCH",
                    "detail": f"{schema['title']}.{key}: 원소 타입 불일치",
                })
    return violations


def effective_retraction_status(evidence: dict) -> str:
    """H2: 가장 최근 공지 우선, 날짜 결측 시 보수적 병합."""
    status = str(evidence.get("retraction_status", ""))
    notices = evidence.get("update_notices") or []
    if not notices:
        return status
    dated = [n for n in notices if isinstance(n, dict) and n.get("date") and n.get("status")]
    undated = [n for n in notices if isinstance(n, dict) and not n.get("date") and n.get("status")]
    if dated and not undated:
        latest_status = str(max(dated, key=lambda n: str(n["date"]))["status"])
        if status in ("retracted", "pulled") and latest_status in ("retracted", "pulled"):
            return status
        return latest_status
    candidates = [str(n["status"]) for n in notices if isinstance(n, dict) and n.get("status")]
    if status:
        candidates.append(status)
    return max(candidates, key=lambda s: RETRACTION_SEVERITY.get(s, 0))


def infer_claim_type(text: str, rules: dict) -> str:
    """H4: 정규식 규칙으로 claim_type을 결정론적으로 판정한다."""
    for entry in rules.get("claim_type_rules", []):
        for pattern in entry.get("patterns", []):
            if re.search(pattern, text, flags=re.IGNORECASE):
                return entry["claim_type"]
    return rules.get("default_claim_type", "qualitative_mechanism")


def infer_min_risk_tier(text: str, rules: dict) -> str:
    """H5: 단위 패턴과 한·영 안전어 사전으로 위험 등급 하한(T1~T3)을 결정론적으로 판정한다."""
    lower = text.lower()
    has_unit_safety = bool(re.search(rules.get("t3_unit_safety_pattern", "$^"), text))
    has_strict_safety = any(term.lower() in lower for term in rules.get("t3_strict_safety_terms", []))
    has_general_safety = any(term.lower() in lower for term in rules.get("t3_safety_terms", []))
    is_non_safety_metaphor = any(ctx.lower() in lower for ctx in rules.get("t3_non_safety_contexts", []))

    # 수치+안전단위 또는 고위험 공학어(열폭주·절연파괴 등)는 비유 단어가 있어도 항상 T3
    if has_unit_safety or has_strict_safety or (has_general_safety and not is_non_safety_metaphor):
        return "T3"
    if re.search(rules.get("t2_unit_pattern", "$^"), text):
        return "T2"
    return "T1"


def _extract_num_units(text: str) -> list[tuple[float, str]]:
    out: list[tuple[float, str]] = []
    for num_str, unit_str in NUM_UNIT_RE.findall(normalize_text(text)):
        val = float(num_str)
        if math.isfinite(val):
            out.append((val, (unit_str or "").lower()))
    return out


def _check_h3_numeric(claim: dict, cid: str, linked_evs: list[dict], linked_chks: list[dict]) -> list[dict]:
    """H3: 숫자+단위 쌍이 정규화된 verbatim_quote 또는 C 기록 안에 rel_tol/abs_tol 이내로 존재하는지 검사한다."""
    if claim.get("claim_type") not in ("numeric_measurement", "unit_conversion"):
        return []
    claim_pairs = _extract_num_units(str(claim.get("text", "")))
    if not claim_pairs:
        return []
    rel_tol = float(claim.get("rel_tol") or 0.0)
    abs_tol = float(claim.get("abs_tol") or 0.0)
    if not math.isfinite(rel_tol) or rel_tol < 0 or not math.isfinite(abs_tol) or abs_tol < 0:
        return [{
            "claim_id": cid,
            "gate": "H3",
            "code": "INVALID_TOLERANCE",
            "detail": "rel_tol/abs_tol은 0 이상의 유한수여야 한다",
        }]
    source_pairs: list[tuple[float, str]] = []
    for ev in linked_evs:
        source_pairs.extend(_extract_num_units(str(ev.get("verbatim_quote", ""))))
    for chk in linked_chks:
        source_pairs.extend(_extract_num_units(str(chk.get("input", ""))))

    violations: list[dict] = []
    for val, unit in claim_pairs:
        matched = any(
            (not unit or unit == ref_unit)
            and abs(val - ref_val) <= max(abs_tol, rel_tol * max(abs(val), abs(ref_val)))
            for ref_val, ref_unit in source_pairs
        )
        if not matched:
            label = f"{val} {unit}".strip()
            violations.append({
                "claim_id": cid,
                "gate": "H3",
                "code": "NUMERIC_MISMATCH",
                "detail": f"주장 수치/단위({label})가 인용문/C 기록에 허용 오차 이내로 없다",
            })
    return violations


def _reconstruct_openalex_abstract(inv_idx: dict) -> str:
    positions: dict[int, str] = {}
    for word, idxs in inv_idx.items():
        if isinstance(idxs, list):
            for pos in idxs:
                if isinstance(pos, int):
                    positions[pos] = str(word)
    return " ".join(positions[i] for i in sorted(positions))


def parse_raw_payload(raw_bytes: bytes) -> dict:
    """Crossref JSON · OpenAlex JSON · arXiv Atom XML · 평면 JSON을 공통 구조로 파싱한다."""
    text = raw_bytes.decode("utf-8")
    stripped = text.lstrip()
    if stripped.startswith("<"):
        root = ET.fromstring(text)
        ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
        entry = root.find("atom:entry", ns) or root
        title = (entry.findtext("atom:title", "", ns) or "").strip()
        summary = (entry.findtext("atom:summary", "", ns) or "").strip()
        doi = (entry.findtext("arxiv:doi", "", ns) or "").strip()
        aid = (entry.findtext("atom:id", "", ns) or "").strip()
        return {"doi": doi, "url": aid, "corpus": f"{title} {summary}", "has_fulltext": False}

    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("raw JSON 최상위가 객체가 아니다")

    # Crossref API: {"message": {"DOI": ..., "title": [...], "abstract": ...}}
    if isinstance(obj.get("message"), dict):
        msg = obj["message"]
        titles = msg.get("title") or []
        title_str = " ".join(titles) if isinstance(titles, list) else str(titles)
        abstract_str = str(msg.get("abstract") or "")
        return {
            "doi": str(msg.get("DOI") or msg.get("doi") or ""),
            "url": str(msg.get("URL") or ""),
            "corpus": f"{title_str} {abstract_str}",
            "has_fulltext": False,
        }

    # OpenAlex API: {"doi": ..., "title": ..., "abstract_inverted_index": {...}}
    parts: list[str] = []
    for key in ("title", "display_name", "abstract", "fulltext", "text", "body"):
        val = obj.get(key)
        if isinstance(val, str) and val:
            parts.append(val)
    if isinstance(obj.get("abstract_inverted_index"), dict):
        parts.append(_reconstruct_openalex_abstract(obj["abstract_inverted_index"]))
    doi = str(obj.get("doi") or obj.get("DOI") or "")
    has_ft = bool(obj.get("fulltext") or obj.get("body"))
    return {"doi": doi, "url": str(obj.get("url") or obj.get("id") or ""), "corpus": " ".join(parts), "has_fulltext": has_ft}


def _check_h6_evidence(
    ev: dict,
    ev_id: str,
    fetch_by_id: dict[str, dict],
    raw_dir: Path,
) -> tuple[list[dict], list[dict], bool]:
    """H6: fetch_log(200) · raw 해시 · DOI/URL · verbatim_quote ⊂ raw · fulltext · 일치 로그 reverified 결속."""
    violations: list[dict] = []
    warnings: list[dict] = []
    refs = ev.get("fetch_refs") or []
    matched_logs = [fetch_by_id[fid] for fid in refs if fid in fetch_by_id]
    if not matched_logs:
        violations.append({
            "claim_id": ev_id,
            "gate": "H6",
            "code": "MISSING_FETCH_LOG",
            "detail": f"{ev_id}: fetch_log에 일치하는 수집 기록이 없다",
        })
        return violations, warnings, False

    ev_hash = str(ev.get("raw_sha256", ""))
    valid_logs = [
        log for log in matched_logs
        if log.get("raw_sha256") == ev_hash
        and type(log.get("http_status")) is int
        and 200 <= log["http_status"] < 300
        and isinstance(log.get("sanitized_url"), str)
        and bool(log["sanitized_url"].strip())
    ]
    raw_path = raw_dir / f"{ev_hash}.json"
    if not valid_logs or not raw_path.is_file():
        violations.append({
            "claim_id": ev_id,
            "gate": "H6",
            "code": "RAW_HASH_MISMATCH",
            "detail": f"{ev_id}: 성공(2xx) fetch_log 또는 raw 파일 해시가 일치하지 않는다",
        })
        return violations, warnings, False

    log_match = valid_logs[0]
    reverified = any(bool(log.get("reverified")) for log in valid_logs)

    raw_bytes = raw_path.read_bytes()
    if hashlib.sha256(raw_bytes).hexdigest() != ev_hash:
        violations.append({
            "claim_id": ev_id,
            "gate": "H6",
            "code": "RAW_FILE_TAMPERED",
            "detail": f"{ev_id}: raw 파일 실제 SHA-256이 장부와 다르다",
        })
        return violations, warnings, False

    try:
        parsed_raw = parse_raw_payload(raw_bytes)
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError, ET.ParseError):
        violations.append({
            "claim_id": ev_id,
            "gate": "H6",
            "code": "RAW_INVALID_FORMAT",
            "detail": f"{ev_id}: raw 응답(JSON/XML)을 파싱할 수 없다",
        })
        return violations, warnings, False

    ids = ev.get("identifiers") or {}
    ev_doi = normalize_doi(ids.get("doi", ""))
    raw_doi = normalize_doi(parsed_raw.get("doi", ""))
    if ev_doi:
        if raw_doi != ev_doi:
            violations.append({
                "claim_id": ev_id,
                "gate": "H6",
                "code": "DOI_MISMATCH",
                "detail": f"{ev_id}: 장부 DOI({ev_doi}) != raw DOI({raw_doi})",
            })
    else:
        ev_url = (ids.get("url") or "").strip().lower()
        log_url = str(log_match.get("sanitized_url", "")).strip().lower()
        if ev_url and ev_url == log_url:
            warnings.append({"evidence_id": ev_id, "code": "NO_DOI_FALLBACK", "detail": "무DOI 출처: URL+해시로 대조"})
        else:
            violations.append({
                "claim_id": ev_id,
                "gate": "H6",
                "code": "NO_DOI_URL_MISMATCH",
                "detail": f"{ev_id}: 무DOI 출처의 URL이 fetch_log와 일치하지 않는다",
            })

    quote = normalize_text(str(ev.get("verbatim_quote", "")))
    raw_corpus = normalize_text(parsed_raw.get("corpus", ""))
    if quote and quote not in raw_corpus:
        violations.append({
            "claim_id": ev_id,
            "gate": "H6",
            "code": "QUOTE_NOT_IN_RAW",
            "detail": f"{ev_id}: verbatim_quote가 raw 본문에 존재하지 않는다",
        })

    if ev.get("read_scope") == "fulltext" and not parsed_raw.get("has_fulltext"):
        violations.append({
            "claim_id": ev_id,
            "gate": "H6",
            "code": "FULLTEXT_RAW_MISSING",
            "detail": f"{ev_id}: 전문 raw 없이 fulltext로 표시되었다",
        })

    return violations, warnings, reverified


def _has_verified_published_backing(ev: dict, ev_by_id: dict[str, dict]) -> bool:
    if ev.get("peer_review_tier") in ("direct_verified", "venue_inferred"):
        return True
    for link in ev.get("version_links") or []:
        if not isinstance(link, dict) or link.get("relation") != "published":
            continue
        pub_doi = normalize_doi(str(link.get("doi") or ""))
        if not pub_doi:
            continue
        # 장부에 실제 검증된 출판판 레코드가 있거나, 링크 자체에 direct_verified 메타가 명시된 경우
        if any(
            normalize_doi((other.get("identifiers") or {}).get("doi", "")) == pub_doi
            and other.get("existence_status") == "verified"
            and other.get("peer_review_tier") in ("direct_verified", "venue_inferred")
            for other in ev_by_id.values()
        ):
            return True
        if link.get("peer_review_tier") == "direct_verified" and link.get("verified_raw_sha256"):
            return True
    return False


def evaluate_gates(
    evidences: list[dict],
    claims: list[dict],
    checks: list[dict],
    fetch_logs: list[dict],
    raw_dir: Path,
    schemas: dict[str, dict],
    risk_rules: dict,
) -> dict:
    """결정론 하드 게이트(H1 ~ H7)를 평가하고 결과를 dict로 반환한다."""
    violations: list[dict] = []
    warnings: list[dict] = []
    ev_by_id: dict[str, dict] = {}
    chk_by_id: dict[str, dict] = {}
    reverified_ev: dict[str, bool] = {}
    fetch_by_id: dict[str, dict] = {}
    for log in fetch_logs:
        fid = str(log.get("fetch_id", ""))
        if fid:
            fetch_by_id[fid] = log

    for idx, ev in enumerate(evidences):
        ev_id = str(ev.get("evidence_id") or f"E#line{idx + 1}")
        if ev_id in ev_by_id:
            violations.append({"claim_id": ev_id, "gate": "H1", "code": "DUPLICATE_ID", "detail": f"중복 evidence_id: {ev_id}"})
        ev_by_id[ev_id] = ev
        violations.extend(validate_record_schema(ev, schemas["evidence"], ev_id))
        h6_v, h6_w, is_rev = _check_h6_evidence(ev, ev_id, fetch_by_id, raw_dir)
        violations.extend(h6_v)
        warnings.extend(h6_w)
        reverified_ev[ev_id] = is_rev

    for idx, chk in enumerate(checks):
        chk_id = str(chk.get("check_id") or f"C#line{idx + 1}")
        if chk_id in chk_by_id:
            violations.append({"claim_id": chk_id, "gate": "H1", "code": "DUPLICATE_ID", "detail": f"중복 check_id: {chk_id}"})
        chk_by_id[chk_id] = chk
        violations.extend(validate_record_schema(chk, schemas["check"], chk_id))

    seen_claims: set[str] = set()
    for idx, claim in enumerate(claims):
        cid = str(claim.get("claim_id") or f"CL#line{idx + 1}")
        if cid in seen_claims:
            violations.append({"claim_id": cid, "gate": "H1", "code": "DUPLICATE_ID", "detail": f"중복 claim_id: {cid}"})
        seen_claims.add(cid)
        violations.extend(validate_record_schema(claim, schemas["claim"], cid))

        ev_ids = claim.get("evidence_ids") or []
        chk_ids = claim.get("check_ids") or []
        linked_evs = [ev_by_id[eid] for eid in ev_ids if eid in ev_by_id]
        linked_chks = [chk_by_id[kid] for kid in chk_ids if kid in chk_by_id]

        # 참조 무결성 검사 (누락 E/C ID, check.claim_id 불일치)
        for eid in ev_ids:
            if eid not in ev_by_id:
                violations.append({"claim_id": cid, "gate": "H1", "code": "MISSING_EVIDENCE_REF", "detail": f"존재하지 않는 evidence_id: {eid}"})
        for kid in chk_ids:
            if kid not in chk_by_id:
                violations.append({"claim_id": cid, "gate": "H1", "code": "MISSING_CHECK_REF", "detail": f"존재하지 않는 check_id: {kid}"})
            elif chk_by_id[kid].get("claim_id") != cid:
                violations.append({"claim_id": cid, "gate": "H1", "code": "CHECK_CLAIM_MISMATCH", "detail": f"{kid}.claim_id != {cid}"})

        # H2: 철회 차단 + 복원 공지 없는 reinstated 차단
        for eid in ev_ids:
            ev = ev_by_id.get(eid)
            if ev is None:
                continue
            eff = effective_retraction_status(ev)
            if eff in ("retracted", "pulled"):
                violations.append({
                    "claim_id": cid,
                    "gate": "H2",
                    "code": "RETRACTED_EVIDENCE",
                    "detail": f"{eid}: 철회/철수된 출처 ({eff})",
                })
            elif ev.get("retraction_status") == "reinstated":
                has_rein_notice = any(
                    isinstance(n, dict) and n.get("status") == "reinstated"
                    for n in (ev.get("update_notices") or [])
                )
                if not has_rein_notice:
                    violations.append({
                        "claim_id": cid,
                        "gate": "H7",
                        "code": "UNVERIFIED_REINSTATEMENT",
                        "detail": f"{eid}: 복원 공지 없이 reinstated로 표시되었다",
                    })

        # H3: 숫자+단위 결속
        violations.extend(_check_h3_numeric(claim, cid, linked_evs, linked_chks))

        # H4: claim_type 결정론 검사
        text = claim.get("text")
        declared_type = claim.get("claim_type")
        if isinstance(text, str) and isinstance(declared_type, str):
            expected_type = infer_claim_type(text, risk_rules)
            if declared_type != expected_type:
                violations.append({
                    "claim_id": cid,
                    "gate": "H4",
                    "code": "CLAIM_TYPE_MISMATCH",
                    "detail": f"선언={declared_type}, 규칙 판정={expected_type}",
                })

        # H5: 위험 등급 하한 검사
        declared_tier = claim.get("risk_tier")
        if isinstance(text, str) and declared_tier in TIER_ORDER:
            min_tier = infer_min_risk_tier(text, risk_rules)
            if TIER_ORDER[declared_tier] < TIER_ORDER[min_tier]:
                violations.append({
                    "claim_id": cid,
                    "gate": "H5",
                    "code": "RISK_TIER_UNDERCLASSIFIED",
                    "detail": f"선언={declared_tier}, 코드 하한={min_tier}",
                })

        # H6 (T3 --reverify 필수)
        if declared_tier == "T3" and linked_evs:
            if not all(reverified_ev.get(eid, False) for eid in ev_ids if eid in ev_by_id):
                violations.append({
                    "claim_id": cid,
                    "gate": "H6",
                    "code": "T3_REVERIFY_REQUIRED",
                    "detail": "T3 주장은 캐시 없는 표본 재조회(--reverify)가 필수다",
                })

        # H7: 출처 자격
        for ev in linked_evs:
            eid = str(ev.get("evidence_id", ""))
            if ev.get("existence_status") != "verified":
                violations.append({
                    "claim_id": cid,
                    "gate": "H7",
                    "code": "UNVERIFIED_EXISTENCE",
                    "detail": f"{eid}: existence_status != verified",
                })
            if ev.get("read_scope") == "metadata_only" and declared_type != "existence":
                violations.append({
                    "claim_id": cid,
                    "gate": "H7",
                    "code": "METADATA_ONLY_CONTENT_CLAIM",
                    "detail": f"{eid}: metadata_only는 존재 주장에만 쓸 수 있다",
                })
            if declared_tier == "T3" and ev.get("retraction_status") in ("concern", "unknown_no_doi"):
                violations.append({
                    "claim_id": cid,
                    "gate": "H7",
                    "code": "T3_INELIGIBLE_RETRACTION_STATUS",
                    "detail": f"{eid}: {ev.get('retraction_status')} 상태는 T3 근거로 쓸 수 없다",
                })

        if declared_tier == "T3":
            if claim.get("regime_mismatch") is True:
                violations.append({
                    "claim_id": cid,
                    "gate": "H7",
                    "code": "T3_REGIME_MISMATCH",
                    "detail": "T3 주장의 validity_regime 불일치",
                })
            if linked_evs and not any(_has_verified_published_backing(ev, ev_by_id) for ev in linked_evs):
                violations.append({
                    "claim_id": cid,
                    "gate": "H7",
                    "code": "T3_PREPRINT_ONLY",
                    "detail": "검증된 출판판 연결 없는 프리프린트 단독은 T3 근거가 되지 못한다",
                })

    violations.sort(key=lambda v: (v["claim_id"], v["gate"], v["code"], v["detail"]))
    warnings.sort(key=lambda w: (w.get("evidence_id", ""), w.get("code", "")))
    return {"passed": len(violations) == 0, "violations": violations, "warnings": warnings}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="assay 결정론 하드 게이트 CLI")
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--claims", required=True)
    parser.add_argument("--checks", required=True)
    parser.add_argument("--fetch-log", required=True)
    parser.add_argument("--raw-dir", required=True)
    parser.add_argument("--domain-dir", default="")
    parser.add_argument("--reverify-log", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        schemas = {
            "evidence": load_json(REFERENCES_DIR / "schema_evidence.json"),
            "claim": load_json(REFERENCES_DIR / "schema_claim.json"),
            "check": load_json(REFERENCES_DIR / "schema_check.json"),
        }
        risk_rules = load_json(REFERENCES_DIR / "risk_rules.json")
        evidences = load_jsonl(Path(args.evidence))
        claims = load_jsonl(Path(args.claims))
        checks = load_jsonl(Path(args.checks))
        fetch_logs = load_jsonl(Path(args.fetch_log))
        if args.reverify_log:
            fetch_logs.extend(load_jsonl(Path(args.reverify_log)))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 1

    result = evaluate_gates(evidences, claims, checks, fetch_logs, Path(args.raw_dir), schemas, risk_rules)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
