//! `clew` 자체 상태: 선택 기능과 수집(프라이버시).

use super::ScanContext;
use crate::mask;
use crate::model::*;
use serde_json::Value;
use std::path::Path;

pub(super) fn scan_extras(context: &mut ScanContext) {
    let path = context.home.join(".clew/profile/profile.json");
    let profile = context.read_json(&path);
    // `profile_repo.extras_of`와 같은 규칙: 프로필에 키가 없으면 codex-rules만 켜짐.
    let enabled: Vec<String> = match &profile {
        None => Vec::new(),
        Some(data) => match data.get("extras") {
            None => vec!["codex-rules".into()],
            Some(value) => value
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(|v| v.as_str().map(str::to_string))
                .collect(),
        },
    };
    let unknown = enabled
        .iter()
        .map(String::as_str)
        .filter(|name| !KNOWN_EXTRAS.contains(name));
    for name in KNOWN_EXTRAS.into_iter().chain(unknown) {
        let known = KNOWN_EXTRAS.contains(&name);
        let shown = mask::text(name);
        context.report.items.push(HarnessItem {
            id: format!("extra:{shown}"),
            name: shown,
            agent: Agent::Shared,
            origin: Origin::ClewManaged,
            category: Category::ClewExtra,
            enabled: enabled.iter().any(|e| e == name),
            toggleable: known && profile.is_some(),
            source_path: path.clone(),
            summary: if known {
                "clew 선택 기능"
            } else {
                "이 판이 모르는 선택 기능"
            }
            .into(),
            detail: String::new(),
            tokens: 0,
            action: if known {
                ToggleAction::ClewExtra { name: name.into() }
            } else {
                ToggleAction::None
            },
        });
    }
}

pub(super) fn scan_privacy(context: &mut ScanContext, path: &Path) {
    let Some(state) = context.read_json(path) else {
        return;
    };
    let consented = state.pointer("/consent/value").and_then(Value::as_str) == Some("yes");
    let paused = state
        .get("pause")
        .is_some_and(|pause| *pause != Value::Bool(false));
    let summary = match (consented, paused) {
        (false, _) => "동의 없음: 수집하지 않는다",
        (true, true) => "멈춤",
        (true, false) => "수집 중",
    };
    context.report.items.push(HarnessItem {
        id: "privacy:collection".into(),
        name: "수집".into(),
        agent: Agent::Shared,
        origin: Origin::ClewManaged,
        category: Category::Privacy,
        enabled: consented && !paused,
        toggleable: consented,
        source_path: path.to_path_buf(),
        summary: summary.into(),
        detail: if consented {
            String::new()
        } else {
            "터미널에서 `clew privacy consent`를 실행한다".into()
        },
        tokens: 0,
        action: ToggleAction::Privacy { consented },
    });
}
