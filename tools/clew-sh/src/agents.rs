//! Minimal client slug normalization for `clew-sh` (replaces upstream's 22-agent installer registry).

#[derive(Debug, Clone, serde::Serialize, Default)]
pub struct AgentStatus {
    pub id: &'static str,
    pub name: &'static str,
    pub detected: bool,
    pub configured: bool,
    pub default_preset: Option<&'static str>,
}

pub fn client_is_known(slug: &str) -> bool {
    matches!(
        slug,
        "antigravity" | "claude-code" | "claude-desktop" | "codex" | "cursor" | "windsurf" | "cli"
    )
}

pub fn normalize_client(raw: &str) -> String {
    let lower = raw.trim().to_ascii_lowercase().replace('_', "-");
    if lower.is_empty() {
        return "other".to_string();
    }
    if lower.contains("antigravity") || lower.contains("agy") {
        "antigravity".to_string()
    } else if lower.contains("claude-code") || lower.contains("claude code") || lower == "claude" {
        "claude-code".to_string()
    } else if lower.contains("claude-desktop") || lower.contains("claude desktop") {
        "claude-desktop".to_string()
    } else if lower.contains("codex") {
        "codex".to_string()
    } else if lower.contains("cursor") {
        "cursor".to_string()
    } else if lower.contains("windsurf") {
        "windsurf".to_string()
    } else if lower == "cli" {
        "cli".to_string()
    } else {
        "other".to_string()
    }
}

pub fn resolve_mcp_client_with_env(
    raw: &str,
    env: impl IntoIterator<Item = (String, String)>,
) -> String {
    let direct = normalize_client(raw);
    if direct != "other" {
        return direct;
    }
    // 환경 변수는 이름순이라, 우선순위가 높은 증거부터 전체를 차례로 본다
    let env: Vec<(String, String)> = env.into_iter().collect();
    let chosen = env
        .iter()
        .filter(|(key, _)| {
            key.eq_ignore_ascii_case("CLEW_SH_CLIENT") || key.eq_ignore_ascii_case("FASTSH_CLIENT")
        })
        .map(|(_, val)| normalize_client(val))
        .find(|norm| norm != "other");
    if let Some(client) = chosen {
        return client;
    }
    env.iter()
        .find_map(|(key, val)| runtime_marker(key, val))
        .or_else(|| {
            env.iter()
                .any(|(key, _)| is_agy_runtime(key))
                .then_some("antigravity")
        })
        .unwrap_or("other")
        .to_string()
}

/// 이름이 정확히 알려진 실행 중 표시. CODEX_HOME 은 늘 설정해 두는 값이라 넣지 않는다.
fn runtime_marker(key: &str, val: &str) -> Option<&'static str> {
    match key.to_ascii_uppercase().as_str() {
        "CHROME_DEVTOOLS_MCP_JS" if val.to_ascii_lowercase().contains("antigravity") => {
            Some("antigravity")
        }
        "CLAUDECODE" | "CLAUDE_CODE_ENTRYPOINT" => Some("claude-code"),
        "CODEX_SANDBOX" | "CODEX_THREAD_ID" => Some("codex"),
        "CURSOR_TRACE_ID" => Some("cursor"),
        _ => None,
    }
}

/// `AGY_HOME`, `AGY_MODEL` 같은 설정값은 지금 실행 중인 호스트의 증거가 아니다.
fn is_agy_runtime(key: &str) -> bool {
    let upper = key.to_ascii_uppercase();
    upper.starts_with("AGY_")
        && ![
            "_HOME", "_DIR", "_CONFIG", "_API_KEY", "_MODEL", "_PATH", "_BYTES",
        ]
        .iter()
        .any(|suffix| upper.ends_with(suffix))
}

pub fn display_name(id: &str) -> &'static str {
    match id {
        "antigravity" => "Antigravity",
        "claude-code" => "Claude Code",
        "claude-desktop" => "Claude Desktop",
        "codex" => "Codex",
        "cursor" => "Cursor",
        "windsurf" => "Windsurf",
        "cli" => "CLI",
        _ => "Other",
    }
}

pub fn default_preset(id: &str) -> Option<&'static str> {
    match id {
        "antigravity" => Some("gemini"),
        "claude-code" | "claude-desktop" => Some("claude"),
        "codex" => Some("chatgpt"),
        _ => None,
    }
}
