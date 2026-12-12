"""GitHub 최신 릴리스에서 clew.exe를 내려받아 바탕화면에 배치한다."""

from __future__ import annotations

import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

RELEASE_URL = "https://github.com/DotoriLab/clew/releases/latest/download/clew.exe"
TIMEOUT_SECONDS = 30
MAX_BYTES = 50 * 1024 * 1024  # 50 MB 상한


def desktop_dir(home: Path | None = None) -> Path:
    base = home if home is not None else Path.home()
    return base / "Desktop"


def install_gui(
    dest_dir: Path | None = None,
    url: str = RELEASE_URL,
    opener=urllib.request.urlopen,
) -> Path:
    if not url.startswith("https://"):
        raise ValueError("HTTPS 릴리스 URL만 허용합니다.")
    target_dir = dest_dir if dest_dir is not None else desktop_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "clew.exe"
    part = target_dir / f"clew.exe.part.{os.getpid()}"

    req = urllib.request.Request(url, headers={"User-Agent": "clew-installer/1.2"})
    try:
        with opener(req, timeout=TIMEOUT_SECONDS) as resp:
            data = resp.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("다운로드 파일이 허용 크기(50MB)를 넘었습니다.")
        if len(data) < 2 or data[:2] != b"MZ":
            raise ValueError("유효한 Windows 실행 파일(PE/MZ)이 아닙니다.")
        part.write_bytes(data)
        os.replace(part, target)
    except Exception:
        if part.exists():
            part.unlink(missing_ok=True)
        raise
    return target


def main() -> int:
    try:
        path = install_gui()
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        print(f"[clew] GUI(clew.exe) 다운로드 실패: {exc}", file=sys.stderr)
        print(f"[clew] 직접 내려받기: {RELEASE_URL}", file=sys.stderr)
        return 1
    print(f"[clew] GUI 앱을 바탕화면에 설치했습니다: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
