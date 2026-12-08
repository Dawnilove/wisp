"""파일 1개를 안전하게 쓴다: 하드링크 · 읽기 전용 거부 → 백업 → 임시 파일 → fsync → 교체."""

import os
import stat
from datetime import datetime, timezone
from pathlib import Path


def is_link(path: Path) -> bool:
    """심볼릭 링크 또는 정션. `os.path.isjunction`은 3.12부터라 쓰지 않는다."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISLNK(info.st_mode) or bool(reparse)


def display_path(path: Path) -> str:
    """미리보기 표시용. 정션 · 링크 등으로 실제 경로가 다르면 실제 경로를 같이 보인다."""
    real = path.resolve()
    if os.path.normcase(os.path.abspath(path)) != os.path.normcase(real):
        return f"{path} -> {real}"
    return str(path)


def dedupe_paths(items: list[Path]) -> list[Path]:
    """실제 경로(`resolve()`) 기준으로 중복을 제거해 첫 번째 경로만 남긴다."""
    seen: set[str] = set()
    result: list[Path] = []
    for path in items:
        key = os.path.normcase(path.resolve())
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def dedupe_plans(plans: list[tuple[Path, bytes]]) -> list[tuple[Path, bytes]]:
    """같은 실제 파일에 대한 계획을 정리한다. 내용이 같으면 1번만 남기고, 다르면 두 경로를 보이고 중단한다."""
    seen: dict[str, tuple[Path, bytes]] = {}
    result: list[tuple[Path, bytes]] = []
    for path, data in plans:
        real = path.resolve()
        key = os.path.normcase(real)
        if key in seen:
            prev_path, prev_data = seen[key]
            if prev_data != data:
                raise ValueError(
                    f"서로 다른 두 경로가 같은 실제 파일을 가리키고 쓸 내용이 다르다: "
                    f"{prev_path}, {path} (실제 경로: {real})"
                )
            continue
        seen[key] = (path, data)
        result.append((path, data))
    return result


def check_writable(path: Path) -> None:
    """쓸 수 없는 대상이면 OSError. 없는 파일은 통과한다."""
    real = path.resolve()  # 링크를 쓰는 사용자의 링크가 일반 파일로 바뀌지 않게 실제 파일을 본다.
    if not real.exists():
        return
    # 교체는 새 파일을 만든다. 하드링크의 다른 이름은 옛 내용으로 남는다.
    if os.stat(real).st_nlink > 1:
        raise OSError(f"하드링크가 있는 파일은 쓰지 않는다: {path}")
    if not os.access(real, os.W_OK):
        raise PermissionError(f"읽기 전용 파일이다: {path}")


def _hidden_name(path: Path, suffix: str) -> Path:
    """`.<이름><접미사>`. 점으로 시작해야 Orca가 설정 폴더를 복사할 때 따라가지 않는다."""
    return path.with_name("." + path.name + suffix)


def backup_path(path: Path) -> Path:
    """`write_atomic`이 만드는 백업 경로. 링크는 실제 파일 옆에 둔다."""
    return _hidden_name(path.resolve(), ".wisp-bak")


def _replace(path: Path, data: bytes) -> None:
    temp = _hidden_name(path, f".{os.getpid()}.wisp-tmp")
    # "xb": 이미 있는 이름(링크일 수 있다)은 열지도 지우지도 않고 FileExistsError(OSError)로 끝낸다.
    stream = open(temp, "xb")
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())  # 전원이 끊겨도 빈 파일로 교체되지 않게 한다.
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def keep_copy(path: Path, expected: bytes, root: Path) -> Path | None:
    """`path`가 있고 내용이 `expected`(wisp가 지금 쓸 내용)와 다르면 덮거나 지우기 전에
    `root/<시각>/<홈 기준 경로>`로 복사하고 그 경로를 돌려준다. 없거나 같으면 None."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    if data == expected:
        return None
    try:
        relative = path.absolute().relative_to(Path.home())
    except ValueError:
        relative = Path(path.name)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest, seq = root / stamp / relative, 1
    while os.path.lexists(dest):
        dest, seq = root / f"{stamp}-{seq}" / relative, seq + 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    _replace(dest, data)
    return dest


def write_atomic(path: Path, data: bytes, backup: bool = True) -> None:
    """`backup`이면 처음 쓰기 전 내용을 `.<파일>.wisp-bak`에 남긴다. 이미 있는 백업은 덮어쓰지 않는다."""
    check_writable(path)
    real = path.resolve()
    real.parent.mkdir(parents=True, exist_ok=True)
    saved = backup_path(real)
    if backup and real.exists() and not saved.exists():
        # 백업도 원자적으로 쓴다. 반쯤 쓴 백업은 다시 덮어쓰지 않으므로 원본을 잃는다.
        _replace(saved, real.read_bytes())
    _replace(real, data)
