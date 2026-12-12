//! 공용 안전 IO. `scanner`는 "읽기 전용 검사" 구획만 쓴다. "쓰기" 구획은 `toggler` 전용이다.

use std::ffi::OsString;
use std::fs;
use std::io::{ErrorKind, Write};
use std::path::{Path, PathBuf};

const BOM: char = '\u{feff}';

// --- 읽기 전용 검사 ---

/// 심볼릭 링크와 Windows 정션.
pub fn is_link(path: &Path) -> bool {
    fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink())
}

/// `file`의 실제 위치가 `folder` 안인지. 확인하지 못하면 `false`.
pub fn is_inside(file: &Path, folder: &Path) -> bool {
    matches!(
        (file.canonicalize(), folder.canonicalize()),
        (Ok(real), Ok(root)) if real.starts_with(&root)
    )
}

pub fn strip_bom(text: &str) -> &str {
    text.trim_start_matches(BOM)
}

pub fn refuse_link(path: &Path) -> Result<(), String> {
    if is_link(path) {
        Err(format!("{}: 링크라서 바꾸지 않는다", path.display()))
    } else {
        Ok(())
    }
}

pub fn io_error(path: &Path) -> impl Fn(std::io::Error) -> String + '_ {
    move |error| format!("{}: {error}", path.display())
}

/// `None`은 파일이 없다는 뜻이다.
pub fn read_original(path: &Path) -> Result<Option<String>, String> {
    match fs::read_to_string(path) {
        Ok(text) => Ok(Some(text)),
        Err(error) if error.kind() == ErrorKind::NotFound => Ok(None),
        Err(error) => Err(io_error(path)(error)),
    }
}

/// 새 내용에 원본의 줄바꿈(CRLF)과 BOM을 입힌다.
pub fn restore_encoding(mut text: String, like: &str) -> String {
    if like.contains("\r\n") {
        text = text.replace("\r\n", "\n").replace('\n', "\r\n");
    }
    if like.starts_with(BOM) && !text.starts_with(BOM) {
        text.insert(0, BOM);
    }
    text
}

// --- 쓰기 ---

fn suffixed(path: &Path, suffix: &str) -> PathBuf {
    let mut name = OsString::from(path);
    name.push(suffix);
    name.into()
}

/// `<file>.clew-ui-bak` = 직전 내용.
pub fn backup(path: &Path) -> Result<(), String> {
    let target = suffixed(path, ".clew-ui-bak");
    refuse_link(&target)?;
    fs::copy(path, &target).map_err(io_error(&target))?;
    Ok(())
}

struct WriteLock {
    path: PathBuf,
}

impl WriteLock {
    fn acquire(target: &Path) -> Result<Self, String> {
        let lock_path = suffixed(target, ".clew-ui-lock");
        refuse_link(&lock_path)?;
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&lock_path)
            .map_err(|e| {
                if e.kind() == ErrorKind::AlreadyExists {
                    format!("{}: 다른 쓰기 작업이 진행 중이다", target.display())
                } else {
                    io_error(&lock_path)(e)
                }
            })?;
        Ok(Self { path: lock_path })
    }
}

impl Drop for WriteLock {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.path);
    }
}

/// 백업 뒤 임시 파일을 rename으로 교체한다. `original`은 호출자가 읽은 내용이다.
pub fn atomic_write(path: &Path, original: Option<&str>, content: &str) -> Result<(), String> {
    refuse_link(path)?;
    let _lock = WriteLock::acquire(path)?;
    // 잠금 획득 뒤 다시 확인해 다른 프로세스의 쓰기를 덮지 않는다.
    if read_original(path)?.as_deref() != original {
        return Err(format!("{}: 읽은 뒤에 파일이 바뀌었다", path.display()));
    }
    if original.is_some() {
        backup(path)?;
    }
    let temp = suffixed(path, &format!(".clew-ui-tmp.{}", std::process::id()));
    let written = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temp)
        .and_then(|mut file| {
            file.write_all(content.as_bytes())?;
            file.sync_all()
        })
        .and_then(|()| match fs::metadata(path) {
            Ok(meta) => fs::set_permissions(&temp, meta.permissions()),
            Err(_) => Ok(()),
        })
        .and_then(|()| fs::rename(&temp, path));
    if written.is_err() {
        let _ = fs::remove_file(&temp); // 우리가 만든 임시 파일만 치운다.
    } else if original.is_some() {
        // 원자적 교체가 성공하면 평문 비밀값이 남지 않도록 직전 백업을 즉시 치운다.
        let _ = fs::remove_file(suffixed(path, ".clew-ui-bak"));
    }
    written.map_err(io_error(path))
}
