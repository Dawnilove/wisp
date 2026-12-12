"""`clew proof`: 마지막 시험 통과 시점과 현재 소스 해시를 비교해 일치 · 변경 · 미확인 증명."""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from clew.core import guard
from clew.core.atomic import write_atomic
from clew.core.paths import clew_dir

_MAX_FILE_BYTES = 2 * 1024 * 1024


def proof_file() -> Path:
    return clew_dir() / "proof.json"


def _source_hash(cwd: Path) -> tuple[str, int]:
    """git 추적 파일(비밀 파일 제외)의 결정론적 SHA-256 합산 해시."""
    try:
        done = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=cwd,
            capture_output=True,
            timeout=15,
        )
        if done.returncode != 0:
            raise OSError("git ls-files 실패")
        names = [n for n in done.stdout.decode("utf-8", errors="replace").split("\0") if n]
    except (OSError, subprocess.SubprocessError):
        names = [str(p.relative_to(cwd)) for p in sorted(cwd.rglob("*")) if p.is_file() and ".git" not in p.parts]

    h = hashlib.sha256()
    count = 0
    for rel in sorted(names):
        if guard.is_forbidden_path(rel):
            continue
        p = cwd / rel
        if not p.is_file():
            continue
        try:
            if p.stat().st_size > _MAX_FILE_BYTES:
                continue
            h.update(rel.encode("utf-8"))
            h.update(b"\0")
            h.update(hashlib.sha256(p.read_bytes()).digest())
            count += 1
        except OSError:
            continue
    return h.hexdigest()[:24], count


def _load_records() -> dict:
    p = proof_file()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew proof")
    sub = parser.add_subparsers(dest="action", required=True)
    p_rec = sub.add_parser("record", help="시험 명령을 실행하고 통과 시 소스 해시를 기록한다")
    p_rec.add_argument("--cwd", help="대상 프로젝트 폴더 (기본: 현재 폴더)")
    p_rec.add_argument("cmd", nargs=argparse.REMAINDER, help="실행할 시험 명령")
    p_chk = sub.add_parser("check", help="현재 소스가 마지막 통과 기록과 일치하는지 확인한다")
    p_chk.add_argument("--cwd", help="대상 프로젝트 폴더 (기본: 현재 폴더)")
    args = parser.parse_args(argv)

    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd().resolve()
    key = hashlib.sha256(str(cwd).encode("utf-8")).hexdigest()[:16]

    if args.action == "record":
        cmd = [c for c in args.cmd if c != "--"]
        if not cmd:
            print("실행할 명령을 적어야 한다. 예: clew proof record -- python -m unittest", file=sys.stderr)
            return 2
        before_hash, count = _source_hash(cwd)
        done = subprocess.run(cmd, cwd=cwd)
        after_hash, _ = _source_hash(cwd)
        records = _load_records()
        records[key] = {
            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cmd": " ".join(cmd),
            "returncode": done.returncode,
            "hash": after_hash,
            "changed_during_run": before_hash != after_hash,
            "files": count,
        }
        write_atomic(proof_file(), (json.dumps(records, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        status = "통과" if done.returncode == 0 else f"실패(exit {done.returncode})"
        print(f"proof 기록함: {status} · 해시 {after_hash} ({count}개 파일)")
        return done.returncode

    records = _load_records()
    rec = records.get(key)
    if not isinstance(rec, dict):
        print("미확인: 이 폴더의 proof 기록이 없다 (`clew proof record -- <시험 명령>`)")
        return 1
    cur_hash, count = _source_hash(cwd)
    if rec.get("returncode") != 0:
        print(f"실패 기록: 마지막 실행({rec.get('at')})이 exit {rec.get('returncode')}로 끝났다")
        return 1
    if cur_hash != rec.get("hash"):
        print(f"변경됨: 마지막 통과({rec.get('at')}, {rec.get('hash')}) 이후 소스가 바뀌었다 (현재 {cur_hash})")
        return 1
    print(f"일치: 마지막 통과({rec.get('at')}) 이후 소스 변경 없음 (해시 {cur_hash}, {count}개 파일)")
    return 0
