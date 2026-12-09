"""`signals.<agent>.jsonl`의 append · 읽기 · 60일 삭제 · 집계."""

import json
import os
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from clew.core import lock, paths
from clew.core.signal import TS_FORMAT

_COUNTED = ("turn_start", "turn_end", "error")
_FIELDS = ("permission_mode", "terminationReason", "error_class")
_QUICK_RETRY = timedelta(seconds=30)
_REPEATED_ERRORS = 3


def encode(record: dict) -> str:
    return json.dumps(record, ensure_ascii=True, separators=(",", ":")) + "\n"


def append(agent: str, records: list[dict]) -> None:
    if not records:
        return
    data = "".join(map(encode, records)).encode("ascii")
    target = paths.signal_file(agent)
    target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = paths.signal_lock_file(agent)
    for attempt in range(3):
        try:
            with lock.held(lock_path):
                with open(target, "ab") as stream:
                    stream.write(data)
                return
        except lock.Busy:
            if attempt == 2:
                return
            time.sleep(0.005)


def _parse(line: bytes) -> tuple[dict, datetime] | None:
    """`ts`를 읽을 수 있는 줄만 (기록, 시각)으로 돌려준다."""
    try:
        record = json.loads(line.decode("utf-8-sig"))
        stamp = datetime.strptime(record["ts"], TS_FORMAT).replace(tzinfo=timezone.utc)
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    return record, stamp


def _entries(agent: str) -> Iterator[tuple[dict, datetime]]:
    try:
        stream = open(paths.signal_file(agent), "rb")
    except FileNotFoundError:
        return
    with stream:
        for line in stream:
            parsed = _parse(line)
            if parsed is None:
                continue
            record = parsed[0]
            if (
                type(record.get("v")) is int
                and record["v"] == 1
                and isinstance(record.get("agent"), str)
                and record.get("kind") in _COUNTED
                and isinstance(record.get("proj"), str)
            ):
                yield parsed


def read(agent: str) -> Iterator[dict]:
    return (record for record, _ in _entries(agent))


def span(agent: str) -> tuple[int, str | None, str | None]:
    """(읽힌 줄 수, 가장 이른 ts, 가장 늦은 ts). `read`와 같은 기준이고 쓰지 않는다."""
    count, first, last = 0, None, None
    for _, stamp in _entries(agent):
        count += 1
        first = stamp if first is None else min(first, stamp)
        last = stamp if last is None else max(last, stamp)
    if not count:
        return 0, None, None
    return count, first.strftime(TS_FORMAT), last.strftime(TS_FORMAT)


def _prune_file(target: Path, cutoff: datetime) -> int:
    lines = target.read_bytes().splitlines(keepends=True)
    kept = [line for line in lines if (parsed := _parse(line)) is None or parsed[1] >= cutoff]
    if len(kept) == len(lines):
        return 0
    temp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        temp.write_bytes(b"".join(kept))
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return len(lines) - len(kept)


def prune(now: datetime | None = None, days: int = 60) -> int:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    removed = 0
    for agent in paths.AGENTS:
        target = paths.signal_file(agent)
        if not target.exists():
            continue
        try:
            with lock.held(paths.signal_lock_file(agent)):
                removed += _prune_file(target, cutoff)
        except (OSError, lock.Busy):
            # 파일이 없거나 훅이 잡고 있다. 삭제는 다음 명령이 다시 한다 (명령을 막지 않는다).
            continue
    return removed


def aggregate(agent: str, days: int = 14, now: datetime | None = None) -> dict:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    daily: dict[tuple[str, str], Counter] = {}
    fields: dict[str, Counter] = {name: Counter() for name in _FIELDS}
    ended: dict[str, datetime] = {}  # proj → 아직 다음 turn_start가 없는 turn_end 시각
    recent = (entry for entry in _entries(agent) if entry[1] >= cutoff)
    for record, stamp in sorted(recent, key=lambda entry: entry[1]):
        kind, proj = record["kind"], record["proj"]
        counts = daily.setdefault((stamp.date().isoformat(), proj), Counter())
        counts[kind] += 1
        if kind == "turn_end":
            ended[proj] = stamp
        elif kind == "turn_start":
            last_end = ended.pop(proj, None)
            if last_end is not None and stamp - last_end <= _QUICK_RETRY:
                counts["quick_retry"] += 1
        for name in _FIELDS:
            if isinstance(value := record.get(name), str):
                fields[name][value] += 1
    rows = [
        {"date": date, "proj": proj} | {key: counts[key] for key in (*_COUNTED, "quick_retry")}
        for (date, proj), counts in sorted(daily.items())
    ]
    return {
        "agent": agent,
        "days": days,
        "daily": rows,
        "repeated_errors": [
            {"date": row["date"], "proj": row["proj"], "count": row["error"]}
            for row in rows
            if row["error"] >= _REPEATED_ERRORS
        ],
        "fields": {name: dict(counter) for name, counter in fields.items()},
    }
