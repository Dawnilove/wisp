"""MCP 카탈로그(`.mcp.json`) 검사 및 에이전트별 출력 생성 (출력 전용 · 상태 없음)."""

import json
import re
from pathlib import Path
from typing import Any

from clew.core import guard

AGENTS = ("claude", "codex", "antigravity")
# MCP stdio command/args에는 절대 경로가 정상적으로 들어가므로 비밀 3종만 검사한다.
SECRET_KINDS = frozenset({"토큰", "개인키", "비밀 대입"})

_BARE_TOML_KEY = re.compile(r"^[A-Za-z0-9_-]+$")
_ENV_REF = re.compile(r"\$\{[^}]+\}")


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


def find_secrets(text: str, data: Any = None) -> list[guard.Finding]:
    """카탈로그 원문과(있으면) 파싱 뒤 정규화 JSON에서 비밀 3종(`토큰` · `개인키` · `비밀 대입`)만 찾는다."""
    findings = [f for f in guard.scan(text) if f.kind in SECRET_KINDS]
    if data is not None:
        normalized = json.dumps(data, ensure_ascii=False, indent=2)
        findings.extend(f for f in guard.scan(normalized) if f.kind in SECRET_KINDS)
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


def load_catalog(path: Path) -> dict[str, dict[str, Any]]:
    """`.mcp.json` 카탈로그를 읽고 스키마와 비밀값 3종을 검사해 `mcpServers`를 돌려준다."""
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

    findings = find_secrets(raw, data)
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
