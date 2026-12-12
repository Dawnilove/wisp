//! 인자 없음: 관리 창. `--scan-json`: 현재 HOME을 읽기 전용으로 스캔해 JSON 출력.

use std::io::Write;
use std::path::PathBuf;
use std::process::ExitCode;

fn main() -> ExitCode {
    let flag = std::env::args().nth(1);
    if !matches!(flag.as_deref(), None | Some("--scan-json" | "--dump-json")) {
        eprintln!("사용법: clew-ui [--scan-json]");
        return ExitCode::from(2);
    }
    let Some(home) = std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME")) else {
        eprintln!("HOME을 찾지 못했다");
        return ExitCode::FAILURE;
    };
    let home = PathBuf::from(home);
    let local = resolve_local_dir(&home);
    match flag {
        Some(_) => print_scan(&home, local),
        None => open_window(home, local),
    }
}

fn resolve_local_dir(home: &std::path::Path) -> Option<PathBuf> {
    if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA").map(PathBuf::from)
    } else if cfg!(target_os = "macos") {
        Some(home.join("Library").join("Application Support"))
    } else {
        std::env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .or_else(|| Some(home.join(".local").join("share")))
    }
}

fn print_scan(home: &std::path::Path, local: Option<PathBuf>) -> ExitCode {
    let report = clew_ui::scanner::scan_home(home, local.as_deref());
    match serde_json::to_string_pretty(&report) {
        // `| head`처럼 파이프가 먼저 닫혀도 패닉하지 않는다.
        Ok(json) => {
            let _ = writeln!(std::io::stdout(), "{json}");
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("직렬화 실패: {error}");
            ExitCode::FAILURE
        }
    }
}

fn open_window(home: PathBuf, local: Option<PathBuf>) -> ExitCode {
    match clew_ui::ui::run(home, local, detach_console) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("창을 열지 못했다: {error}");
            ExitCode::FAILURE
        }
    }
}

/// 창이 뜬 뒤에 콘솔을 뗀다 (그 전의 시작 오류는 콘솔에 남는다).
// shortcut: 더블 클릭하면 콘솔이 잠깐 보인다. 거슬리면 `consoleAllocationPolicy` 매니페스트를 넣는다.
fn detach_console() {
    #[cfg(windows)]
    {
        #[link(name = "kernel32")]
        extern "system" {
            fn FreeConsole() -> i32;
        }
        // SAFETY: 인자가 없고, 콘솔이 없으면 0을 돌려줄 뿐이다.
        unsafe { FreeConsole() };
    }
}
