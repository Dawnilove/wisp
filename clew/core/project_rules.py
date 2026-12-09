"""프로젝트(레포)별 모듈형 규칙 관리.

Git 저장소 안에는 파일을 전혀 만들지 않고, 사용자 로컬 격리 폴더
(`paths.local_dir() / "projects" / <proj-hash-12> / "rules"`)에 `<slug>.md`로 보관한다.

로컬 승인 해시 무결성 점검: 사람 승인(`confirm_human`) 뒤의 `add_rule`만 `.approved.json`에 sha256을 남긴다.
로드할 때 해시 · 크기 상한 · `guard.scan`을 다시 검사해 직접 편집 · 변조 실수, 크기 폭주, 민감정보 유입을 막는다(fail-closed).
같은 사용자 권한의 공격자는 막지 못한다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from clew.core import guard, paths
from clew.core.atomic import is_link, write_atomic

_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_GIT_TIMEOUT_S = 3.0
MAX_RULE_BYTES = 4096  # 파일 1개 상한
MAX_TOTAL_BYTES = 16384  # 프로젝트 전체 주입 상한
_MANIFEST = ".approved.json"
_MAX_MANIFEST_BYTES = 65536


def _git_toplevel(cwd: Path) -> Path | None:
    """`cwd`가 git 저장소 안이면 최상위 경로를 돌려준다. 실패 · 비-git이면 None."""
    if not cwd.is_dir():
        return None
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(cwd),
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    raw = proc.stdout.strip()
    if not raw:
        return None
    top = Path(raw)
    return top.resolve() if top.is_dir() else None


def project_id(cwd: Path | None = None) -> str:
    """git 저장소 최상위 경로(비-git이면 `cwd.resolve()`)를 정규화(Windows `normcase`)해 `sha256` 앞 12자 프로젝트 ID를 만든다."""
    base = (Path.cwd() if cwd is None else Path(cwd)).resolve()
    target = _git_toplevel(base) or base
    normalized = os.path.normcase(str(target))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def project_rules_dir(cwd: Path | None = None) -> Path:
    """현재 프로젝트의 격리된 모듈형 규칙 폴더 경로를 돌려준다."""
    return paths.local_dir() / "projects" / project_id(cwd) / "rules"


def validate_slug(name: str) -> str:
    """규칙 이름이 `<slug>` 형식인지 검사한다. 경로 순회 · 특수문자를 차단한다."""
    if not isinstance(name, str) or _SLUG.fullmatch(name) is None:
        raise ValueError(
            f"잘못된 규칙 이름이다 (영소문자 · 숫자 · 하이픈 1~40자, 첫 글자는 영소문자 · 숫자): {name!r}"
        )
    return name


def validate_body(body: str) -> str:
    """규칙 본문이 비어 있지 않고 민감 정보(토큰 · 개인키 · 비밀 대입 · 개인 경로 등)가 없는지 검사한다."""
    if not isinstance(body, str) or not body.strip():
        raise ValueError("규칙 본문이 비어 있다.")
    findings = guard.scan(body)
    if findings:
        kinds = ", ".join(dict.fromkeys(f.kind for f in findings))
        raise ValueError(f"규칙 본문에 허용되지 않는 민감 정보가 포함돼 있다 ({kinds}).")
    content = body.replace("\r\n", "\n").rstrip("\n") + "\n"
    size = len(content.encode("utf-8"))
    if size > MAX_RULE_BYTES:
        raise ValueError(f"규칙 본문이 너무 크다 ({size}바이트 > {MAX_RULE_BYTES}바이트).")
    return content


def _check_dir_chain(cwd: Path | None = None) -> Path:
    local = paths.local_dir()
    projects = local / "projects"
    proj = projects / project_id(cwd)
    rules_dir = proj / "rules"
    for ancestor in (local, projects, proj, rules_dir):
        if is_link(ancestor):
            raise ValueError(f"심볼릭 링크 · 정션 경로는 허용하지 않는다: {ancestor}")
    return rules_dir


def _rule_path(name: str, cwd: Path | None = None) -> Path:
    slug = validate_slug(name)
    rules_dir = _check_dir_chain(cwd)
    target = rules_dir / f"{slug}.md"
    if is_link(target):
        raise ValueError(f"심볼릭 링크 · 정션 파일은 허용하지 않는다: {target}")
    if not target.resolve().is_relative_to(rules_dir.resolve()):
        raise ValueError(f"규칙 경로가 격리 폴더 밖을 가리킨다: {target}")
    return target


def _read_manifest(rules_dir: Path) -> dict[str, str]:
    """승인 해시 매니페스트를 읽는다. 없거나 링크 · 크기 초과 · 깨진 형식이면 빈 dict(승인 0건)."""
    manifest = rules_dir / _MANIFEST
    try:
        if is_link(manifest) or not manifest.is_file():
            return {}
        with manifest.open("rb") as stream:
            raw = stream.read(_MAX_MANIFEST_BYTES + 1)
        if len(raw) > _MAX_MANIFEST_BYTES:
            return {}
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):  # UnicodeDecodeError · JSONDecodeError는 ValueError다.
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def _write_manifest(rules_dir: Path, manifest: dict[str, str]) -> None:
    target = rules_dir / _MANIFEST
    if is_link(target):
        raise ValueError(f"심볼릭 링크 · 정션 파일은 허용하지 않는다: {target}")
    text = json.dumps(dict(sorted(manifest.items())), ensure_ascii=True, indent=2) + "\n"
    write_atomic(target, text.encode("utf-8"), backup=False)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def list_rules(cwd: Path | None = None) -> list[str]:
    """현재 프로젝트의 모듈형 규칙 이름 목록을 정렬해 돌려준다."""
    rules_dir = _check_dir_chain(cwd)
    if not rules_dir.is_dir():
        return []
    names: list[str] = []
    for entry in sorted(rules_dir.iterdir(), key=lambda p: p.name):
        if entry.suffix != ".md" or is_link(entry) or not entry.is_file():
            continue
        if _SLUG.fullmatch(entry.stem) is not None:
            names.append(entry.stem)
    return names


def read_rule(name: str, cwd: Path | None = None) -> str:
    """지정한 프로젝트 규칙 본문을 읽어 돌려준다."""
    target = _rule_path(name, cwd)
    if not target.is_file():
        raise FileNotFoundError(f"규칙이 없다: {name}")
    return target.read_text(encoding="utf-8")


def approved_rules(cwd: Path | None = None) -> list[tuple[str, str]]:
    """주입해도 되는 규칙만 `(이름, 본문)`으로 돌려준다.

    승인 해시 일치 · 파일 상한 · 누적 상한 · `guard.scan` 통과를 모두 만족해야 한다.
    """
    rules_dir = _check_dir_chain(cwd)
    manifest = _read_manifest(rules_dir)
    approved: list[tuple[str, str]] = []
    total = 0
    for name in list_rules(cwd):
        expected = manifest.get(name)
        if expected is None:
            continue
        try:
            with (rules_dir / f"{name}.md").open("rb") as stream:
                data = stream.read(MAX_RULE_BYTES + 1)  # 거대 파일을 통째로 읽지 않는다.
        except OSError:
            continue
        if len(data) > MAX_RULE_BYTES or total + len(data) > MAX_TOTAL_BYTES:
            continue
        if _sha256(data) != expected:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if guard.scan(text):
            continue
        total += len(data)
        approved.append((name, text))
    return approved


def unapproved_rules_summary() -> list[tuple[str, str, str]]:
    """전체 프로젝트(`local_dir()/projects/*/rules`, 링크 제외)에서 주입되지 않는 규칙 `(프로젝트ID, 이름, 사유)` 목록을 돌려준다."""
    local = paths.local_dir()
    projects_root = local / "projects"
    if is_link(local) or is_link(projects_root) or not projects_root.is_dir():
        return []
    found: list[tuple[str, str, str]] = []
    for proj_dir in sorted(projects_root.iterdir(), key=lambda p: p.name):
        if is_link(proj_dir) or not proj_dir.is_dir():
            continue
        rules_dir = proj_dir / "rules"
        if is_link(rules_dir) or not rules_dir.is_dir():
            continue
        manifest = _read_manifest(rules_dir)
        total = 0
        for entry in sorted(rules_dir.iterdir(), key=lambda p: p.name):
            if entry.suffix != ".md" or is_link(entry) or not entry.is_file():
                continue
            name = entry.stem
            if _SLUG.fullmatch(name) is None:
                continue
            expected = manifest.get(name)
            if expected is None:
                found.append((proj_dir.name, name, "해시"))
                continue
            try:
                with entry.open("rb") as stream:
                    data = stream.read(MAX_RULE_BYTES + 1)
            except OSError:
                found.append((proj_dir.name, name, "크기"))
                continue
            if len(data) > MAX_RULE_BYTES or total + len(data) > MAX_TOTAL_BYTES:
                found.append((proj_dir.name, name, "크기"))
                continue
            if _sha256(data) != expected:
                found.append((proj_dir.name, name, "해시"))
                continue
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                found.append((proj_dir.name, name, "가드"))
                continue
            if guard.scan(text):
                found.append((proj_dir.name, name, "가드"))
                continue
            total += len(data)
    return found


def add_rule(name: str, body: str, cwd: Path | None = None) -> Path:
    """규칙을 검증해 원자적으로 저장하고 승인 해시를 남긴다. 사람 승인(`confirm_human`) 뒤에만 부른다."""
    target = _rule_path(name, cwd)
    data = validate_body(body).encode("utf-8")
    others = sum(len(text.encode("utf-8")) for rule, text in approved_rules(cwd) if rule != name)
    if others + len(data) > MAX_TOTAL_BYTES:
        raise ValueError(
            f"프로젝트 규칙 합계가 너무 크다 ({others + len(data)}바이트 > {MAX_TOTAL_BYTES}바이트)."
        )
    rules_dir = target.parent
    manifest = _read_manifest(rules_dir)
    # 파일을 먼저 쓴다. 매니페스트 기록 전에 멈추면 해시 불일치로 주입되지 않는다(fail-closed).
    write_atomic(target, data, backup=False)
    manifest[name] = _sha256(data)
    _write_manifest(rules_dir, manifest)
    return target


def remove_rule(name: str, cwd: Path | None = None) -> Path:
    """지정한 프로젝트 규칙 파일을 삭제한다."""
    target = _rule_path(name, cwd)
    if not target.is_file():
        raise FileNotFoundError(f"규칙이 없다: {name}")
    manifest = _read_manifest(target.parent)
    if manifest.pop(name, None) is not None:
        # 승인을 먼저 지운다. 삭제 중에 멈춰도 남은 파일은 주입되지 않는다.
        _write_manifest(target.parent, manifest)
    target.unlink()
    return target


def render_project_rules(cwd: Path | None = None) -> str:
    """승인 검증을 통과한 규칙만 마크다운 섹션으로 합쳐 돌려준다. 없으면 빈 문자열."""
    sections: list[str] = []
    for name, text in approved_rules(cwd):
        body = text.strip()
        if body:
            sections.append(f"## {name}\n\n{body}")
    return ("\n\n".join(sections) + "\n") if sections else ""


def run_hook(stdin_text: str) -> str:
    """Claude SessionStart 훅: stdin JSON의 `cwd` 프로젝트 규칙을 컨텍스트 JSON으로 돌려준다.

    승인된 규칙이 없거나 오류가 나면 빈 문자열을 돌려준다(주입 0바이트, fail-closed).
    """
    try:
        payload = json.loads(stdin_text) if isinstance(stdin_text, str) and stdin_text.strip() else {}
        if not isinstance(payload, dict):
            return ""
        raw_cwd = payload.get("cwd")
        if raw_cwd is None or raw_cwd == "":
            target = Path.cwd()
        elif isinstance(raw_cwd, str):
            target = Path(raw_cwd)
        else:
            return ""
        rendered = render_project_rules(target)
        if not rendered:
            return ""
        context = f"# 프로젝트 규칙 (clew project)\n\n{rendered.strip()}\n"
        output = {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": context,
            }
        }
        return json.dumps(output, ensure_ascii=True)
    except Exception:
        return ""
