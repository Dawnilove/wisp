//! IPC 메시지의 모양. 처리 규칙은 `bridge`.

use crate::ui_state::{AgentFilter, CategoryFilter, OriginFilter};
use serde::{Deserialize, Serialize};
use serde_json::Value;

// `ui_state`의 필터에 serde 표현만 붙인다. 변형이 어긋나면 컴파일이 실패한다.
#[derive(Serialize, Deserialize)]
#[serde(remote = "OriginFilter")]
enum OriginDef {
    All,
    ClewManaged,
    UserAdded,
}

#[derive(Serialize, Deserialize)]
#[serde(remote = "AgentFilter")]
enum AgentDef {
    All,
    Claude,
    Codex,
    Antigravity,
    Shared,
}

#[derive(Serialize, Deserialize)]
#[serde(remote = "CategoryFilter")]
enum CategoryDef {
    All,
    ClewExtra,
    Skill,
    Plugin,
    McpServer,
    Hook,
    Privacy,
}

#[derive(Deserialize)]
#[serde(tag = "type", deny_unknown_fields)]
pub(super) enum Request {
    Scan,
    ToggleOrigin {
        #[serde(with = "OriginDef")]
        origin: OriginFilter,
    },
    SetFilter {
        #[serde(with = "AgentDef")]
        agent: AgentFilter,
        #[serde(with = "CategoryDef")]
        category: CategoryFilter,
        search: String,
        only_disabled: bool,
    },
    OpenExtras,
    PreviewToggle {
        id: String,
    },
    CancelToggle,
    ApplyToggle {
        id: String,
    },
    EvolveAuto,
    ApproveProposal {
        id: String,
    },
    RejectProposal {
        id: String,
    },
    SnoozeProposal {
        id: String,
        days: u8,
    },
}

#[derive(Serialize)]
pub struct View {
    #[serde(with = "OriginDef")]
    pub(super) origin: OriginFilter,
    #[serde(with = "AgentDef")]
    pub(super) agent: AgentFilter,
    #[serde(with = "CategoryDef")]
    pub(super) category: CategoryFilter,
    pub(super) search: String,
    pub(super) only_disabled: bool,
    pub(super) visible: Vec<String>,
}

#[derive(Serialize)]
#[serde(tag = "type")]
pub enum Response {
    /// 스캔 결과. `notice`는 방금 끝난 변경의 (성공 여부, 문구)다.
    Report {
        report: Value,
        counts: Value,
        view: View,
        notice: Option<(bool, String)>,
    },
    View {
        view: View,
    },
    Preview {
        id: String,
        preview: String,
    },
    Cancelled,
    Applying {
        id: String,
    },
    Error {
        message: String,
    },
}
