mod common;

use clew_ui::model::{Agent, Category, Origin, DISABLED_MCP_KEY, DISABLED_SKILLS};
use common::*;

#[test]
fn secrets_never_reach_the_report() {
    let home = fixture();
    let json = serde_json::to_string(&scan(home.path())).unwrap();
    for secret in SECRETS {
        assert!(!json.contains(secret), "{secret} 노출");
    }
    assert!(
        !json.contains("0123456789abcdef0123456789abcdef"),
        "salt 노출"
    );
    assert!(json.contains("API_KEY=***"));
    assert!(json.contains("Authorization=***"));
    assert!(json.contains("https://example.com"));
    assert!(json.contains("node my-hook.js"));
}

#[test]
fn a_broken_file_is_isolated_as_a_warning() {
    let home = fixture();
    let fake_sk = SECRETS[0];
    write(
        home.path(),
        ".claude.json",
        &format!("{{\"mcpServers\": {fake_sk}"),
    );
    write(
        home.path(),
        ".codex/config.toml",
        &format!("key = {fake_sk}"),
    );
    let report = scan(home.path());
    for file in [".claude.json", "config.toml"] {
        assert!(report
            .warnings
            .iter()
            .any(|w| w.source_path.ends_with(file) && w.message.contains("파싱 실패")));
    }
    assert!(report.items.iter().any(|i| i.category == Category::Skill));
    assert!(report.items.iter().any(|i| i.category == Category::Hook));
    let json = serde_json::to_string(&report).unwrap();
    assert!(!json.contains(fake_sk));
}

#[test]
fn empty_home_only_warns() {
    let home = tempfile::TempDir::new().unwrap();
    let report = scan(home.path());
    assert!(!report.warnings.is_empty());
    assert!(report
        .items
        .iter()
        .all(|i| i.category == Category::ClewExtra && !i.enabled && !i.toggleable));
}

#[test]
fn origin_is_classified() {
    let home = fixture();
    let report = scan(home.path());
    let origin = |category, name: &str| {
        let item = find(home.path(), category, name);
        (item.origin, item.toggleable, item.enabled)
    };
    use Origin::{ClewManaged, UserAdded};
    assert_eq!(origin(Category::Skill, "mine"), (UserAdded, true, true));
    assert_eq!(origin(Category::Skill, "off"), (UserAdded, true, false));
    assert_eq!(
        origin(Category::Skill, "packed"),
        (ClewManaged, false, true)
    );
    assert_eq!(
        origin(Category::Skill, "evolve"),
        (ClewManaged, false, true)
    );
    assert_eq!(
        origin(Category::McpServer, "clew-sh"),
        (ClewManaged, true, true)
    );
    assert_eq!(origin(Category::McpServer, "mine"), (UserAdded, true, true));
    assert_eq!(
        origin(Category::McpServer, "other"),
        (UserAdded, true, false)
    );
    assert!(
        !report.items.iter().any(|i| i.name == "old"),
        ".trash 스캔됨"
    );

    let hooks: Vec<_> = report
        .items
        .iter()
        .filter(|i| i.category == Category::Hook)
        .map(|i| (i.origin, i.toggleable))
        .collect();
    assert_eq!(hooks.len(), 4);
    assert_eq!(
        hooks.iter().filter(|h| **h == (ClewManaged, false)).count(),
        2
    );
    assert_eq!(hooks.iter().filter(|h| **h == (UserAdded, true)).count(), 2);

    assert!(find(home.path(), Category::ClewExtra, "verify-gate").enabled);
    assert!(!find(home.path(), Category::ClewExtra, "codex-rules").enabled);
    assert!(find(home.path(), Category::Privacy, "수집").enabled);
    assert_eq!(find(home.path(), Category::Skill, "packed").summary, "팩");
    assert!(find(home.path(), Category::Skill, "mine")
        .summary
        .starts_with("내 스킬 설명"));
}

#[test]
fn duplicate_on_and_off_names_keep_distinct_ids() {
    let home = fixture();
    write(
        home.path(),
        &format!(".claude/skills/{DISABLED_SKILLS}/mine/SKILL.md"),
        "---\ndescription: \"비활성 사본\"\n---\n",
    );
    write(
        home.path(),
        ".claude.json",
        &format!(
            r#"{{"mcpServers":{{"dup":{{"command":"a"}}}},"{DISABLED_MCP_KEY}":{{"dup":{{"command":"b"}}}}}}"#
        ),
    );
    let report = scan(home.path());
    let skill_ids: Vec<_> = report
        .items
        .iter()
        .filter(|i| i.category == Category::Skill && i.agent == Agent::Claude && i.name == "mine")
        .map(|i| i.id.as_str())
        .collect();
    assert_eq!(skill_ids.len(), 2);
    assert_ne!(skill_ids[0], skill_ids[1]);

    let mcp_ids: Vec<_> = report
        .items
        .iter()
        .filter(|i| {
            i.category == Category::McpServer && i.agent == Agent::Claude && i.name == "dup"
        })
        .map(|i| i.id.as_str())
        .collect();
    assert_eq!(mcp_ids.len(), 2);
    assert_ne!(mcp_ids[0], mcp_ids[1]);
}
