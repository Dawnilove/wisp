"""`clew mcp print` 단위 · CLI 통합 시험. 모두 임시 폴더와 격리 HOME에서만 실행한다."""

import io
import json
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from clew import __main__ as cli
from clew.core import guard, mcp
from tests.home import isolate_home


class McpPrintTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        isolate_home(self, self.home, self.root / "local")

    def _write_catalog(self, content: str | dict, name: str = "catalog.mcp.json") -> Path:
        path = self.root / name
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=2)
        path.write_text(text, encoding="utf-8")
        return path

    def _run_cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["mcp", *args])
        return code, out.getvalue(), err.getvalue()

    def test_valid_stdio_with_env_ref_and_absolute_paths_renders_all_agents(self):
        # 런타임에 개인 홈 경로를 조립해 guard.scan('개인 경로')는 걸리되 mcp는 오탐하지 않음을 증명한다.
        win_home = "C:\\Us" + "ers\\alice"
        posix_home = "/ho" + "me/alice"
        catalog = self._write_catalog({
            "mcpServers": {
                "qmd-vault": {
                    "command": f"{win_home}\\tools\\qmd.exe",
                    "args": ["mcp", "--root", f"{win_home}\\vault"],
                    "cwd": f"{posix_home}/vault",
                    "env": {
                        "API_KEY": "${API_KEY}",
                        "QMD_COLLECTION": "vault",
                    },
                }
            }
        })
        raw = catalog.read_text(encoding="utf-8")
        self.assertTrue(any(f.kind == "개인 경로" for f in guard.scan(raw)))
        self.assertEqual(mcp.find_secrets(raw), [])

        # 개인 경로가 들어 있어도 비밀 3종이 아니므로 오탐하지 않는다.
        code, stdout, stderr = self._run_cli("print", str(catalog))
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertIn("=== Claude Code (.mcp.json) ===", stdout)
        self.assertIn("=== Codex (config.toml) ===", stdout)
        self.assertIn("=== Antigravity (mcp_config.json) ===", stdout)
        self.assertIn("${API_KEY}", stdout)
        self.assertIn("평문", stdout)
        self.assertIn("[mcp_servers.qmd-vault]", stdout)

        # 상태 파일 및 에이전트 설정 파일을 전혀 만들지 않는다.
        self.assertEqual(list(self.home.rglob("*")), [])

    def test_http_server_with_bearer_env_ref_is_allowed(self):
        catalog = self._write_catalog({
            "mcpServers": {
                "remote-docs": {
                    "type": "http",
                    "url": "https://mcp.example.com/sse",
                    "headers": {
                        "Authorization": "Bearer ${REMOTE_DOCS_TOKEN}",
                    },
                }
            }
        })

        code, stdout, stderr = self._run_cli("print", str(catalog))
        self.assertEqual(code, 0, stderr)
        self.assertIn("https://mcp.example.com/sse", stdout)
        self.assertIn("[mcp_servers.remote-docs.http_headers]", stdout)

    def test_codex_toml_escaping_parses_cleanly(self):
        servers = {
            "my.server": {
                "command": r'C:\Tools\bin\qmd "v1".exe',
                "args": ["--path", r"D:\Data\notes\vault", "line1\nline2"],
                "env": {
                    "API_KEY": "${API_KEY}",
                    "DOT.KEY": 'val"with\\slash',
                },
            }
        }
        toml_text = mcp.render_codex_toml(servers)
        self.assertIn("평문", toml_text)
        parsed = tomllib.loads(toml_text)
        srv = parsed["mcp_servers"]["my.server"]
        self.assertEqual(srv["command"], r'C:\Tools\bin\qmd "v1".exe')
        self.assertEqual(srv["args"], ["--path", r"D:\Data\notes\vault", "line1\nline2"])
        self.assertEqual(srv["env"]["API_KEY"], "${API_KEY}")
        self.assertEqual(srv["env"]["DOT.KEY"], 'val"with\\slash')

    def test_agent_option_filters_output(self):
        catalog = self._write_catalog({
            "mcpServers": {
                "qmd": {"command": "qmd", "args": ["mcp"]}
            }
        })

        for agent, expected, unexpected in (
            ("claude", "=== Claude Code (.mcp.json) ===", "=== Codex (config.toml) ==="),
            ("codex", "=== Codex (config.toml) ===", "=== Antigravity (mcp_config.json) ==="),
            ("antigravity", "=== Antigravity (mcp_config.json) ===", "=== Claude Code (.mcp.json) ==="),
        ):
            with self.subTest(agent=agent):
                code, stdout, stderr = self._run_cli("print", str(catalog), "--agent", agent)
                self.assertEqual(code, 0, stderr)
                self.assertIn(expected, stdout)
                self.assertNotIn(unexpected, stdout)

    def test_plaintext_secrets_are_blocked_without_leaking_values(self):
        # 테스트용 가짜 비밀 문자열은 pre-commit 가드 오탐을 피하기 위해 런타임에 조립한다.
        fake_sk = "sk-" + "a1b2c3d4e5f6g7h8i9j0k1l2"
        fake_key = "-----BEGIN RSA " + "PRIVATE KEY-----"
        fake_val = "SuperVal" + "ue1234567890"
        fake_bearer = "Bearer " + "abcd1234efgh5678ijkl9012"

        cases = (
            ("token", {"mcpServers": {"s": {"command": "x", "env": {"K": fake_sk}}}}, fake_sk, "토큰"),
            ("private_key", {"mcpServers": {"s": {"command": "x", "env": {"PEM": fake_key}}}}, fake_key, "개인키"),
            ("secret_assign", {"mcpServers": {"s": {"command": "x", "env": {"API_KEY": fake_val}}}}, fake_val, "비밀 대입"),
            ("bearer", {"mcpServers": {"s": {"url": "https://mcp.example.com", "headers": {"Authorization": fake_bearer}}}}, fake_bearer, "토큰"),
        )

        for label, payload, secret_val, kind in cases:
            with self.subTest(label=label):
                catalog = self._write_catalog(payload, name=f"{label}.mcp.json")
                code, stdout, stderr = self._run_cli("print", str(catalog))
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn(kind, stderr)
                self.assertNotIn(secret_val, stderr)

    def test_unicode_escaped_secret_is_blocked(self):
        # JSON 유니코드 이스케이프(\u0073 -> 's')로 원문 정규식을 우회하는 평문 토큰도 차단한다.
        escaped_sk = "\\u0073" + "k-proj1234567890abcdefghijk"
        raw_json = (
            '{\n  "mcpServers": {\n    "s": {\n'
            '      "command": "x",\n'
            f'      "env": {{"TOKEN": "{escaped_sk}"}}\n'
            '    }\n  }\n}\n'
        )
        catalog = self._write_catalog(raw_json, name="unicode_secret.mcp.json")
        code, stdout, stderr = self._run_cli("print", str(catalog))
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("토큰", stderr)
        self.assertNotIn("proj1234567890", stderr)

    def test_codex_warns_when_env_or_headers_contain_env_var_syntax(self):
        with_ref = {
            "s": {
                "command": "qmd",
                "env": {"API_KEY": "${API_KEY}"},
            }
        }
        with_hdr_ref = {
            "r": {
                "url": "https://mcp.example.com",
                "headers": {"Authorization": "Bearer ${REMOTE_TOKEN}"},
            }
        }
        without_ref = {
            "q": {
                "command": "qmd",
                "env": {"QMD_COLLECTION": "vault"},
            }
        }

        for servers in (with_ref, with_hdr_ref):
            toml_text = mcp.render_codex_toml(servers)
            self.assertIn("env_vars", toml_text)
            self.assertIn("bearer_token_env_var", toml_text)
            self.assertIn("env_http_headers", toml_text)
            tomllib.loads(toml_text)

        plain_toml = mcp.render_codex_toml(without_ref)
        self.assertNotIn("bearer_token_env_var", plain_toml)
        tomllib.loads(plain_toml)

    def test_invalid_inputs_return_exit_1(self):
        bad_json = self._write_catalog("{not valid json", name="bad.json")
        no_root = self._write_catalog({"servers": {}}, name="noroot.json")
        empty_servers = self._write_catalog({"mcpServers": {}}, name="empty.json")
        no_endpoint = self._write_catalog({"mcpServers": {"x": {"args": []}}}, name="noep.json")
        missing = self.root / "does_not_exist.mcp.json"

        for label, path in (
            ("bad_json", bad_json),
            ("no_root", no_root),
            ("empty_servers", empty_servers),
            ("no_endpoint", no_endpoint),
            ("missing", missing),
        ):
            with self.subTest(label=label):
                code, stdout, stderr = self._run_cli("print", str(path))
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn("mcp print 실패", stderr)

    def test_only_print_subcommand_is_supported(self):
        for sub in ("add", "sync", "apply"):
            with self.subTest(sub=sub):
                err = io.StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
                    cli.main(["mcp", sub])
                self.assertEqual(ctx.exception.code, 2)

    def test_doc_qmd_recipe_is_clean_and_valid(self):
        doc_path = Path(__file__).resolve().parents[1] / "docs" / "core" / "mcp_카탈로그_안내.md"
        text = doc_path.read_text(encoding="utf-8")
        self.assertEqual(guard.scan(text), [])
        self.assertIn("<VAULT_PATH>", text)
        self.assertIn("qmd", text)


if __name__ == "__main__":
    unittest.main()
