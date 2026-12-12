//! 도메인 모델과, `scanner` · `toggler`가 똑같이 알아야 하는 이름 · 경로.

use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum Agent {
    Claude,
    Codex,
    Antigravity,
    Shared,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum Origin {
    ClewManaged,
    UserAdded,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum Category {
    ClewExtra,
    Hook,
    Skill,
    Plugin,
    McpServer,
    Privacy,
}

/// 토글에 필요한 좌표. 직렬화되므로 설정 값(훅 본문 · env)은 담지 않는다.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub enum ToggleAction {
    ClewExtra {
        name: String,
    },
    Privacy {
        consented: bool,
    },
    /// `parent/name` ↔ `parent/<stash>/name`
    Folder {
        parent: PathBuf,
        name: String,
        stash: &'static str,
    },
    ClaudePlugin {
        id: String,
    },
    JsonMcp {
        name: String,
    },
    TomlMcp {
        name: String,
    },
    Hook {
        group: Option<String>,
        event: String,
        fingerprint: String,
        /// 내용이 같은 훅 가운데 몇 번째인지 (켜진 훅 · 보관 훅 각각 0부터).
        occurrence: usize,
    },
    None,
}

#[derive(Debug, Clone, Serialize)]
pub struct HarnessItem {
    pub id: String,
    pub name: String,
    pub agent: Agent,
    pub origin: Origin,
    pub category: Category,
    pub enabled: bool,
    pub toggleable: bool,
    pub source_path: PathBuf,
    pub summary: String,
    pub detail: String,
    pub tokens: u64,
    pub action: ToggleAction,
}

#[derive(Debug, Clone, Serialize)]
pub struct AgentTokenCost {
    pub agent: Agent,
    pub file_tokens: u64,
    pub skill_tokens: u64,
    pub total_tokens: u64,
}

#[derive(Debug, Clone, Serialize)]
pub struct ScanWarning {
    pub source_path: PathBuf,
    pub message: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct PendingProposal {
    pub id: String,
    pub kind: String,
    pub agent: String,
    pub created: String,
    pub summary: String,
    pub preview: String,
    pub snoozed_until: Option<String>,
}

#[derive(Debug, Default, Serialize)]
pub struct ScanReport {
    pub items: Vec<HarnessItem>,
    pub warnings: Vec<ScanWarning>,
    pub token_costs: Vec<AgentTokenCost>,
    pub pending_count: usize,
    pub pending_proposals: Vec<PendingProposal>,
}

/// 비활성 사용자 훅 1개. `~/.clew/ui-disabled/hooks.json`의 원소다.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct StashedHook {
    pub id: String,
    pub file: PathBuf,
    pub event: String,
    pub group: Option<String>,
    pub index: usize,
    pub entry: Value,
}

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct HookStash {
    pub hooks: Vec<StashedHook>,
}

pub const DISABLED_SKILLS: &str = ".clew-disabled-skills";
pub const DISABLED_PLUGINS: &str = ".clew-disabled-plugins";
pub const DISABLED_MCP_KEY: &str = "_clew_disabled_mcp";

/// `clew/core/adapters.py`의 `EXTRA_NAMES`와 같은 목록. CLI에는 이 이름만 넘긴다.
pub const KNOWN_EXTRAS: [&str; 12] = [
    "reply-guard",
    "compact-handoff",
    "token-gate-claude",
    "token-gate-codex",
    "token-gate-antigravity",
    "session-length-claude",
    "session-length-codex",
    "verify-gate",
    "project-rules",
    "agents",
    "codex-rules",
    "clew-sh",
];

pub struct HookFile {
    pub agent: Agent,
    pub path: PathBuf,
    /// Antigravity는 `hooks` 키 대신 최상위 그룹 아래에 이벤트가 있다.
    pub grouped: bool,
}

pub fn hook_files(home: &Path) -> [HookFile; 3] {
    let file = |agent, relative: &str, grouped| HookFile {
        agent,
        path: home.join(relative),
        grouped,
    };
    [
        file(Agent::Claude, ".claude/settings.json", false),
        file(Agent::Codex, ".codex/hooks.json", false),
        file(Agent::Antigravity, ".gemini/config/hooks.json", true),
    ]
}

pub fn hook_stash_path(home: &Path) -> PathBuf {
    home.join(".clew/ui-disabled/hooks.json")
}

/// 훅 원소의 식별값 (FNV-1a). 판이 바뀌어도 같아야 해서 `DefaultHasher`를 쓰지 않는다.
pub fn fingerprint(entry: &Value) -> String {
    let hash = entry
        .to_string()
        .bytes()
        .fold(0xcbf29ce484222325u64, |hash, byte| {
            (hash ^ u64::from(byte)).wrapping_mul(0x100000001b3)
        });
    format!("{hash:016x}")
}
