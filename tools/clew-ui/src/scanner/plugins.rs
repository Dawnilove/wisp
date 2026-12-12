//! Claude `enabledPlugins`와 Antigravity(Gemini) 플러그인 폴더.

use super::{origin, ScanContext};
use crate::model::*;
use serde_json::Value;

pub(super) fn scan(context: &mut ScanContext) {
    scan_claude(context);
    scan_antigravity(context);
}

fn scan_claude(context: &mut ScanContext) {
    let path = context.home.join(".claude/settings.json");
    let Some(settings) = context.read_json(&path) else {
        return;
    };
    let Some(plugins) = settings.get("enabledPlugins").and_then(Value::as_object) else {
        return;
    };
    for (id, value) in plugins {
        context.report.items.push(HarnessItem {
            id: format!("plugin:Claude:{id}"),
            name: id.clone(),
            agent: Agent::Claude,
            origin: origin(id.starts_with("clew-")),
            category: Category::Plugin,
            enabled: value.as_bool() != Some(false),
            toggleable: value.is_boolean(),
            source_path: path.clone(),
            summary: "Claude 플러그인".into(),
            detail: String::new(),
            tokens: 0,
            action: ToggleAction::ClaudePlugin { id: id.clone() },
        });
    }
}

fn scan_antigravity(context: &mut ScanContext) {
    let root = context.home.join(".gemini/config/plugins");
    for (dir, enabled) in [(root.clone(), true), (root.join(DISABLED_PLUGINS), false)] {
        for child in context.child_dirs(&dir) {
            let managed =
                child.path.join(".clew-pack.json").exists() || child.name.starts_with("clew-");
            context.report.items.push(HarnessItem {
                id: format!("plugin:Antigravity:{}", child.name),
                name: child.name.clone(),
                agent: Agent::Antigravity,
                origin: origin(managed),
                category: Category::Plugin,
                enabled,
                toggleable: !managed,
                source_path: child.path,
                summary: "Antigravity 플러그인".into(),
                detail: String::new(),
                tokens: 0,
                action: ToggleAction::Folder {
                    parent: root.clone(),
                    name: child.name,
                    stash: DISABLED_PLUGINS,
                },
            });
        }
    }
}
