"""세션 길이 알림 (선택 훅 `session-length-*`): 대화 기록 파일이 커지면 사용자 입력 때 1줄을 알린다.

긴 대화는 매 턴 전체 문맥을 다시 읽어 토큰이 가장 많이 든다. 파일 내용은 읽지 않고 크기만 본다.
같은 구간에서는 1번만 알리고, 알린 뒤 COOLDOWN_SECONDS 안에는 다시 알리지 않는다 (구간 번호와 시각을 임시 폴더의 작은 파일에 둔다).
"""

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import TextIO

# shortcut: 정책값을 상수로 둔다. 사용자별로 바꿔야 하면 `profile.json`에서 읽게 올린다.
WARN_BYTES = 1_500_000  # 첫 알림. carbon 보고의 위험 세션이 0.5 ~ 1.8MB 구간이고, Claude 기록은 도구 결과가 커서 높게 잡았다
STEP_BYTES = 1_000_000  # 이후 이만큼 더 자랄 때마다 다시 알린다
COOLDOWN_SECONDS = 1800  # 압축 직후에도 기록 파일은 계속 커진다. 연속 압축을 막는다


def zone(size: int) -> int:
    """기록 크기 → 구간 번호. 0 = 알림 아래, 1 = 첫 임계, 이후 STEP마다 +1."""
    return 0 if size < WARN_BYTES else 1 + (size - WARN_BYTES) // STEP_BYTES


def message(size: int) -> str:
    return (
        f"세션 기록이 {size / 1_000_000:.1f}MB다. 매 턴 전체를 다시 읽어 토큰이 크게 든다. "
        "사용자에게 /compact를 부탁하지 말고, 지금 일 단위를 끝낸 뒤 HANDOFF.compact.md(또는 HANDOFF.md)를 쓰고 "
        "직접 /compact(Orca 채팅은 orca agent send orca_session_id:<자기 ID> \"/compact\")를 실행한다. "
        "직전에 이미 압축했으면 건너뛴다."
    )


def _state_file(session_key: str) -> Path:
    digest = hashlib.sha256(session_key.encode("utf-8", "replace")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"clew-len-{digest}"


def _last_notice(path: Path) -> tuple[int, int]:
    """직전 알림의 (구간 번호, 시각). 시각이 없는 옛 파일은 시각을 0으로 본다."""
    try:
        parts = path.read_text(encoding="ascii").split()
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except (OSError, ValueError, IndexError):
        return 0, 0


def _extract(raw: str) -> tuple[str, str] | None:
    """훅 입력 → (기록 파일 경로, 세션 키). 모르는 모양이면 None."""
    data = json.loads(raw)
    transcript = data.get("transcript_path") if isinstance(data, dict) else None
    if not isinstance(transcript, str) or not transcript:
        return None
    session = data.get("session_id")
    return transcript, session if isinstance(session, str) and session else Path(transcript).name


def _remember(path: Path, current: int, now: float) -> None:
    # shortcut: 세션마다 임시 파일 1개가 남고 지우지 않는다 (OS 임시 폴더 정리에 맡긴다). 쌓여서 문제가 되면 오래된 것을 지운다.
    try:
        path.write_text(f"{current} {int(now)}", encoding="ascii")
    except OSError:
        pass  # 기록하지 못하면 다음 턴에 다시 알린다. 알림을 놓치는 것보다 낫다


def _check(raw: str) -> str | None:
    """훅 입력 → 알림 글. 알릴 것이 없으면 None. 알리기로 하면 구간 번호와 시각을 기록한다."""
    extracted = _extract(raw)
    if extracted is None:
        return None
    transcript, session_key = extracted
    size = os.stat(transcript).st_size
    state = _state_file(session_key)
    current = zone(size)
    last_zone, last_time = _last_notice(state)
    now = time.time()
    if current <= last_zone or now - last_time < COOLDOWN_SECONDS:
        return None
    _remember(state, current, now)
    return message(size)


def main(raw: str, out: TextIO) -> None:
    """훅 입력 JSON 1개를 본다. 알릴 것이 없거나 알 수 없는 입력은 아무것도 쓰지 않는다."""
    try:  # 어떤 입력에도 훅이 예외로 죽지 않는다
        line = _check(raw)
    except Exception:  # noqa: BLE001
        return
    if line:
        out.write(line + "\n")
