//! 가역 변경. 읽기 · 파싱 · 링크 검사 중 하나라도 실패하면 원본을 건드리지 않는다.
//! 사용자 자산은 지우지 않고 옮기거나 불리언만 바꾼다.

mod fs_toggle;
mod hook_toggle;
mod json_toggle;
mod toml_toggle;

use crate::model::*;
use std::path::{Path, PathBuf};
use std::process::Command;

pub type Result<T = ()> = std::result::Result<T, String>;

pub trait CliRunner {
    fn run(&self, args: &[&str]) -> Result;
}

/// 설치된 `clew` shim을 절대 경로로 부른다 (PATH · 현재 폴더의 다른 `clew`를 피한다).
pub struct SystemCliRunner {
    shim: PathBuf,
}

impl SystemCliRunner {
    pub fn new(home: &Path) -> Self {
        let name = if cfg!(windows) { "clew.cmd" } else { "clew" };
        Self {
            shim: home.join(".clew/bin").join(name),
        }
    }

    pub fn run_capture(&self, args: &[&str]) -> Result<String> {
        let mut command = Command::new(&self.shim);
        command.args(args).env("PYTHONUTF8", "1");
        #[cfg(windows)]
        std::os::windows::process::CommandExt::creation_flags(&mut command, 0x0800_0000); // CREATE_NO_WINDOW
        let output = command
            .output()
            .map_err(|e| format!("clew 실행 실패 ({}): {e}", self.shim.display()))?;
        if output.status.success() {
            Ok(String::from_utf8_lossy(&output.stdout).trim().to_string())
        } else {
            let err = String::from_utf8_lossy(&output.stderr).trim().to_string();
            let out = String::from_utf8_lossy(&output.stdout).trim().to_string();
            let detail = if !err.is_empty() { err } else { out };
            Err(format!("clew {} 실패: {detail}", args.join(" ")))
        }
    }
}

impl CliRunner for SystemCliRunner {
    fn run(&self, args: &[&str]) -> Result {
        self.run_capture(args).map(|_| ())
    }
}

fn cli_args(item: &HarnessItem) -> Result<Vec<&str>> {
    match &item.action {
        ToggleAction::ClewExtra { name } if KNOWN_EXTRAS.contains(&name.as_str()) => {
            let flag = if item.enabled { "--without" } else { "--with" };
            Ok(vec!["init", "--yes", flag, name])
        }
        ToggleAction::Privacy { .. } if item.enabled => Ok(vec!["privacy", "pause"]),
        ToggleAction::Privacy { consented: true } => Ok(vec!["privacy", "resume"]),
        // 동의는 사람이 직접 읽고 답해야 하므로 대신 실행하지 않는다.
        ToggleAction::Privacy { consented: false } => {
            Err("터미널에서 `clew privacy consent`를 직접 실행한다".into())
        }
        _ => Err("clew에 넘길 수 없는 항목이다".into()),
    }
}

fn stale() -> String {
    "화면의 상태와 파일이 다르다. 다시 스캔한다".into()
}

/// 확인 창에 보일 1줄: 대상과 동작.
pub fn preview_toggle(item: &HarnessItem) -> String {
    let verb = if item.enabled { "끄기" } else { "켜기" };
    if !item.toggleable {
        return format!("{}: 여기서 바꿀 수 없다", item.name);
    }
    let path = item.source_path.display();
    let change = match &item.action {
        ToggleAction::ClewExtra { .. } => match cli_args(item) {
            Ok(args) => format!(
                "`clew {}` 실행 (모든 에이전트 규칙·훅 전체 동기화 포함)",
                args.join(" ")
            ),
            Err(guide) => guide,
        },
        ToggleAction::Privacy { .. } => match cli_args(item) {
            Ok(args) => format!("`clew {}` 실행", args.join(" ")),
            Err(guide) => guide,
        },
        ToggleAction::Folder {
            parent,
            name,
            stash,
        } => {
            let (from, to) = fs_toggle::folder_move(parent, name, stash, item.enabled);
            format!("{} → {} 폴더 이동", from.display(), to.display())
        }
        ToggleAction::ClaudePlugin { id } => {
            format!("{path}의 enabledPlugins.{id} = {}", !item.enabled)
        }
        ToggleAction::JsonMcp { name } => {
            let (from, to) = json_toggle::mcp_move(item.enabled);
            format!("{path}의 {from}.{name} → {to}.{name} 이동")
        }
        ToggleAction::TomlMcp { name } => {
            let edit = if item.enabled {
                "enabled = false 설정"
            } else {
                "enabled 키 제거"
            };
            format!("{path}의 [mcp_servers.{name}]에 {edit}")
        }
        ToggleAction::Hook { event, .. } => {
            let edit = if item.enabled {
                "항목을 보관 파일로 옮기기"
            } else {
                "항목을 보관 파일에서 되돌리기"
            };
            format!("{path}의 {event} 훅 {edit}")
        }
        ToggleAction::None => "동작 없음".into(),
    };
    format!("{verb}: {change}")
}

pub fn apply_toggle(home: &Path, item: &HarnessItem, cli: &dyn CliRunner) -> Result {
    if !item.toggleable {
        return Err(format!("{}: 여기서 바꿀 수 없는 항목이다", item.name));
    }
    let path = &item.source_path;
    match &item.action {
        ToggleAction::ClewExtra { .. } | ToggleAction::Privacy { .. } => cli.run(&cli_args(item)?),
        ToggleAction::Folder {
            parent,
            name,
            stash,
        } => fs_toggle::move_folder(parent, name, stash, item.enabled),
        ToggleAction::ClaudePlugin { id } => json_toggle::toggle_plugin(path, id, item.enabled),
        ToggleAction::JsonMcp { name } => json_toggle::toggle_mcp(path, name, item.enabled),
        ToggleAction::TomlMcp { name } => toml_toggle::toggle_mcp(path, name, item.enabled),
        ToggleAction::Hook {
            group,
            event,
            fingerprint,
            occurrence,
        } => {
            let target = hook_toggle::HookTarget {
                file: path,
                group: group.as_deref(),
                event,
                fingerprint,
                occurrence: *occurrence,
            };
            if item.enabled {
                hook_toggle::disable(home, &target, &item.id)
            } else {
                hook_toggle::enable(home, &target)
            }
        }
        ToggleAction::None => Err("동작이 없는 항목이다".into()),
    }
}
