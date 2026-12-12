mod common;

use clew_ui::model::{Category, HarnessItem};
use clew_ui::toggler::{apply_toggle, preview_toggle, CliRunner};
use common::*;
use serde_json::Value;
use std::cell::RefCell;
use std::collections::HashSet;
use std::path::Path;

#[derive(Default)]
struct MockCli(RefCell<Vec<String>>);

impl CliRunner for MockCli {
    fn run(&self, args: &[&str]) -> Result<(), String> {
        self.0.borrow_mut().push(args.join(" "));
        Ok(())
    }
}

fn toggle(home: &Path, item: &HarnessItem) -> Result<(), String> {
    apply_toggle(home, item, &MockCli::default())
}

fn json(text: &str) -> Value {
    serde_json::from_str(text).unwrap()
}

/// 끄고 다시 켠다. 끈 상태가 스캔에 `enabled: false`로 보여야 한다.
fn round_trip(home: &Path, category: Category, name: &str) {
    let on = find(home, category, name);
    assert!(on.enabled);
    assert!(preview_toggle(&on).starts_with("끄기"));
    toggle(home, &on).unwrap();
    let off = find(home, category, name);
    assert!(!off.enabled);
    assert!(preview_toggle(&off).starts_with("켜기"));
    toggle(home, &off).unwrap();
    assert!(find(home, category, name).enabled);
}

#[test]
fn user_skill_and_antigravity_plugin_move_and_return() {
    let home = fixture();
    let before = read(home.path(), ".claude/skills/mine/SKILL.md");
    round_trip(home.path(), Category::Skill, "mine");
    assert_eq!(read(home.path(), ".claude/skills/mine/SKILL.md"), before);
    round_trip(home.path(), Category::Plugin, "obsidian");
    assert!(home
        .path()
        .join(".gemini/config/plugins/obsidian/plugin.json")
        .is_file());
}

#[test]
fn folder_conflict_fails_closed() {
    let home = fixture();
    let item = find(home.path(), Category::Skill, "mine");
    write(
        home.path(),
        ".claude/skills/.clew-disabled-skills/mine/keep",
        "k",
    );
    assert!(toggle(home.path(), &item).is_err());
    assert!(home.path().join(".claude/skills/mine/SKILL.md").is_file());
    assert_eq!(
        read(
            home.path(),
            ".claude/skills/.clew-disabled-skills/mine/keep"
        ),
        "k"
    );
}

#[test]
fn claude_plugin_round_trip_is_byte_identical() {
    let home = fixture();
    let before = read(home.path(), ".claude/settings.json");
    round_trip(home.path(), Category::Plugin, "ponytail@ponytail");
    // 첫 저장에서 JSON 들여쓰기가 정규화되므로 값으로 비교하고, 두 번째 왕복은 바이트로 비교한다.
    let once = read(home.path(), ".claude/settings.json");
    assert_eq!(json(&once), json(&before));
    round_trip(home.path(), Category::Plugin, "ponytail@ponytail");
    assert_eq!(read(home.path(), ".claude/settings.json"), once);
    assert!(!home
        .path()
        .join(".claude/settings.json.clew-ui-bak")
        .exists());
}

#[test]
fn json_mcp_round_trip_keeps_every_value() {
    let home = fixture();
    let before = read(home.path(), ".claude.json");
    let item = find(home.path(), Category::McpServer, "mine");
    toggle(home.path(), &item).unwrap();
    assert!(!home.path().join(".claude.json.clew-ui-bak").exists());
    let off = json(&read(home.path(), ".claude.json"));
    assert!(off["mcpServers"].get("mine").is_none());
    assert_eq!(
        off["_clew_disabled_mcp"]["mine"],
        json(&before)["mcpServers"]["mine"]
    );
    toggle(home.path(), &find(home.path(), Category::McpServer, "mine")).unwrap();
    let after = read(home.path(), ".claude.json");
    assert_eq!(json(&after), json(&before));
    assert!(after.contains("0.30000000000000004"));
    assert!(after.find("numStartups") < after.find("mcpServers"));
    // 화면이 낡았으면 아무것도 쓰지 않는다.
    toggle(home.path(), &item).unwrap();
    let off = read(home.path(), ".claude.json");
    assert!(toggle(home.path(), &item).is_err());
    assert_eq!(read(home.path(), ".claude.json"), off);
}

#[test]
fn toml_mcp_round_trip_preserves_comments_bytes_and_crlf() {
    let home = fixture();
    for newline in ["\n", "\r\n"] {
        let before = read(home.path(), ".codex/config.toml")
            .replace("\r\n", "\n")
            .replace('\n', newline);
        write(home.path(), ".codex/config.toml", &before);
        toggle(home.path(), &find(home.path(), Category::McpServer, "tool")).unwrap();
        let off = read(home.path(), ".codex/config.toml");
        assert!(off.contains("enabled = false"));
        for kept in [
            "# 맨 위 주석",
            "# 줄 끝 주석",
            "# env 앞 주석",
            "[profiles.x]",
        ] {
            assert!(off.contains(kept), "{kept} 사라짐");
        }
        toggle(home.path(), &find(home.path(), Category::McpServer, "tool")).unwrap();
        assert_eq!(read(home.path(), ".codex/config.toml"), before);
    }
}

#[test]
fn user_hook_round_trip_restores_position() {
    let home = fixture();
    for (file, name) in [
        (".claude/settings.json", "Stop"),
        (".gemini/config/hooks.json", "my-group · PreInvocation"),
    ] {
        let before = json(&read(home.path(), file));
        let user_hook = |enabled: bool| {
            scan(home.path())
                .items
                .into_iter()
                .find(|i| i.name == name && i.toggleable && i.enabled == enabled)
                .unwrap()
        };
        toggle(home.path(), &user_hook(true)).unwrap();
        assert_ne!(json(&read(home.path(), file)), before);
        assert!(read(home.path(), ".clew/ui-disabled/hooks.json").contains("\"entry\""));
        toggle(home.path(), &user_hook(false)).unwrap();
        assert_eq!(json(&read(home.path(), file)), before);
        assert_eq!(
            json(&read(home.path(), ".clew/ui-disabled/hooks.json"))["hooks"],
            Value::Array(Vec::new())
        );
    }
}

/// 내용이 완전히 같은 훅 2개: id가 달라야 하고, 하나씩 따로 끄고 켤 수 있어야 한다.
#[test]
fn identical_hooks_have_unique_ids_and_toggle_one_at_a_time() {
    let home = fixture();
    let file = ".codex/hooks.json";
    write(
        home.path(),
        file,
        r#"{"hooks": {"Stop": [{"command": "bash a.sh"}, {"command": "bash a.sh"}]}}"#,
    );
    let before = json(&read(home.path(), file));
    let copies = || -> Vec<HarnessItem> {
        let items = scan(home.path()).items.into_iter();
        items.filter(|i| i.source_path.ends_with(file)).collect()
    };
    let states = || -> Vec<bool> {
        let items = copies();
        let ids: HashSet<&str> = items.iter().map(|i| i.id.as_str()).collect();
        assert_eq!(ids.len(), items.len(), "id 충돌");
        items.iter().map(|i| i.enabled).collect()
    };
    let live = || {
        json(&read(home.path(), file))["hooks"]["Stop"]
            .as_array()
            .unwrap()
            .len()
    };
    assert_eq!(states(), [true, true]);
    // 두 번째 항목을 지정해도 1개만 빠진다.
    toggle(home.path(), &copies()[1]).unwrap();
    assert_eq!((live(), states()), (1, vec![true, false]));
    toggle(home.path(), &copies()[1]).unwrap();
    assert_eq!(json(&read(home.path(), file)), before);
    // 둘 다 끈 뒤 보관 항목 중 두 번째만 켠다.
    toggle(home.path(), &copies()[0]).unwrap();
    toggle(home.path(), &copies()[0]).unwrap();
    assert_eq!((live(), states()), (0, vec![false, false]));
    toggle(home.path(), &copies()[1]).unwrap();
    assert_eq!((live(), states()), (1, vec![true, false]));
    toggle(home.path(), &copies()[1]).unwrap();
    assert_eq!(json(&read(home.path(), file)), before);
    assert_eq!(states(), [true, true]);
}

#[test]
fn broken_files_stay_byte_identical() {
    let home = fixture();
    let cases = [
        (Category::McpServer, "mine", ".claude.json"),
        (Category::McpServer, "tool", ".codex/config.toml"),
        (
            Category::Plugin,
            "ponytail@ponytail",
            ".claude/settings.json",
        ),
    ];
    for (category, name, file) in cases {
        let item = find(home.path(), category, name);
        write(home.path(), file, "{ broken [");
        assert!(toggle(home.path(), &item).is_err());
        assert_eq!(read(home.path(), file), "{ broken [");
        assert!(!home.path().join(format!("{file}.clew-ui-bak")).exists());
    }
}

#[test]
fn broken_stash_blocks_hook_disable() {
    let home = fixture();
    let before = read(home.path(), ".claude/settings.json");
    let item = scan(home.path())
        .items
        .into_iter()
        .find(|i| i.category == Category::Hook && i.toggleable)
        .unwrap();
    write(home.path(), ".clew/ui-disabled/hooks.json", "nope");
    assert!(toggle(home.path(), &item).is_err());
    assert_eq!(read(home.path(), ".claude/settings.json"), before);
    assert_eq!(read(home.path(), ".clew/ui-disabled/hooks.json"), "nope");
}

#[test]
fn clew_items_are_delegated_to_the_cli() {
    let home = fixture();
    let cli = MockCli::default();
    let run = |category, name| apply_toggle(home.path(), &find(home.path(), category, name), &cli);
    run(Category::ClewExtra, "verify-gate").unwrap();
    run(Category::ClewExtra, "reply-guard").unwrap();
    run(Category::Privacy, "수집").unwrap();
    write(
        home.path(),
        "local/clew/state.json",
        r#"{"pause": true, "consent": {"value": "yes"}}"#,
    );
    run(Category::Privacy, "수집").unwrap();
    run(Category::McpServer, "clew-sh").unwrap();
    assert!(run(Category::Skill, "packed").is_err());
    assert_eq!(
        *cli.0.borrow(),
        [
            "init --yes --without verify-gate",
            "init --yes --with reply-guard",
            "privacy pause",
            "privacy resume",
        ]
    );
}
