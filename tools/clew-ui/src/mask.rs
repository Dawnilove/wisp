//! 비밀값 마스킹 경계: 설정에서 읽은 문자열은 여기를 거쳐야 화면 문자열이 된다.
//! 가능한 곳은 "보여도 되는 것만 고른다"(허용 목록). 자유 글(설명)만 패턴으로 가린다.

use serde_json::Value;

const MASK: &str = "***";
const SECRET_PREFIXES: [&str; 11] = [
    "sk-",
    "sk_",
    "ghp_",
    "gho_",
    "ghs_",
    "github_pat_",
    "xoxb-",
    "xoxp-",
    "AKIA",
    "AIza",
    "eyJ",
];
const SCRIPT_EXTENSIONS: [&str; 9] = [
    ".py", ".js", ".mjs", ".cjs", ".ps1", ".sh", ".cmd", ".bat", ".exe",
];

fn looks_secret(part: &str) -> bool {
    SECRET_PREFIXES.iter().any(|p| part.starts_with(p))
        || (part.len() >= 32
            && part
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || "_-+".contains(c))
            && part.chars().any(|c| c.is_ascii_digit()))
}

pub fn text(input: &str) -> String {
    let mut after_bearer = false;
    let words: Vec<&str> = input
        .split_whitespace()
        .map(|word| {
            let hide = after_bearer
                || word
                    .split(|c: char| "=:\"'`(),;<>[]{}/?&@".contains(c))
                    .any(looks_secret);
            after_bearer = word
                .trim_matches(|c: char| !c.is_ascii_alphanumeric())
                .eq_ignore_ascii_case("bearer");
            if hide {
                MASK
            } else {
                word
            }
        })
        .collect();
    words.join(" ")
}

fn base_name(path: &str) -> &str {
    path.rsplit(['/', '\\']).next().unwrap_or(path)
}

/// 훅 command에서 프로그램 이름과 스크립트 파일 이름만 남긴다.
pub fn command_label(command: &str) -> String {
    let kept: Vec<&str> = command
        .split(|c: char| c.is_whitespace() || c == '"' || c == '\'')
        // 앞에 붙은 KEY=값을 버린 뒤에 순번을 매겨야 프로그램 이름이 첫 칸이 된다.
        .filter(|token| !token.is_empty() && !token.contains('=') && !token.contains("://"))
        .map(base_name)
        .enumerate()
        .filter(|(index, name)| {
            let lower = name.to_ascii_lowercase();
            *index == 0 || SCRIPT_EXTENSIONS.iter().any(|ext| lower.ends_with(ext))
        })
        .map(|(_, name)| name)
        .collect();
    text(&kept.join(" "))
}

/// 실행 파일 이름만. 인자가 `command`에 섞여 있어도 버린다.
fn program(command: &str) -> String {
    let first = base_name(command)
        .split_whitespace()
        .next()
        .unwrap_or_default();
    if first.contains('=') {
        MASK.into()
    } else {
        text(first)
    }
}

/// `scheme://host`만. 경로 · 쿼리 · userinfo에 토큰이 들어갈 수 있다.
fn origin_of(url: &str) -> String {
    let Some((scheme, rest)) = url.split_once("://") else {
        return MASK.into();
    };
    let authority = rest.split(['/', '?', '#']).next().unwrap_or_default();
    let host = authority.rsplit('@').next().unwrap_or_default();
    format!("{scheme}://{host}")
}

fn masked_keys(server: &Value, field: &str) -> Option<String> {
    let map = server.get(field)?.as_object()?;
    let pairs: Vec<String> = map.keys().map(|key| format!("{key}={MASK}")).collect();
    (!pairs.is_empty()).then(|| format!("{field}: {}", pairs.join(", ")))
}

/// MCP 서버 정의 → (요약, 상세). 값은 하나도 옮기지 않는다.
pub fn mcp(server: &Value) -> (String, String) {
    let string = |field| server.get(field).and_then(Value::as_str);
    let summary = if let Some(command) = string("command") {
        format!("stdio · {}", program(command))
    } else if let Some(url) = ["url", "serverUrl", "httpUrl"].into_iter().find_map(string) {
        format!("remote · {}", origin_of(url))
    } else {
        "실행 정보 없음".into()
    };
    let args = server
        .get("args")
        .and_then(Value::as_array)
        .filter(|args| !args.is_empty())
        .map(|args| format!("args: {MASK} ({}개)", args.len()));
    let detail: Vec<String> = args
        .into_iter()
        .chain(
            ["env", "headers", "http_headers"]
                .into_iter()
                .filter_map(|field| masked_keys(server, field)),
        )
        .collect();
    (summary, detail.join("\n"))
}
