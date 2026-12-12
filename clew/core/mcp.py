"""MCP 카탈로그(`.mcp.json`) 검사, 에이전트별 출력 생성 및 공식 CLI 위임 적용 · 제거."""

from dataclasses import dataclass
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from clew.core import guard

AGENTS = ("claude", "codex", "antigravity")
APPLY_AGENTS = ("claude", "codex")
APPLY_TIMEOUT_S = 30
# MCP stdio command/args에는 절대 경로가 정상적으로 들어가므로 비밀 3종만 검사한다.
SECRET_KINDS = frozenset({"토큰", "개인키", "비밀 대입"})

_BARE_TOML_KEY = re.compile(r"^[A-Za-z0-9_-]+$")
_ENV_REF = re.compile(r"\$\{[^}]+\}")
# 이름(플래그 · env 키 · 헤더)이 비밀을 가리키면 값이 짧거나 영문만이어도 평문 비밀로 본다.
_SECRET_NAME = re.compile(
    r"(?:^|[_-])(?:api[_-]?key|key|secret|token|passw(?:or)?d|pwd|credentials?|authorization|cookie)(?:[_-]|$)",
    re.IGNORECASE,
)
_NOT_SECRET_NAME = re.compile(r"[_-](?:file|path|dir|url|uri|env|var|name|id|type|mode)$", re.IGNORECASE)
_FLAG = re.compile(r"--?([A-Za-z0-9_-]+)(?:=(.*))?", re.DOTALL)


class McpError(ValueError):
    """카탈로그 형식 · 읽기 오류."""


class McpSecretError(McpError):
    """카탈로그에서 평문 비밀값이 감지됨."""

    def __init__(self, findings: list[guard.Finding]) -> None:
        self.findings = findings
        summary = ", ".join(f"{f.line}줄({f.kind})" for f in findings)
        super().__init__(
            f"카탈로그에 평문 비밀값이 감지되어 출력을 중단했다: {summary}. "
            '비밀값은 "${ENV_VAR}" 같은 환경변수 참조로 바꾼다.'
        )


def _names_secret(name: str) -> bool:
    return bool(_SECRET_NAME.search(name)) and not _NOT_SECRET_NAME.search(name)


def _is_literal(value: str) -> bool:
    """환경변수 참조(`${VAR}` · `$VAR` · `%VAR%`)나 다음 플래그가 아닌 8자 이상 값."""
    return len(value) >= 8 and not value.startswith(("$", "%", "-")) and not _ENV_REF.search(value)


def _plain_secret_values(spec: Any) -> list[str]:
    """서버 1개의 `args` 플래그 쌍 · `env` · `headers`에서 이름이 비밀을 가리키는 평문 값."""
    if not isinstance(spec, dict):
        return []
    found: list[str] = []
    args = spec.get("args") if isinstance(spec.get("args"), list) else []
    for index, arg in enumerate(args):
        flag = _FLAG.fullmatch(arg) if isinstance(arg, str) else None
        if flag is None or not _names_secret(flag.group(1)):
            continue
        value = flag.group(2)
        if value is None:  # `--api-key <값>`처럼 다음 칸에 값이 온다.
            value = args[index + 1] if index + 1 < len(args) and isinstance(args[index + 1], str) else ""
        if _is_literal(value):
            found.append(value)
    for field in ("env", "headers"):
        mapping = spec.get(field)
        if isinstance(mapping, dict):
            found += [value for key, value in mapping.items()
                      if isinstance(key, str) and isinstance(value, str)
                      and _names_secret(key) and _is_literal(value)]
    return found


def _line_of(text: str, value: str) -> int:
    for needle in (json.dumps(value, ensure_ascii=False)[1:-1], json.dumps(value)[1:-1]):
        index = text.find(needle)
        if index >= 0:
            return text.count("\n", 0, index) + 1
    return 1  # 유니코드 이스케이프를 섞어 쓴 값은 원문 위치를 찾지 못한다.


def find_secrets(text: str, data: Any = None) -> list[guard.Finding]:
    """카탈로그 원문과(있으면) 파싱 뒤 정규화 JSON에서 비밀 3종(`토큰` · `개인키` · `비밀 대입`)을 찾는다.

    `data`가 있으면 서버별 `args` 플래그 쌍 · `env` · `headers`의 평문 비밀값도 찾는다."""
    findings = [f for f in guard.scan(text) if f.kind in SECRET_KINDS]
    if data is not None:
        normalized = json.dumps(data, ensure_ascii=False, indent=2)
        findings.extend(f for f in guard.scan(normalized) if f.kind in SECRET_KINDS)
        if isinstance(data, dict):
            for spec in _unwrap_servers(data).values():
                findings.extend(guard.Finding(_line_of(text, value), "비밀 대입")
                                for value in _plain_secret_values(spec))
    return list(dict.fromkeys(findings))


def _validate_str_dict(value: Any, field: str, server: str) -> dict[str, str]:
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise McpError(f"서버 '{server}'의 '{field}'는 문자열 키-값 객체여야 한다.")
    return value


def _validate_server(name: Any, spec: Any) -> dict[str, Any]:
    if not isinstance(name, str) or not name.strip():
        raise McpError("서버 이름은 비어 있지 않은 문자열이어야 한다.")
    if not isinstance(spec, dict):
        raise McpError(f"서버 '{name}'의 정의는 JSON 객체여야 한다.")

    command = spec.get("command")
    url = spec.get("url")
    if command is None and url is None:
        raise McpError(f"서버 '{name}'에는 'command' 또는 'url' 중 하나가 있어야 한다.")

    if command is not None and (not isinstance(command, str) or not command.strip()):
        raise McpError(f"서버 '{name}'의 'command'는 비어 있지 않은 문자열이어야 한다.")
    if url is not None and (not isinstance(url, str) or not url.strip()):
        raise McpError(f"서버 '{name}'의 'url'은 비어 있지 않은 문자열이어야 한다.")

    args = spec.get("args")
    if args is not None and (
        not isinstance(args, list) or not all(isinstance(item, str) for item in args)
    ):
        raise McpError(f"서버 '{name}'의 'args'는 문자열 배열이어야 한다.")

    cwd = spec.get("cwd")
    if cwd is not None and (not isinstance(cwd, str) or not cwd.strip()):
        raise McpError(f"서버 '{name}'의 'cwd'는 비어 있지 않은 문자열이어야 한다.")

    server_type = spec.get("type")
    if server_type is not None and (not isinstance(server_type, str) or not server_type.strip()):
        raise McpError(f"서버 '{name}'의 'type'은 비어 있지 않은 문자열이어야 한다.")

    if "env" in spec:
        _validate_str_dict(spec["env"], "env", name)
    if "headers" in spec:
        _validate_str_dict(spec["headers"], "headers", name)

    return spec


def load_catalog(path: Path, *, check_secrets: bool = True) -> dict[str, dict[str, Any]]:
    """`.mcp.json` 카탈로그를 읽고 스키마와 비밀값 3종을 검사해 `mcpServers`를 돌려준다.

    `check_secrets=False`는 `remove`만 쓴다. 이름만 넘기므로 옛 규칙으로 적용한 카탈로그도 지울 수 있어야 한다."""
    if not path.is_file():
        raise McpError(f"카탈로그 파일이 없다: {path}")

    try:
        raw = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise McpError(f"카탈로그를 읽지 못했다 ({path}): {error}") from error

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise McpError(
            f"JSON 구문 오류 ({path}, {error.lineno}줄 {error.colno}열): {error.msg}"
        ) from error

    if not isinstance(data, dict) or "mcpServers" not in data:
        raise McpError("카탈로그 최상위에 'mcpServers' 객체가 있어야 한다.")

    servers = data["mcpServers"]
    if not isinstance(servers, dict) or not servers:
        raise McpError("'mcpServers'는 서버가 1개 이상 들어 있는 JSON 객체여야 한다.")

    validated: dict[str, dict[str, Any]] = {}
    for name, spec in servers.items():
        validated[name] = _validate_server(name, spec)

    findings = find_secrets(raw, data) if check_secrets else []
    if findings:
        raise McpSecretError(findings)

    return validated


def _toml_str(value: str) -> str:
    """문자열을 TOML 기본 문자열 리터럴로 안전하게 이스케이프한다."""
    out = ['"']
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _toml_key(key: str) -> str:
    return key if _BARE_TOML_KEY.match(key) else _toml_str(key)


def render_claude(servers: dict[str, dict[str, Any]]) -> str:
    """Claude Code `.mcp.json` 조각을 만든다."""
    body = json.dumps({"mcpServers": servers}, ensure_ascii=False, indent=2)
    return "\n".join([
        "=== Claude Code (.mcp.json) ===",
        "# 프로젝트 루트의 .mcp.json에 그대로 둘 수 있으며 ${ENV_VAR} 참조를 지원한다.",
        body,
    ])


def _has_env_ref(servers: dict[str, dict[str, Any]]) -> bool:
    for spec in servers.values():
        for field in ("env", "headers"):
            mapping = spec.get(field)
            if isinstance(mapping, dict) and any(_ENV_REF.search(v) for v in mapping.values()):
                return True
    return False


def render_codex_toml(servers: dict[str, dict[str, Any]]) -> str:
    """Codex `config.toml`에 붙여넣을 순수 TOML 조각만 만든다."""
    lines = [
        "# 주의: Codex config.toml의 env 값은 평문으로 저장될 수 있으므로 비밀값 직접 기입을 피한다.",
    ]
    if _has_env_ref(servers):
        lines.append(
            "# 주의: Codex는 ${VAR}를 자동 치환하지 않고 리터럴로 전달할 수 있으므로 "
            "필요 시 env_vars · bearer_token_env_var · env_http_headers 등 공식 환경변수 참조 키를 사용한다."
        )
    for name, spec in servers.items():
        key = _toml_key(name)
        lines.append(f"[mcp_servers.{key}]")
        if "command" in spec:
            lines.append(f"command = {_toml_str(spec['command'])}")
        if "args" in spec:
            formatted = ", ".join(_toml_str(arg) for arg in spec["args"])
            lines.append(f"args = [{formatted}]")
        if "cwd" in spec:
            lines.append(f"cwd = {_toml_str(spec['cwd'])}")
        if "url" in spec:
            lines.append(f"url = {_toml_str(spec['url'])}")
        if spec.get("env"):
            lines.append("")
            lines.append(f"[mcp_servers.{key}.env]")
            for env_key, env_val in spec["env"].items():
                lines.append(f"{_toml_key(env_key)} = {_toml_str(env_val)}")
        if spec.get("headers"):
            lines.append("")
            lines.append(f"[mcp_servers.{key}.http_headers]")
            for hdr_key, hdr_val in spec["headers"].items():
                lines.append(f"{_toml_key(hdr_key)} = {_toml_str(hdr_val)}")
        lines.append("")
    return "\n".join(lines).rstrip()


def render_codex(servers: dict[str, dict[str, Any]]) -> str:
    """Codex `~/.codex/config.toml`에 붙여넣을 `[mcp_servers.<이름>]` TOML 조각을 만든다."""
    return "\n".join([
        "=== Codex (config.toml) ===",
        render_codex_toml(servers),
    ])


def render_antigravity(servers: dict[str, dict[str, Any]]) -> str:
    """Antigravity MCP 설정 JSON(`mcpServers`) 조각을 만든다."""
    body = json.dumps({"mcpServers": servers}, ensure_ascii=False, indent=2)
    return "\n".join([
        "=== Antigravity (mcp_config.json) ===",
        "# 주의: 환경변수 참조 치환 여부는 버전에 따라 다를 수 있으며 평문 비밀값 저장에 주의한다.",
        body,
    ])


_RENDERERS = {
    "claude": render_claude,
    "codex": render_codex,
    "antigravity": render_antigravity,
}


def render_catalog(servers: dict[str, dict[str, Any]], agent: str | None = None) -> str:
    """선택한 에이전트(미지정 시 3종 모두)용 MCP 설정 조각을 문자열로 돌려준다."""
    if agent is not None:
        if agent not in _RENDERERS:
            raise McpError(f"지원하지 않는 에이전트다: {agent} ({', '.join(AGENTS)})")
        return _RENDERERS[agent](servers)
    return "\n\n".join(_RENDERERS[name](servers) for name in AGENTS)


@dataclass(frozen=True)
class ApplyResult:
    """공식 CLI 1건 실행 결과."""

    argv: list[str]
    returncode: int
    stdout: str = ""
    stderr: str = ""


def _unwrap_servers(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw = catalog.get("mcpServers")
    if isinstance(raw, dict) and all(isinstance(v, dict) for v in raw.values()):
        return raw
    return catalog


def _target_agents(agent: str | None, warn: list[str]) -> list[str]:
    if agent is None:
        return list(APPLY_AGENTS)
    if agent in APPLY_AGENTS:
        return [agent]
    warn.append(f"에이전트 '{agent}'는 공식 CLI 적용을 지원하지 않아 건너뛴다 (지원: {', '.join(APPLY_AGENTS)}).")
    return []


def _check_cli_name(name: Any) -> None:
    if not isinstance(name, str) or not _BARE_TOML_KEY.match(name) or name.startswith("-"):
        raise McpError(
            f"서버 이름 '{name}'은 공식 CLI 적용에 허용되지 않는다 "
            "(영문자 · 숫자 · 밑줄 · 하이픈만 허용하며 '-'로 시작할 수 없다)."
        )


def build_remove_commands(
    catalog: dict[str, Any],
    agent: str | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[list[str]]:
    """`apply`가 추가한 서버를 공식 CLI(`claude mcp remove`, `codex mcp remove`)로 지울 argv 목록을 만든다."""
    warn = warnings if warnings is not None else []
    servers = _unwrap_servers(catalog)
    commands: list[list[str]] = []
    for target in _target_agents(agent, warn):
        for name in servers:
            _check_cli_name(name)
            if target == "claude":
                commands.append(["claude", "mcp", "remove", "--scope", "user", name])
            else:
                commands.append(["codex", "mcp", "remove", name])
    return commands


_PLACEHOLDER = re.compile(r"<[A-Z][A-Z0-9_]*>")


def _check_placeholders(name: str, spec: dict[str, Any]) -> None:
    """`<CLEW_SH_EXE>` 같은 미치환 자리표시자가 있으면 적용을 거부한다."""
    values: list[str] = []
    for field in ("command", "url", "cwd"):
        val = spec.get(field)
        if isinstance(val, str):
            values.append(val)
    raw_args = spec.get("args")
    if isinstance(raw_args, list):
        values.extend(a for a in raw_args if isinstance(a, str))
    for val in values:
        hit = _PLACEHOLDER.search(val)
        if hit:
            raise McpError(
                f"서버 '{name}'에 미치환 자리표시자 '{hit.group(0)}'가 남아 있어 적용할 수 없다. "
                "실제 경로·값으로 바꾼 뒤 다시 실행한다."
            )


def build_apply_commands(
    catalog: dict[str, Any],
    agent: str | None = None,
    *,
    warnings: list[str] | None = None,
) -> list[list[str]]:
    """에이전트 공식 CLI(`claude mcp add-json`, `codex mcp add`)에 넘길 argv 목록을 만든다.

    지원하지 않는 에이전트나 서버 형태는 건너뛰고 `warnings`에 이유를 기록한다.
    """
    warn = warnings if warnings is not None else []
    servers = _unwrap_servers(catalog)

    commands: list[list[str]] = []
    for target in _target_agents(agent, warn):
        for name, spec in servers.items():
            _check_cli_name(name)
            if not isinstance(spec, dict):
                warn.append(f"서버 '{name}'({target})의 정의가 객체가 아니어서 건너뛴다.")
                continue
            _check_placeholders(name, spec)
            has_command = isinstance(spec.get("command"), str) and bool(spec["command"].strip())
            has_url = isinstance(spec.get("url"), str) and bool(spec["url"].strip())

            if target == "claude":
                if not has_command and not has_url:
                    warn.append(f"서버 '{name}'(claude)는 command/url이 없어 건너뛴다.")
                    continue
                commands.append([
                    "claude",
                    "mcp",
                    "add-json",
                    "--scope",
                    "user",
                    name,
                    json.dumps(spec, ensure_ascii=False),
                ])
            elif target == "codex":
                if has_command:
                    raw_args = spec.get("args")
                    extra_args = list(raw_args) if isinstance(raw_args, list) else []
                    commands.append([
                        "codex",
                        "mcp",
                        "add",
                        name,
                        "--",
                        spec["command"],
                        *extra_args,
                    ])
                    if spec.get("env"):
                        warn.append(
                            f"codex '{name}': env는 공식 CLI 인자로 자동 전달하지 않는다 "
                            "(config.toml의 env에 평문 비밀값이 저장될 수 있으므로 필요 시 env_vars 등으로 직접 설정한다)."
                        )
                elif has_url:
                    commands.append([
                        "codex",
                        "mcp",
                        "add",
                        name,
                        "--url",
                        spec["url"],
                    ])
                    if spec.get("headers"):
                        warn.append(
                            f"codex '{name}': headers는 공식 CLI 인자로 자동 전달하지 않는다 "
                            "(필요 시 bearer_token_env_var · env_http_headers를 직접 설정한다)."
                        )
                else:
                    warn.append(f"서버 '{name}'(codex)는 지원하지 않는 형태(command/url 없음)라 건너뛴다.")
    return commands


apply_commands = build_apply_commands


def format_command(argv: list[str]) -> str:
    """미리보기 · 수동 실행 안내용 명령 문자열. Windows는 cmd.exe가 작은따옴표를 인용으로 보지 않는다."""
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def apply_catalog(
    commands: list[list[str]],
    *,
    runner: Callable[..., Any] | None = None,
    timeout: float = APPLY_TIMEOUT_S,
) -> list[ApplyResult]:
    """공식 CLI argv 목록을 `shell=False`로 순차 실행하고 결과 목록을 돌려준다."""
    exec_fn = runner or subprocess.run
    results: list[ApplyResult] = []
    for argv in commands:
        if not argv:
            results.append(ApplyResult(argv=argv, returncode=1, stderr="빈 명령은 실행할 수 없다."))
            continue
        resolved = shutil.which(argv[0])
        if resolved is None:
            results.append(
                ApplyResult(
                    argv=argv,
                    returncode=1,
                    stderr=f"실행 파일을 찾을 수 없다: {argv[0]}",
                )
            )
            continue
        if os.name == "nt" and Path(resolved).suffix.lower() in (".cmd", ".bat"):
            manual = format_command(argv)
            results.append(
                ApplyResult(
                    argv=argv,
                    returncode=1,
                    stderr=(
                        f"Windows 배치 shim({Path(resolved).name})은 cmd.exe 인자 인젝션 위험 때문에 "
                        f"직접 실행하지 않는다. 아래 명령을 직접 실행한다: {manual}"
                    ),
                )
            )
            continue
        try:
            proc = exec_fn(argv, shell=False, timeout=timeout)
            results.append(
                ApplyResult(
                    argv=argv,
                    returncode=int(getattr(proc, "returncode", 0)),
                    stdout=str(getattr(proc, "stdout", "") or ""),
                    stderr=str(getattr(proc, "stderr", "") or ""),
                )
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            results.append(ApplyResult(argv=argv, returncode=1, stderr=str(error)))
    return results
