//! 화면 상태 · 필터 · 확인 절차. GUI 없이 시험한다.
//! 불변식: 변경은 `request_toggle` → `take_confirmed`를 거친 항목에만 일어난다.

use crate::model::{Agent, Category, HarnessItem, Origin, ScanReport};
use crate::scanner::scan_home;
use crate::toggler::{apply_toggle, preview_toggle, CliRunner};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum OriginFilter {
    #[default]
    All,
    ClewManaged,
    UserAdded,
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum AgentFilter {
    #[default]
    All,
    Claude,
    Codex,
    Antigravity,
    Shared,
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum CategoryFilter {
    #[default]
    All,
    ClewExtra,
    Skill,
    Plugin,
    McpServer,
    Hook,
    Privacy,
}

impl OriginFilter {
    fn matches(self, origin: Origin) -> bool {
        match self {
            Self::All => true,
            Self::ClewManaged => origin == Origin::ClewManaged,
            Self::UserAdded => origin == Origin::UserAdded,
        }
    }
}

impl AgentFilter {
    fn matches(self, agent: Agent) -> bool {
        match self {
            Self::All => true,
            Self::Claude => agent == Agent::Claude,
            Self::Codex => agent == Agent::Codex,
            Self::Antigravity => agent == Agent::Antigravity,
            Self::Shared => agent == Agent::Shared,
        }
    }
}

impl CategoryFilter {
    fn matches(self, category: Category) -> bool {
        match self {
            Self::All => true,
            Self::ClewExtra => category == Category::ClewExtra,
            Self::Skill => category == Category::Skill,
            Self::Plugin => category == Category::Plugin,
            Self::McpServer => category == Category::McpServer,
            Self::Hook => category == Category::Hook,
            Self::Privacy => category == Category::Privacy,
        }
    }
}

/// 화면에 보이는 에이전트 이름. 검색도 같은 이름으로 맞춘다.
pub fn agent_label(agent: Agent) -> &'static str {
    match agent {
        Agent::Claude => "Claude",
        Agent::Codex => "Codex",
        Agent::Antigravity => "Antigravity",
        Agent::Shared => "공유",
    }
}

/// 확인을 기다리는 변경. 확인 창에 보인 항목 그대로를 실행한다.
#[derive(Debug, Clone)]
pub struct PendingToggle {
    pub item: HarnessItem,
    pub preview: String,
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct Counts {
    pub total: usize,
    pub enabled: usize,
    pub disabled: usize,
    pub managed: usize,
    pub user: usize,
    pub warnings: usize,
}

#[derive(Default)]
pub struct UiState {
    pub report: ScanReport,
    pub local_app_data: Option<PathBuf>,
    pub origin: OriginFilter,
    pub agent: AgentFilter,
    pub category: CategoryFilter,
    pub search: String,
    pub only_disabled: bool,
    pub selected_id: Option<String>,
    pub confirm_pending: Option<PendingToggle>,
    /// (성공 여부, 문구)
    pub status_banner: Option<(bool, String)>,
    pub show_warnings: bool,
    pub dark_mode: bool,
}

impl UiState {
    pub fn new(home: &Path, local_app_data: Option<PathBuf>) -> Self {
        let mut state = Self {
            local_app_data,
            ..Self::default()
        };
        state.rescan(home);
        state
    }

    pub fn rescan(&mut self, home: &Path) {
        self.report = scan_home(home, self.local_app_data.as_deref());
    }

    pub fn item(&self, id: &str) -> Option<&HarnessItem> {
        self.report.items.iter().find(|item| item.id == id)
    }

    /// 확인 창만 띄운다. 디스크는 바꾸지 않는다.
    pub fn request_toggle(&mut self, item_id: &str) {
        match self.item(item_id).cloned() {
            Some(item) if item.toggleable => {
                let preview = preview_toggle(&item);
                self.confirm_pending = Some(PendingToggle { item, preview });
            }
            Some(item) => self.status_banner = Some((false, preview_toggle(&item))),
            None => {
                self.status_banner = Some((false, "항목이 없다. 새로고침한다".into()));
            }
        }
    }

    pub fn cancel_confirm(&mut self) {
        self.confirm_pending = None;
    }

    /// 확인한 변경을 꺼낸다. 변경을 실행하는 모든 경로는 여기를 지난다.
    pub fn take_confirmed(&mut self) -> Option<PendingToggle> {
        self.confirm_pending.take()
    }

    /// 실행 결과를 알리고, 성공 · 실패와 관계없이 다시 스캔한다.
    pub fn finish_toggle(
        &mut self,
        home: &Path,
        pending: &PendingToggle,
        result: &Result<(), String>,
    ) {
        self.status_banner = Some(match result {
            Ok(()) => (
                true,
                format!("{} — 완료: {}", pending.item.name, pending.preview),
            ),
            Err(error) => (false, format!("{} — 실패: {error}", pending.item.name)),
        });
        self.rescan(home);
    }

    /// 확인을 기다리는 변경만 이 스레드에서 실행한다.
    pub fn execute_confirmed(&mut self, home: &Path, runner: &dyn CliRunner) -> Result<(), String> {
        let Some(pending) = self.take_confirmed() else {
            return Err("확인한 변경이 없다".into());
        };
        let result = apply_toggle(home, &pending.item, runner);
        self.finish_toggle(home, &pending, &result);
        result
    }

    pub fn filtered_items(&self) -> Vec<&HarnessItem> {
        let needle = self.search.trim().to_lowercase();
        self.report
            .items
            .iter()
            .filter(|item| {
                self.origin.matches(item.origin)
                    && self.agent.matches(item.agent)
                    && self.category.matches(item.category)
                    && !(self.only_disabled && item.enabled)
                    && (needle.is_empty()
                        || [
                            item.name.as_str(),
                            &item.summary,
                            &item.detail,
                            agent_label(item.agent),
                        ]
                        .iter()
                        .any(|text| text.to_lowercase().contains(&needle))
                        || item
                            .source_path
                            .to_string_lossy()
                            .to_lowercase()
                            .contains(&needle))
            })
            .collect()
    }

    pub fn count(&self, category: CategoryFilter) -> usize {
        let items = self.report.items.iter();
        items.filter(|i| category.matches(i.category)).count()
    }

    /// 같은 출처를 다시 고르면 전체로 돌아간다.
    pub fn toggle_origin(&mut self, origin: OriginFilter) {
        self.origin = if self.origin == origin {
            OriginFilter::All
        } else {
            origin
        };
    }

    /// 다른 필터가 남아 있으면 목적지가 비어 보일 수 있어서 함께 푼다.
    pub fn open_clew_extras(&mut self) {
        self.category = CategoryFilter::ClewExtra;
        self.origin = OriginFilter::All;
        self.agent = AgentFilter::All;
        self.only_disabled = false;
        self.search.clear();
    }

    pub fn counts(&self) -> Counts {
        let items = &self.report.items;
        let enabled = items.iter().filter(|i| i.enabled).count();
        let managed = items
            .iter()
            .filter(|i| i.origin == Origin::ClewManaged)
            .count();
        Counts {
            total: items.len(),
            enabled,
            disabled: items.len() - enabled,
            managed,
            user: items.len() - managed,
            warnings: self.report.warnings.len(),
        }
    }
}
