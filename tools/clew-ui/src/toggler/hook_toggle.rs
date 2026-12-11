//! 사용자 훅: 원본에서 빼서 보관 파일에 두고, 켤 때 되돌린다.

use super::json_toggle::{child_object, JsonFile};
use super::{stale, Result};
use crate::fs_safe::{self, io_error, refuse_link};
use crate::model::*;
use serde_json::Value;
use std::fs;
use std::path::{Path, PathBuf};

/// 바꿀 훅 1개. `occurrence`는 내용이 같은 훅 가운데 몇 번째인지다.
pub(super) struct HookTarget<'a> {
    pub file: &'a Path,
    pub group: Option<&'a str>,
    pub event: &'a str,
    pub fingerprint: &'a str,
    pub occurrence: usize,
}

impl HookTarget<'_> {
    fn same_slot(&self, hook: &StashedHook) -> bool {
        hook.file == self.file && hook.group.as_deref() == self.group && hook.event == self.event
    }

    /// `(위치, 원소)` 가운데 내용이 같은 것의 `occurrence`번째 위치.
    fn position<'a>(&self, entries: impl Iterator<Item = (usize, &'a Value)>) -> Result<usize> {
        entries
            .filter(|(_, entry)| fingerprint(entry) == self.fingerprint)
            .nth(self.occurrence)
            .map(|(index, _)| index)
            .ok_or_else(stale)
    }

    /// 이 이벤트의 배열. 파일에서 사라졌으면 만든다.
    fn entries<'a>(&self, file: &'a mut JsonFile) -> Result<&'a mut Vec<Value>> {
        let parent = child_object(file.root(), self.group.unwrap_or("hooks"))?;
        parent
            .entry(self.event)
            .or_insert_with(|| Value::Array(Vec::new()))
            .as_array_mut()
            .ok_or_else(|| format!("`{}`가 배열이 아니다", self.event))
    }
}

struct Stash {
    path: PathBuf,
    original: Option<String>,
    data: HookStash,
}

impl Stash {
    fn load(home: &Path) -> Result<Self> {
        let path = hook_stash_path(home);
        refuse_link(&path)?;
        let original = fs_safe::read_original(&path)?;
        let data = match &original {
            None => HookStash::default(),
            Some(text) => serde_json::from_str(text)
                .map_err(|_| format!("{}: 보관 파일이 깨졌다", path.display()))?,
        };
        Ok(Self {
            path,
            original,
            data,
        })
    }

    /// 저장하고, 다음 저장이 기준으로 삼을 내용을 갱신한다.
    fn save(&mut self) -> Result {
        let folder = self.path.parent().ok_or("보관 폴더가 없다")?;
        refuse_link(folder)?;
        fs::create_dir_all(folder).map_err(io_error(folder))?;
        let text = serde_json::to_string_pretty(&self.data).map_err(|e| e.to_string())?;
        fs_safe::atomic_write(&self.path, self.original.as_deref(), &text)?;
        self.original = Some(text);
        Ok(())
    }
}

/// 보관 파일에 먼저 쓰고 원본에서 뺀다 (중간에 끊겨도 항목을 잃지 않는다).
pub(super) fn disable(home: &Path, target: &HookTarget, id: &str) -> Result {
    let mut file = JsonFile::load(target.file)?;
    let mut stash = Stash::load(home)?;
    let entries = target.entries(&mut file)?;
    let index = target.position(entries.iter().enumerate())?;
    let hook = StashedHook {
        id: id.into(),
        file: target.file.into(),
        event: target.event.into(),
        group: target.group.map(str::to_string),
        index,
        entry: entries.remove(index),
    };
    stash.data.hooks.push(hook);
    stash.save()?;
    file.save().inspect_err(|_| {
        stash.data.hooks.pop();
        let _ = stash.save(); // 실패해도 항목이 양쪽에 남을 뿐 잃지 않는다.
    })
}

pub(super) fn enable(home: &Path, target: &HookTarget) -> Result {
    // 보관 파일의 경로를 믿고 쓰지 않는다: 알려진 훅 파일만 고친다.
    if !hook_files(home).iter().any(|f| f.path == target.file) {
        return Err("알 수 없는 훅 파일이다".into());
    }
    let mut stash = Stash::load(home)?;
    let in_slot = stash.data.hooks.iter().enumerate();
    let position = target.position(
        in_slot
            .filter(|(_, hook)| target.same_slot(hook))
            .map(|(index, hook)| (index, &hook.entry)),
    )?;
    let hook = stash.data.hooks[position].clone();
    let mut file = JsonFile::load(target.file)?;
    let entries = target.entries(&mut file)?;
    entries.insert(hook.index.min(entries.len()), hook.entry);
    file.save()?;
    stash.data.hooks.remove(position);
    stash.save()
}
