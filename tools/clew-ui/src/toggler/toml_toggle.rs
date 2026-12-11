//! Codex TOML MCP. 주석 · 순서 · CRLF를 보존하려고 `toml_edit`을 쓴다.

use super::{stale, Result};
use crate::fs_safe::{self, io_error, refuse_link};
use std::fs;
use std::path::Path;

pub(super) fn toggle_mcp(path: &Path, name: &str, enabled: bool) -> Result {
    refuse_link(path)?;
    let original = fs::read_to_string(path).map_err(io_error(path))?;
    let mut document = fs_safe::strip_bom(&original)
        .parse::<toml_edit::DocumentMut>()
        .map_err(|_| format!("{}: TOML 파싱 실패", path.display()))?;
    let server = document
        .get_mut("mcp_servers")
        .and_then(|servers| servers.get_mut(name))
        .and_then(|server| server.as_table_like_mut())
        .ok_or_else(stale)?;
    let current = server.get("enabled").and_then(|v| v.as_bool()) != Some(false);
    if current != enabled {
        return Err(stale());
    }
    if enabled {
        match server.get_mut("enabled").and_then(|v| v.as_value_mut()) {
            Some(value) => {
                let decor = value.decor().clone();
                *value = false.into();
                *value.decor_mut() = decor;
            }
            None => {
                server.insert("enabled", toml_edit::value(false));
            }
        }
    } else {
        server.remove("enabled");
    }
    let text = fs_safe::restore_encoding(document.to_string(), &original);
    fs_safe::atomic_write(path, Some(&original), &text)
}
