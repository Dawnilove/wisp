"""assay 철회 대조 CLI: Retraction Watch CSV와 evidence.jsonl의 DOI를 대조해 상태를 갱신한다."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

NATURE_TO_STATUS = {
    "retraction": "retracted",
    "retracted": "retracted",
    "expression of concern": "concern",
    "concern": "concern",
    "correction": "correction",
    "erratum": "correction",
    "corrigendum": "correction",
    "reinstatement": "reinstated",
    "reinstated": "reinstated",
    "withdrawal": "pulled",
    "pulled": "pulled",
}

SEVERITY = {"retracted": 4, "pulled": 4, "concern": 3, "correction": 2, "reinstated": 1, "clear": 0}


def normalize_doi(raw: str) -> str:
    """DOI 정규화: URL/doi: 접두 제거, URL 디코드, 소문자."""
    text = unquote(raw.strip()).lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return text.strip()


def load_rw_csv(csv_path: Path) -> tuple[dict[str, list[dict]], bool]:
    """RW CSV를 OriginalPaperDOI 기준으로 인덱싱한다. (인덱스, 실제 로드 여부) 반환."""
    index: dict[str, list[dict]] = {}
    if not csv_path or not csv_path.is_file():
        return index, False
    with open(csv_path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            doi = normalize_doi(row.get("OriginalPaperDOI", ""))
            if not doi:
                continue
            nature = (row.get("RetractionNature") or "").strip().lower()
            status = NATURE_TO_STATUS.get(nature, "concern" if "concern" in nature else "retracted")
            notice = {
                "date": (row.get("RetractionDate") or "").strip(),
                "status": status,
                "retraction_doi": normalize_doi(row.get("RetractionDOI", "")),
                "reason": (row.get("Reason") or "").strip(),
                "source": "retraction_watch",
            }
            index.setdefault(doi, []).append(notice)
    return index, True


def resolve_status(existing_status: str, notices: list[dict]) -> str:
    """가장 최근 공지가 상태를 결정하고, 날짜 결측 시 보수적 병합(retracted 우선)을 적용한다."""
    if not notices:
        return existing_status or "clear"
    dated = [n for n in notices if n.get("date") and n.get("status")]
    undated = [n for n in notices if not n.get("date") and n.get("status")]
    if dated and not undated:
        return str(max(dated, key=lambda n: str(n["date"]))["status"])
    candidates = [str(n["status"]) for n in notices if n.get("status")]
    if existing_status:
        candidates.append(existing_status)
    return max(candidates, key=lambda s: SEVERITY.get(s, 0))


def dedupe_notices(notices: list[dict]) -> list[dict]:
    seen: set[tuple] = set()
    result: list[dict] = []
    for item in notices:
        key = (item.get("date", ""), item.get("status", ""), item.get("retraction_doi", ""), item.get("reason", ""))
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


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


def check_evidences(records: list[dict], rw_index: dict[str, list[dict]], rw_loaded: bool) -> tuple[list[dict], dict]:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated: list[dict] = []
    counts = {"checked": 0, "retracted": 0, "concern": 0, "correction": 0, "rw_loaded": rw_loaded}
    for rec in records:
        item = dict(rec)
        counts["checked"] += 1
        doi = normalize_doi((item.get("identifiers") or {}).get("doi", ""))
        if not doi:
            item["retraction_status"] = item.get("retraction_status") or "unknown_no_doi"
            if rw_loaded:
                item["retraction_checked_at"] = now
            updated.append(item)
            continue
        if not rw_loaded:
            # RW CSV가 없으면 기존 상태를 clear로 덮어쓰지 않고 그대로 유지한다.
            updated.append(item)
            continue
        matched = rw_index.get(doi, [])
        merged_notices = dedupe_notices(list(item.get("update_notices") or []) + matched)
        item["update_notices"] = merged_notices
        status = resolve_status(item.get("retraction_status", "clear"), merged_notices)
        item["retraction_status"] = status
        item["retraction_checked_at"] = now
        if status in ("retracted", "pulled"):
            counts["retracted"] += 1
        elif status == "concern":
            counts["concern"] += 1
        elif status == "correction":
            counts["correction"] += 1
        updated.append(item)
    return updated, counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="assay 철회 대조 CLI")
    parser.add_argument("--evidence", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--rw-csv", default="")
    parser.add_argument("--offline", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        ev_path = Path(args.evidence)
        records = [json.loads(line) for line in ev_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        rw_index, rw_loaded = load_rw_csv(Path(args.rw_csv)) if args.rw_csv else ({}, False)
        updated, counts = check_evidences(records, rw_index, rw_loaded)
        atomic_write_jsonl(Path(args.out), updated)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(counts, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
