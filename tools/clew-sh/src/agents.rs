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
    let lower = raw.trim().to_ascii_lowercase();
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
    for (key, val) in env {
        if key.eq_ignore_ascii_case("CLEW_SH_CLIENT") || key.eq_ignore_ascii_case("FASTSH_CLIENT") {
            let norm = normalize_client(&val);
            if norm != "other" {
                return norm;
            }
        }
        if key.eq_ignore_ascii_case("CLAUDECODE") || key.eq_ignore_ascii_case("CLAUDE_CODE_ENTRYPOINT") {
            return "claude-code".to_string();
        }
        if key.eq_ignore_ascii_case("CODEX_HOME")
            || key.eq_ignore_ascii_case("CODEX_SANDBOX")
            || key.eq_ignore_ascii_case("CODEX_THREAD_ID")
        {
            return "codex".to_string();
        }
        if key.eq_ignore_ascii_case("CURSOR_TRACE_ID") {
            return "cursor".to_string();
        }
    }
    "other".to_string()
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
