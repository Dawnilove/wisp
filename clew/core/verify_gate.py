"""Claude Stop 훅의 결정론적 구문 검증 로직 (`verify-gate`).

`cwd`가 git 저장소이고 수정·추가된 `.py` 파일이 있으면(최대 20개) `py_compile.compile(..., doraise=True)`로
구문 오류를 검사한다. git 미설치·비-git 폴더·예기치 않은 오류는 모두 조용히 통과한다(fail-open).
"""

from __future__ import annotations

import json
import py_compile
import subprocess
import tempfile
from pathlib import Path
from typing import TextIO

MAX_FILES = 20
GIT_TIMEOUT_S = 3.0


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc if proc.returncode == 0 else None


def _parse_porcelain_z(output: str) -> list[str]:
    """`git status --porcelain -z` 출력에서 현재 작업 트리의 상대 경로 목록을 추출한다."""
    paths: list[str] = []
    tokens = output.split("\0")
    i = 0
    while i < len(tokens):
        entry = tokens[i]
        i += 1
        if len(entry) < 4:
            continue
        status = entry[:2]
        path = entry[3:]
        # Rename/Copy (`R`/`C`) 항목은 `-z`에서 바로 뒤에 원래 경로 토큰 1개가 더 온다.
        if "R" in status or "C" in status:
            i += 1
        # 작업 트리에서 삭제된 파일은 컴파일 대상이 아니다.
        if status == "D " or status == " D" or status == "DD":
            continue
        if path:
            paths.append(path)
    return paths


def find_changed_py_files(cwd: str | Path, limit: int = MAX_FILES) -> list[tuple[str, Path]]:
    """git 저장소에서 수정·추가된 `.py` 파일 `(상대경로, 절대경로)`를 최대 `limit`개까지 찾는다."""
    work_dir = Path(cwd)
    if not work_dir.is_dir():
        return []

    top_proc = _run_git(work_dir, "rev-parse", "--show-toplevel")
    if top_proc is None:
        return []
    repo_root = Path(top_proc.stdout.strip())
    if not repo_root.is_dir():
        return []

    status_proc = _run_git(work_dir, "status", "--porcelain", "-z", "-uall")
    if status_proc is None:
        return []

    result: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for rel in _parse_porcelain_z(status_proc.stdout):
        if not rel.endswith(".py") or rel in seen:
            continue
        full = repo_root / rel
        try:
            if full.is_symlink() or not full.is_file():
                continue
        except OSError:
            continue
        seen.add(rel)
        result.append((rel, full))
        if len(result) >= limit:
            break
    return result


def check_python_files(files: list[tuple[str, Path]]) -> list[str]:
    """각 Python 파일을 임시 `.pyc` 대상으로 `py_compile` 검사해 `<상대경로:줄>` 오류 목록을 돌려준다."""
    errors: list[str] = []
    if not files:
        return errors

    with tempfile.TemporaryDirectory(prefix="clew-verify-gate-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        for idx, (rel, full) in enumerate(files):
            try:
                if full.is_symlink() or not full.is_file():
                    continue
                py_compile.compile(str(full), cfile=str(tmp_root / f"f{idx}.pyc"), doraise=True)
            except py_compile.PyCompileError as exc:
                lineno = getattr(exc.exc_value, "lineno", None)
                errors.append(f"{rel}:{lineno}" if lineno else rel)
            except OSError:
                continue
    return errors


def decide(payload: dict, *, cwd: str | Path | None = None, enabled: bool = True) -> dict | None:
    """구문 오류가 있으면 Claude Stop 훅 차단 응답(dict), 아니면 None을 돌려준다."""
    if not enabled:
        return None
    if payload.get("stop_hook_active"):
        return None
    work_dir = payload.get("cwd") or cwd
    if not work_dir:
        return None
    changed = find_changed_py_files(work_dir)
    if not changed:
        return None
    errors = check_python_files(changed)
    if not errors:
        return None
    joined = ", ".join(errors)
    return {
        "decision": "block",
        "reason": f"수정한 Python 파일에 구문 오류가 있다: {joined}. 수정하고 다시 확인한다.",
    }


def main(raw: str, out: TextIO, *, enabled: bool = True, cwd: str | Path | None = None) -> None:
    """stdin 문자열을 받아 막아야 할 때만 JSON 1개를 `out`에 쓴다. 모든 예외는 통과(fail-open)다."""
    if not enabled:
        return
    try:
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            return
        result = decide(payload, cwd=cwd, enabled=enabled)
    except (ValueError, OSError, TypeError, subprocess.SubprocessError):
        return
    if result:
        out.write(json.dumps(result, ensure_ascii=False))
        out.flush()
