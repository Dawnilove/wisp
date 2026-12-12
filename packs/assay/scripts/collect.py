"""assay L0 배치 수집 CLI: 허용 호스트 화이트리스트 · HTTPS 리다이렉트 재검증 · 구조화 마스킹 · 원자적 로그."""

import sys

sys.dont_write_bytecode = True
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

import argparse
import hashlib
import json
import os
import platform
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlparse, urlunparse

ALLOWED_HOSTS = frozenset({
    "api.crossref.org",
    "api.openalex.org",
    "export.arxiv.org",
    "arxiv.org",
    "gitlab.com",
})
SENSITIVE_PARAMS = frozenset({"api_key", "apikey", "key", "token", "mailto", "email"})
HTTP_TIMEOUT = 15
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MiB


class NoCrossHostRedirectHandler(urllib.request.HTTPRedirectHandler):
    """교차 호스트 및 비-HTTPS 리다이렉트를 거부한다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        orig = urlparse(req.full_url)
        nxt = urlparse(newurl)
        orig_host = (orig.hostname or "").lower()
        next_host = (nxt.hostname or "").lower()
        if nxt.scheme != "https" or orig_host != next_host or next_host not in ALLOWED_HOSTS:
            raise urllib.error.HTTPError(
                sanitize_url(newurl, _env_secrets()),
                code,
                f"허용되지 않는 리다이렉트 거부: {orig.scheme}://{orig_host} -> {nxt.scheme}://{next_host}",
                headers,
                fp,
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def cache_dir() -> Path:
    """clew/core/paths.py:local_dir() 규약과 동일한 동적 캐시 경로."""
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    elif system == "Darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "clew" / "cache" / "assay"


def validate_url(url: str) -> str:
    """HTTPS 및 허용 호스트 화이트리스트를 검증한다."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"허용되지 않는 스킴: {parsed.scheme}")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"허용 호스트 목록에 없음: {host}")
    return url


def redact_text(text: str, secrets: list[str] | None = None) -> str:
    """평문 및 URL-encoded 비밀값을 `<redacted>`로 치환한다."""
    out = text
    for secret in secrets or []:
        if not secret:
            continue
        for variant in (secret, quote(secret, safe=""), unquote(secret)):
            if variant:
                out = out.replace(variant, "<redacted>")
    return out


def sanitize_url(url: str, secrets: list[str] | None = None) -> str:
    """URL userinfo · 민감 쿼리 파라미터 · 평문/인코딩 비밀값을 `<redacted>`로 치환한다."""
    parsed = urlparse(url)
    netloc = parsed.netloc
    if "@" in netloc:
        _, hostpart = netloc.rsplit("@", 1)
        netloc = f"<redacted>@{hostpart}"
    redacted_params = []
    for k, v in parse_qsl(parsed.query, keep_blank_values=True):
        if k.lower() in SENSITIVE_PARAMS:
            redacted_params.append((k, "<redacted>"))
        else:
            redacted_params.append((k, redact_text(v, secrets)))
    cleaned = urlunparse(parsed._replace(netloc=netloc, query=urlencode(redacted_params, safe="<>")))
    return redact_text(cleaned, secrets)


def _env_secrets() -> list[str]:
    return [v for name in ("CLEW_OPENALEX_KEY", "CLEW_ACADEMIC_MAILTO") if (v := os.environ.get(name))]


def fetch_url_bytes(url: str) -> tuple[int, bytes]:
    validate_url(url)
    opener = urllib.request.build_opener(NoCrossHostRedirectHandler())
    headers = {"User-Agent": "clew-assay/1.0"}
    req = urllib.request.Request(url, headers=headers, method="GET")
    with opener.open(req, timeout=HTTP_TIMEOUT) as resp:
        data = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(data) > MAX_RESPONSE_BYTES:
            raise ValueError(f"응답 크기 상한({MAX_RESPONSE_BYTES} bytes) 초과")
        return int(resp.status), data


def _next_fetch_seq(log_path: Path) -> int:
    """기존 fetch_log.jsonl과 충돌하지 않는 다음 순번을 계산한다."""
    if not log_path.exists():
        return 1
    max_seq = 0
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            fid = str(json.loads(line).get("fetch_id", ""))
            if fid.startswith("F-") and fid[2:].isdigit():
                max_seq = max(max_seq, int(fid[2:]))
        except (ValueError, json.JSONDecodeError):
            continue
    return max_seq + 1


def _atomic_append_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_bytes() if path.exists() else b""
    if existing and not existing.endswith(b"\n"):
        existing += b"\n"
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(temp, "wb") as stream:
            stream.write(existing)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def run_batch(
    queries: list[dict],
    out_dir: Path,
    reverify: bool = False,
    online: bool = False,
    max_calls: int = 20,
) -> dict:
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cdir = cache_dir()
    cdir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "fetch_log.jsonl"
    secrets = _env_secrets()
    seq = _next_fetch_seq(log_path)
    fetched = 0
    cached = 0
    errors: list[dict] = []
    budget_exceeded = False
    log_lines: list[str] = []

    for idx, query in enumerate(queries, start=1):
        url = str(query.get("url", "")).strip()
        if not url:
            errors.append({"index": idx, "code": "EMPTY_URL"})
            continue
        safe_url = sanitize_url(url, secrets)
        try:
            validate_url(url)
        except ValueError as exc:
            errors.append({"index": idx, "code": "DISALLOWED_URL", "detail": redact_text(str(exc), secrets)})
            continue

        cache_key = hashlib.sha256(safe_url.encode("utf-8")).hexdigest()
        cache_file = cdir / f"{cache_key}.raw"

        if not reverify and cache_file.is_file():
            if cache_file.stat().st_size > MAX_RESPONSE_BYTES:
                errors.append({"index": idx, "code": "CACHE_TOO_LARGE", "url": safe_url})
                continue
            raw_bytes = cache_file.read_bytes()
            http_status = 200
            cached += 1
        elif not online:
            errors.append({"index": idx, "code": "OFFLINE_CACHE_MISS", "url": safe_url})
            continue
        else:
            if fetched >= max_calls:
                budget_exceeded = True
                errors.append({"index": idx, "code": "BUDGET_EXCEEDED", "url": safe_url})
                break
            try:
                http_status, raw_bytes = fetch_url_bytes(url)
                cache_file.write_bytes(raw_bytes)
                fetched += 1
            except (OSError, ValueError, urllib.error.URLError) as exc:
                errors.append({"index": idx, "code": "FETCH_ERROR", "detail": redact_text(str(exc), secrets), "url": safe_url})
                continue

        digest = hashlib.sha256(raw_bytes).hexdigest()
        (raw_dir / f"{digest}.json").write_bytes(raw_bytes)
        entry = {
            "fetch_id": f"F-{seq:04d}",
            "sanitized_url": safe_url,
            "http_status": http_status,
            "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "raw_sha256": digest,
            "reverified": bool(reverify),
        }
        seq += 1
        log_lines.append(json.dumps(entry, ensure_ascii=False, sort_keys=True))

    if log_lines:
        _atomic_append_lines(log_path, log_lines)

    return {
        "fetched": fetched,
        "cached": cached,
        "errors": errors,
        "budget_exceeded": budget_exceeded,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="assay L0 배치 수집 CLI")
    parser.add_argument("--input", required=True, help="질의 JSONL 파일")
    parser.add_argument("--out-dir", required=True, help="evidence 출력 디렉터리")
    parser.add_argument("--reverify", action="store_true")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--max-calls", type=int, default=20)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        queries = [
            json.loads(line)
            for line in Path(args.input).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        summary = run_batch(
            queries,
            Path(args.out_dir),
            reverify=args.reverify,
            online=args.online,
            max_calls=args.max_calls,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": redact_text(str(exc), _env_secrets())}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 1 if summary["budget_exceeded"] or any(e["code"] == "DISALLOWED_URL" for e in summary["errors"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
