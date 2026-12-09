"""커밋 전 개인정보 가드의 패턴. 순수 함수만 둔다 (값은 돌려주지 않는다)."""
import re
from typing import Iterable, NamedTuple


class Finding(NamedTuple):
    line: int
    kind: str  # "이메일" · "토큰" · "개인키" · "비밀 대입" · "사용자명" · "개인 경로"


# 앞쪽 경계가 없으면 "@" 없는 긴 줄에서 모든 위치를 다시 훑어 제곱 시간이 된다.
_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")
# 문서용 예약 도메인(RFC 2606 · 6761)과 로컬 전용 이름은 실제 사람을 가리키지 않는다.
_SAFE_DOMAIN = re.compile(
    r"(?:.*\.)?(?:example\.(?:com|org|net)|users\.noreply\.github\.com)"
    r"|.*\.(?:example|invalid|test|local|localhost)"
    r"|\d+x\.(?:png|jpe?g|svg|webp)"  # icon@2x.png 같은 파일 이름
    r"|.*\.(?:json|ya?ml|toml|lock)",  # torch@v2.json 같은 파일 이름
    re.IGNORECASE,
)
_SAFE_LOCAL = {"git", "noreply", "no-reply"}  # SSH 주소 · 발신 전용 주소

_TOKEN = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"sk-(?=[A-Za-z_-]{0,200}\d)[A-Za-z0-9_-]{20,}"  # 숫자 없는 CSS 이름(.sk-loading-…) 제외
    r"|sk-ant-[A-Za-z0-9_-]{20,}"  # Anthropic 키는 숫자가 없어도 접두사로 안다
    r"|glpat-[A-Za-z0-9_-]{20,}"
    r"|sk_(?:live|test)_[A-Za-z0-9]{16,}"
    r"|npm_[A-Za-z0-9]{30,}"
    r"|pypi-AgE[A-Za-z0-9_-]{20,}"
    r"|GOCSPX-[A-Za-z0-9_-]{20,}"
    r"|hooks\.slack\.com/services/[A-Za-z0-9]{6,}/[A-Za-z0-9]{6,}/[A-Za-z0-9]{16,}"
    r"|gh[pousr]_[A-Za-z0-9]{30,}"
    r"|github_pat_[A-Za-z0-9_]{30,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{35}"
    r"|ya29\.[0-9A-Za-z_-]{20,}"
    r"|xox[abprs]-[0-9A-Za-z-]{10,}"
    r"|hf_[A-Za-z0-9]{30,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r")"
)
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")
# 따옴표 없는 값은 `.` `(` 가 이어지면 코드 식으로 본다. 배포 접미사(`_PROD` · `_LIVE` 등)만 허용한다.
_ASSIGN = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(api[_-]?key|secret|token|passw(?:or)?d|access[_-]?key|private[_-]?key|credential)"
    r"(?:[_-]?(?:key|id|value)|[_-](?:prod|production|live|test|dev|staging|stage|local|v?\d+))?"
    r"(?![A-Za-z0-9_-])[\"']?\s*[:=]\s*"
    r"(?:[\"']([A-Za-z0-9_+/=.!@#$%^&*-]{8,})[\"']"
    r"|([A-Za-z0-9_+/=!@#$%^&*-]{8,})(?![\w.(\[+/=!@#$%^&*-]))",
    re.IGNORECASE,
)
_FILE_EXT = re.compile(
    r"\.(?:json|ya?ml|toml|txt|md|pem|crt|key|pub|env|cfg|conf|ini|xml|py|js|ts|sh|ps1)$",
    re.IGNORECASE,
)
_BEARER = re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=-]{16,})", re.IGNORECASE)
# `user:pass`의 base64는 숫자가 없을 수 있어 헤더 이름과 함께 볼 때만 잡는다.
_BASIC = re.compile(r"\bAuthorization[\"']?\s*[:=]\s*[\"']?Basic\s+[A-Za-z0-9+/]{8,}", re.IGNORECASE)
_URL_PASSWORD = re.compile(r"://[^:/@\s\"'`<>\[\](){}\\]*:([^/@\s\"'`<>]+)@")
_PLACEHOLDER_PASSWORDS = {"pass", "password", "passwd", "pw", "pwd", "secret", "token", "xxx"}
_HOME_PATH = re.compile(
    r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]+Users"
    r"|(?<![\w.])(?:(?:/mnt)?/[A-Za-z]/Users|/Users|/home))"
    r"[\\/]+([^\\/\s\"'`<>|:*?()\[\]{},;$%.][^\\/\s\"'`<>|:*?()\[\]{},;]*)",
    re.IGNORECASE,
)
# runner: CI 문서의 /home/runner/work는 사람이 아니다.
_PLACEHOLDER_NAMES = {"me", "you", "user", "username", "name", "public", "default", "runner"}
# 흔한 낱말과 같은 계정명은 낱말 검사를 하면 오탐만 난다. 개인 경로 검사는 그대로 동작한다.
_GENERIC_USERS = _PLACEHOLDER_NAMES | {"admin", "administrator", "root"}


# 개인 설정 · 인증 정보라 커밋하면 안 되는 이름 목록. 폴더 이름은 그 아래 전부를 막는다.
# `settings.json`은 흔한 이름이라 넣지 않는다 (개인 것은 `claude-profiles/` 같은 폴더로 걸린다).
_FORBIDDEN_PATH = re.compile(
    r"(?:^|/)(?:"
    r"(?:trustedFolders\.json|oauth_creds\.json|google_accounts\.json|mcp_config\.json"
    r"|cap_sid|installation_id|hooks\.json\.pre-orca"
    r"|config/config\.json|\.claude/settings\.local\.json)$"
    r"|(?:\.sandbox-secrets|agent-hooks|claude-profiles|skill-installs/locks"
    r"|codex-real-home-hooks)(?:/|$)"
    r")",
    re.IGNORECASE,
)


def is_forbidden_path(path: str) -> bool:
    """저장소에 두면 안 되는 비밀 · 식별자 파일 이름인지 본다. `path`는 `/` 구분이다."""
    return _FORBIDDEN_PATH.search(path) is not None


def _is_noise(local: str, domain: str) -> bool:
    # 이진 파일(PNG)의 압축 바이트가 `x@w.rs` 꼴을 만든다. 둘 다 1글자인 실제 주소는 없다고 본다.
    return len(local) == 1 and domain.index(".") == 1


def _is_email(line: str) -> bool:
    for m in _EMAIL.finditer(line):
        local, domain = m.group(0).split("@")[0], m.group(1)
        if (
            local.lower() not in _SAFE_LOCAL
            and not _SAFE_DOMAIN.fullmatch(domain)
            and not _is_noise(local, domain)
            and not line.startswith("(", m.end())  # A@np.linalg.inv(B) 같은 행렬 곱
        ):
            return True
    return False


def _is_mixed(value: str) -> bool:
    # 글자와 숫자가 섞인 값만 비밀로 본다 (식별자 · 설명 문구 제외).
    return bool(re.search(r"[A-Za-z]", value) and re.search(r"\d", value))


def _is_secret_value(key: str, value: str) -> bool:
    if value.startswith(("$", "%")):  # $VAR · %VAR%는 참조다.
        return False
    if "/" in value and _FILE_EXT.search(value):  # 파일 경로는 비밀값이 아니다.
        return False
    if not _is_mixed(value):
        return False
    # 비밀번호는 짧아도 기호가 섞이면 실제 값으로 본다.
    return len(value) >= 16 or (key.lower().startswith("pass") and bool(re.search(r"[!@#$%^&*]", value)))


def _is_secret_assignment(line: str) -> bool:
    return any(_is_secret_value(m.group(1), m.group(2) or m.group(3)) for m in _ASSIGN.finditer(line))


def _is_bearer(line: str) -> bool:
    return any(_is_mixed(m.group(1)) for m in _BEARER.finditer(line))


def _is_url_password(line: str) -> bool:
    return any(
        value.lower() not in _PLACEHOLDER_PASSWORDS
        and not value.startswith(("$", "{", "%", "*"))
        and "…" not in value
        for value in (m.group(1) for m in _URL_PASSWORD.finditer(line))
    )


def _is_home_path(line: str) -> bool:
    return any(m.group(1).lower() not in _PLACEHOLDER_NAMES for m in _HOME_PATH.finditer(line))


def _user_pattern(users: Iterable[str]) -> re.Pattern[str] | None:
    names = {u for u in users if len(u) >= 3 and u.lower() not in _GENERIC_USERS}
    if not names:
        return None
    joined = "|".join(map(re.escape, sorted(names)))
    return re.compile(rf"(?<![A-Za-z0-9])(?:{joined})(?![A-Za-z0-9])", re.IGNORECASE)


def scan(text: str, users: Iterable[str] = ()) -> list[Finding]:
    """텍스트에서 개인정보를 찾는다. `users`는 호출한 쪽이 환경에서 읽은 OS 사용자명이다."""
    user_pattern = _user_pattern(users)
    checks = [
        ("이메일", _is_email),
        ("토큰", _TOKEN.search),
        ("토큰", _is_bearer),
        ("토큰", _BASIC.search),
        ("개인키", _PRIVATE_KEY.search),
        ("비밀 대입", _is_secret_assignment),
        ("비밀 대입", _is_url_password),
        ("개인 경로", _is_home_path),
    ]
    if user_pattern:
        checks.append(("사용자명", user_pattern.search))
    # 같은 종류를 두 검사가 찾으면 한 번만 보고한다.
    return list(dict.fromkeys(
        Finding(number, kind)
        for number, line in enumerate(text.split("\n"), 1)
        for kind, found in checks
        if found(line)
    ))
