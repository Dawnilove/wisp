//! 세 에이전트의 훅과 보관(비활성) 훅.

use super::{origin, ScanContext, SUMMARY_CHARS};
use crate::mask;
use crate::model::*;
use serde_json::Value;
use std::collections::HashMap;

pub(super) fn scan(context: &mut ScanContext) {
    // 켜진 훅과 보관 훅이 함께 쓴다: 내용이 같은 훅이 양쪽에 있어도 id가 겹치지 않는다.
    let mut seen = HashMap::new();
    scan_active(context, &mut seen);
    scan_stashed(context, &mut seen);
}

/// 내용까지 같은 훅을 구분하는 순번.
#[derive(Default)]
struct Copies {
    /// 켜진 · 보관을 합친 순번 (id용).
    total: usize,
    /// 그중 보관 훅의 수 (보관 쪽 토글 대상 지정용).
    stashed: usize,
}

type Seen = HashMap<String, Copies>;

/// 훅 1개가 있는 자리.
struct Place<'a> {
    file: &'a HookFile,
    group: Option<&'a str>,
    event: &'a str,
}

fn scan_active(context: &mut ScanContext, seen: &mut Seen) {
    for file in hook_files(context.home) {
        let Some(root) = context.read_json(&file.path) else {
            continue;
        };
        let groups: Vec<(Option<&str>, &Value)> = if file.grouped {
            root.as_object()
                .into_iter()
                .flatten()
                .map(|(name, events)| (Some(name.as_str()), events))
                .collect()
        } else {
            root.get("hooks").map(|h| (None, h)).into_iter().collect()
        };
        for (group, events) in groups {
            for (event, entries) in events.as_object().into_iter().flatten() {
                let place = Place {
                    file: &file,
                    group,
                    event,
                };
                for entry in entries.as_array().into_iter().flatten() {
                    context
                        .report
                        .items
                        .push(hook_item(&place, entry, true, seen));
                }
            }
        }
    }
}

fn scan_stashed(context: &mut ScanContext, seen: &mut Seen) {
    let path = hook_stash_path(context.home);
    if !path.exists() {
        return;
    }
    let Some(value) = context.read_json(&path) else {
        return;
    };
    let Ok(stash) = serde_json::from_value::<HookStash>(value) else {
        context.warn(&path, "스태시 형식이 틀렸다");
        return;
    };
    let files = hook_files(context.home);
    for hook in stash.hooks {
        let Some(file) = files.iter().find(|f| f.path == hook.file) else {
            context.warn(&path, "스태시에 알 수 없는 훅 파일이 있다");
            continue;
        };
        let place = Place {
            file,
            group: hook.group.as_deref(),
            event: &hook.event,
        };
        context
            .report
            .items
            .push(hook_item(&place, &hook.entry, false, seen));
    }
}

fn commands_in<'a>(value: &'a Value, found: &mut Vec<&'a str>) {
    match value {
        Value::Object(map) => {
            for (key, child) in map {
                match child.as_str() {
                    Some(command) if key == "command" => found.push(command),
                    _ => commands_in(child, found),
                }
            }
        }
        Value::Array(items) => items.iter().for_each(|item| commands_in(item, found)),
        _ => {}
    }
}

fn hook_item(place: &Place, entry: &Value, enabled: bool, seen: &mut Seen) -> HarnessItem {
    let &Place { file, group, event } = place;
    let mut commands = Vec::new();
    commands_in(entry, &mut commands);
    let managed = commands
        .iter()
        .any(|c| c.contains("clew-hook.py") || c.contains("-m clew.hook"));
    let labels: Vec<String> = commands.iter().map(|c| mask::command_label(c)).collect();
    let summary = if labels.is_empty() {
        "command 없는 훅".into()
    } else {
        labels.join(" · ")
    };
    let detail = if managed {
        Some("clew 선택 기능 탭에서 제어한다".into())
    } else {
        entry
            .get("matcher")
            .and_then(Value::as_str)
            .map(|m| format!("matcher: {}", mask::text(m)))
    };
    let fingerprint = fingerprint(entry);
    let base = format!(
        "hook:{:?}:{}:{event}:{fingerprint}",
        file.agent,
        group.unwrap_or("")
    );
    let copies = seen.entry(base.clone()).or_default();
    // 켜진 훅을 모두 읽은 뒤에 보관 훅을 읽으므로, 켜진 쪽의 순번은 total과 같다.
    let occurrence = if enabled {
        copies.total
    } else {
        copies.stashed
    };
    let id = format!("{base}#{}", copies.total);
    copies.total += 1;
    copies.stashed += usize::from(!enabled);
    HarnessItem {
        id,
        name: group.map_or_else(|| event.to_string(), |g| format!("{g} · {event}")),
        agent: file.agent,
        origin: origin(managed),
        category: Category::Hook,
        enabled,
        toggleable: !managed,
        source_path: file.path.clone(),
        summary: summary.chars().take(SUMMARY_CHARS).collect(),
        detail: detail.unwrap_or_default(),
        tokens: 0,
        action: ToggleAction::Hook {
            group: group.map(str::to_string),
            event: event.into(),
            fingerprint,
            occurrence,
        },
    }
}
