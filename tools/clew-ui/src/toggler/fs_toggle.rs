//! 폴더 가역 이동: 사용자 스킬 · Antigravity 플러그인.

use super::{stale, Result};
use crate::fs_safe::{io_error, refuse_link};
use std::fs;
use std::path::{Component, Path, PathBuf};

/// (옮길 곳, 놓을 곳). 확인 창의 미리보기도 같은 값을 쓴다.
pub(super) fn folder_move(
    parent: &Path,
    name: &str,
    stash: &str,
    enabled: bool,
) -> (PathBuf, PathBuf) {
    let active = parent.join(name);
    let disabled = parent.join(stash).join(name);
    if enabled {
        (active, disabled)
    } else {
        (disabled, active)
    }
}

pub(super) fn move_folder(parent: &Path, name: &str, stash: &str, enabled: bool) -> Result {
    let mut parts = Path::new(name).components();
    if !matches!(
        (parts.next(), parts.next()),
        (Some(Component::Normal(_)), None)
    ) {
        return Err(format!("{name}: 폴더 이름이 아니다"));
    }
    let (from, to) = folder_move(parent, name, stash, enabled);
    refuse_link(&parent.join(stash))?;
    refuse_link(&from)?;
    if !from.is_dir() {
        return Err(stale());
    }
    if fs::symlink_metadata(&to).is_ok() {
        return Err(format!("{}: 이미 있다. 덮어쓰지 않는다", to.display()));
    }
    if enabled {
        fs::create_dir_all(parent.join(stash)).map_err(io_error(parent))?;
    }
    fs::rename(&from, &to).map_err(io_error(&from))
}
