//! 세 에이전트의 스킬 폴더와 비활성 보관 폴더.

use super::{estimate_tokens, origin, ScanContext, SUMMARY_CHARS};
use crate::model::*;
use crate::{fs_safe, mask};
use std::fs;
use std::io::Read;
use std::path::Path;

const SKILL_READ_LIMIT: u64 = 64 * 1024;

pub(super) fn scan(context: &mut ScanContext) {
    let roots = [
        (Agent::Claude, context.home.join(".claude/skills")),
        (Agent::Codex, context.home.join(".agents/skills")),
        (
            Agent::Antigravity,
            context.home.join(".gemini/config/skills"),
        ),
    ];
    for (agent, root) in roots {
        if !root.is_dir() {
            context.warn(&root, "폴더 없음");
            continue;
        }
        for (dir, enabled) in [(root.clone(), true), (root.join(DISABLED_SKILLS), false)] {
            for child in context.child_dirs(&dir) {
                let Some((description, tokens)) = skill_description(context, &child.path) else {
                    continue;
                };
                let managed = child.path.join(".clew-pack.json").exists() || child.name == "evolve";
                let state = if enabled { "on" } else { "off" };
                context.report.items.push(HarnessItem {
                    id: format!("skill:{agent:?}:{state}:{}", child.name),
                    name: child.name.clone(),
                    agent,
                    origin: origin(managed),
                    category: Category::Skill,
                    enabled,
                    toggleable: !managed,
                    source_path: child.path,
                    summary: description,
                    detail: if managed {
                        "clew 팩이 관리한다 (`clew packs`)".into()
                    } else {
                        String::new()
                    },
                    tokens,
                    action: ToggleAction::Folder {
                        parent: root.clone(),
                        name: child.name,
                        stash: DISABLED_SKILLS,
                    },
                });
            }
        }
    }
}

/// `SKILL.md`가 없으면 None (스킬이 아니다). 폴더 밖을 가리키는 링크는 읽지 않는다.
fn skill_description(context: &mut ScanContext, skill_dir: &Path) -> Option<(String, u64)> {
    let file = skill_dir.join("SKILL.md");
    fs::symlink_metadata(&file).ok()?;
    if !fs_safe::is_inside(&file, skill_dir) {
        context.warn(&file, "스킬 폴더 밖을 가리켜 읽지 않는다");
        return None;
    }
    let mut bytes = Vec::new();
    if let Err(error) =
        fs::File::open(&file).and_then(|f| f.take(SKILL_READ_LIMIT).read_to_end(&mut bytes))
    {
        context.warn(&file, format!("읽기 실패: {}", error.kind()));
    }
    let description = frontmatter_description(&String::from_utf8_lossy(&bytes));
    let tokens = estimate_tokens(&description);
    let summary = mask::text(&description)
        .chars()
        .take(SUMMARY_CHARS)
        .collect();
    Some((summary, tokens))
}

fn frontmatter_description(text: &str) -> String {
    let mut lines = fs_safe::strip_bom(text).lines();
    if lines.next().map(str::trim_end) != Some("---") {
        return String::new();
    }
    let mut front = lines.take_while(|line| line.trim_end() != "---");
    let Some(first) = front.find_map(|line| line.strip_prefix("description:")) else {
        return String::new();
    };
    let first = first.trim();
    // 블록 스칼라(`>` · `|`)와 여러 줄 값은 들여 쓴 줄을 이어 붙인다.
    let head = if first.starts_with(['>', '|']) {
        ""
    } else {
        first
    };
    let rest = front.take_while(|line| line.starts_with([' ', '\t']));
    let joined = std::iter::once(head)
        .chain(rest.map(str::trim))
        .collect::<Vec<_>>()
        .join(" ");
    joined.trim().trim_matches(['"', '\'']).to_string()
}
