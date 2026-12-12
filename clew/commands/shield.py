"""`clew shield`: 비침습 커밋 비밀값 유출 + 다중 포맷(.py/.json/.toml) 구문 일괄 관문."""

import argparse
import json
import py_compile
import subprocess
import sys
import tomllib
from pathlib import Path

from clew.core import guard


def _changed_files(cwd: Path, check_all: bool) -> list[Path]:
    args = ["git", "ls-files", "-z"] if check_all else ["git", "status", "--porcelain", "-z"]
    try:
        done = subprocess.run(args, cwd=cwd, capture_output=True, timeout=15)
        if done.returncode != 0:
            return []
        raw = done.stdout.decode("utf-8", errors="replace").split("\0")
    except (OSError, subprocess.SubprocessError):
        return []
    paths: list[Path] = []
    for entry in raw:
        if not entry:
            continue
        rel = entry if check_all else entry[3:]
        if not rel:
            continue
        p = cwd / rel
        if p.is_file():
            paths.append(p)
    return sorted(set(paths))


def check_files(cwd: Path, files: list[Path]) -> list[str]:
    issues: list[str] = []
    for path in files:
        rel = path.relative_to(cwd).as_posix()
        if guard.is_forbidden_path(rel):
            issues.append(f"{rel}: 금지된 비밀 파일")
            continue
        try:
            raw = path.read_bytes()
        except OSError as error:
            issues.append(f"{rel}: 읽기 실패 ({error})")
            continue
        text = raw.decode("utf-8-sig", errors="replace")
        for f in guard.scan(text, []):
            issues.append(f"{rel}:{f.line}: {f.kind}")
        suffix = path.suffix.lower()
        if suffix == ".py":
            try:
                py_compile.compile(str(path), doraise=True)
            except py_compile.PyCompileError as error:
                issues.append(f"{rel}: Python 구문 오류 ({error.msg})")
        elif suffix == ".json":
            try:
                json.loads(text)
            except ValueError as error:
                issues.append(f"{rel}: JSON 구문 오류 ({error})")
        elif suffix == ".toml":
            try:
                tomllib.loads(text)
            except ValueError as error:
                issues.append(f"{rel}: TOML 구문 오류 ({error})")
    return issues


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew shield")
    parser.add_argument("--all", action="store_true", help="변경 파일 대신 전체 추적 파일을 점검한다")
    parser.add_argument("--cwd", help="대상 프로젝트 폴더 (기본: 현재 폴더)")
    args = parser.parse_args(argv)

    cwd = Path(args.cwd).resolve() if args.cwd else Path.cwd().resolve()
    files = _changed_files(cwd, args.all)
    if not files:
        print("shield: 점검할 파일 없음 (통과)")
        return 0
    issues = check_files(cwd, files)
    if issues:
        print(f"shield 차단: {len(issues)}건 발견 ({len(files)}개 파일 점검):", file=sys.stderr)
        for line in issues[:30]:
            print(f"  - {line}", file=sys.stderr)
        return 1
    print(f"shield 통과: {len(files)}개 파일 (비밀값 · .py/.json/.toml 구문 이상 없음)")
    return 0
