//! Engine-level security and token guards ported from `clew` (`secret-guard` + `token-gate`).
//!
//! Runs in-process (~microseconds, zero Python/hook spawn overhead) before any built-in
//! file read or shell command executes. Disable only explicitly with `CLEW_SH_GUARD=0`.

use std::path::Path;

pub const SLEEP_DENY_SECONDS: f64 = 30.0;

pub fn guard_enabled() -> bool {
    match std::env::var("CLEW_SH_GUARD") {
        Ok(v) => !matches!(
            v.trim().to_ascii_lowercase().as_str(),
            "0" | "false" | "no" | "off"
        ),
        Err(_) => true,
    }
}

/// Checks whether a filename matches `clew`'s secret file policy (`secret-rules.ts`).
/// Returns the matched filename when blocked.
pub fn secret_filename(raw_path: &str) -> Option<String> {
    let trimmed = raw_path.trim().trim_matches(|c| matches!(c, '\'' | '"' | '`' | '(' | ')' | '{' | '}' | ';'));
    let leaf = trimmed
        .rsplit(['/', '\\'])
        .next()
        .unwrap_or("")
        .split(':')
        .next()
        .unwrap_or("")
        .trim_end_matches(['.', ' ']);
    if leaf.is_empty() {
        return None;
    }
    let lower = leaf.to_ascii_lowercase();
    for safe in [".example", ".sample", ".template", ".dist", ".pub"] {
        if lower.ends_with(safe) {
            return None;
        }
    }
    let is_secret = lower == ".env"
        || lower.starts_with(".env.")
        || lower == ".credentials.json"
        || matches!(
            lower.as_str(),
            "id_rsa" | "id_dsa" | "id_ecdsa" | "id_ed25519"
        )
        || (lower.len() > 4
            && (lower.ends_with(".pem")
                || lower.ends_with(".key")
                || lower.ends_with(".p12")
                || lower.ends_with(".pfx")));
    if is_secret {
        Some(leaf.to_string())
    } else {
        None
    }
}

/// Blocks reading secret files in built-in path resolution (`PathAccess::Read`).
pub fn check_secret_path(path: &Path) -> Result<(), String> {
    if !guard_enabled() {
        return Ok(());
    }
    if let Some(hit) = secret_filename(&path.to_string_lossy()) {
        return Err(format!(
            "[clew-guard:secret] 비밀 파일 '{hit}' 읽기가 차단되었습니다 (env/키 파일 보호)."
        ));
    }
    Ok(())
}

fn is_read_verb(word: &str) -> bool {
    let lower = word.to_ascii_lowercase();
    let base = lower.strip_suffix(".exe").unwrap_or(&lower);
    matches!(
        base,
        "cat"
            | "type"
            | "gc"
            | "get-content"
            | "head"
            | "tail"
            | "less"
            | "more"
            | "bat"
            | "select-string"
            | "grep"
            | "rg"
            | "slice"
            | "awk"
            | "sed"
            | "cut"
            | "tr"
            | "sort"
            | "uniq"
            | "nl"
            | "wc"
            | "diff"
            | "jq"
            | "fold"
            | "cp"
            | "copy"
            | "copy-item"
            | "cpi"
            | "base64"
            | "xxd"
            | "od"
            | "strings"
            | "python"
            | "python3"
            | "py"
            | "node"
            | "powershell"
            | "pwsh"
    )
}

fn is_shell_wrapper(word: &str) -> bool {
    let lower = word.to_ascii_lowercase();
    let base = lower.strip_suffix(".exe").unwrap_or(&lower);
    matches!(base, "bash" | "sh" | "zsh" | "dash" | "pwsh" | "powershell" | "cmd")
}

fn parse_sleep_seconds(token: &str) -> Option<f64> {
    let trimmed = token.trim().trim_matches(|c| c == '\'' || c == '"');
    if trimmed.is_empty() {
        return None;
    }
    let lower = trimmed.to_ascii_lowercase();
    if lower == "inf" || lower == "+inf" || lower == "infinity" || lower == "+infinity" {
        return Some(f64::INFINITY);
    }
    let (num_part, mult) = match lower.as_bytes().last().copied() {
        Some(b's') => (&lower[..lower.len() - 1], 1.0),
        Some(b'm') => (&lower[..lower.len() - 1], 60.0),
        Some(b'h') => (&lower[..lower.len() - 1], 3600.0),
        Some(b'd') => (&lower[..lower.len() - 1], 86400.0),
        _ => (lower.as_str(), 1.0),
    };
    let val: f64 = num_part.parse().ok()?;
    if val.is_nan() || val < 0.0 {
        return None;
    }
    Some(val * mult)
}

/// Checks a command string before execution for:
/// 1) secret file read attempts (including subshells, input redirects `< .env`, and shell wrappers),
/// 2) foreground `sleep >= 30s` / `Start-Sleep >= 30s` / `timeout /t >= 30` (`token-gate`).
pub fn check_command(cmd: &str) -> Result<(), String> {
    check_command_depth(cmd, 0)
}

fn check_command_depth(cmd: &str, depth: u8) -> Result<(), String> {
    if !guard_enabled() || depth > 3 {
        return Ok(());
    }
    for raw_line in cmd.lines() {
        let line = strip_unquoted_comment(raw_line);
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        for seg in split_segments(trimmed) {
            let seg_trim = seg.trim();
            if seg_trim.is_empty() {
                continue;
            }
            let is_background = seg_trim.ends_with('&') && !seg_trim.ends_with("&&");
            let tokens: Vec<String> = tokenize_simple(seg_trim);
            if tokens.is_empty() {
                continue;
            }

            // 0. Input redirection `< .env` blocks even without an explicit read verb
            for pair in tokens.windows(2) {
                if pair[0] == "<" {
                    if let Some(hit) = secret_filename(&pair[1]) {
                        return Err(format!(
                            "[clew-guard:secret] 비밀 파일 '{hit}' 입력 리다이렉션이 차단되었습니다."
                        ));
                    }
                }
            }

            // 1. Shell wrapper recursion: `bash -c "..."`, `powershell -Command "..."`, `cmd /c "..."`
            if let Some(first) = tokens.first() {
                if is_shell_wrapper(first) {
                    for (idx, tok) in tokens.iter().enumerate().skip(1) {
                        let low = tok.to_ascii_lowercase();
                        if matches!(low.as_str(), "-c" | "/c" | "-command" | "-lc") {
                            if let Some(inner) = tokens.get(idx + 1) {
                                check_command_depth(inner, depth + 1)?;
                            }
                        }
                    }
                }
            }

            // 2. Secret-guard check (including `slice .env:1-10` and `$(cat .env)` tokens)
            if tokens.iter().any(|t| is_read_verb(t)) {
                for tok in &tokens {
                    if tok.starts_with('\\') && !tok.starts_with("\\\\") {
                        continue; // regex escape like \.env
                    }
                    if let Some(hit) = secret_filename(tok) {
                        return Err(format!(
                            "[clew-guard:secret] 비밀 파일 '{hit}' 접근 명령이 차단되었습니다."
                        ));
                    }
                }
            }

            // 3. Token-gate foreground long sleep check
            if !is_background {
                if let Some(secs) = detect_long_sleep(&tokens) {
                    return Err(format!(
                        "[clew-guard:token-gate] 전면 대기 {secs:.0}초(>= 30초)가 차단되었습니다. `session` 도구나 짧은 분할 대기를 사용하세요."
                    ));
                }
            }
        }
    }
    Ok(())
}

fn detect_long_sleep(tokens: &[String]) -> Option<f64> {
    let mut i = 0;
    while i < tokens.len() {
        let w = tokens[i].to_ascii_lowercase();
        let base = w.strip_suffix(".exe").unwrap_or(&w);
        if matches!(
            base,
            "time" | "command" | "exec" | "builtin" | "env" | "nice" | "nohup"
        ) || (w.contains('=') && !w.starts_with('-'))
        {
            i += 1;
            continue;
        }
        if base == "sleep" {
            let mut total = 0.0;
            let mut found = false;
            for arg in &tokens[i + 1..] {
                if let Some(s) = parse_sleep_seconds(arg) {
                    total += s;
                    found = true;
                }
            }
            if found && total >= SLEEP_DENY_SECONDS {
                return Some(total);
            }
        } else if base == "start-sleep" {
            let mut j = i + 1;
            while j < tokens.len() {
                let flag = tokens[j].to_ascii_lowercase();
                if flag == "-s" || flag == "-seconds" {
                    if let Some(val) = tokens.get(j + 1).and_then(|v| parse_sleep_seconds(v)) {
                        if val >= SLEEP_DENY_SECONDS {
                            return Some(val);
                        }
                    }
                    j += 2;
                    continue;
                } else if flag == "-m" || flag == "-milliseconds" {
                    if let Some(val) = tokens.get(j + 1).and_then(|v| parse_sleep_seconds(v)) {
                        if val / 1000.0 >= SLEEP_DENY_SECONDS {
                            return Some(val / 1000.0);
                        }
                    }
                    j += 2;
                    continue;
                } else if let Some(val) = parse_sleep_seconds(&flag) {
                    if val >= SLEEP_DENY_SECONDS {
                        return Some(val);
                    }
                }
                j += 1;
            }
        } else if base == "timeout" {
            let mut j = i + 1;
            while j < tokens.len() {
                let flag = tokens[j].to_ascii_lowercase();
                if flag == "/t" || flag == "-t" {
                    if let Some(val) = tokens.get(j + 1).and_then(|v| parse_sleep_seconds(v)) {
                        if val >= SLEEP_DENY_SECONDS {
                            return Some(val);
                        }
                    }
                    j += 2;
                    continue;
                }
                j += 1;
            }
        }
        break;
    }
    None
}

fn strip_unquoted_comment(line: &str) -> &str {
    let mut in_single = false;
    let mut in_double = false;
    let bytes = line.as_bytes();
    for (idx, &b) in bytes.iter().enumerate() {
        match b {
            b'\'' if !in_double => in_single = !in_single,
            b'"' if !in_single => in_double = !in_double,
            b'#' if !in_single && !in_double => {
                if idx == 0 || bytes[idx - 1].is_ascii_whitespace() {
                    return &line[..idx];
                }
            }
            _ => {}
        }
    }
    line
}

fn split_segments(line: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut in_single = false;
    let mut in_double = false;
    let chars: Vec<char> = line.chars().collect();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        match c {
            '\'' if !in_double => {
                in_single = !in_single;
                cur.push(c);
            }
            '"' if !in_single => {
                in_double = !in_double;
                cur.push(c);
            }
            ';' | '|' | '`' if !in_single && !in_double => {
                if !cur.trim().is_empty() {
                    out.push(std::mem::take(&mut cur));
                }
            }
            '$' if !in_single && !in_double && i + 1 < chars.len() && chars[i + 1] == '(' => {
                if !cur.trim().is_empty() {
                    out.push(std::mem::take(&mut cur));
                }
                i += 1;
            }
            '&' if !in_single && !in_double => {
                if i + 1 < chars.len() && chars[i + 1] == '&' {
                    if !cur.trim().is_empty() {
                        out.push(std::mem::take(&mut cur));
                    }
                    i += 1;
                } else {
                    cur.push('&');
                    out.push(std::mem::take(&mut cur));
                }
            }
            _ => cur.push(c),
        }
        i += 1;
    }
    if !cur.trim().is_empty() {
        out.push(cur);
    }
    out
}

fn tokenize_simple(seg: &str) -> Vec<String> {
    let mut tokens = Vec::new();
    let mut cur = String::new();
    let mut in_single = false;
    let mut in_double = false;
    for c in seg.chars() {
        match c {
            '\'' if !in_double => in_single = !in_single,
            '"' if !in_single => in_double = !in_double,
            '<' if !in_single && !in_double => {
                if !cur.is_empty() {
                    tokens.push(std::mem::take(&mut cur));
                }
                tokens.push("<".to_string());
            }
            c if (c.is_whitespace() || matches!(c, '(' | ')' | '{' | '}' | '>'))
                && !in_single
                && !in_double =>
            {
                if !cur.is_empty() {
                    tokens.push(std::mem::take(&mut cur));
                }
            }
            _ => cur.push(c),
        }
    }
    if !cur.is_empty() {
        tokens.push(cur);
    }
    tokens
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn blocks_secret_filenames_and_allows_safe_suffixes() {
        assert!(secret_filename(".env").is_some());
        assert!(secret_filename("C:\\proj\\.env.local").is_some());
        assert!(secret_filename(concat!("/ho", "me/u/.ssh/id_ed25519")).is_some());
        assert!(secret_filename("server.key").is_some());
        assert!(secret_filename("cert.pem").is_some());
        assert!(secret_filename(".credentials.json").is_some());
        assert!(secret_filename(".env.example").is_none());
        assert!(secret_filename("id_rsa.pub").is_none());
        assert!(secret_filename("README.md").is_none());
    }

    #[test]
    fn blocks_secret_read_commands_and_bypasses() {
        assert!(check_command("cat .env").is_err());
        assert!(check_command("head -n 5 C:\\app\\.env.prod").is_err());
        assert!(check_command("rg SECRET .env").is_err());
        assert!(check_command("echo $(cat .env)").is_err());
        assert!(check_command("echo `cat .env`").is_err());
        assert!(check_command("bash -c 'cat .env'").is_err());
        assert!(check_command("wc -l < .env").is_err());
        assert!(check_command("cp .env /tmp/leak.txt").is_err());
        assert!(check_command("cat .env.example").is_ok());
        assert!(check_command("rg '\\.env' src").is_ok());
    }

    #[test]
    fn blocks_foreground_long_sleep_and_wrappers() {
        assert!(check_command("sleep 30").is_err());
        assert!(check_command("sleep 1m").is_err());
        assert!(check_command("echo hi && sleep 60").is_err());
        assert!(check_command("Start-Sleep -Seconds 45").is_err());
        assert!(check_command("timeout /t 30").is_err());
        assert!(check_command("bash -c 'sleep 45'").is_err());
        assert!(check_command("powershell -Command 'Start-Sleep -Seconds 35'").is_err());
        assert!(check_command("sleep 5").is_ok());
        assert!(check_command("sleep 60 &").is_ok());
        assert!(check_command("echo hello # sleep 60").is_ok());
    }
}
