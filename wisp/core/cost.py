"""매 턴 컨텍스트에 실리는 관리 구간의 바이트 · 토큰 근사치와 크기 경고. 읽기만 한다."""

from math import ceil

from wisp.core.paths import agent_global_file
from wisp.core.profile_repo import read_profile
from wisp.core.region import RegionError, region_body
from wisp.core.render import render

WARN_BYTES = 18_000  # FILE_LIMIT의 75%
FILE_LIMIT = 24_000  # Antigravity는 파일 단위로 이 크기까지만 읽는다.


def estimate_tokens(text: str) -> int:
    # 근사다 (측정으로 맞추지 않았다). 비교용이고 청구 계산에 쓰지 않는다.
    ascii_count = sum(char.isascii() for char in text)
    return ceil(ascii_count / 4) + len(text) - ascii_count


def _tokens(data: bytes) -> int:
    return estimate_tokens(data.decode("utf-8-sig", errors="replace"))


def turn_costs() -> list[dict]:
    """`profile.json`의 에이전트마다 1건. profile이 없으면 FileNotFoundError, 깨진 마커는 RegionError."""
    profile = read_profile()
    costs = []
    for agent in profile["agents"]:
        path = agent_global_file(agent)
        data = path.read_bytes() if path.exists() else b""
        try:
            region = region_body(data)
        except RegionError as error:
            raise RegionError(f"{path}: {error}") from None
        synced = region is not None
        if not synced:
            region = render(agent, profile.get("language", "ko"), profile=profile).encode("utf-8")
        costs.append({
            "agent": agent,
            "region_bytes": len(region),
            "region_tokens": _tokens(region),
            "file_bytes": len(data),
            "file_tokens": _tokens(data),
            "synced": synced,
        })
    return costs


def size_warnings(costs: list[dict]) -> list[str]:
    warnings = []
    for cost in costs:
        if cost["region_bytes"] > WARN_BYTES:
            warnings.append(
                f"경고: {cost['agent']} 관리 구간 {cost['region_bytes']}바이트가 18,000바이트(24,000의 75%)를 넘는다. "
                "정리: /evolve 또는 wisp rollback"
            )
        if cost["agent"] == "antigravity" and cost["file_bytes"] > FILE_LIMIT:
            warnings.append(
                f"경고: antigravity 파일 전체 {cost['file_bytes']}바이트가 24,000바이트를 넘는다. 넘는 부분은 읽히지 않는다"
            )
    return warnings
