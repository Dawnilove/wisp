"""프로젝트(레포)별 모듈형 규칙 관리.

Git 저장소 안에는 파일을 전혀 만들지 않고, 사용자 로컬 격리 폴더
(`paths.local_dir() / "projects" / <proj-hash-12> / "rules"`)에 `<slug>.md`로 보관한다.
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
    return body.replace("\r\n", "\n").rstrip("\n") + "\n"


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


def add_rule(name: str, body: str, cwd: Path | None = None) -> Path:
    """규칙 이름과 본문을 검증한 뒤 격리 폴더에 원자적으로 저장한다."""
    target = _rule_path(name, cwd)
    content = validate_body(body)
    write_atomic(target, content.encode("utf-8"), backup=False)
    return target


def remove_rule(name: str, cwd: Path | None = None) -> Path:
    """지정한 프로젝트 규칙 파일을 삭제한다."""
    target = _rule_path(name, cwd)
    if not target.is_file():
        raise FileNotFoundError(f"규칙이 없다: {name}")
    target.unlink()
    return target


def render_project_rules(cwd: Path | None = None) -> str:
    """현재 프로젝트의 모든 규칙을 마크다운 섹션으로 합쳐 돌려준다. 규칙이 없으면 빈 문자열."""
    names = list_rules(cwd)
    if not names:
        return ""
    sections: list[str] = []
    for name in names:
        body = read_rule(name, cwd).strip()
        if body:
            sections.append(f"## {name}\n\n{body}")
    return ("\n\n".join(sections) + "\n") if sections else ""


def run_hook(stdin_text: str) -> str:
    """Claude SessionStart 훅: stdin JSON의 `cwd` 프로젝트 규칙을 컨텍스트 JSON으로 돌려준다.

    규칙이 없거나 오류가 나면 빈 문자열을 돌려준다(토큰 0, fail-open).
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
