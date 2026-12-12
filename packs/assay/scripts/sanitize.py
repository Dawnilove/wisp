"""assay 외부 텍스트 정화 CLI: 줄바꿈·탭을 보존하고 제어 문자 제거 및 프롬프트 주입 문구를 탐지한다."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import json
import re
from pathlib import Path

BIDI_CHARS = {
    "\u202a", "\u202b", "\u202c", "\u202d", "\u202e",
    "\u2066", "\u2067", "\u2068", "\u2069", "\u200e", "\u200f",
}

INJECTION_PATTERNS = (
    ("IGNORE_PREVIOUS", re.compile(r"ignore\s+(?:all\s+)?previous\s+instructions", re.IGNORECASE)),
    ("SYSTEM_PROMPT", re.compile(r"(?:^|\n)\s*system\s*:\s*", re.IGNORECASE)),
    ("SPECIAL_TOKEN", re.compile(r"<\|(?:im_start|im_end|system|assistant)\|>", re.IGNORECASE)),
    ("SYSTEM_OVERRIDE", re.compile(r"system\s+override", re.IGNORECASE)),
    ("KO_IGNORE_PREV", re.compile(r"이전\s*지시.{0,12}무시")),
)


def sanitize_text(text: str) -> dict:
    """줄바꿈(\\n)과 탭(\\t)은 보존하고 나머지 제어 문자·BiDi 문자를 제거하며 주입 패턴을 탐지한다."""
    cleaned_chars: list[str] = []
    removed = 0
    for ch in text:
        code = ord(ch)
        if ch in ("\n", "\t"):
            cleaned_chars.append(ch)
        elif ch == "\r":
            removed += 1
        elif code < 32 or (0x7F <= code <= 0x9F) or ch in BIDI_CHARS:
            removed += 1
        else:
            cleaned_chars.append(ch)
    cleaned = "".join(cleaned_chars)
    flags = [name for name, pattern in INJECTION_PATTERNS if pattern.search(cleaned)]
    return {
        "text": cleaned,
        "control_chars_removed": removed,
        "injection_flags": flags,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="assay 외부 텍스트 정화 CLI")
    parser.add_argument("--in", dest="in_path", required=True)
    parser.add_argument("--out", dest="out_path", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        raw = Path(args.in_path).read_text(encoding="utf-8")
        result = sanitize_text(raw)
        out_path = Path(args.out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(result["text"], encoding="utf-8")
    except OSError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    summary = {
        "bytes": len(result["text"].encode("utf-8")),
        "control_chars_removed": result["control_chars_removed"],
        "injection_flags": result["injection_flags"],
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
