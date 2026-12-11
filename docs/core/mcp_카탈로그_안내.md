# MCP 카탈로그 안내 (`clew mcp print` · `apply` · `remove`)

`clew mcp`는 표준 `.mcp.json` 카탈로그 1개를 읽어 Claude Code · Codex · Antigravity용 MCP 설정을 다룬다. `print`는 설정 조각을 **화면에 출력만** 한다. `apply` · `remove`는 사람 승인 뒤에 에이전트 **공식 CLI에 위임**한다.

## 1. 안전 원칙

1. **설정 파일 직접 편집 0곳**: `clew`는 `~/.claude.json`, `~/.codex/config.toml`, Antigravity `mcp_config.json` 등 에이전트 설정 파일을 직접 읽거나 쓰지 않는다. 등록 · 해제는 공식 CLI(`claude` · `codex`)가 한다.
2. **상태 없음**: `~/.clew/profile/` 아래에 MCP 상태를 저장하지 않는다. 인자로 넘긴 `.mcp.json` 파일만 읽는다.
3. **하위 명령 3개 (`print` · `apply` · `remove`)**: `print`는 출력만 한다. `apply`(등록) · `remove`(해제)는 실행할 공식 CLI 명령을 먼저 보이고, 사람 확인 창(`confirm_human`)의 승인을 받은 뒤에만 실행한다. 승인하지 않으면 아무 명령도 실행하지 않는다. 두 명령 모두 `--dry-run`이면 명령만 출력한다. Antigravity는 공식 CLI가 없어 `print` 조각을 사람이 직접 반영한다.
4. **비밀값 3종 차단**: 출력 · 실행 전에 카탈로그 원문에서 `토큰` · `개인키` · `비밀 대입` 3종을 검사한다. 평문 비밀값이 있으면 중단한다(exit 1). `command` · `args`의 로컬 경로는 정상 입력으로 허용한다.

## 2. 사용법

```powershell
# 3개 에이전트 조각을 모두 출력
clew mcp print path\to\.mcp.json

# 특정 에이전트 조각만 출력 (claude | codex | antigravity)
clew mcp print path\to\.mcp.json --agent codex

# 사람 승인 뒤 공식 CLI(claude · codex)로 등록 · 해제
clew mcp apply path\to\.mcp.json --agent claude --dry-run
clew mcp apply path\to\.mcp.json --agent claude
clew mcp remove path\to\.mcp.json --agent claude
```

### 카탈로그 형식 (`.mcp.json`)

Claude Code 프로젝트 범위 표준 모양(`{"mcpServers": {...}}`)을 그대로 쓴다. 비밀값은 반드시 `${ENV_VAR}` 같은 환경변수 참조로 적는다.

```json
{
  "mcpServers": {
    "example-stdio": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "<WORKSPACE_PATH>"],
      "env": {
        "EXAMPLE_API_KEY": "${EXAMPLE_API_KEY}"
      }
    },
    "example-http": {
      "type": "http",
      "url": "https://mcp.example.com/mcp",
      "headers": {
        "Authorization": "Bearer ${EXAMPLE_TOKEN}"
      }
    }
  }
}
```

### 에이전트별 적용 시 주의

- **Claude Code**: 프로젝트 루트의 `.mcp.json`에 그대로 둘 수 있으며 `${ENV_VAR}` 환경변수 참조를 지원한다.
- **Codex**: 출력된 `[mcp_servers.<이름>]` TOML 조각을 `~/.codex/config.toml`에 직접 붙여 넣는다. `env` 표에 비밀값을 평문으로 적으면 설정 파일에 그대로 남으므로 평문 저장에 주의한다.
- **Antigravity**: 출력된 `mcpServers` JSON 조각을 MCP 설정에 반영한다. 환경변수 참조 치환 여부는 버전에 따라 다를 수 있으므로 평문 비밀값 저장에 주의한다.

---

## 3. 예시 카탈로그: `tobi/qmd` 볼트 시맨틱 검색 (Stage C)

Obsidian 세컨드 브레인 볼트(`orca.vault`)의 마크다운 노트(`wiki/*.md` 등)가 수백 개 이상으로 커졌을 때, `tobi/qmd`(로컬 BM25 + 벡터 + GGUF 리랭커)를 MCP 서버로 연결해 의미 기반 검색을 가속하는 레시피다.

- **원본 보존**: 마크다운 정본(`harvest`로 컴파일한 `wiki/*.md`)은 100% 읽기 전용으로 유지된다.
- **파생 인덱스**: `qmd`가 만드는 검색 인덱스는 언제든 지우고 다시 만들 수 있는 로컬 파생 캐시다.

### 3.1 사전 준비 (1회)

`<VAULT_PATH>`를 본인 볼트 폴더 경로로 바꿔 컬렉션을 등록하고 로컬 인덱스를 만든다.

```powershell
# qmd 설치 후 볼트 컬렉션 등록 및 임베딩 생성
qmd collection add "<VAULT_PATH>" --name vault
qmd embed
```

### 3.2 `.mcp.json` 예시 카탈로그 (`qmd-vault.mcp.json`)

개인 경로 대신 `<VAULT_PATH>` 자리표시를 둔 템플릿이다. 로컬에서만 복사해 `<VAULT_PATH>`를 채워 쓰고, 개인 경로가 들어간 파일은 공개 저장소에 커밋하지 않는다.

```json
{
  "mcpServers": {
    "qmd-vault": {
      "command": "qmd",
      "args": ["mcp"],
      "cwd": "<VAULT_PATH>",
      "env": {
        "QMD_COLLECTION": "vault"
      }
    }
  }
}
```

### 3.3 에이전트별 설정 조각 출력

```powershell
clew mcp print qmd-vault.mcp.json
clew mcp print qmd-vault.mcp.json --agent codex
```

출력된 조각을 검토한 뒤 사용하는 에이전트 설정에 직접 반영한다.

---

## 4. 예시 카탈로그: `clew-sh` Windows 고속 셸 MCP (`fastsh` 맞춤형 개조판)

Windows 환경에서 매 도구 호출마다 PowerShell 프로세스를 새로 띄우는 지연(~100–150 ms)과 고아 파이프 멈춤(25–60 s)을 없애고, `clew`의 `secret-guard` · `token-gate`를 엔진 내부에 통합한 경량 Rust MCP 서버다.

### 4.1 빌드 (1회)

```powershell
Set-Location tools\clew-sh
cargo build --release --locked
```

생성된 `tools\clew-sh\target\release\clew-sh.exe` 경로를 `docs\core\clew-sh.mcp.json`의 `<CLEW_SH_EXE>`에 채운 로컬 사본을 만든다.

### 4.2 전역 MCP 적용 및 초압축 규칙 활성화

```powershell
# 3개 에이전트(Claude · Codex · Antigravity) 설정 조각 출력
clew mcp print clew-sh.local.mcp.json

# 사람 승인 뒤 공식 CLI로 적용 (Claude · Codex)
clew mcp apply clew-sh.local.mcp.json --agent claude
clew mcp apply clew-sh.local.mcp.json --agent codex

# 관리 구간에 초압축 clew-sh 사용 규칙 5줄 반영
clew init --with clew-sh
```
