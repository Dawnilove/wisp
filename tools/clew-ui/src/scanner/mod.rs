//! 읽기 전용 관측. 이 모듈은 디스크를 바꾸지 않는다.
//! 파일 하나가 없거나 깨져도 경고로 남기고 나머지를 계속 읽는다.
//! 자산 종류를 늘리려면 모듈 1개를 만들고 `scan_home`에 1줄을 넣는다.

mod clew;
mod hooks;
mod mcp;
mod plugins;
mod skills;

use crate::fs_safe;
use crate::model::{Origin, ScanReport, ScanWarning};
use serde_json::Value;
use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};

const SUMMARY_CHARS: usize = 120;

pub fn scan_home(home: &Path, local_app_data: Option<&Path>) -> ScanReport {
    let mut context = ScanContext {
        home,
        report: ScanReport::default(),
    };
    clew::scan_extras(&mut context);
    if let Some(local) = local_app_data {
        clew::scan_privacy(&mut context, &local.join("clew/state.json"));
    }
    skills::scan(&mut context);
    plugins::scan(&mut context);
    mcp::scan(&mut context);
    hooks::scan(&mut context);
    context.report
}

/// 자산 스캐너가 공유하는 입력(HOME)과 출력(보고서).
struct ScanContext<'a> {
    home: &'a Path,
    report: ScanReport,
}

struct ChildDir {
    name: String,
    path: PathBuf,
}

impl ScanContext<'_> {
    fn warn(&mut self, path: &Path, message: impl Into<String>) {
        self.report.warnings.push(ScanWarning {
            source_path: path.to_path_buf(),
            message: message.into(),
        });
    }

    fn read_text(&mut self, path: &Path) -> Option<String> {
        match fs::read_to_string(path) {
            Ok(text) => Some(fs_safe::strip_bom(&text).to_string()),
            Err(error) if error.kind() == ErrorKind::NotFound => {
                self.warn(path, "파일 없음");
                None
            }
            Err(error) => {
                self.warn(path, format!("읽기 실패: {}", error.kind()));
                None
            }
        }
    }

    fn read_json(&mut self, path: &Path) -> Option<Value> {
        let text = self.read_text(path)?;
        match serde_json::from_str::<Value>(&text) {
            Ok(value) if value.is_object() => Some(value),
            Ok(_) => {
                self.warn(path, "최상위가 객체가 아니다");
                None
            }
            Err(error) => {
                self.warn(path, format!("JSON 파싱 실패 ({}번째 줄)", error.line()));
                None
            }
        }
    }

    /// 하위 폴더를 이름순으로. 점으로 시작하는 폴더(.trash · 격리 폴더)는 뺀다.
    /// 링크 폴더는 경고만 남기고 건너뛴다.
    fn child_dirs(&mut self, parent: &Path) -> Vec<ChildDir> {
        let entries = match fs::read_dir(parent) {
            Ok(entries) => entries,
            Err(error) => {
                if error.kind() != ErrorKind::NotFound {
                    self.warn(parent, format!("폴더 읽기 실패: {}", error.kind()));
                }
                return Vec::new();
            }
        };
        let mut dirs: Vec<ChildDir> = entries
            .flatten()
            .filter_map(|entry| {
                let kind = entry.file_type().ok()?;
                let name = entry.file_name().into_string().ok()?;
                let usable = !name.starts_with('.') && (kind.is_dir() || kind.is_symlink());
                usable.then(|| ChildDir {
                    name,
                    path: entry.path(),
                })
            })
            .collect();
        dirs.sort_by(|a, b| a.name.cmp(&b.name));
        dirs.retain(|dir| {
            let link = fs_safe::is_link(&dir.path);
            if link {
                self.warn(&dir.path, "링크 폴더라 건너뛴다");
            }
            !link
        });
        dirs
    }
}

fn origin(managed: bool) -> Origin {
    if managed {
        Origin::ClewManaged
    } else {
        Origin::UserAdded
    }
}
