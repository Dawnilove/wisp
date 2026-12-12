"""개인정보 가드 시험. 가짜 샘플은 이 파일이 가드에 걸리지 않도록 조각을 이어 만든다."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from clew.core.guard import is_forbidden_path, scan

HOOKS = Path(__file__).resolve().parents[1] / "tools" / "hooks"
USER = "fakehong"
AT = "@"
EMAIL = f"hong.gildong{AT}fake-corp.co.kr"


def kinds(text: str) -> set[str]:
    return {f.kind for f in scan(text, [USER])}


class ScanTest(unittest.TestCase):
    def test_blocks_samples(self):
        body = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        samples = {
            "이메일": [EMAIL],
            "토큰": [
                "sk-" + "ant-api03-" + body,
                "ghp" + "_" + body,
                "github" + "_pat_" + body,
                "AKIA" + "ABCDEFGHIJKLMNOP",
                "AIza" + body[:35],
            ],
            "개인키": ["-----BEGIN " + "RSA PRIVATE KEY-----"],
            "비밀 대입": [
                "API_KEY" + "=" + body,
                '"client_secret"' + ': "' + body + '"',
                "password" + " = '" + body + "'",
            ],
            "사용자명": [f"계정은 {USER.upper()}이다", f"C--Users-{USER}-x"],
            "개인 경로": [
                "C:" + "\\Users\\" + "gildong\\a.txt",
                "C:" + "\\\\Users\\\\" + "홍길동",
                "/c" + "/Users/" + "gildong/x",
                "/home" + "/gildong",
                "d:" + "/users/" + "gildong",
            ],
        }
        for kind, texts in samples.items():
            for index, text in enumerate(texts):
                with self.subTest(kind=kind, index=index):
                    self.assertIn(kind, kinds(text))

    def test_passes_normal_text(self):
        for text in [
            "user@example.com", f"noreply{AT}anthropic.com", f"git{AT}github.com:o/r.git",
            f"clew{AT}clew.local", f"icon{AT}2x.png", f"{AT}types/node",
            r"C:\Users\<user>\x", r"C:\Users\<이름>", "/c/Users/<이름>", "/home/<이름>",
            r"C:\Users\me", r"C:\Users\%USERNAME%", "/home/$USER", "~/.clew/profile/",
            "https://site.invalid/home/index", "max_tokens = 4096", "token = None",
            "token = self.read_token_v2(path)", "task-aaaaaaaaaaaaaaaaaaaaaaaa",
            "api_key = <your-key-here>", f"{USER}son", "비밀값 · password 규칙",
        ]:
            with self.subTest(text=text):
                self.assertEqual(kinds(text), set())

    def test_line_numbers_and_no_values(self):
        self.assertEqual(scan(f"a\r\n\r\n{EMAIL}\r\n"), [(3, "이메일")])

    def test_empty_and_generic_user(self):
        self.assertEqual(scan(""), [])
        self.assertEqual(scan("root user ab", ["root", "user", "ab", ""]), [])


BODY = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
TOKEN = "ghp" + "_" + BODY


class NewPatternTest(unittest.TestCase):
    def test_blocks_new_formats(self):
        samples = {
            "토큰": [
                "glpat" + "-" + BODY[:20],
                "sk" + "_live_" + BODY,
                "sk" + "_test_" + BODY,
                "npm" + "_" + BODY,
                "pypi" + "-AgE" + BODY,
                "GOCSPX" + "-" + BODY[:24],
                "https://hooks.slack" + ".com/services/T00000000/B00000000/" + "X" * 24,
                "Authorization: " + "Bearer " + "abc.def-1234567890xyz",
            ],
            "비밀 대입": [
                "postgres://admin" + ":S3cretPass99" + "@localhost:5432/db",
                "redis://" + ":S3cretPass99" + "@localhost",
                "DB_PASSWORD" + "=" + "Hunter2024!",
                "password" + ': "' + "P@ssw0rd!2024xyz" + '"',
                "api_key" + "=" + "abcd1234!@#$efgh5678",
            ],
        }
        for kind, texts in samples.items():
            for index, text in enumerate(texts):
                with self.subTest(kind=kind, index=index):
                    self.assertIn(kind, kinds(text))

    def test_passes_false_positives(self):
        for text in [
            f"y = A{AT}np.linalg.inv(B)", f"pin torch{AT}v2.json", ".sk-loading-spinner-container { }",
            "CI path /home/runner/work/x", "https://user:pass" + AT + "host", "://user:<password>" + AT + "host",
            "postgres://u:${DB_PASS}" + AT + "db", "http://localhost:8080/a" + AT + "b",
            "Authorization: Bearer <token>", "Bearer authentication_scheme",
            "password=$DB_PASSWORD_2", "token: npm_config_registry", f"�x{AT}w.rs�",
        ]:
            with self.subTest(text=text):
                self.assertEqual(kinds(text), set())

    def test_blocks_cross_validation_bypasses(self):
        # P3-A: 교차검증에서 우회했던 형태. 값은 조각으로 이어 이 파일이 가드에 걸리지 않게 한다.
        # 15자 짧은 키와 영문 전용 값은 공용 가드 대신 구조적 검사(`tests/test_mcp.py`)가 담당한다.
        mixed = "a1b2c3d4" + "e5f6g7h8i9"
        samples = {
            "GITHUB_TOKEN_PROD": ("GITHUB_TOKEN_PROD" + "=" + mixed, "비밀 대입"),
            "API_KEY_LIVE": ("API_KEY_LIVE" + "=" + mixed, "비밀 대입"),
            "Basic 헤더": ('"Authorization"' + ': "Basic ' + "dXNlcjpw" + 'YXNz"', "토큰"),
            "MY_CREDENTIAL": ("MY_CREDENTIAL" + "=" + mixed, "비밀 대입"),
            "숫자 없는 sk-ant": ("sk-" + "ant-api-" + "abcdefghijklmnopqrstuvwxyz", "토큰"),
        }
        for label, (text, kind) in samples.items():
            with self.subTest(label=label):
                self.assertIn(kind, kinds(text))

    def test_env_refs_and_identifiers_still_pass(self):
        for text in [
            '"GITHUB_TOKEN_PROD": "${GITHUB_TOKEN_PROD}"', "API_KEY_LIVE=$API_KEY_LIVE",
            "MY_CREDENTIAL=%MY_CREDENTIAL%", "Authorization: Basic ${BASIC_AUTH}",
            '"Authorization": "Bearer ${TOKEN}"', "token = getAccessTokenFromEnvironment",
            "max_tokens_limit = 4096", "Basic authentication is disabled",
        ]:
            with self.subTest(text=text):
                self.assertEqual(kinds(text), set())

    def test_passes_normal_config_statements(self):
        # 정상 설정 문장 음성 회귀 시험(오탐 0건).
        for text in [
            'token_budget = "v1-beta-2026"',
            'token_model = "gpt-4o-mini-2026"',
            'tokenizer = "cl100k_base_v2"',
            'credentials_path = "/etc/ssl/creds_2026.json"',
            'password_policy = "min12_upper1_digit1"',
            'secret_name = "app-secret-v2-2026"',
            'API_KEY_PATH = "/etc/ssl/key_2026.pem"',
            'TOKEN_FILE = "/var/run/token_2026.txt"',
            'GOOGLE_APPLICATION_CREDENTIALS = "/opt/gcp/sa_2026.json"',
            'secret_manager = "aws-sm-v2-prod"',
            'token_expiry = "2026-12-09T00:00:00Z"',
            'api_key = "/etc/certs/client_2026.pem"',
            'secret = "ThisIsMyVeryLongIdentifierNameForVault"',
            'API_KEY = "short1234567890"',
        ]:
            with self.subTest(text=text):
                self.assertEqual(kinds(text), set())

    def test_long_lines_are_fast(self):
        size = 500_000
        for unit in ["a", "a.", "A+/9", "://", "sk-", f"a{AT}"]:
            with self.subTest(unit=unit):
                line = unit * (size // len(unit))
                start = time.perf_counter()
                scan(line, [USER])
                self.assertLess(time.perf_counter() - start, 3.0)


class ForbiddenPathTest(unittest.TestCase):
    def test_blocks_listed_names(self):
        for path in [
            "trustedFolders.json", "a/oauth_creds.json", "google_accounts.json",
            ".sandbox-secrets/x", "cap_sid", "codex/installation_id", "x/MCP_CONFIG.JSON",
            "gemini/config/config.json", ".claude/settings.local.json",
            "agent-hooks/a.db", "o/claude-profiles/id/s.json", "skill-installs/locks/l",
            "codex-real-home-hooks/h.json", "hooks.json.pre-orca",
        ]:
            with self.subTest(path=path):
                self.assertTrue(is_forbidden_path(path))

    def test_passes_similar_names(self):
        for path in [
            "", "config.json", "config/settings.json", "settings.json", "settings.local.json",
            ".claude/settings.json", "my_oauth_creds.json", "installation_id.md",
            "clew/core/settings_edit.py", "docs/agent-hooks.md",
        ]:
            with self.subTest(path=path):
                self.assertFalse(is_forbidden_path(path))


class RepoCase(unittest.TestCase):
    """임시 저장소의 실제 git으로 훅을 시험한다."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name) / "repo"
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            HOME=temp.name, USERPROFILE=temp.name, USERNAME=USER, USER=USER,
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
        )
        for args in (
            ["init", "-q"],
            ["config", "user.name", "t"],
            ["config", "user.email", "t@example.com"],
            ["config", "core.hooksPath", HOOKS.as_posix()],
            ["config", "core.autocrlf", "false"],
            ["symbolic-ref", "HEAD", "refs/heads/main"],
        ):
            self.assertEqual(self.git(*args).returncode, 0)

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env,
            capture_output=True, encoding="utf-8", errors="replace",
        )

    def commit(self, name: str, data: bytes):
        (self.repo / name).write_bytes(data)
        self.assertEqual(self.git("add", "--", name).returncode, 0)
        return self.git("commit", "-qm", "t")

    def assert_blocked(self, result, location: str):
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn(location, output)
        self.assertNotIn("fake-corp", output)
        self.assertNotIn(BODY, output)

    def ok(self, *args):
        result = self.git(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class HookTest(RepoCase):
    def test_blocks_korean_file_name(self):
        result = self.commit("한글 문서.md", f"첫 줄\n{EMAIL}\n".encode())
        self.assert_blocked(result, "한글 문서.md:2: 이메일")
        self.assertNotEqual(self.git("rev-parse", "HEAD").returncode, 0)

    def test_blocks_os_user_from_environment(self):
        self.assert_blocked(self.commit("a.txt", USER.encode()), "a.txt:1: 사용자명")

    def test_blocks_forbidden_file_but_allows_its_removal(self):
        result = self.commit("oauth_creds.json", b"{}")
        self.assert_blocked(result, "oauth_creds.json: 금지 파일")
        self.assertEqual(self.git("commit", "-qm", "old", "--no-verify").returncode, 0)
        self.git("mv", "oauth_creds.json", "cap_sid")  # 내용이 같은 이름 바꾸기도 막는다.
        self.assert_blocked(self.git("commit", "-qm", "rename"), "cap_sid: 금지 파일")
        self.git("rm", "-qf", "cap_sid")
        result = self.git("commit", "-qm", "remove")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_blocks_utf16(self):
        self.assert_blocked(self.commit("u.txt", EMAIL.encode("utf-16")), "u.txt:1: 이메일")

    def test_checks_staged_blob_not_work_tree(self):
        path = self.repo / "a.txt"
        path.write_bytes(EMAIL.encode())
        self.git("add", "a.txt")
        path.write_bytes(b"clean")
        self.assert_blocked(self.git("commit", "-qm", "t"), "a.txt:1: 이메일")

    def test_only_added_lines(self):
        (self.repo / "a.txt").write_bytes(f"{EMAIL}\nb\n".encode())
        self.git("add", "a.txt")
        self.assertEqual(self.git("commit", "-qm", "old", "--no-verify").returncode, 0)
        self.assertEqual(self.commit("a.txt", f"{EMAIL}\nb\nc\n".encode()).returncode, 0)
        self.git("mv", "a.txt", "moved.txt")
        self.assertEqual(self.git("commit", "-qm", "rename").returncode, 0)
        self.git("rm", "-q", "moved.txt")
        result = self.git("commit", "-qm", "delete only")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_added_line_that_looks_like_diff_header(self):
        result = self.commit("a.txt", f"++ b/other\n{EMAIL}\n".encode())
        self.assert_blocked(result, "a.txt:2: 이메일")

    def test_blocks_nul_byte(self):
        self.assert_blocked(self.commit("b.txt", b"x\0y\n" + EMAIL.encode()), "b.txt:2: 이메일")

    def test_blocks_diff_attribute(self):
        (self.repo / ".gitattributes").write_bytes(b"s.txt -diff\n")
        self.ok("add", ".gitattributes")
        self.assert_blocked(self.commit("s.txt", TOKEN.encode()), "s.txt:1: 토큰")

    def test_blocks_utf16_without_bom(self):
        for encoding in ("utf-16-le", "utf-16-be"):
            with self.subTest(encoding=encoding):
                data = f"x\n{EMAIL}\n".encode(encoding)
                self.assert_blocked(self.commit(f"{encoding}.txt", data), f"{encoding}.txt:2: 이메일")

    def test_all_reads_nul_files(self):
        (self.repo / "u.txt").write_bytes(EMAIL.encode("utf-16-le"))
        self.ok("add", "u.txt")
        result = subprocess.run(
            [sys.executable, str(HOOKS.parent / "pre_commit.py"), "--all"], cwd=self.repo, env=self.env,
            capture_output=True, encoding="utf-8", errors="replace",
        )
        self.assert_blocked(result, "u.txt:1: 이메일")

    def test_binary_and_clean_text_pass(self):
        self.assertEqual(self.commit("b.bin", bytes(range(256))).returncode, 0)
        self.assertEqual(self.commit("c.md", "정상 user@example.com".encode()).returncode, 0)


class PushTest(RepoCase):
    """로컬 bare 저장소를 원격으로 쓴다."""

    def setUp(self):
        super().setUp()
        bare = self.repo.parent / "remote.git"
        self.ok("init", "-q", "--bare", str(bare))
        self.ok("remote", "add", "origin", bare.as_posix())
        self.assertEqual(self.commit("base.txt", b"base\n").returncode, 0)

    def sneak(self, name: str, text: str):
        """pre-commit을 건너뛴 커밋."""
        (self.repo / name).write_bytes(text.encode())
        self.ok("add", "--", name)
        self.ok("commit", "-qm", name, "--no-verify")

    def side_with_token(self):
        self.ok("push", "-q", "origin", "main")
        self.ok("checkout", "-qb", "side")
        self.sneak("m.txt", TOKEN)
        self.ok("checkout", "-q", "main")
        self.assertEqual(self.commit("n.txt", b"n\n").returncode, 0)

    def assert_push_blocked(self, location: str, branch: str = "main"):
        self.assert_blocked(self.git("push", "origin", branch), location)

    def test_first_push_checks_history_and_removed_values(self):
        self.sneak("a.txt", TOKEN)
        self.ok("rm", "-q", "a.txt")
        self.ok("commit", "-qm", "remove")
        self.assert_push_blocked("a.txt:1: 토큰")

    def test_blocks_merge(self):
        self.side_with_token()
        self.ok("merge", "-q", "--no-ff", "side", "-m", "merge")
        self.assert_push_blocked("m.txt:1: 토큰")

    def test_blocks_cherry_pick(self):
        self.side_with_token()
        self.ok("cherry-pick", "side")
        self.assert_push_blocked("m.txt:1: 토큰")

    def test_blocks_line_added_in_merge_commit(self):
        self.ok("push", "-q", "origin", "main")
        self.ok("checkout", "-qb", "side")
        self.assertEqual(self.commit("s.txt", b"s\n").returncode, 0)
        self.ok("checkout", "-q", "main")
        self.ok("merge", "-q", "--no-ff", "--no-commit", "side")
        self.sneak("evil.txt", EMAIL)
        self.assert_push_blocked("evil.txt:1: 이메일")

    def test_new_branch_forbidden_file_and_utf16(self):
        self.ok("push", "-q", "origin", "main")
        self.ok("checkout", "-qb", "feature")
        self.sneak("cap_sid", "x")
        (self.repo / "u.txt").write_bytes(EMAIL.encode("utf-16"))
        self.ok("add", "u.txt")
        self.ok("commit", "-qm", "u", "--no-verify")
        result = self.git("push", "origin", "feature")
        self.assert_blocked(result, "cap_sid: 금지 파일")
        self.assert_blocked(result, "u.txt:1: 이메일")

    def test_clean_push_skips_published_and_allows_delete(self):
        self.sneak("old.txt", EMAIL)
        self.ok("push", "-q", "--no-verify", "origin", "main")
        self.assertEqual(self.commit("c.txt", b"c\n").returncode, 0)
        self.ok("push", "-q", "origin", "main")  # 이미 원격에 있는 값은 다시 막지 않는다.
        self.ok("push", "-q", "origin", "main:feature")
        self.ok("push", "-q", "origin", "--delete", "feature")


if __name__ == "__main__":
    unittest.main()
