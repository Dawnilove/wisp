//! MCP 서버: JSON 설정 3개와 Codex TOML.

use super::{origin, ScanContext};
use crate::mask;
use crate::model::*;
use serde_json::{Map, Value};
use std::path::Path;

pub(super) fn scan(context: &mut ScanContext) {
    scan_json(context);
    scan_toml(context);
}

fn mcp_item(
    agent: Agent,
    path: &Path,
    name: &str,
    server: &Value,
    enabled: bool,
    action: ToggleAction,
) -> HarnessItem {
    let managed = name.contains("clew-sh");
    let (summary, mut detail) = mask::mcp(server);
    if managed {
        detail.push_str(
            "\n개별 에이전트 MCP만 켜고 끌 수 있다 (`clew init --without clew-sh`는 규칙 제거)",
        );
    }
    let file = path.file_name().unwrap_or_default().to_string_lossy();
    let state = if enabled { "on" } else { "off" };
    HarnessItem {
        id: format!("mcp:{agent:?}:{file}:{state}:{name}"),
        name: name.into(),
        agent,
        origin: origin(managed),
        category: Category::McpServer,
        enabled,
        toggleable: true,
        source_path: path.to_path_buf(),
        summary,
        detail: detail.trim().into(),
        tokens: 0,
        action,
    }
}

fn scan_json(context: &mut ScanContext) {
    let files = [
        (Agent::Claude, ".claude.json"),
        (Agent::Antigravity, ".gemini/config/mcp_config.json"),
        (Agent::Antigravity, ".gemini/settings.json"),
    ];
    for (agent, relative) in files {
        let path = context.home.join(relative);
        let Some(root) = context.read_json(&path) else {
            continue;
        };
        for (key, enabled) in [("mcpServers", true), (DISABLED_MCP_KEY, false)] {
            let servers = root.get(key).and_then(Value::as_object);
            for (name, server) in servers.into_iter().flatten() {
                let action = ToggleAction::JsonMcp { name: name.clone() };
                let item = mcp_item(agent, &path, name, server, enabled, action);
                context.report.items.push(item);
            }
        }
    }
}

fn scan_toml(context: &mut ScanContext) {
    let path = context.home.join(".codex/config.toml");
    let Some(text) = context.read_text(&path) else {
        return;
    };
    let document = match text.parse::<toml_edit::DocumentMut>() {
        Ok(document) => document,
        Err(error) => {
            // 오류 문장 전체에는 원문 줄이 들어가므로 줄 번호만 남긴다.
            let line = error
                .span()
                .map_or(0, |span| text[..span.start].matches('\n').count() + 1);
            context.warn(&path, format!("TOML 파싱 실패 ({line}번째 줄)"));
            return;
        }
    };
    let Some(servers) = document
        .get("mcp_servers")
        .and_then(|item| item.as_table_like())
    else {
        return;
    };
    for (name, item) in servers.iter() {
        let Some(table) = item.as_table_like() else {
            continue;
        };
        let enabled = table.get("enabled").and_then(|v| v.as_bool()) != Some(false);
        let action = ToggleAction::TomlMcp { name: name.into() };
        let item = mcp_item(
            Agent::Codex,
            &path,
            name,
            &mask_shape(table),
            enabled,
            action,
        );
        context.report.items.push(item);
    }
}

/// 마스킹 함수가 읽는 모양(키 이름 · 개수)으로만 옮긴다.
fn mask_shape(table: &dyn toml_edit::TableLike) -> Value {
    let mut server = Map::new();
    for (key, value) in table.iter() {
        let shape = if let Some(text) = value.as_str() {
            Value::from(text)
        } else if let Some(array) = value.as_array() {
            Value::from(vec![Value::Null; array.len()])
        } else if let Some(map) = value.as_table_like() {
            Value::Object(map.iter().map(|(k, _)| (k.into(), Value::Null)).collect())
        } else {
            continue;
        };
        server.insert(key.into(), shape);
    }
    Value::Object(server)
}
