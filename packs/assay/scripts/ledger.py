"""assay L1 장부 CLI: evidence/claims/checks JSONL에 레코드를 원자적으로 추가한다."""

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

SUBCOMMAND_MAP = {
    "append-evidence": ("evidence.jsonl", "evidence_id"),
    "append-claim": ("claims.jsonl", "claim_id"),
    "append-check": ("checks.jsonl", "check_id"),
}


def load_record_input(record_arg: str) -> dict:
    """`--record` 인자(`-`, 파일 경로, 또는 JSON 문자열)를 dict로 파싱한다."""
    if record_arg == "-":
        raw = sys.stdin.read()
    else:
        candidate = Path(record_arg)
        raw = candidate.read_text(encoding="utf-8") if candidate.is_file() else record_arg
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("레코드는 JSON 객체여야 한다")
    return data


def atomic_append_jsonl(path: Path, record: dict) -> None:
    """기존 JSONL에 1줄을 붙여 임시 파일 + fsync + os.replace로 원자적 갱신한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_bytes() if path.exists() else b""
    if existing and not existing.endswith(b"\n"):
        existing += b"\n"
    new_line = (json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(temp, "wb") as stream:
            stream.write(existing)
            stream.write(new_line)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="assay 장부 원자적 기록 CLI")
    parser.add_argument("action", choices=sorted(SUBCOMMAND_MAP))
    parser.add_argument("--dir", required=True, help="evidence 디렉터리 경로")
    parser.add_argument("--record", required=True, help="JSON 문자열, 파일 경로, 또는 '-' (stdin)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    filename, id_key = SUBCOMMAND_MAP[args.action]
    try:
        record = load_record_input(args.record)
        rec_id = record.get(id_key)
        if not isinstance(rec_id, str) or not rec_id:
            raise ValueError(f"필수 식별자 '{id_key}'가 비어 있다")
        target = Path(args.dir) / filename
        atomic_append_jsonl(target, record)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps({"id": rec_id, "file": filename}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
