//! JSON 설정 파일: Claude 플러그인 · JSON MCP 서버.

use super::{stale, Result};
use crate::fs_safe::{self, io_error, refuse_link};
use crate::model::DISABLED_MCP_KEY;
use serde::Serialize;
use serde_json::{Map, Value};
use std::fs;
use std::path::{Path, PathBuf};

/// 읽은 원문을 함께 들고 있다가, 그 사이에 파일이 바뀌지 않았을 때만 저장한다.
pub(super) struct JsonFile {
    path: PathBuf,
    original: String,
    value: Value,
}

impl JsonFile {
    pub(super) fn load(path: &Path) -> Result<Self> {
        refuse_link(path)?;
        let original = fs::read_to_string(path).map_err(io_error(path))?;
        let value: Value = serde_json::from_str(fs_safe::strip_bom(&original))
            .map_err(|e| format!("{}: JSON 파싱 실패 ({}번째 줄)", path.display(), e.line()))?;
        if !value.is_object() {
            return Err(format!("{}: 최상위가 객체가 아니다", path.display()));
        }
        Ok(Self {
            path: path.to_path_buf(),
            original,
            value,
        })
    }

    pub(super) fn save(&self) -> Result {
        let text = render(&self.value, &self.original)?;
        fs_safe::atomic_write(&self.path, Some(&self.original), &text)
    }

    pub(super) fn root(&mut self) -> &mut Map<String, Value> {
        self.value.as_object_mut().expect("load가 객체만 받는다")
    }
}

/// 원본의 들여쓰기 · 줄바꿈 · BOM · 끝 줄바꿈을 따라 쓴다.
fn render(value: &Value, like: &str) -> Result<String> {
    let indent: String = like
        .lines()
        .find(|line| line.starts_with([' ', '\t']))
        .map(|line| {
            line.chars()
                .take_while(|c| *c == ' ' || *c == '\t')
                .collect()
        })
        .unwrap_or_else(|| "  ".into());
    let mut bytes = Vec::new();
    let formatter = serde_json::ser::PrettyFormatter::with_indent(indent.as_bytes());
    value
        .serialize(&mut serde_json::Serializer::with_formatter(
            &mut bytes, formatter,
        ))
        .map_err(|e| e.to_string())?;
    let mut text = String::from_utf8(bytes).map_err(|e| e.to_string())?;
    if like.ends_with('\n') {
        text.push('\n');
    }
    Ok(fs_safe::restore_encoding(text, like))
}

pub(super) fn child_object<'a>(
    map: &'a mut Map<String, Value>,
    key: &str,
) -> Result<&'a mut Map<String, Value>> {
    map.entry(key)
        .or_insert_with(|| Value::Object(Map::new()))
        .as_object_mut()
        .ok_or_else(|| format!("`{key}`가 객체가 아니다"))
}

pub(super) fn toggle_plugin(path: &Path, id: &str, enabled: bool) -> Result {
    let mut file = JsonFile::load(path)?;
    let flag = file
        .value
        .get_mut("enabledPlugins")
        .and_then(|plugins| plugins.get_mut(id))
        .filter(|flag| flag.as_bool() == Some(enabled))
        .ok_or_else(stale)?;
    *flag = Value::Bool(!enabled);
    file.save()
}

/// (옮길 키, 놓을 키). 확인 창의 미리보기도 같은 값을 쓴다.
pub(super) fn mcp_move(enabled: bool) -> (&'static str, &'static str) {
    if enabled {
        ("mcpServers", DISABLED_MCP_KEY)
    } else {
        (DISABLED_MCP_KEY, "mcpServers")
    }
}

pub(super) fn toggle_mcp(path: &Path, name: &str, enabled: bool) -> Result {
    let (from, to) = mcp_move(enabled);
    let mut file = JsonFile::load(path)?;
    let root = file.root();
    if root.get(to).and_then(|t| t.get(name)).is_some() {
        return Err(format!("{to}.{name}이 이미 있다. 덮어쓰지 않는다"));
    }
    let source = root
        .get_mut(from)
        .and_then(Value::as_object_mut)
        .ok_or_else(stale)?;
    let server = source.shift_remove(name).ok_or_else(stale)?;
    if from == DISABLED_MCP_KEY && source.is_empty() {
        root.shift_remove(DISABLED_MCP_KEY);
    }
    child_object(root, to)?.insert(name.into(), server);
    file.save()
}
