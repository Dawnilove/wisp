"""관리 구간(마커 사이)만 바꾼다. 구간 밖 바이트는 그대로 둔다."""

import re

BEGIN = b"<!-- BEGIN WISP -->"
END = b"<!-- END WISP -->"
_BOM = b"\xef\xbb\xbf"


def _line_of(marker: bytes) -> re.Pattern[bytes]:
    # 마커는 한 줄 전체일 때만 마커다. 사용자 글 속의 언급을 구간 경계로 읽으면 그 글이 지워진다.
    return re.compile(rb"(?m)^(?:\xef\xbb\xbf)?(" + re.escape(marker) + rb")[ \t]*(?=\r?$)")


_BEGIN_LINE = _line_of(BEGIN)
_END_LINE = _line_of(END)


class RegionError(ValueError):
    """마커가 깨졌거나 본문 · 파일을 안전하게 다룰 수 없다."""


def has_marker(text: str) -> bool:
    return BEGIN.decode() in text or END.decode() in text


def _find_region(data: bytes) -> tuple[int, int] | None:
    begins = list(_BEGIN_LINE.finditer(data))
    ends = list(_END_LINE.finditer(data))
    if not begins and not ends:
        return None
    if len(begins) != 1 or len(ends) != 1 or begins[0].start(1) > ends[0].start(1):
        raise RegionError(
            f"관리 구간 마커가 깨졌다 (BEGIN {len(begins)}개, END {len(ends)}개). 파일을 직접 고친다."
        )
    return begins[0].start(1), ends[0].end()


def region_body(data: bytes) -> bytes | None:
    """마커 줄 사이 바이트 (마지막 줄바꿈 포함). 구간이 없으면 None, 깨진 마커는 RegionError."""
    region = _find_region(data)
    if not region:
        return None
    # BEGIN 줄은 줄바꿈까지가 마커 줄이다.
    return data[data.index(b"\n", region[0]) + 1 : region[1] - len(END)]


def apply_region(data: bytes, body: str) -> bytes:
    """`data`의 관리 구간을 `body`로 바꾼다. 마커가 없으면 파일 끝에 붙인다."""
    if has_marker(body):
        raise RegionError("본문에 관리 구간 마커 문자열이 있다.")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise RegionError("대상 파일이 UTF-8이 아니다. 섞어 쓰면 파일이 깨진다.") from None
    newline = b"\r\n" if b"\r\n" in data else b"\n"
    text = body.replace("\r\n", "\n").strip("\n")
    block = newline.join([BEGIN, *text.encode("utf-8").split(b"\n"), END])

    region = _find_region(data)
    if region:
        start, end = region
        return data[:start] + block + data[end:]
    if data in (b"", _BOM) or data.endswith(b"\n"):
        return data + block + newline
    # 개행 없는 끝: END 뒤에도 개행을 넣지 않는다. remove_region이 이 모양으로 원본을 되살린다.
    return data + newline + block


def remove_region(data: bytes) -> bytes:
    """관리 구간을 뺀다. 구간이 없으면 그대로 돌려준다."""
    region = _find_region(data)
    if not region:
        return data
    head, tail = data[: region[0]], data[region[1] :]
    for newline in (b"\r\n", b"\n"):
        if tail.startswith(newline):
            return head + tail[len(newline) :]
    if not tail:
        for newline in (b"\r\n", b"\n"):
            if head.endswith(newline):
                return head[: -len(newline)]
    return head + tail
