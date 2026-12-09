"""`clew vault search` · `clew vault reindex` 단위 시험 (격리 HOME · 읽기 전용 볼트)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from clew.commands import vault as vault_cmd
from clew.core import paths, vault_search
from tests.home import isolate_home


def _write_profile(vault: Path | None) -> None:
    profile_dir = paths.profile_dir()
    profile_dir.mkdir(parents=True, exist_ok=True)
    data: dict[str, object] = {"language": "ko", "agents": ["claude"]}
    if vault is not None:
        data["orca"] = {"vault": str(vault)}
    (profile_dir / "profile.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _snapshot_vault(vault: Path) -> dict[str, tuple[int, bytes]]:
    snap: dict[str, tuple[int, bytes]] = {}
    for root, dirs, files in os.walk(vault, followlinks=False):
        dirs.sort()
        for name in sorted(files):
            file_path = Path(root) / name
            if vault_search.is_link(file_path):
                continue
            st = os.lstat(file_path)
            rel = file_path.relative_to(vault).as_posix()
            snap[rel] = (st.st_mtime_ns, file_path.read_bytes())
    return snap


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = vault_cmd.run(argv)
    return code, out.getvalue(), err.getvalue()


class TestVaultSearch(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.home = root / "home"
        self.local = root / "local"
        self.vault = root / "vault"
        self.home.mkdir()
        self.local.mkdir()
        self.vault.mkdir()
        isolate_home(self, self.home, self.local)
        _write_profile(self.vault)

        (self.vault / "wiki").mkdir()
        (self.vault / "project").mkdir()
        (self.vault / "archive").mkdir()
        (self.vault / "daily").mkdir()  # 대상 외 폴더

        (self.vault / "wiki" / "auth.md").write_text(
            "# 인증 토큰 설계\n\n액세스 토큰을 만료 전에 갱신하고, 훅(hook)으로 검증한다.\n",
            encoding="utf-8",
        )
        (self.vault / "project" / "clew.md").write_text(
            "---\ntitle: Clew 아키텍처\n---\n\n"
            "FTS5 특수문자 예시: key:value -flag (group) *wild* \"quoted\".\n"
            "Lightweight SQLite trigram search engine.\n",
            encoding="utf-8",
        )
        (self.vault / "archive" / "old_note.md").write_text(
            "# 과거 메모\n\n인증과 분리된 토큰을 보관하던 구형 방식.\n",
            encoding="utf-8",
        )
        (self.vault / "daily" / "ignored.md").write_text(
            "# 일상 메모\n\n인증 토큰이 여기 있어도 대상 폴더 밖이라 인덱싱되지 않는다.\n",
            encoding="utf-8",
        )

    def test_korean_josa_short_stem_english_and_fts5_special_chars(self) -> None:
        # 1. 한국어 조사 변화: "인증 토큰", "토큰을", 2글자 "토큰"
        hits_phrase = vault_search.search("인증 토큰")
        self.assertIn("wiki/auth.md", [h.rel_path for h in hits_phrase])
        self.assertNotIn("daily/ignored.md", [h.rel_path for h in hits_phrase])

        hits_josa = vault_search.search("토큰을")
        self.assertEqual(
            {"wiki/auth.md", "archive/old_note.md"},
            {h.rel_path for h in hits_josa},
        )

        # 2. 1~2글자 짧은 어근 LIKE 폴백: "훅", "토큰"
        hits_one = vault_search.search("훅")
        self.assertEqual(["wiki/auth.md"], [h.rel_path for h in hits_one])
        self.assertIn("[훅]", hits_one[0].snippet)

        hits_two = vault_search.search("토큰")
        self.assertEqual(
            {"wiki/auth.md", "archive/old_note.md"},
            {h.rel_path for h in hits_two},
        )

        # 3. 영문 검색
        hits_en = vault_search.search("trigram")
        self.assertEqual(["project/clew.md"], [h.rel_path for h in hits_en])
        self.assertEqual("Clew 아키텍처", hits_en[0].title)

        # 4. FTS5 특수문자 질의 (", *, :, -, (, )) — 구문 오류 없이 안전하게 검색
        for special_query in ('key:value', '-flag', '(group)', '*wild*', '"quoted"'):
            hits = vault_search.search(special_query)
            self.assertEqual(
                ["project/clew.md"],
                [h.rel_path for h in hits],
                f"특수문자 질의 실패: {special_query!r}",
            )

        # 매칭되지 않는 기호 조합도 예외 없이 빈 결과 반환
        for hostile in ('"""', '***', '(((', '----', ':::', 'a:b -c (d) * "e"'):
            self.assertEqual([], vault_search.search(hostile))

    def test_incremental_sync_modify_and_delete(self) -> None:
        db = vault_search.index_db_path()
        first = vault_search.sync_index(self.vault, db)
        self.assertEqual(3, first.total)
        self.assertEqual(3, first.added)
        self.assertEqual(0, first.updated)
        self.assertEqual(0, first.removed)

        # 변경 없음 -> 재색인 0건
        unchanged = vault_search.sync_index(self.vault, db)
        self.assertEqual((3, 0, 0, 0), (unchanged.total, unchanged.added, unchanged.updated, unchanged.removed))

        # 파일 수정 -> 변경 파일만 재색인
        target = self.vault / "wiki" / "auth.md"
        target.write_text("# 수정된 보안 문서\n\n새로운 패스키 정책을 적용한다.\n", encoding="utf-8")
        st = target.stat()
        os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

        modified = vault_search.sync_index(self.vault, db)
        self.assertEqual(1, modified.updated)
        self.assertEqual(0, modified.added)
        self.assertEqual(0, modified.removed)

        self.assertEqual(["wiki/auth.md"], [h.rel_path for h in vault_search.search("패스키")])
        self.assertEqual([], vault_search.search("훅"))

        # 파일 삭제 -> 인덱스에서 제거
        (self.vault / "archive" / "old_note.md").unlink()
        deleted = vault_search.sync_index(self.vault, db)
        self.assertEqual(2, deleted.total)
        self.assertEqual(1, deleted.removed)
        self.assertEqual([], vault_search.search("구형 방식"))

    def test_vault_is_strictly_read_only(self) -> None:
        before = _snapshot_vault(self.vault)

        vault_search.search("인증 토큰")
        vault_search.search("훅")
        vault_search.reindex()

        after = _snapshot_vault(self.vault)
        self.assertEqual(before, after)
        self.assertTrue(vault_search.index_db_path().is_file())
        self.assertFalse((self.vault / vault_search.INDEX_FILENAME).exists())

    def test_skips_symlinks_junctions_and_oversized_files(self) -> None:
        # 512KB 초과 파일은 건너뛴다
        huge = self.vault / "wiki" / "huge.md"
        huge.write_text("# 초대형\n" + ("거대본문" * 100_000), encoding="utf-8")

        # 볼트 밖 폴더를 가리키는 정션/심볼릭 링크
        outside = Path(self._tmp.name) / "outside_secret"
        outside.mkdir()
        (outside / "secret.md").write_text("# 외부 비밀\n\n외부비밀토큰\n", encoding="utf-8")

        link_dir = self.vault / "wiki" / "linked_dir"
        linked_created = False
        try:
            os.symlink(outside, link_dir, target_is_directory=True)
            linked_created = True
        except OSError:
            if os.name == "nt":
                done = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_dir), str(outside)],
                    capture_output=True,
                    check=False,
                )
                linked_created = done.returncode == 0
        self.assertTrue(linked_created, "테스트용 디렉토리 링크/정션 생성 실패")

        stats = vault_search.sync_index(self.vault)
        self.assertGreaterEqual(stats.skipped, 2)
        self.assertEqual([], vault_search.search("외부비밀토큰"))
        self.assertEqual([], vault_search.search("거대본문"))

        # 파일 심볼릭 링크 건너뛰기: 실제 os.symlink 시도 후 권한 없으면 is_link 모의로 검증
        link_file = self.vault / "wiki" / "linked_file.md"
        try:
            os.symlink(outside / "secret.md", link_file)
            self.assertEqual([], vault_search.search("외부비밀토큰", sync_ttl_s=0))
        except OSError:
            fake_link = self.vault / "wiki" / "fake_link.md"
            fake_link.write_text("# 링크 파일\n\n링크전용문자열\n", encoding="utf-8")
            real_is_link = vault_search.is_link
            with mock.patch.object(
                vault_search,
                "is_link",
                side_effect=lambda p: p == fake_link or real_is_link(p),
            ):
                self.assertEqual([], vault_search.search("링크전용문자열", sync_ttl_s=0))

    def test_cli_search_reindex_and_missing_vault_error(self) -> None:
        code, out, err = _run_cli(["search", "인증 토큰"])
        self.assertEqual(0, code, err)
        self.assertIn("wiki/auth.md", out)
        self.assertNotIn(str(self.vault), out)  # 개인 절대 경로 미노출

        code, out, err = _run_cli(["search", "토큰", "--limit", "1"])
        self.assertEqual(0, code, err)
        # 1건만 출력 (제목 줄 1개 + 스니펫 줄 1개)
        rel_lines = [line for line in out.splitlines() if not line.startswith("  ")]
        self.assertEqual(1, len(rel_lines))

        code, out, err = _run_cli(["reindex"])
        self.assertEqual(0, code, err)
        self.assertIn("3개 문서", out)

        # orca.vault 미설정 시 오류 코드 1
        _write_profile(vault=None)
        code, out, err = _run_cli(["search", "토큰"])
        self.assertEqual(1, code)
        self.assertIn("orca.vault", err)

        code, out, err = _run_cli(["reindex"])
        self.assertEqual(1, code)
        self.assertIn("orca.vault", err)

    def test_corrupt_cache_db_auto_rebuilds(self) -> None:
        db = vault_search.index_db_path()
        db.parent.mkdir(parents=True, exist_ok=True)
        db.write_bytes(b"not a valid sqlite database")

        hits = vault_search.search("인증 토큰")
        self.assertIn("wiki/auth.md", [h.rel_path for h in hits])

    def test_clean_snippet_strips_ansi_esc_and_control_characters(self) -> None:
        raw = "앞쪽 \x1b[31m위험색상\x1b[0m \x1b]0;악성제목\x07 중간\x00널\x07벨\x7f삭제\n다음줄"
        cleaned = vault_search._clean_snippet(raw)
        self.assertNotIn("\x1b", cleaned)
        self.assertNotIn("\x00", cleaned)
        self.assertNotIn("\x07", cleaned)
        self.assertNotIn("\x7f", cleaned)
        self.assertNotIn("[31m", cleaned)
        self.assertIn("위험색상", cleaned)
        self.assertIn("다음줄", cleaned)

        (self.vault / "wiki" / "ansi.md").write_text(
            "# ANSI 테스트\n\n안전 \x1b[31m이스케이프주입\x1b[0m 본문\x07 끝.\n",
            encoding="utf-8",
        )
        for query in ("이스케이프주입", "안전"):
            hits = vault_search.search(query)
            ansi_hits = [h for h in hits if h.rel_path == "wiki/ansi.md"]
            self.assertEqual(len(ansi_hits), 1, f"질의 {query!r} 결과 누락")
            self.assertNotIn("\x1b", ansi_hits[0].snippet)
            self.assertNotIn("\x07", ansi_hits[0].snippet)
            self.assertNotIn("[31m", ansi_hits[0].snippet)

    def test_short_ascii_query_uses_word_boundary(self) -> None:
        (self.vault / "wiki" / "gate.md").write_text(
            "# 관문\n\nfail-closed 방식으로 막는다. mail 서버, Kaiser 표기.\n",
            encoding="utf-8",
        )
        (self.vault / "wiki" / "agent.md").write_text(
            "# 에이전트\n\nfail-closed 관문 뒤에 AI agent를 붙인다.\n",
            encoding="utf-8",
        )

        hits = vault_search.search("AI")
        self.assertEqual(["wiki/agent.md"], [h.rel_path for h in hits])
        self.assertIn("[AI]", hits[0].snippet)  # "fail" 속 부분 일치가 아닌 단어를 강조한다
        self.assertEqual(["wiki/agent.md"], [h.rel_path for h in vault_search.search("ai")])

        # 짧은 영문 토큰이 섞인 질의의 LIKE 보충 경로도 같은 경계를 쓴다
        mixed = vault_search.search("AI 관문")
        self.assertEqual(["wiki/agent.md"], [h.rel_path for h in mixed])

    def test_sync_ttl_and_no_sync_skip_vault_scan(self) -> None:
        with mock.patch.object(vault_search, "_scan_vault", wraps=vault_search._scan_vault) as scan:
            self.assertTrue(vault_search.search("훅"))
            self.assertEqual(1, scan.call_count)

            # TTL 안 + 기존 결과 적중: 볼트 스캔을 건너뛴다
            self.assertTrue(vault_search.search("훅"))
            self.assertEqual(1, scan.call_count)

            # sync=False(--no-sync): 0건이어도 재동기화하지 않는다
            (self.vault / "wiki" / "new.md").write_text("# 새 문서\n\n새글표식\n", encoding="utf-8")
            self.assertEqual([], vault_search.search("새글표식", sync=False, sync_ttl_s=0))
            code, out, err = _run_cli(["search", "새글표식", "--no-sync"])
            self.assertEqual((0, ""), (code, err))
            self.assertIn("검색 결과 없음", out)
            self.assertEqual(1, scan.call_count)

            # TTL 안 + sync=True + 0건: 1회 재동기화해 신규 문서를 바로 찾는다
            hits = vault_search.search("새글표식")
            self.assertEqual(["wiki/new.md"], [h.rel_path for h in hits])
            self.assertEqual(2, scan.call_count)

            # TTL 0: 항상 즉시 동기화
            self.assertTrue(vault_search.search("새글표식", sync_ttl_s=0))
            self.assertEqual(3, scan.call_count)

            # TTL 만료: 마지막 동기화보다 1시간 뒤면 다시 스캔한다
            later = vault_search.time.time_ns() + 3600 * 1_000_000_000
            with mock.patch.object(vault_search.time, "time_ns", return_value=later):
                vault_search.search("훅")
            self.assertEqual(4, scan.call_count)

            # reindex는 TTL과 관계없이 항상 스캔한다
            vault_search.reindex()
            self.assertEqual(5, scan.call_count)

    def test_no_sync_builds_index_once_when_db_missing(self) -> None:
        self.assertFalse(vault_search.index_db_path().exists())
        code, out, err = _run_cli(["search", "훅", "--no-sync"])
        self.assertEqual(0, code, err)
        self.assertIn("wiki/auth.md", out)

    def test_no_sync_resyncs_when_vault_changes(self) -> None:
        # 첫 볼트 색인 생성
        self.assertEqual(["wiki/auth.md"], [h.rel_path for h in vault_search.search("훅")])

        # 다른 볼트로 전환한 뒤 --no-sync 호출 시 이전 볼트 결과가 누출되지 않아야 한다
        other_vault = Path(self._tmp.name) / "vault_other"
        (other_vault / "wiki").mkdir(parents=True)
        (other_vault / "wiki" / "other.md").write_text("# 다른 볼트\n\n전환볼트고유어\n", encoding="utf-8")
        _write_profile(other_vault)

        self.assertEqual([], vault_search.search("훅", sync=False))
        hits = vault_search.search("전환볼트고유어", sync=False)
        self.assertEqual(["wiki/other.md"], [h.rel_path for h in hits])


if __name__ == "__main__":
    unittest.main()
