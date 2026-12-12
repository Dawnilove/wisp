mod common;

use clew_ui::app::{asset, is_app_url, App};
use clew_ui::model::{Agent, Category, Origin};
use clew_ui::toggler::CliRunner;
use clew_ui::ui_state::{AgentFilter, CategoryFilter, OriginFilter, UiState};
use common::*;
use serde_json::{json, Value};
use std::cell::Cell;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

#[derive(Default)]
struct CountingCli(Cell<usize>);

impl CliRunner for CountingCli {
    fn run(&self, _args: &[&str]) -> Result<(), String> {
        self.0.set(self.0.get() + 1);
        Ok(())
    }
}

fn state(home: &Path) -> UiState {
    UiState::new(home, Some(home.join("local")))
}

fn id_of(state: &UiState, category: Category, name: &str) -> String {
    state
        .report
        .items
        .iter()
        .find(|i| i.category == category && i.name == name)
        .unwrap()
        .id
        .clone()
}

/// 격리 HOME의 모든 파일과 내용.
fn snapshot(root: &Path) -> BTreeMap<PathBuf, Vec<u8>> {
    let mut files = BTreeMap::new();
    let mut folders = vec![root.to_path_buf()];
    while let Some(folder) = folders.pop() {
        for entry in std::fs::read_dir(folder).unwrap() {
            let path = entry.unwrap().path();
            if path.is_dir() {
                folders.push(path);
            } else {
                let bytes = std::fs::read(&path).unwrap();
                files.insert(path, bytes);
            }
        }
    }
    files
}

#[test]
fn nothing_runs_without_a_pending_confirmation() {
    let home = fixture();
    let before = snapshot(home.path());
    let mut state = state(home.path());
    let cli = CountingCli::default();
    assert!(state.execute_confirmed(home.path(), &cli).is_err());
    assert_eq!(cli.0.get(), 0);
    assert_eq!(snapshot(home.path()), before);
}

#[test]
fn request_then_cancel_changes_nothing() {
    let home = fixture();
    let before = snapshot(home.path());
    let mut state = state(home.path());
    let cli = CountingCli::default();
    let id = id_of(&state, Category::McpServer, "mine");
    state.request_toggle(&id);
    assert!(state.confirm_pending.is_some());
    assert_eq!(snapshot(home.path()), before);
    state.cancel_confirm();
    assert!(state.execute_confirmed(home.path(), &cli).is_err());
    assert_eq!(snapshot(home.path()), before);
}

#[test]
fn confirmed_toggle_runs_once_and_rescans() {
    let home = fixture();
    let mut state = state(home.path());
    let cli = CountingCli::default();
    let id = id_of(&state, Category::Skill, "mine");
    state.request_toggle(&id);
    state.execute_confirmed(home.path(), &cli).unwrap();
    assert!(!find(home.path(), Category::Skill, "mine").enabled);
    let skill = state
        .report
        .items
        .iter()
        .find(|i| i.category == Category::Skill && i.name == "mine")
        .unwrap();
    assert!(!skill.enabled);
    assert!(state.confirm_pending.is_none());
    assert!(matches!(state.status_banner, Some((true, _))));
    assert!(state.execute_confirmed(home.path(), &cli).is_err());
}

#[test]
fn non_toggleable_and_unknown_items_never_become_pending() {
    let home = fixture();
    let mut state = state(home.path());
    let locked = state.report.items.iter().find(|i| !i.toggleable).unwrap();
    let id = locked.id.clone();
    for id in [id.as_str(), "no-such-id"] {
        state.request_toggle(id);
        assert!(state.confirm_pending.is_none());
        assert!(matches!(state.status_banner, Some((false, _))));
    }
}

#[test]
fn filters_and_counts() {
    let home = fixture();
    let mut state = state(home.path());
    let counts = state.counts();
    assert_eq!(counts.total, state.report.items.len());
    assert_eq!(counts.total, counts.enabled + counts.disabled);
    assert_eq!(counts.total, counts.managed + counts.user);
    assert_eq!(state.filtered_items().len(), counts.total);

    state.origin = OriginFilter::ClewManaged;
    assert_eq!(state.filtered_items().len(), counts.managed);
    assert!(state
        .filtered_items()
        .iter()
        .all(|i| i.origin == Origin::ClewManaged));
    state.origin = OriginFilter::UserAdded;
    assert_eq!(state.filtered_items().len(), counts.user);
    state.origin = OriginFilter::All;

    state.agent = AgentFilter::Codex;
    assert!(!state.filtered_items().is_empty());
    assert!(state
        .filtered_items()
        .iter()
        .all(|i| i.agent == Agent::Codex));
    state.category = CategoryFilter::McpServer;
    let names: Vec<_> = state.filtered_items().iter().map(|i| &i.name).collect();
    assert_eq!(names, ["tool", "other"]);
    state.only_disabled = true;
    let names: Vec<_> = state.filtered_items().iter().map(|i| &i.name).collect();
    assert_eq!(names, ["other"]);

    state.agent = AgentFilter::All;
    state.category = CategoryFilter::All;
    state.only_disabled = false;
    state.search = "  PONYTAIL ".into();
    let names: Vec<_> = state.filtered_items().iter().map(|i| &i.name).collect();
    assert_eq!(names, ["ponytail@ponytail"]);
    state.search = "antigravity".into();
    assert!(state
        .filtered_items()
        .iter()
        .any(|i| i.agent == Agent::Antigravity));
    state.search = "no-such-thing".into();
    assert!(state.filtered_items().is_empty());
}

#[test]
fn embedded_screen_files_are_present_and_navigation_stays_local() {
    let screen = [
        "/index.html",
        "/styles.css",
        "/descriptions.js",
        "/shaders.js",
        "/graph.js",
        "/panel.js",
        "/app.js",
    ];
    for path in screen.into_iter().chain(["/mascot.jpg"]) {
        let (_, body) = asset(path).unwrap_or_else(|| panic!("없다: {path}"));
        assert!(!body.is_empty(), "{path}");
    }
    assert!(asset("/../Cargo.toml").is_none());
    // 화면 파일은 외부 주소를 부르지 않고, 데이터를 HTML로 해석하지 않는다.
    for path in screen {
        let text = std::str::from_utf8(asset(path).unwrap().1).unwrap();
        assert!(!text.contains("http://") && !text.contains("https://"));
        assert!(!text.contains("innerHTML"), "{path}");
    }
    assert!(is_app_url("clew://localhost/index.html"));
    assert!(is_app_url("http://clew.localhost/index.html"));
    assert!(is_app_url("about:blank"));
    for outside in [
        "https://example.com/",
        "http://clew.localhost.example.com/",
        "file:///C:/",
    ] {
        assert!(!is_app_url(outside), "{outside}");
    }
}

fn app(home: &Path) -> App {
    App::new(home.into(), Some(home.join("local")))
}

fn send(app: &mut App, message: Value) -> Value {
    serde_json::to_value(app.handle(&message.to_string())).unwrap()
}

fn finish(app: &mut App) -> Value {
    loop {
        if let Some(response) = app.poll() {
            return serde_json::to_value(response).unwrap();
        }
        std::thread::yield_now();
    }
}

#[test]
fn ipc_scan_preview_apply_round_trip() {
    let home = fixture();
    let mut app = app(home.path());
    let scan = send(&mut app, json!({"type": "Scan"}));
    assert_eq!(scan["type"], "Report");
    assert_eq!(scan["counts"]["total"], scan["counts"]["categories"]["All"]);
    assert!(scan["notice"].is_null());
    let text = scan.to_string();
    assert!(SECRETS.iter().all(|secret| !text.contains(secret)));

    let id = find(home.path(), Category::McpServer, "mine").id;
    let preview = send(&mut app, json!({"type": "PreviewToggle", "id": id}));
    assert_eq!(preview["type"], "Preview");
    assert!(find(home.path(), Category::McpServer, "mine").enabled);
    let applying = send(&mut app, json!({"type": "ApplyToggle", "id": id}));
    assert_eq!(applying["type"], "Applying");
    assert!(app.busy());
    // 적용 중에는 새 변경을 받지 않는다.
    for kind in ["PreviewToggle", "ApplyToggle"] {
        let second = send(&mut app, json!({"type": kind, "id": id}));
        assert_eq!(second["type"], "Error", "{kind}");
    }
    let done = finish(&mut app);
    assert_eq!(done["type"], "Report");
    assert_eq!(done["notice"][0], true);
    assert!(!find(home.path(), Category::McpServer, "mine").enabled);
    assert!(!app.busy());
}

#[test]
fn ipc_fails_closed_without_a_matching_confirmation() {
    let home = fixture();
    let before = snapshot(home.path());
    let mut app = app(home.path());
    send(&mut app, json!({"type": "Scan"}));
    let mine = find(home.path(), Category::McpServer, "mine").id;
    let skill = find(home.path(), Category::Skill, "mine").id;
    let apply = |app: &mut App, id: &str| send(app, json!({"type": "ApplyToggle", "id": id}));

    assert_eq!(apply(&mut app, &mine)["type"], "Error");
    send(&mut app, json!({"type": "PreviewToggle", "id": mine}));
    assert_eq!(apply(&mut app, &skill)["type"], "Error");
    send(&mut app, json!({"type": "CancelToggle"}));
    assert_eq!(apply(&mut app, &mine)["type"], "Error");
    let unknown = send(&mut app, json!({"type": "PreviewToggle", "id": "no-such"}));
    assert_eq!(unknown["type"], "Error");
    for bad in ["", "[]", r#"{"type":"Delete"}"#] {
        let response = serde_json::to_value(app.handle(bad)).unwrap();
        assert_eq!(response["type"], "Error", "{bad}");
    }
    assert!(!app.busy());
    assert_eq!(snapshot(home.path()), before);
}

#[test]
fn ipc_filters_follow_the_state_rules() {
    let home = fixture();
    let mut app = app(home.path());
    let scan = send(&mut app, json!({"type": "Scan"}));
    let total = scan["counts"]["total"].as_u64().unwrap() as usize;
    let shown = |v: &Value| v["view"]["visible"].as_array().unwrap().len();
    let origin = json!({"type": "ToggleOrigin", "origin": "ClewManaged"});
    let managed = send(&mut app, origin.clone());
    assert_eq!(
        shown(&managed) as u64,
        scan["counts"]["managed"].as_u64().unwrap()
    );
    assert_eq!(shown(&send(&mut app, origin)), total);

    let hooks = json!({"type": "SetFilter", "agent": "Claude", "category": "Hook",
        "search": "hook", "only_disabled": false});
    assert!(shown(&send(&mut app, hooks)) < total);
    let extras = send(&mut app, json!({"type": "OpenExtras"}));
    assert_eq!(extras["view"]["category"], "ClewExtra");
    assert_eq!(extras["view"]["agent"], "All");
    assert_eq!(extras["view"]["search"], "");
}
