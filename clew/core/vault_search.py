"""Obsidian 볼트(`orca.vault`) 읽기 전용 파생 인덱싱 · FTS5 trigram 검색.

외부 패키지 없이 Python 표준 `sqlite3`만 쓴다. 볼트 안 어떤 파일도 쓰기 · 수정 · 삭제하지 않으며,
파생 인덱스 DB는 `local_dir() / "vault_index.sqlite3"`에 두고 언제든 지우고 다시 만들 수 있다.
"""

from __future__ import annotations

import contextlib
import os
import re
import sqlite3
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from clew.core.atomic import is_link
from clew.core.paths import local_dir
from clew.core.profile_repo import read_profile

TARGET_DIRS = ("wiki", "project", "archive")
MAX_FILE_BYTES = 512 * 1024
INDEX_FILENAME = "vault_index.sqlite3"
_SCHEMA_VERSION = "1"
_WHITESPACE_RE = re.compile(r"\s+")
_ANSI_ESC_RE = re.compile(r"\x1b(?:\[[0-9;?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SHORT_ASCII_RE = re.compile(r"[A-Za-z0-9]{1,2}")
DEFAULT_SYNC_TTL_S = 30.0


@dataclass(frozen=True)
class SearchHit:
    rel_path: str
    title: str
    snippet: str


@dataclass(frozen=True)
class SyncStats:
    total: int
    added: int
    updated: int
    removed: int
    skipped: int


def index_db_path() -> Path:
    """파생 인덱스 DB 경로 (`%LOCALAPPDATA%/clew/vault_index.sqlite3`)."""
    return local_dir() / INDEX_FILENAME


def resolve_vault() -> Path:
    """`profile.json`의 `orca.vault` 폴더를 돌려준다. 없거나 폴더가 아니면 ValueError."""
    profile = read_profile()
    raw = (profile.get("orca") or {}).get("vault")
    if not raw or not isinstance(raw, str):
        raise ValueError("orca.vault가 설정되지 않았다. `clew init --vault <폴더>`로 볼트를 지정한다.")
    vault = Path(raw)
    if is_link(vault):
        raise ValueError(f"심볼릭 링크 · 정션인 볼트 폴더는 지원하지 않는다: {vault}")
    if not vault.is_dir():
        raise ValueError(f"볼트 폴더가 없다: {vault}")
    return vault


def _validate_vault_dir(vault: Path) -> Path:
    if is_link(vault):
        raise ValueError(f"심볼릭 링크 · 정션인 볼트 폴더는 지원하지 않는다: {vault}")
    if not vault.is_dir():
        raise ValueError(f"볼트 폴더가 없다: {vault}")
    return vault


def _extract_title(text: str, fallback: str) -> str:
    """첫 H1 제목(`# ...`), 없으면 frontmatter `title`, 없으면 파일 이름."""
    lines = text.splitlines()
    idx = 0
    fm_title: str | None = None
    if lines and lines[0].strip() == "---":
        idx = 1
        while idx < len(lines):
            stripped = lines[idx].strip()
            if stripped in ("---", "..."):
                idx += 1
                break
            if stripped.lower().startswith("title:") and fm_title is None:
                value = stripped.split(":", 1)[1].strip().strip("\"'")
                if value:
                    fm_title = value
            idx += 1

    in_fence = False
    for line in lines[idx:]:
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if stripped.startswith("# "):
            heading = stripped[2:].strip().rstrip("#").strip()
            if heading:
                return heading
    return fm_title or fallback


def _scan_vault(vault: Path) -> tuple[dict[str, tuple[Path, int, int]], int]:
    """대상 하위 폴더(`wiki`, `project`, `archive`)의 `.md` 파일을 읽기 전용으로 스캔한다."""
    found: dict[str, tuple[Path, int, int]] = {}
    skipped = 0

    def walk(folder: Path) -> None:
        nonlocal skipped
        try:
            with os.scandir(folder) as entries:
                items = list(entries)
        except OSError:
            skipped += 1
            return
        for entry in items:
            entry_path = Path(entry.path)
            if is_link(entry_path):
                skipped += 1
                continue
            try:
                info = os.lstat(entry_path)
            except OSError:
                skipped += 1
                continue
            if stat.S_ISDIR(info.st_mode):
                walk(entry_path)
            elif stat.S_ISREG(info.st_mode):
                if not entry.name.lower().endswith(".md"):
                    continue
                if info.st_size > MAX_FILE_BYTES:
                    skipped += 1
                    continue
                rel_path = entry_path.relative_to(vault).as_posix()
                found[rel_path] = (entry_path, info.st_mtime_ns, info.st_size)

    for name in TARGET_DIRS:
        sub = vault / name
        if not sub.exists():
            continue
        if is_link(sub) or not sub.is_dir():
            skipped += 1
            continue
        walk(sub)
    return found, skipped


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS index_meta ("
        "key TEXT PRIMARY KEY, "
        "value TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS docs ("
        "doc_id INTEGER PRIMARY KEY, "
        "rel_path TEXT UNIQUE NOT NULL, "
        "mtime_ns INTEGER NOT NULL, "
        "size INTEGER NOT NULL, "
        "title TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5("
        "rel_path, title, body, tokenize='trigram')"
    )


def _norm_vault(vault: Path) -> str:
    return os.path.normcase(str(vault.resolve()))


def _reset_tables(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM docs_fts")
    conn.execute("DELETE FROM docs")


def _sync_into_db(vault: Path, db_path: Path, *, rebuild: bool) -> SyncStats:
    if is_link(db_path):
        raise OSError(f"인덱스 DB 경로가 심볼릭 링크다: {db_path}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if rebuild and db_path.exists():
        db_path.unlink()

    found, skipped = _scan_vault(vault)
    norm_vault = _norm_vault(vault)

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        _ensure_schema(conn)
        meta = dict(conn.execute("SELECT key, value FROM index_meta").fetchall())
        if meta.get("vault_root") != norm_vault or meta.get("schema_version") != _SCHEMA_VERSION:
            _reset_tables(conn)
            conn.execute(
                "INSERT OR REPLACE INTO index_meta(key, value) VALUES (?, ?), (?, ?)",
                ("vault_root", norm_vault, "schema_version", _SCHEMA_VERSION),
            )

        existing: dict[str, tuple[int, int, int]] = {
            rel_path: (doc_id, mtime_ns, size)
            for doc_id, rel_path, mtime_ns, size in conn.execute(
                "SELECT doc_id, rel_path, mtime_ns, size FROM docs"
            ).fetchall()
        }

        removed_paths = sorted(existing.keys() - found.keys())
        for rel_path in removed_paths:
            doc_id = existing[rel_path][0]
            conn.execute("DELETE FROM docs_fts WHERE rowid = ?", (doc_id,))
            conn.execute("DELETE FROM docs WHERE doc_id = ?", (doc_id,))

        added = 0
        updated = 0
        indexed_total = 0

        for rel_path in sorted(found):
            file_path, mtime_ns, size = found[rel_path]
            prev = existing.get(rel_path)
            if prev is not None and prev[1] == mtime_ns and prev[2] == size:
                indexed_total += 1
                continue
            if is_link(file_path):
                skipped += 1
                continue
            try:
                with file_path.open("rb") as f:
                    raw = f.read(MAX_FILE_BYTES + 1)
            except OSError:
                skipped += 1
                continue
            if len(raw) > MAX_FILE_BYTES:
                skipped += 1
                continue
            body = raw.decode("utf-8-sig", errors="replace")
            title = _extract_title(body, file_path.stem)

            if prev is not None:
                doc_id = prev[0]
                conn.execute(
                    "UPDATE docs SET mtime_ns = ?, size = ?, title = ? WHERE doc_id = ?",
                    (mtime_ns, len(raw), title, doc_id),
                )
                conn.execute("DELETE FROM docs_fts WHERE rowid = ?", (doc_id,))
                conn.execute(
                    "INSERT INTO docs_fts(rowid, rel_path, title, body) VALUES (?, ?, ?, ?)",
                    (doc_id, rel_path, title, body),
                )
                updated += 1
            else:
                cur = conn.execute(
                    "INSERT INTO docs(rel_path, mtime_ns, size, title) VALUES (?, ?, ?, ?)",
                    (rel_path, mtime_ns, len(raw), title),
                )
                doc_id = cur.lastrowid
                conn.execute(
                    "INSERT INTO docs_fts(rowid, rel_path, title, body) VALUES (?, ?, ?, ?)",
                    (doc_id, rel_path, title, body),
                )
                added += 1
            indexed_total += 1

        conn.execute(
            "INSERT OR REPLACE INTO index_meta(key, value) VALUES ('last_sync_ns', ?)",
            (str(time.time_ns()),),
        )
        conn.commit()
    return SyncStats(
        total=indexed_total,
        added=added,
        updated=updated,
        removed=len(removed_paths),
        skipped=skipped,
    )


def sync_index(vault: Path, db_path: Path | None = None, *, rebuild: bool = False) -> SyncStats:
    """볼트 문서를 증분 동기화한다. 손상된 캐시 DB는 1회 자동 재생성한다."""
    _validate_vault_dir(vault)
    target_db = db_path if db_path is not None else index_db_path()
    try:
        return _sync_into_db(vault, target_db, rebuild=rebuild)
    except sqlite3.DatabaseError:
        if rebuild or is_link(target_db):
            raise
        target_db.unlink(missing_ok=True)
        return _sync_into_db(vault, target_db, rebuild=True)


def _db_matches_vault(vault: Path, db_path: Path) -> dict[str, str] | None:
    """`db_path`가 현재 `vault`와 같은 스키마의 유효한 인덱스면 `index_meta`를 돌려준다."""
    if is_link(db_path) or not db_path.is_file():
        return None
    try:
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            meta = dict(conn.execute("SELECT key, value FROM index_meta").fetchall())
    except sqlite3.Error:
        return None
    if meta.get("vault_root") != _norm_vault(vault) or meta.get("schema_version") != _SCHEMA_VERSION:
        return None
    return meta


def _sync_is_fresh(vault: Path, db_path: Path, ttl_s: float) -> bool:
    """같은 볼트를 `ttl_s`초 안에 동기화한 인덱스면 True. 판단할 수 없으면 False(= 동기화한다)."""
    if ttl_s <= 0:
        return False
    meta = _db_matches_vault(vault, db_path)
    if meta is None:
        return False
    try:
        last_ns = int(meta.get("last_sync_ns", ""))
    except ValueError:
        return False
    age_ns = time.time_ns() - last_ns
    return 0 <= age_ns < ttl_s * 1_000_000_000


def reindex(vault: Path | None = None, db_path: Path | None = None) -> SyncStats:
    """파생 인덱스를 처음부터 다시 만든다."""
    target_vault = vault if vault is not None else resolve_vault()
    return sync_index(target_vault, db_path, rebuild=True)


def _fts_quote(term: str) -> str:
    """FTS5 특수문자(`"`, `*`, `:`, `-`, `(`, `)`)를 안전하게 리터럴 구문으로 감싼다."""
    escaped = term.replace("\x00", "").replace('"', '""')
    return f'"{escaped}"'


def _like_escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _clean_snippet(text: str) -> str:
    cleaned = _ANSI_ESC_RE.sub("", text)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned)
    cleaned = _CONTROL_RE.sub("", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


def _term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term)
    if _SHORT_ASCII_RE.fullmatch(term):
        # SQLite LIKE는 "fail" 속 "ai" 같은 부분 일치도 돌려주므로, 짧은 영문 · 숫자는 단어 경계로 거른다.
        escaped = rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])"
    return re.compile(escaped, re.IGNORECASE)


def _make_like_snippet(title: str, body: str, patterns: list[re.Pattern[str]], radius: int = 40) -> str:
    haystack = _clean_snippet(body) or _clean_snippet(title)
    if not haystack:
        return ""
    best_pos = -1
    best_len = 0
    for pattern in patterns:
        match = pattern.search(haystack)
        if match and (best_pos == -1 or match.start() < best_pos):
            best_pos = match.start()
            best_len = match.end() - match.start()
    if best_pos == -1:
        return haystack[: radius * 2] + ("..." if len(haystack) > radius * 2 else "")
    start = max(0, best_pos - radius)
    end = min(len(haystack), best_pos + best_len + radius)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(haystack) else ""
    matched = haystack[best_pos : best_pos + best_len]
    before = haystack[start:best_pos]
    after = haystack[best_pos + best_len : end]
    return f"{prefix}{before}[{matched}]{after}{suffix}"


def _search_fts(conn: sqlite3.Connection, fts_query: str, limit: int) -> list[SearchHit]:
    rows = conn.execute(
        "SELECT rel_path, title, snippet(docs_fts, -1, '[', ']', '...', 16) "
        "FROM docs_fts "
        "WHERE docs_fts MATCH ? "
        "ORDER BY bm25(docs_fts, 1.0, 5.0, 1.0), rel_path "
        "LIMIT ?",
        (fts_query, limit),
    ).fetchall()
    return [
        SearchHit(rel_path=rel_path, title=title, snippet=_clean_snippet(snip or ""))
        for rel_path, title, snip in rows
    ]


def _search_like(
    conn: sqlite3.Connection,
    terms: list[str],
    limit: int,
    exclude: set[str] | None = None,
) -> list[SearchHit]:
    if limit <= 0 or not terms:
        return []
    clauses: list[str] = []
    params: list[object] = []
    for term in terms:
        pat = f"%{_like_escape(term)}%"
        clauses.append("(title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\' OR rel_path LIKE ? ESCAPE '\\')")
        params.extend((pat, pat, pat))

    first_pat = f"%{_like_escape(terms[0])}%"
    where = " AND ".join(clauses)
    patterns = [_term_pattern(term) for term in terms]
    needs_boundary = any(_SHORT_ASCII_RE.fullmatch(term) for term in terms)
    # 단어 경계 후처리로 몇 행이 빠질지 모르므로 그때는 SQL LIMIT을 풀고(-1) 커서를 필요한 만큼만 읽는다.
    fetch_limit = -1 if needs_boundary else limit + (len(exclude) if exclude else 0)
    sql = (
        "SELECT rel_path, title, body FROM docs_fts "
        f"WHERE {where} "
        "ORDER BY CASE "
        "WHEN title LIKE ? ESCAPE '\\' THEN 0 "
        "WHEN body LIKE ? ESCAPE '\\' THEN 1 "
        "ELSE 2 END, rel_path "
        "LIMIT ?"
    )
    rows = conn.execute(sql, (*params, first_pat, first_pat, fetch_limit))
    hits: list[SearchHit] = []
    skip = exclude or set()
    for rel_path, title, body in rows:
        if rel_path in skip:
            continue
        if needs_boundary and not all(
            pattern.search(title) or pattern.search(body) or pattern.search(rel_path)
            for pattern in patterns
        ):
            continue
        hits.append(
            SearchHit(
                rel_path=rel_path,
                title=title,
                snippet=_make_like_snippet(title, body, patterns),
            )
        )
        if len(hits) >= limit:
            break
    return hits


def _run_query(db_path: Path, cleaned: str, tokens: list[str], limit: int) -> list[SearchHit]:
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        if len(cleaned) < 3:
            return _search_like(conn, tokens, limit)

        if all(len(tok) >= 3 for tok in tokens):
            fts_query = " ".join(_fts_quote(tok) for tok in tokens)
            return _search_fts(conn, fts_query, limit)

        # 전체 길이는 3글자 이상이지만 1~2글자 토큰이 섞인 경우(예: "인증 토큰"):
        # FTS5 구문 검색을 먼저 쓰고, 부족하면 모든 토큰을 포함하는 LIKE 폴백으로 보충한다.
        hits = _search_fts(conn, _fts_quote(cleaned), limit)
        if len(hits) < limit:
            extra = _search_like(
                conn,
                tokens,
                limit - len(hits),
                exclude={hit.rel_path for hit in hits},
            )
            hits.extend(extra)
        return hits


def search(
    query: str,
    limit: int = 10,
    *,
    vault: Path | None = None,
    db_path: Path | None = None,
    sync_ttl_s: float = DEFAULT_SYNC_TTL_S,
    sync: bool = True,
) -> list[SearchHit]:
    """증분 인덱싱 후 볼트 문서를 검색한다. 3글자 이상은 FTS5 trigram, 1~2글자는 LIKE 폴백.

    마지막 동기화가 `sync_ttl_s`초 안이면 볼트 스캔을 건너뛰되, 결과가 0건이면 1회 재동기화한다 (`0`이면 항상 동기화).
    `sync=False`는 현재 볼트와 일치하는 인덱스 DB가 있으면 스캔하지 않는다. DB가 없거나 다른 볼트면 1회 동기화한다.
    """
    if limit < 1:
        raise ValueError("limit은 1 이상이어야 한다.")
    cleaned = query.replace("\x00", "").strip()
    if not cleaned:
        return []

    target_vault = vault if vault is not None else resolve_vault()
    target_db = db_path if db_path is not None else index_db_path()
    if sync:
        skip_sync = _sync_is_fresh(target_vault, target_db, sync_ttl_s)
    else:
        skip_sync = _db_matches_vault(target_vault, target_db) is not None
    if not skip_sync:
        sync_index(target_vault, target_db)

    tokens = cleaned.split()
    hits = _run_query(target_db, cleaned, tokens, limit)
    if not hits and skip_sync and sync:
        sync_index(target_vault, target_db)
        hits = _run_query(target_db, cleaned, tokens, limit)
    return hits
