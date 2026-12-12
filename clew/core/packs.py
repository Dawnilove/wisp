"""외부 스킬 팩: 매니페스트 검사, commit SHA 고정 설치, 통째 백업 규칙으로 안전한 교체 · 제거."""

import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

from clew.core import adapters, guard, lock, paths, profile_repo
from clew.core.atomic import dedupe_paths, is_link
from clew.core.paths import AGENTS

MARK = ".clew-pack.json"
MAX_FILES = 500
MAX_BYTES = 5 * 1024 * 1024
GIT_TIMEOUT = 120
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_SHA = re.compile(r"[0-9a-f]{40}")
_GITHUB_SPEC = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")


class PackError(ValueError):
    """매니페스트 · 출처가 규칙에 맞지 않거나 내려받지 못했다."""


class InstallResult(NamedTuple):
    installed: list[Path]
    warnings: list[str]
    up_to_date: list[Path]


def manifest_path() -> Path:
    return adapters.packs_root() / "manifest.json"


@contextlib.contextmanager
def _pack_lock():
    paths.clew_dir().mkdir(parents=True, exist_ok=True)
    with lock.held():
        yield


# --- 매니페스트 ------------------------------------------------------------------


def _line(value: object, limit: int) -> bool:
    # 미리보기에 그대로 보인다. `isprintable`이 개행 · 제어 · 방향 제어 문자를 막는다.
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def _relative(value: object) -> bool:
    return (_line(value, 200) and "\\" not in value and ":" not in value
            and not value.startswith("/") and ".." not in value.split("/"))


def _problem(pack: object, schemes: tuple[str, ...]) -> str | None:
    """틀린 필드 이름. 맞으면 None."""
    if not isinstance(pack, dict):
        return "항목"
    name, source, agents = pack.get("name"), pack.get("source"), pack.get("agents")
    if not isinstance(name, str) or not _NAME.fullmatch(name) or name == "evolve":
        return "name"
    if pack.get("kind") != "skill":
        return "kind"
    if not _line(pack.get("description"), 200):
        return "description"
    if source == "local":
        if "commit" in pack or "path" in pack:
            return "commit · path (local에는 없어야 한다)"
    else:
        if not _line(source, 500) or not source.startswith(schemes):
            return "source"
        commit = pack.get("commit")
        if not isinstance(commit, str) or not _SHA.fullmatch(commit):
            return "commit"
        if "path" in pack and not _relative(pack["path"]):
            return "path"
    if not _line(pack.get("license"), 64):
        return "license"
    if not isinstance(agents, list) or not agents or any(agent not in AGENTS for agent in agents):
        return "agents"
    return None


def load_manifest(path: Path | None = None, allow_file: bool = False) -> list[dict]:
    """하나라도 틀리면 매니페스트 전체를 거부한다. `allow_file`(`file://` 출처)은 시험만 쓴다."""
    schemes = ("https://", "file://") if allow_file else ("https://",)
    path = path or manifest_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as error:
        raise PackError(f"{path}을 읽지 못했다: {error}") from None
    if not (isinstance(data, dict) and type(data.get("v")) is int and data["v"] == 1
            and isinstance(data.get("packs"), list)):
        raise PackError(f'{path}: 최상위는 {{"v": 1, "packs": [...]}}여야 한다')
    names = set()
    for number, pack in enumerate(data["packs"], 1):
        problem = _problem(pack, schemes)
        if problem is None and pack["name"] in names:
            problem = "name (겹친다)"
        if problem:
            raise PackError(f"{path}: {number}번째 팩의 {problem}이 틀렸다")
        names.add(pack["name"])
    return data["packs"]


# --- 외부 GitHub 저장소 ------------------------------------------------------------


def github_url(owner: str, repo: str) -> str:
    """외부 GitHub 저장소 URL. 항상 `https://github.com/`으로 고정한다."""
    return f"https://github.com/{owner}/{repo}.git"


def parse_github_spec(spec: str, subpath: str | None = None) -> tuple[str, str, str]:
    """`<owner/repo>` 형식 검증 후 `(owner, repo, name)`을 돌려준다."""
    if not _line(spec, 200) or not _GITHUB_SPEC.fullmatch(spec):
        raise PackError(f"GitHub 저장소 형식(<owner/repo>)이 아니다: {spec}")
    owner, repo = spec.split("/", 1)
    if (".." in owner or ".." in repo
            or owner in (".", "..") or repo in (".", "..")
            or owner.startswith("-") or repo.startswith("-")):
        raise PackError(f"GitHub 저장소 이름이 규칙에 맞지 않는다: {spec}")
    if subpath is not None:
        if not _relative(subpath) or not subpath.strip("/"):
            raise PackError(f"path가 규칙에 맞지 않는다: {subpath}")
        raw_name = subpath.strip("/").split("/")[-1].lower()
    else:
        raw_name = repo.lower()
    if not _NAME.fullmatch(raw_name) or raw_name == "evolve":
        raise PackError(f"팩 이름이 규칙에 맞지 않는다: {raw_name}")
    return owner, repo, raw_name


def resolve_remote_head(url: str) -> str:
    """원격 저장소 기본 브랜치(HEAD)의 40자리 commit SHA를 조회한다."""
    try:
        output = profile_repo.git_at(
            Path(tempfile.gettempdir()), "ls-remote", "--", url, "HEAD", timeout=GIT_TIMEOUT,
        )
    except profile_repo.GitError as error:
        raise PackError(f"{url}: 원격 HEAD를 조회하지 못했다. {error}") from None
    for line in output.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "HEAD" and _SHA.fullmatch(parts[0]):
            return parts[0]
    raise PackError(f"{url}: 원격 HEAD 커밋 SHA를 찾지 못했다")


def resolve_github_pack(spec: str, subpath: str | None = None, *, allow_file: bool = False) -> dict:
    """매니페스트 밖 외부 GitHub 저장소의 HEAD SHA를 조회해 합성 pack dict를 만든다.

    `allow_file`(`file://` 출처)은 시험만 쓴다."""
    owner, repo, name = parse_github_spec(spec, subpath)
    url = github_url(owner, repo)
    schemes = ("https://", "file://") if allow_file else ("https://",)
    if not _line(url, 500) or not url.startswith(schemes):
        raise PackError(f"허용되지 않은 출처 URL이다: {url}")
    agents = list(profile_repo.read_profile()["agents"])
    commit = resolve_remote_head(url)
    clean_path = subpath.strip("/") if subpath is not None else None
    description = f"외부 GitHub 저장소 ({owner}/{repo}" + (f", path={clean_path})" if clean_path else ")")
    pack: dict = {
        "name": name,
        "kind": "skill",
        "description": description,
        "source": url,
        "commit": commit,
        "license": "unknown (외부 GitHub)",
        "agents": agents,
    }
    if clean_path is not None:
        pack["path"] = clean_path
    if agents:
        problem = _problem(pack, schemes)
        if problem:
            raise PackError(f"외부 팩 {problem}이 규칙에 맞지 않는다")
    return pack


# --- 대상 폴더 --------------------------------------------------------------------


def targets(pack: dict) -> list[Path]:
    """profile의 에이전트 ∩ 팩의 에이전트마다 1곳. 정션으로 같은 실제 폴더를 공유하면 1번만 포함한다."""
    agents = [a for a in profile_repo.read_profile()["agents"] if a in pack["agents"]]
    return dedupe_paths([adapters.skill_target(a).parent / pack["name"] for a in agents])


def _skill_roots() -> list[Path]:
    return dedupe_paths([adapters.skill_target(a).parent for a in AGENTS])


def _is_pack(folder: Path) -> bool:
    # 링크 폴더는 clew가 만들지 않는다. 지우면 가리키는 쪽이 지워진다.
    return not is_link(folder) and (folder / MARK).is_file() and not is_link(folder / MARK)


def _read_mark(folder: Path) -> dict:
    try:
        data = json.loads((folder / MARK).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def state(pack: dict, folder: Path) -> str:
    """"설치됨" | "없음" | "다른 커밋" | "비-clew 폴더"."""
    if not os.path.lexists(folder):
        return "없음"
    if not _is_pack(folder):
        return "비-clew 폴더"
    mark = _read_mark(folder)
    same = mark.get("name") == pack["name"] and mark.get("commit") == pack.get("commit")
    return "설치됨" if same else "다른 커밋"


# --- 설치 · 백업 · 정리 -----------------------------------------------------------


def _writable_and_retry(function, path, _) -> None:
    mode = stat.S_IRUSR | stat.S_IWUSR | (stat.S_IXUSR if os.path.isdir(path) else 0)
    os.chmod(path, mode)  # git 객체는 읽기 전용이라 Windows에서 지워지지 않는다. POSIX에서는 읽기 권한을 유지한다.
    function(path)


def _remove_tree(folder: Path) -> None:
    shutil.rmtree(folder, onerror=_writable_and_retry)


def _unlink_writable(path: Path) -> None:
    try:
        os.unlink(path)
    except OSError:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        os.unlink(path)


def _remove_pristine_tree(folder: Path) -> None:
    """표식(`.clew-pack.json`)을 마지막에 지운다. 중간에 실패해도 재실행이 잔여 폴더를 찾을 수 있다."""
    mark = folder / MARK
    for entry in sorted(folder.iterdir()):
        if entry == mark:
            continue
        if entry.is_dir() and not is_link(entry):
            _remove_tree(entry)
        else:
            _unlink_writable(entry)
    if os.path.lexists(mark):
        _unlink_writable(mark)
    folder.rmdir()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _mark_files(mark: dict) -> dict[str, str] | None:
    files = mark.get("files")
    if isinstance(files, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
        return files
    return None


def _is_pristine(folder: Path) -> bool:
    """폴더가 설치한 그대로(유효한 표식 해시와 실제 파일 목록이 대소문자 포함 일치, 링크 · 정션 없음)인가."""
    if not _is_pack(folder):
        return False
    mark = _read_mark(folder)
    if type(mark.get("v")) is not int or mark["v"] != 1 or not isinstance(mark.get("name"), str):
        return False
    recorded = _mark_files(mark)
    if recorded is None:
        return False
    recorded_dirs: set[str] = set()
    for key in recorded:
        parent = Path(key).parent
        while parent != Path("."):
            recorded_dirs.add(parent.as_posix())
            parent = parent.parent
    scanned: dict[str, Path] = {}
    for current, names, found in os.walk(folder):
        for name in names:
            sub = Path(current, name)
            if is_link(sub):
                return False  # 하위 정션 · 링크가 있으면 절대 지우지 않는다.
            rel_dir = sub.relative_to(folder)
            if "__pycache__" in rel_dir.parts:
                continue
            if rel_dir.as_posix() not in recorded_dirs:
                return False  # 기록에 없는 하위 폴더(빈 폴더 포함)도 사용자 변경으로 본다.
        for name in found:
            path = Path(current, name)
            if is_link(path):
                return False
            rel = path.relative_to(folder)
            if rel == Path(MARK) or "__pycache__" in rel.parts:
                continue
            scanned[rel.as_posix()] = path
    if set(scanned) != set(recorded):
        return False
    for key, path in scanned.items():
        if _sha256(path) != recorded[key]:
            return False
    return True


def _rename_into(folder: Path, root: Path, label: str) -> Path:
    """폴더를 `root` 아래 겹치지 않는 이름으로 `os.rename`한다."""
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = f"{label}-{stamp}"
    dest = root / base
    seq = 1
    while os.path.lexists(dest):
        dest = root / f"{base}-{seq}"
        seq += 1
    os.rename(folder, dest)
    return dest


def _backup_folder(folder: Path, label: str) -> Path:
    """폴더를 통째 `~/.clew/backup/packs/`로 `os.rename`한다. 복사 후 삭제하지 않는다.

    다른 볼륨이라 옮길 수 없으면(스킬 루트가 다른 드라이브로 가는 정션) 같은 볼륨인 실제 스킬 루트의 부모 아래
    `clew-pack-backup/`으로 옮긴다. 에이전트가 스킬로 읽는 폴더 밖이다."""
    try:
        return _rename_into(folder, paths.pack_backup_dir(), label)
    except OSError as error:
        if error.errno != errno.EXDEV:  # Windows 오류 17(ERROR_NOT_SAME_DEVICE)도 EXDEV로 온다
            raise
    return _rename_into(folder, Path(os.path.realpath(folder)).parent.parent / "clew-pack-backup", label)


def _dispose_pack_folder(folder: Path, label: str, warnings: list[str]) -> None:
    """설치한 그대로이면 삭제하고, 아니면 `~/.clew/backup/packs/`로 통째 이동한다."""
    if _is_pristine(folder):
        staging = _rename_into(folder, folder.parent, f".{folder.name}.clew-rm")
        _remove_pristine_tree(staging)
        return
    dest = _backup_folder(folder, label)
    warnings.append(f"{folder}: 사용자가 추가 · 수정했거나 판정할 수 없는 파일이 있어 백업으로 옮겼다: {dest}")


def _recover_interrupted(target: Path, warnings: list[str]) -> None:
    """다운로드 전에 직전 교체 중단 잔여물(`.clew-old`, `.clew-new`)을 복구 · 정리한다."""
    old = target.with_name(target.name + ".clew-old")
    new = target.with_name(target.name + ".clew-new")
    if os.path.lexists(old):
        if is_link(old):
            raise PackError(f"링크인 잔여 폴더가 있다: {old}")
        if not os.path.lexists(target):
            os.rename(old, target)
        else:
            _dispose_pack_folder(old, f"{target.name}-old", warnings)
    if os.path.lexists(new):
        if is_link(new):
            raise PackError(f"링크인 잔여 폴더가 있다: {new}")
        _dispose_pack_folder(new, f"{target.name}-new", warnings)


def _download(pack: dict, temp: Path) -> Path:
    """`commit`을 체크아웃한 저장소 폴더."""
    repo = temp / "repo"
    repo.mkdir()
    options = ("-c", "core.symlinks=false")
    try:
        profile_repo.git_at(repo, *options, "init", "-q", timeout=GIT_TIMEOUT)
        profile_repo.git_at(repo, "remote", "add", "origin", pack["source"], timeout=GIT_TIMEOUT)
        profile_repo.git_at(
            repo, *options, "fetch", "--quiet", "--depth", "1", "--filter=blob:none",
            "--no-tags", "origin", pack["commit"], timeout=GIT_TIMEOUT,
        )
        if pack.get("path"):
            pattern = f"/{pack['path'].strip('/')}/"
            profile_repo.git_at(repo, "sparse-checkout", "init", "--no-cone", timeout=GIT_TIMEOUT)
            profile_repo.git_at(repo, "sparse-checkout", "set", "--", pattern, timeout=GIT_TIMEOUT)
        profile_repo.git_at(repo, *options, "checkout", "--quiet", "--detach", "FETCH_HEAD",
                            timeout=GIT_TIMEOUT)
        head = profile_repo.git_at(repo, "rev-parse", "HEAD").strip()
    except profile_repo.GitError as error:
        raise PackError(f"{pack['name']}: 내려받지 못했다. {error}") from None
    if head != pack["commit"]:
        raise PackError(f"{pack['name']}: 받은 커밋 {head}이 매니페스트의 {pack['commit']}와 다르다")
    return repo


def _source_files(repo: Path, origin: Path) -> tuple[Path, list[Path]]:
    """(원본 폴더, 복사할 파일의 상대 경로). `.git`과 링크는 뺀다."""
    folder = origin.resolve()
    if not folder.is_relative_to(repo.resolve()) or not folder.is_dir():
        raise PackError(f"원본 폴더가 없거나 저장소 밖이다: {origin.name}")
    if not (folder / "SKILL.md").is_file() or is_link(folder / "SKILL.md"):
        raise PackError("원본 폴더에 SKILL.md가 없다")
    files: list[Path] = []
    size = 0
    for current, names, found in os.walk(folder):
        # os.walk는 정션을 따라간다. 여기서 뺀다.
        names[:] = [n for n in names if n.lower() != ".git" and n != "__pycache__" and not is_link(Path(current, n))]
        for name in found:
            path = Path(current, name)
            if name.lower() == ".git" or is_link(path):
                continue
            files.append(path.relative_to(folder))
            size += path.stat().st_size
            if len(files) > MAX_FILES or size > MAX_BYTES:
                raise PackError(f"팩이 너무 크다 (파일 {MAX_FILES}개 · 5MB까지)")
    return folder, files


def _replace_folder(
    pack: dict, source: Path, files: list[Path], new_hashes: dict[str, str], target: Path, warnings: list[str]
) -> None:
    """새 폴더를 옆에 만들고 이름 바꾸기로 교체한다. 기존 폴더가 그대로가 아니면 통째 백업으로 옮긴다."""
    new = target.with_name(target.name + ".clew-new")
    old = target.with_name(target.name + ".clew-old")
    mark = {"v": 1, "name": pack["name"], "source": pack["source"], "commit": pack.get("commit"),
            "license": pack["license"], "files": new_hashes}
    try:
        new.mkdir(parents=True)
        (new / MARK).write_text(json.dumps(mark, ensure_ascii=False) + "\n", encoding="utf-8")
        for relative in files:
            if relative == Path(MARK):
                continue
            (new / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / relative, new / relative)

        if not os.path.lexists(target):
            os.rename(new, target)
            return

        if _is_pristine(target):
            os.rename(target, old)
            try:
                os.rename(new, target)
            except OSError:
                os.rename(old, target)
                raise
            try:
                _remove_tree(old)
            except OSError as error:
                warnings.append(f"{old}: 옛 폴더를 지우지 못했다: {error}")
            return

        # 설치한 그대로가 아니다: 통째 백업으로 이동 실패 시 target을 건드리지 않고 그대로 실패한다.
        dest = _backup_folder(target, target.name)
        try:
            os.rename(new, target)
        except OSError:
            os.rename(dest, target)
            raise
        warnings.append(f"{target}: 사용자가 추가 · 수정했거나 판정할 수 없는 파일이 있어 백업으로 옮겼다: {dest}")
    finally:
        if new.exists():
            shutil.rmtree(new, ignore_errors=True)


class Staged(NamedTuple):
    """임시 폴더에 내려받아 검증한 팩 본문."""
    source: Path
    files: list[Path]
    hashes: dict[str, str]


@contextlib.contextmanager
def stage_pack(pack: dict, warnings: list[str]):
    """`commit`을 임시 폴더로 내려받아 검증한 본문을 준다. 끝나면(거부 · 오류 포함) 임시 폴더를 지운다."""
    temp = Path(tempfile.mkdtemp(prefix="clew-pack-"))
    try:
        if pack["source"] == "local":
            repo = adapters.packs_root()
            origin = repo / pack["name"]
        else:
            repo = _download(pack, temp)
            origin = repo / pack.get("path", "")
        source, files = _source_files(repo, origin)
        yield Staged(source, files, {rel.as_posix(): _sha256(source / rel) for rel in files if rel != Path(MARK)})
    finally:
        try:
            _remove_tree(temp)
        except OSError as error:
            warnings.append(f"{temp}: 임시 폴더를 지우지 못했다: {error}")


PREVIEW_LINES = 20
PREVIEW_CHARS = 1200
PREVIEW_FILES = 20
PREVIEW_FINDINGS = 5
_EXEC_EXTS = frozenset({".py", ".sh", ".ps1", ".cmd", ".bat", ".js", ".ts", ".exe"})


def _printable(text: str) -> str:
    # 확인 창 · 터미널에 그대로 보인다. 제어 · 방향 제어 문자로 미리보기를 위장하지 못하게 한다.
    return "".join(ch if ch.isprintable() else "?" for ch in text)


def _strip_frontmatter(text: str) -> str:
    """앞쪽 YAML frontmatter(`--- ... ---`)를 건너뛴 본문을 돌려준다. 본문이 비면 원문을 돌려준다."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            body = "\n".join(lines[index + 1:]).lstrip("\n")
            return body if body.strip() else text
    return text


def stage_summary(stage: Staged) -> list[str]:
    """사람이 승인 전에 볼 요약: 파일 목록 · 실행 파일 수 · 스테이징 경로 · `SKILL.md` 본문 · `guard.scan` 경고."""
    ordered = sorted(stage.files, key=lambda rel: rel.as_posix())
    sizes = [(rel, (stage.source / rel).stat().st_size) for rel in ordered]
    size = sum(item_size for _, item_size in sizes)
    exec_count = sum(1 for rel, _ in sizes if rel.suffix.lower() in _EXEC_EXTS)
    findings = []
    for rel, _ in sizes:
        text = (stage.source / rel).read_bytes().decode("utf-8", "replace")
        findings += [f"{rel.as_posix()}:{f.line} {f.kind}" for f in guard.scan(text)]
    file_lines = [
        f"  - {_printable(rel.as_posix())} ({item_size} B)"
        for rel, item_size in sizes[:PREVIEW_FILES]
    ]
    if len(sizes) > PREVIEW_FILES:
        file_lines.append(f"  - 외 {len(sizes) - PREVIEW_FILES}개")
    skill_raw = (stage.source / "SKILL.md").read_bytes().decode("utf-8", "replace")
    skill_body = _strip_frontmatter(skill_raw)[:PREVIEW_CHARS]
    preview = [f"  | {_printable(line)}" for line in skill_body.splitlines()[:PREVIEW_LINES]]
    lines = [
        f"파일: {len(sizes)}개 · {size} 바이트 (실행 파일 {exec_count}개)",
        *file_lines,
        f"스테이징 경로: {_printable(str(stage.source))}",
        "SKILL.md 미리보기:",
        *preview,
        f"guard.scan 경고: {len(findings)}건",
    ]
    lines += [f"  - {_printable(item)}" for item in findings[:PREVIEW_FINDINGS]]
    if len(findings) > PREVIEW_FINDINGS:
        lines.append(f"  - 외 {len(findings) - PREVIEW_FINDINGS}건")
    return lines


def install(pack: dict, warnings: list[str] | None = None, stage: Staged | None = None) -> InstallResult:
    """(설치한 폴더, 경고, 이미 최신이라 건너뛴 폴더). 실패는 PackError · OSError · lock.Busy.

    `stage`를 주면 다시 내려받지 않고 사람이 본 그 본문을 설치한다."""
    installed: list[Path] = []
    up_to_date: list[Path] = []
    notes = warnings if warnings is not None else []
    with _pack_lock():
        usable = []
        for target in targets(pack):
            _recover_interrupted(target, notes)
            if state(pack, target) == "비-clew 폴더":
                notes.append(f"{target}: clew 것이 아닌 같은 이름의 폴더가 있어 건너뛰었다")
            else:
                usable.append(target)
        if not usable:
            if not notes:
                notes.append(f"{pack['name']}: 설치할 에이전트가 profile에 없다")
            return InstallResult(installed, notes, up_to_date)
        with contextlib.nullcontext(stage) if stage is not None else stage_pack(pack, notes) as current:
            source, files, new_hashes = current
            for target in usable:
                mark = _read_mark(target) if _is_pack(target) else {}
                if (_is_pristine(target) and mark.get("name") == pack["name"]
                        and mark.get("commit") == pack.get("commit") and mark.get("files") == new_hashes):
                    notes.append(f"{target}: 이미 최신이라 건너뛰었다")
                    up_to_date.append(target)
                    continue
                _replace_folder(pack, source, files, new_hashes, target, notes)
                installed.append(target)
    return InstallResult(installed, notes, up_to_date)


# --- 제거 -------------------------------------------------------------------------


def installed_folders(name: str) -> list[Path]:
    """`name` 팩의 표시 파일이 있는 폴더(중단된 삭제 잔여 폴더 포함). 매니페스트에서 빠진 팩도 찾는다."""
    if not _NAME.fullmatch(name):  # 명령 인자다. `..`로 스킬 폴더 밖을 가리키지 못하게 한다.
        return []
    prefix = f".{name}.clew-rm-"
    folders: list[Path] = []
    for root in _skill_roots():
        folders.append(root / name)
        if root.is_dir():
            folders += [f for f in sorted(root.iterdir()) if f.name.startswith(prefix)]
    matched: list[Path] = []
    for f in folders:
        if not _is_pack(f):
            continue
        mark = _read_mark(f)
        # 표식 JSON이 깨져 비어 있어도 폴더명이 일치하면 안전 백업 대상으로 포함한다.
        if mark.get("name") == name or not mark:
            matched.append(f)
    return dedupe_paths(matched)


def all_installed_folders() -> tuple[list[Path], list[str]]:
    """모든 에이전트 스킬 폴더에서 `.clew-pack.json`이 있는 폴더와 읽기 오류 (실제 경로 중복 제거)."""
    found: list[Path] = []
    errors: list[str] = []
    for root in _skill_roots():
        try:
            if root.is_dir():
                found += [f for f in sorted(root.iterdir()) if _is_pack(f)]
        except OSError as error:
            errors.append(f"{root}: {error}")
    return dedupe_paths(found), errors


def remove(name: str, warnings: list[str] | None = None) -> list[Path]:
    folders = installed_folders(name)
    if not folders:
        return []
    notes = warnings if warnings is not None else []
    removed: list[Path] = []
    with _pack_lock():
        for folder in installed_folders(name):
            _dispose_pack_folder(folder, folder.name, notes)
            removed.append(folder)
    return removed


def remove_all(warnings: list[str] | None = None) -> list[Path]:
    """`uninstall`용. 표시 파일이 있는 폴더 전부. 1개가 실패해도 나머지를 처리하고 끝에 올린다."""
    candidates, errors = all_installed_folders()
    removed: list[Path] = []
    notes = warnings if warnings is not None else []
    if candidates:
        with _pack_lock():
            for folder in candidates:
                try:
                    _dispose_pack_folder(folder, folder.name, notes)
                    removed.append(folder)
                except OSError as error:
                    errors.append(f"{folder}: {error}")
    if errors:
        raise PackError("팩을 지우지 못했다: " + " / ".join(errors))
    return removed
