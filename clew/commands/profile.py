"""`clew profile export / import`: 비밀값·개인 경로 없는 규칙·프로필 스냅샷 이식."""

import argparse
import json
import re
import sys
from pathlib import Path

from clew.commands.init import confirm_human
from clew.core import guard, lock, packs, profile_repo
from clew.core.atomic import write_atomic
from clew.core.paths import profile_dir

_SAFE_RULE_NAME = re.compile(r"^[A-Za-z0-9._-]+\.md$")
_MAX_IMPORT_BYTES = 1_048_576


def build_snapshot() -> dict:
    """현재 profile.json과 승인 규칙을 개인 경로 없이 스냅샷 dict로 만든다."""
    prof = profile_repo.read_profile()
    orca = dict(prof.get("orca") or {})
    orca.pop("vault", None)  # 로컬 절대 볼트 경로는 내보내지 않는다.
    clean_profile = {
        "agents": list(prof.get("agents", [])),
        "language": prof.get("language", "ko"),
        "extras": list(prof.get("extras", [])),
    }
    if orca:
        clean_profile["orca"] = orca
    rules_root = profile_dir() / "rules"
    rules: dict[str, str] = {}
    if rules_root.is_dir():
        for path in sorted(rules_root.glob("*.md")):
            if path.is_file() and _SAFE_RULE_NAME.fullmatch(path.name):
                rules[path.name] = path.read_text(encoding="utf-8-sig")
    installed_packs: list[str] = []
    folders, _ = packs.all_installed_folders()
    for folder in folders:
        mark = packs._read_mark(folder)
        name = mark.get("name")
        if isinstance(name, str) and name not in installed_packs:
            installed_packs.append(name)
    return {
        "v": 1,
        "profile": clean_profile,
        "rules": rules,
        "packs": sorted(installed_packs),
    }


def _check_clean(text: str, label: str) -> list[str]:
    findings = guard.scan(text, [])
    return [f"{label}:{f.line}: {f.kind}" for f in findings]


def _run_export(args: argparse.Namespace) -> int:
    try:
        snap = build_snapshot()
    except (FileNotFoundError, ValueError, OSError) as error:
        print(f"profile export 실패: {error}", file=sys.stderr)
        return 1
    payload = json.dumps(snap, ensure_ascii=False, indent=2) + "\n"
    issues = _check_clean(payload, "snapshot")
    if issues:
        print("비밀값 또는 개인 경로가 감지돼 내보내기를 차단했다:", file=sys.stderr)
        for line in issues[:10]:
            print(f"  - {line}", file=sys.stderr)
        return 1
    if args.out:
        out_path = Path(args.out)
        write_atomic(out_path, payload.encode("utf-8"))
        print(f"내보냄: {out_path} (규칙 {len(snap['rules'])}개 · 팩 {len(snap['packs'])}개)")
    else:
        print(payload, end="")
    return 0


def _validate_snapshot(data: object) -> dict:
    if not isinstance(data, dict) or data.get("v") != 1:
        raise ValueError("지원하지 않는 스냅샷 형식이다 (v=1 필요)")
    prof = data.get("profile")
    rules = data.get("rules")
    if not isinstance(prof, dict) or not isinstance(rules, dict):
        raise ValueError("profile 또는 rules 필드가 올바르지 않다")
    for name, body in rules.items():
        if not isinstance(name, str) or not _SAFE_RULE_NAME.fullmatch(name) or not isinstance(body, str):
            raise ValueError(f"허용되지 않는 규칙 파일 이름 또는 본문: {name!r}")
    return data


def _run_import(args: argparse.Namespace) -> int:
    src = Path(args.file)
    try:
        if not src.is_file() or src.stat().st_size > _MAX_IMPORT_BYTES:
            raise ValueError(f"읽을 수 없거나 1MB를 넘는 파일이다: {src}")
        raw = src.read_text(encoding="utf-8-sig")
        issues = _check_clean(raw, src.name)
        if issues:
            raise ValueError("비밀값 또는 개인 경로가 포함돼 가져오기를 차단했다: " + ", ".join(issues[:5]))
        snap = _validate_snapshot(json.loads(raw))
    except (OSError, ValueError) as error:
        print(f"profile import 실패: {error}", file=sys.stderr)
        return 1

    rules: dict[str, str] = snap["rules"]
    pack_names = snap.get("packs") if isinstance(snap.get("packs"), list) else []
    preview_lines = [
        f"가져올 스냅샷: {src}",
        f"  규칙 파일 {len(rules)}개: {', '.join(sorted(rules)) or '(없음)'}",
    ]
    if pack_names:
        preview_lines.append(f"  참고 팩 목록 ({len(pack_names)}개, 별도 설치): {', '.join(str(p) for p in pack_names)}")
    preview = "\n".join(preview_lines)
    print(preview)
    if not confirm_human("clew profile import", preview):
        print("취소했다. 바꾼 것이 없다.")
        return 1

    try:
        with lock.held():
            cur = profile_repo.read_profile()
            incoming = snap["profile"]
            if isinstance(incoming.get("extras"), list):
                merged_extras = list(dict.fromkeys([*cur.get("extras", []), *incoming["extras"]]))
                cur["extras"] = merged_extras
            if isinstance(incoming.get("orca"), dict):
                cur_orca = dict(cur.get("orca") or {})
                for k, v in incoming["orca"].items():
                    if k != "vault":
                        cur_orca[k] = v
                cur["orca"] = cur_orca
            write_atomic(profile_dir() / "profile.json", (json.dumps(cur, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            rules_root = profile_dir() / "rules"
            rules_root.mkdir(parents=True, exist_ok=True)
            for name, body in rules.items():
                write_atomic(rules_root / name, body.encode("utf-8"))
            profile_repo.run_git("add", "profile.json", "rules")
            status = profile_repo.run_git("status", "--porcelain")
            if status.strip():
                profile_repo.run_git("commit", "-m", f"profile: import {len(rules)} rules from {src.name}")
    except (lock.Busy, OSError, ValueError, profile_repo.GitError) as error:
        print(f"profile import 실패: {error}", file=sys.stderr)
        return 1

    print(f"가져오기 끝 (규칙 {len(rules)}개 반영). `clew sync`로 에이전트 지시 파일에 적용한다.")
    if pack_names:
        print("팩 설치: " + " / ".join(f"clew packs install {p}" for p in pack_names[:5]))
    return 0


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="clew profile")
    sub = parser.add_subparsers(dest="action", required=True)
    p_exp = sub.add_parser("export", help="비밀값·개인 경로를 제외한 프로필 스냅샷 내보내기")
    p_exp.add_argument("--out", help="저장할 JSON 파일 경로 (생략하면 표준 출력)")
    p_imp = sub.add_parser("import", help="스냅샷 JSON에서 프로필과 규칙 가져오기 (사람 승인 필요)")
    p_imp.add_argument("file", help="가져올 스냅샷 JSON 파일 경로")
    args = parser.parse_args(argv)
    if args.action == "export":
        return _run_export(args)
    return _run_import(args)
