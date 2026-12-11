#![allow(dead_code)] // 시험 파일마다 쓰는 도우미가 다르다.

use clew_ui::model::{Category, HarnessItem, ScanReport};
use clew_ui::scanner::scan_home;
use std::fs;
use std::path::Path;
use tempfile::TempDir;

pub fn write(home: &Path, relative: &str, content: &str) {
    let path = home.join(relative);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, content).unwrap();
}

pub fn read(home: &Path, relative: &str) -> String {
    fs::read_to_string(home.join(relative)).unwrap()
}

pub fn scan(home: &Path) -> ScanReport {
    scan_home(home, Some(&home.join("local")))
}

pub fn find(home: &Path, category: Category, name: &str) -> HarnessItem {
    let report = scan(home);
    report
        .items
        .into_iter()
        .find(|i| i.category == category && i.name == name)
        .unwrap_or_else(|| panic!("{category:?} {name} 없음"))
}

pub const SECRETS: [&str; 6] = [
    concat!("sk-", "proj-AAAA1111BBBB2222"),
    "Bearer tok-9f8e7d",
    "tok-9f8e7d",
    "env-secret-value",
    "url-secret-value",
    "hook-secret-value",
];

pub fn fixture() -> TempDir {
    let dir = TempDir::new().unwrap();
    let home = dir.path();
    let claude_json = format!(
        r#"{{
  "numStartups": 3,
  "mcpServers": {{
    "clew-sh": {{
      "command": "clew-sh.exe"
    }},
    "mine": {{
      "command": "C:\\Program Files\\nodejs\\npx.cmd",
      "args": ["--api-key", "{sk}"],
      "env": {{"API_KEY": "env-secret-value"}}
    }},
    "web": {{
      "url": "https://user:{url_sec}@example.com/mcp?{k}={url_sec}",
      "headers": {{"Authorization": "Bearer tok-9f8e7d"}}
    }}
  }},
  "ratio": 0.30000000000000004
}}
"#,
        sk = SECRETS[0],
        url_sec = SECRETS[4],
        k = "key"
    );
    write(home, ".claude.json", &claude_json);
    write(
        home,
        ".codex/config.toml",
        r#"# 맨 위 주석
model = "gpt"  # 줄 끝 주석

[mcp_servers.tool]
command = "tool.exe"
args = ["Bearer tok-9f8e7d"]

# env 앞 주석
[mcp_servers.tool.env]
TOKEN = "env-secret-value"

[mcp_servers.other]
http_headers = { Authorization = "Bearer tok-9f8e7d" }
url = "https://example.org/mcp"
enabled = false

[profiles.x]
a = 1
"#,
    );
    write(
        home,
        ".claude/settings.json",
        r#"{
  "model": "sonnet",
  "enabledPlugins": {
    "ponytail@ponytail": true,
    "egm@egm": false
  },
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {"type": "command", "command": "python C:/x/clew-hook.py claude turn_end"}
        ]
      },
      {
        "hooks": [
          {"type": "command", "command": "TOKEN=hook-secret-value node my-hook.js --key hook-secret-value -H \"Authorization: Bearer tok-9f8e7d\""}
        ]
      }
    ]
  }
}
"#,
    );
    write(
        home,
        ".gemini/config/hooks.json",
        r#"{
  "my-group": {
    "PreInvocation": [
      {"type": "command", "command": "py -m clew.hook antigravity turn_start"},
      {"type": "command", "command": "bash user.sh"}
    ]
  }
}"#,
    );
    let skill_md = format!(
        "---\nname: mine\ndescription: >\n  내 스킬 설명\n  token {}\n---\n본문\n",
        SECRETS[0]
    );
    write(home, ".claude/skills/mine/SKILL.md", &skill_md);
    write(
        home,
        ".agents/skills/packed/SKILL.md",
        "---\ndescription: \"팩\"\n---\n",
    );
    write(home, ".agents/skills/packed/.clew-pack.json", "{}");
    write(
        home,
        ".gemini/config/skills/evolve/SKILL.md",
        "# 설명 없음\n",
    );
    write(home, ".claude/skills/.trash/old/SKILL.md", "x");
    write(
        home,
        ".claude/skills/.clew-disabled-skills/off/SKILL.md",
        "x",
    );
    write(home, ".gemini/config/plugins/obsidian/plugin.json", "{}");
    write(
        home,
        ".clew/profile/profile.json",
        r#"{"extras": ["verify-gate"]}"#,
    );
    write(
        home,
        "local/clew/state.json",
        r#"{"salt": "0123456789abcdef0123456789abcdef", "pause": false, "consent": {"value": "yes", "at": "2026-01-01T00:00:00Z"}}"#,
    );
    dir
}
