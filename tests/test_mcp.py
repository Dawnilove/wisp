"""`clew mcp print` 단위 · CLI 통합 시험. 모두 임시 폴더와 격리 HOME에서만 실행한다."""

import io
import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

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

    def test_cross_validation_bypasses_are_blocked(self):
        # P3-A: 교차검증에서 우회했던 8종. 값은 런타임에 조립한다.
        mixed = "a1b2c3d4" + "e5f6g7h8i9"
        letters = "XqWvTrPlMnBvCxZa" + "SdFgHjKlQwErTyUi"
        basic = "Basic " + "dXNlcjpw" + "YXNz"
        no_digit_sk = "sk-" + "ant-api-" + "abcdefghijklmnopqrstuvwxyz"
        plain = "plain" + "value"

        def stdio(**fields):
            return {"mcpServers": {"s": {"command": "x", **fields}}}

        cases = {
            "GITHUB_TOKEN_PROD": (stdio(env={"GITHUB_TOKEN_PROD": mixed}), mixed),
            "API_KEY_LIVE": (stdio(env={"API_KEY_LIVE": mixed}), mixed),
            "15자 API_KEY": (stdio(env={"API_KEY": mixed[:15]}), mixed[:15]),
            "영문만 SECRET": (stdio(env={"SECRET": letters}), letters),
            "Basic 헤더": ({"mcpServers": {"s": {"url": "https://mcp.example.com",
                                                 "headers": {"Authorization": basic}}}}, basic),
            "MY_CREDENTIAL": (stdio(env={"MY_CREDENTIAL": mixed}), mixed),
            "숫자 없는 sk-ant": (stdio(env={"NOTE": no_digit_sk}), no_digit_sk),
            "args --api-key": (stdio(args=["--api-key", plain]), plain),
            "args --token=": (stdio(args=["--token=" + plain]), plain),
            "args --key": (stdio(args=["serve", "--key", plain]), plain),
            "헤더 X-Api-Key": ({"mcpServers": {"s": {"url": "https://mcp.example.com",
                                                    "headers": {"X-Api-Key": plain}}}}, plain),
        }
        for label, (payload, secret_val) in cases.items():
            with self.subTest(label=label):
                catalog = self._write_catalog(payload, name="bypass.mcp.json")
                with self.assertRaises(mcp.McpSecretError):
                    mcp.load_catalog(catalog)
                code, stdout, stderr = self._run_cli("print", str(catalog))
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertNotIn(secret_val, stderr)

    def test_env_refs_and_non_secret_flags_are_allowed(self):
        catalog = self._write_catalog({"mcpServers": {
            "a": {"command": "x", "args": ["--api-key", "${API_KEY}", "--token=${TOKEN}",
                                          "--token-file", "/etc/app/token.txt", "--max-tokens", "40960000"],
                  "env": {"GITHUB_TOKEN_PROD": "${GITHUB_TOKEN_PROD}", "LOG_LEVEL": "debugverbose",
                          "API_KEY_PATH": "/etc/ssl/key_2026.pem", "TOKEN_FILE": "/var/run/token_2026.txt"}},
            "b": {"url": "https://mcp.example.com",
                  "headers": {"Authorization": "Bearer ${TOKEN}", "X-Api-Key": "${API_KEY}"}},
        }})
        raw = catalog.read_text(encoding="utf-8")
        self.assertEqual(mcp.find_secrets(raw, json.loads(raw)), [])
        self.assertEqual(set(mcp.load_catalog(catalog)), {"a", "b"})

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

    def test_unsupported_subcommands_are_rejected(self):
        for sub in ("add", "sync"):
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


class McpApplyTest(unittest.TestCase):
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

    def test_build_apply_commands_generates_safe_claude_and_codex_argv(self):
        servers = {
            "qmd-vault": {
                "command": "qmd",
                "args": ["mcp", "--root", "/vault"],
                "env": {"API_KEY": "${API_KEY}"},
            },
            "remote-docs": {
                "type": "http",
                "url": "https://mcp.example.com/sse",
            },
        }
        claude_warnings: list[str] = []
        claude_cmds = mcp.build_apply_commands(servers, "claude", warnings=claude_warnings)
        self.assertEqual(claude_warnings, [])
        self.assertEqual(len(claude_cmds), 2)
        self.assertEqual(claude_cmds[0][:5], ["claude", "mcp", "add-json", "--scope", "user"])
        self.assertEqual(claude_cmds[0][5], "qmd-vault")
        self.assertEqual(json.loads(claude_cmds[0][6]), servers["qmd-vault"])
        self.assertEqual(claude_cmds[1][5], "remote-docs")
        self.assertEqual(json.loads(claude_cmds[1][6]), servers["remote-docs"])

        codex_warnings: list[str] = []
        codex_cmds = mcp.build_apply_commands(servers, "codex", warnings=codex_warnings)
        self.assertEqual(
            codex_cmds,
            [
                ["codex", "mcp", "add", "qmd-vault", "--", "qmd", "mcp", "--root", "/vault"],
                ["codex", "mcp", "add", "remote-docs", "--url", "https://mcp.example.com/sse"],
            ],
        )
        self.assertTrue(any("평문" in w and "env" in w for w in codex_warnings))

        unsupported_warnings: list[str] = []
        self.assertEqual(
            mcp.build_apply_commands(servers, "antigravity", warnings=unsupported_warnings),
            [],
        )
        self.assertEqual(len(unsupported_warnings), 1)

    def test_dry_run_prints_commands_without_running_subprocess_or_confirm(self):
        catalog = self._write_catalog({
            "mcpServers": {
                "qmd": {"command": "qmd", "args": ["mcp"]}
            }
        })
        with (
            mock.patch("clew.core.mcp.subprocess.run") as mock_run,
            mock.patch("clew.commands.mcp.confirm_human") as mock_confirm,
        ):
            code, stdout, stderr = self._run_cli("apply", str(catalog), "--dry-run")

        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertIn("claude mcp add-json --scope user qmd", stdout)
        self.assertIn("codex mcp add qmd -- qmd mcp", stdout)
        mock_run.assert_not_called()
        mock_confirm.assert_not_called()

    def test_apply_blocks_plaintext_and_unicode_escaped_secrets(self):
        fake_sk = "sk-" + "a1b2c3d4e5f6g7h8i9j0k1l2"
        escaped_sk = "\\u0073" + "k-proj1234567890abcdefghijk"
        plain_catalog = self._write_catalog(
            {"mcpServers": {"s": {"command": "x", "env": {"K": fake_sk}}}},
            name="plain_secret.mcp.json",
        )
        unicode_catalog = self._write_catalog(
            (
                '{\n  "mcpServers": {\n    "s": {\n'
                '      "command": "x",\n'
                f'      "env": {{"TOKEN": "{escaped_sk}"}}\n'
                '    }\n  }\n}\n'
            ),
            name="unicode_apply_secret.mcp.json",
        )

        for path in (plain_catalog, unicode_catalog):
            with self.subTest(path=path.name):
                with (
                    mock.patch("clew.core.mcp.subprocess.run") as mock_run,
                    mock.patch("clew.commands.mcp.confirm_human") as mock_confirm,
                ):
                    code, stdout, stderr = self._run_cli("apply", str(path))
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn("mcp apply 실패", stderr)
                self.assertIn("토큰", stderr)
                mock_confirm.assert_not_called()
                mock_run.assert_not_called()

    def test_apply_rejected_by_confirm_human_runs_zero_commands(self):
        catalog = self._write_catalog({
            "mcpServers": {
                "qmd": {"command": "qmd", "args": ["mcp"]}
            }
        })
        with (
            mock.patch("clew.commands.mcp.confirm_human", return_value=False) as mock_confirm,
            mock.patch("clew.core.mcp.subprocess.run") as mock_run,
        ):
            code, stdout, stderr = self._run_cli("apply", str(catalog), "--agent", "codex")

        self.assertEqual(code, 1)
        self.assertEqual(stderr, "")
        self.assertIn("취소했다", stdout)
        mock_confirm.assert_called_once()
        self.assertEqual(mock_confirm.call_args.args[0], "clew MCP 공식 CLI 적용")
        mock_run.assert_not_called()

    def test_apply_approved_by_confirm_human_calls_runner_with_shell_false(self):
        catalog = self._write_catalog({
            "mcpServers": {
                "qmd": {"command": "qmd", "args": ["mcp"]},
                "docs": {"url": "https://mcp.example.com/sse"},
            }
        })
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with (
            mock.patch("clew.commands.mcp.confirm_human", return_value=True) as mock_confirm,
            mock.patch("clew.core.mcp.shutil.which", return_value=r"C:\Tools\codex.exe"),
            mock.patch("clew.core.mcp.subprocess.run", return_value=completed) as mock_run,
        ):
            code, stdout, stderr = self._run_cli("apply", str(catalog), "--agent", "codex")

        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        mock_confirm.assert_called_once()
        self.assertEqual(mock_run.call_count, 2)
        first_call, second_call = mock_run.call_args_list
        self.assertEqual(first_call.args[0], ["codex", "mcp", "add", "qmd", "--", "qmd", "mcp"])
        self.assertEqual(first_call.kwargs, {"shell": False, "timeout": 30})
        self.assertEqual(second_call.args[0], ["codex", "mcp", "add", "docs", "--url", "https://mcp.example.com/sse"])
        self.assertEqual(second_call.kwargs, {"shell": False, "timeout": 30})
        self.assertIn("성공:", stdout)

    def test_apply_does_not_accept_yes_flag(self):
        catalog = self._write_catalog({"mcpServers": {"qmd": {"command": "qmd"}}})
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            cli.main(["mcp", "apply", str(catalog), "--yes"])
        self.assertEqual(ctx.exception.code, 2)

    def test_build_apply_commands_rejects_leading_dash_and_invalid_server_names(self):
        for bad_name in ("-evil", "--scope", "my.server", "bad name"):
            with self.subTest(name=bad_name):
                servers = {bad_name: {"command": "qmd", "args": ["mcp"]}}
                with self.assertRaises(mcp.McpError):
                    mcp.build_apply_commands(servers, "claude")
                with self.assertRaises(mcp.McpError):
                    mcp.build_apply_commands(servers, "codex")

        catalog = self._write_catalog(
            {"mcpServers": {"-flag": {"command": "qmd"}}},
            name="leading_dash.mcp.json",
        )
        with (
            mock.patch("clew.commands.mcp.confirm_human") as mock_confirm,
            mock.patch("clew.core.mcp.subprocess.run") as mock_run,
        ):
            code, stdout, stderr = self._run_cli("apply", str(catalog), "--agent", "codex")
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("mcp apply 실패", stderr)
        mock_confirm.assert_not_called()
        mock_run.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows .cmd/.bat shim 전용 테스트")
    def test_apply_catalog_blocks_windows_cmd_bat_shims_and_missing_executable(self):
        argv = ["codex", "mcp", "add", "qmd", "--", "qmd", "mcp"]
        manual = mcp.format_command(argv)

        for shim_path in (r"C:\npm\codex.cmd", r"C:\npm\CODEX.BAT"):
            with self.subTest(shim=shim_path):
                runner = mock.Mock()
                with (
                    mock.patch("clew.core.mcp.os.name", "nt"),
                    mock.patch("clew.core.mcp.shutil.which", return_value=shim_path),
                ):
                    results = mcp.apply_catalog([argv], runner=runner)
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0].returncode, 1)
                self.assertIn("직접 실행", results[0].stderr)
                self.assertIn(manual, results[0].stderr)
                runner.assert_not_called()

        runner = mock.Mock()
        with mock.patch("clew.core.mcp.shutil.which", return_value=None):
            results = mcp.apply_catalog([argv], runner=runner)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].returncode, 1)
        self.assertIn("찾을 수 없다", results[0].stderr)
        runner.assert_not_called()

    def test_format_command_uses_cmd_quoting_on_windows(self):
        # P3-B: cmd.exe는 작은따옴표를 인용으로 보지 않는다.
        argv = ["claude", "mcp", "add-json", "--scope", "user", "qmd",
                json.dumps({"command": "qmd", "args": ["mcp", "a b"]})]
        with mock.patch("clew.core.mcp.os.name", "nt"):
            windows = mcp.format_command(argv)
        self.assertNotIn("'", windows)
        self.assertEqual(windows, subprocess.list2cmdline(argv))
        self.assertIn('"{\\"command\\": \\"qmd\\"', windows)
        with mock.patch("clew.core.mcp.os.name", "posix"):
            self.assertIn("'{\"command\"", mcp.format_command(argv))

    def test_remove_dry_run_prints_remove_commands_only(self):
        catalog = self._write_catalog({"mcpServers": {"qmd": {"command": "qmd"}, "docs": {"url": "https://mcp.example.com"}}})
        with (
            mock.patch("clew.core.mcp.subprocess.run") as mock_run,
            mock.patch("clew.commands.mcp.confirm_human") as mock_confirm,
        ):
            code, stdout, stderr = self._run_cli("remove", str(catalog), "--dry-run")
        self.assertEqual(code, 0, stderr)
        for expected in ("claude mcp remove --scope user qmd", "claude mcp remove --scope user docs",
                         "codex mcp remove qmd", "codex mcp remove docs"):
            self.assertIn(expected, stdout)
        self.assertNotIn("add", stdout)
        mock_run.assert_not_called()
        mock_confirm.assert_not_called()

    def test_remove_rejected_runs_nothing_and_approved_runs_shell_false(self):
        catalog = self._write_catalog({"mcpServers": {"qmd": {"command": "qmd"}}})
        with (
            mock.patch("clew.commands.mcp.confirm_human", return_value=False) as mock_confirm,
            mock.patch("clew.core.mcp.subprocess.run") as mock_run,
        ):
            code, stdout, _ = self._run_cli("remove", str(catalog), "--agent", "claude")
        self.assertEqual(code, 1)
        self.assertIn("취소했다", stdout)
        self.assertEqual(mock_confirm.call_args.args[0], "clew MCP 공식 CLI 제거")
        self.assertIn("mcp remove --scope user qmd", mock_confirm.call_args.args[1])
        mock_run.assert_not_called()

        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with (
            mock.patch("clew.commands.mcp.confirm_human", return_value=True),
            mock.patch("clew.core.mcp.shutil.which", return_value=r"C:\Tools\codex.exe"),
            mock.patch("clew.core.mcp.subprocess.run", return_value=completed) as mock_run,
        ):
            code, stdout, stderr = self._run_cli("remove", str(catalog), "--agent", "codex")
        self.assertEqual(code, 0, stderr)
        mock_run.assert_called_once_with(["codex", "mcp", "remove", "qmd"], shell=False, timeout=30)
        self.assertIn("성공:", stdout)

    def test_remove_works_for_catalog_applied_under_old_rules(self):
        # 옛 규칙으로 이미 적용된 평문 비밀 카탈로그도 원복할 수 있어야 한다. 출력에는 이름만 나온다.
        plain = "plain" + "value"
        catalog = self._write_catalog({"mcpServers": {"qmd": {"command": "qmd", "args": ["--api-key", plain]}}})
        self.assertEqual(self._run_cli("apply", str(catalog), "--dry-run")[0], 1)
        code, stdout, stderr = self._run_cli("remove", str(catalog), "--dry-run")
        self.assertEqual(code, 0, stderr)
        self.assertIn("codex mcp remove qmd", stdout)
        self.assertNotIn(plain, stdout)

    @unittest.skipUnless(sys.platform == "win32", "Windows .cmd/.bat shim 전용 테스트")
    def test_remove_windows_cmd_shim_is_not_run_and_prints_manual_command(self):
        catalog = self._write_catalog({"mcpServers": {"qmd": {"command": "qmd"}}})
        with (
            mock.patch("clew.commands.mcp.confirm_human", return_value=True),
            mock.patch("clew.core.mcp.os.name", "nt"),
            mock.patch("clew.core.mcp.shutil.which", return_value=r"C:\npm\claude.cmd"),
            mock.patch("clew.core.mcp.subprocess.run") as mock_run,
        ):
            code, _, stderr = self._run_cli("remove", str(catalog), "--agent", "claude")
        self.assertEqual(code, 1)
        self.assertIn("직접 실행", stderr)
        self.assertIn("claude mcp remove --scope user qmd", stderr)
        mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
