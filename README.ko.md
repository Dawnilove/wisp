[English](README.md) | 한국어 | [공식 사이트](https://dotorilab.github.io/clew/) | [clew.exe 내려받기 (v1.2.0)](https://github.com/DotoriLab/clew/releases/latest/download/clew.exe)

<p align="center">
  <img src="assets/clew-mascot.jpg" alt="clew (실타래)" width="148" />
</p>

<h1 align="center">clew (실타래) v1.2</h1>

<p align="center">
  Claude Code · Codex · Antigravity의 지시 파일과 훅을 한곳에서 관리하고,<br/>
  사람이 승인한 규칙만 로컬 git에 남기는 진화형 하네스.
</p>

<p align="center">
  <a href="https://github.com/DotoriLab/clew/actions/workflows/ci.yml"><img src="https://github.com/DotoriLab/clew/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/DotoriLab/clew/actions/workflows/pages.yml"><img src="https://github.com/DotoriLab/clew/actions/workflows/pages.yml/badge.svg" alt="Pages" /></a>
  <a href="https://github.com/DotoriLab/clew/releases/latest"><img src="https://img.shields.io/github/v/release/DotoriLab/clew?color=e8b54a" alt="Release" /></a>
</p>

<p align="center">
  <a href="https://dotorilab.github.io/clew/"><b>공식 사이트 (청사진 도감)</b></a> ·
  <a href="https://github.com/DotoriLab/clew/releases/latest/download/clew.exe"><b>clew.exe 내려받기 (Windows)</b></a> ·
  <a href="#빠른-시작"><b>빠른 시작</b></a>
</p>

| 지원 OS | 지원 에이전트 | 런타임 의존성 | 라이선스 |
|:---:|:---:|:---:|:---:|
| Windows · macOS · Linux | Claude Code · Codex · Antigravity | 0개 (Python 3.11+ 표준 라이브러리 · Rust 단일 GUI) | [MIT](LICENSE) |

## 3D 털실 행성계 GUI (`clew.exe`)

흩어진 에이전트 설정(훅, MCP, 스킬, 플러그인)을 한 화면에 펼치는 네이티브 GUI입니다. Rust WebView2와 순수 WebGL2 셰이더로 묶인 단일 실행 파일(약 1.8 MB)이며, 화면에 띄우기 전에 비밀값과 토큰을 `***`로 가립니다.

<p align="center">
  <img src="assets/clew-ui-hero.png" alt="clew-ui 3D 털실 행성계 전체 화면: 황금 털실 항성 주위를 Claude, Codex, Antigravity, 공유 행성과 외부 성운이 공전한다" width="100%" />
</p>

| 행성 285% 확대 (`Claude` 클릭) | 5계층 모듈 구조 (항성 클릭) |
|:---:|:---:|
| <img src="assets/clew-ui-focus.png" alt="Claude 행성 확대 화면" width="100%" /> | <img src="assets/clew-ui-core.png" alt="항성 클릭 시 열리는 L0~L4 5계층 패널" width="100%" /> |

- **항성**: 공유 코어(규칙, 보안 계약, 동기화 엔진). 클릭하면 L0~L4 5계층 모듈 패널이 열립니다.
- **행성 · 위성 · 성운**: Claude, Codex, Antigravity, 공유 행성 주위를 훅·MCP·스킬·플러그인 위성이 돕니다. clew 밖에서 들어온 MCP와 플러그인은 바깥 성운으로 분리해 보여 줍니다.
- **내려받기**: [최신 릴리스 `clew.exe`](https://github.com/DotoriLab/clew/releases/latest/download/clew.exe)를 직접 받거나, Windows에서 `.\install.cmd --with-gui`를 실행하면 CLI 설치와 함께 바탕화면에 자동 배치됩니다.

## 한눈에 보는 구조

<p align="center">
  <img src="assets/clew-architecture.svg" alt="clew 아키텍처: clew 코어가 에이전트 3개와 기능 모듈을 잇는다" width="100%" />
</p>

### 5계층 모듈 구성

| 계층 | 담당 | 내용 |
|:---:|---|---|
| **L0** | 코어 규칙 · 보안 계약 | 협업 · 안전 규칙과 비밀값 `***` 마스킹 불변식 |
| **L1** | CLI · 동기화 · 선택 기능 엔진 | `CLAUDE.md` / `AGENTS.md` / `GEMINI.md` 비침습 배포와 선택 기능 12종 |
| **L2** | 훅 · 가드 모듈 5종 | 위험 명령, 비밀 파일 읽기, `sleep` 폴링 루프 차단 |
| **L3** | 에이전트 행성계 · 스킬 팩 | 에이전트별 스킬 19+종, MCP, 플러그인, 세컨드 브레인 볼트 |
| **L4** | 네이티브 GUI (`clew.exe`) | WebGL2 털실 행성계 시각화 및 목록 토글 관리 |

### 핵심 기능

| 기능 | 대표 명령 | 설명 |
|---|---|---|
| 3D 행성계 GUI | `.\install.cmd --with-gui` · `clew.exe` | 에이전트별 훅 · MCP · 스킬 · 플러그인을 3D 궤도로 보고 바로 켜고 끈다 |
| 규칙 진화 | `/evolve` → `clew approve` · `clew rollback` | 에이전트가 제안하고 사람이 승인한 규칙만 로컬 git에 쌓인다. 언제든 되돌린다 |
| 비침습 동기화 | `clew sync` | 지시 파일의 `<!-- BEGIN CLEW -->` ~ `<!-- END CLEW -->` 구간만 쓴다. 기존 글은 그대로 남긴다 |
| 고속 셸 MCP (`clew-sh`) | `run` · `run_batch` · `session` | `rg`, `fd`, `jq`, `outline`, `fetch`를 프로세스 안에서 실행해 Windows 고아 파이프 멈춤을 없앤다 |
| 멀티 에이전트 배정표 | `clew init --main-agent <claude\|antigravity\|codex>` | 메인 에이전트를 기준으로 역할 5개를 자동 배정한다 |
| 토큰 가시화 | `clew cost --detail` | 매 턴 고정으로 드는 토큰을 지시 파일 · 스킬 설명까지 수치로 본다 |
| 토큰 · 검증 관문 훅 | `clew init --with token-gate-claude,verify-gate` | `sleep` 폴링 루프를 미리 막고, 고친 `.py` 파일의 구문을 사전 점검한다 (`py_compile`) |
| 스킬 팩 · 임의 GitHub 팩 | `clew packs install <이름\|owner/repo>` | 기본 팩과 임의 GitHub 스킬을 40자리 SHA로 고정해 설치한다 |
| 세컨드 브레인 | `clew vault search <질의>` | Obsidian 볼트를 읽기 전용으로 전문 검색한다 (`harvest` ↔ `recall`) |
| MCP 허브 · 프로젝트 규칙 | `clew mcp print` · `clew project add` | MCP 설정은 비밀값을 검사한 뒤 출력 · 위임하고, 프로젝트 규칙은 팀 저장소 밖에 둔다 |

## 빠른 시작

```sh
# uv (권장, 크로스플랫폼)
uv tool install git+https://github.com/DotoriLab/clew
clew init

# 또는 pipx
pipx install git+https://github.com/DotoriLab/clew
clew init
```

Windows에서 저장소를 clone해 CLI와 `clew.exe` GUI를 함께 깔려면:

```cmd
git clone https://github.com/DotoriLab/clew clew
cd clew
.\install.cmd --with-gui
```

새 터미널에서 상태, 매 턴 토큰 비용, 대기 제안을 확인한다.

```powershell
> clew doctor
경고: 동의 기록이 없어 수집하지 않는다
  고치는 명령: clew privacy consent
문제 없음
claude: 훅 설치됨 · 검증됨
codex: 훅 설치됨 · 미검증
  폴백: `clew pending`으로 대기 제안을 확인한다. Codex는 `/hooks`로 훅 신뢰를 승인해야 돈다.
antigravity: 훅 설치됨 · 검증됨
대기 제안 1건

> clew cost
claude: 관리 구간 6607바이트 ≈ 2099토큰 · 파일 전체 6681바이트 ≈ 2118토큰
codex: 관리 구간 6849바이트 ≈ 2171토큰 · 파일 전체 6887바이트 ≈ 2180토큰
antigravity: 관리 구간 7100바이트 ≈ 2261토큰 · 파일 전체 7138바이트 ≈ 2271토큰
합계 (관리 구간): 약 6531토큰/턴
```

`clew doctor`는 문제 · 경고마다 고치는 명령을 함께 보인다.

## 기능별 안내

### 1. 비침습 지시 파일 동기화 · 규칙 진화

<p align="center">
  <img src="assets/clew-workflow.svg" alt="clew 진화 루프: 로컬 신호 → /evolve 제안 → 사람 승인 → 로컬 git 커밋 → sync · rollback · cost" width="100%" />
</p>

1. 에이전트에게 `/evolve`를 입력한다. 제안이 대기 목록(`~/.clew/pending/`)에 쌓인다.
2. `clew pending`으로 목록을 보고, `clew pending --show <ID>`로 미리 본다.
3. 아래 중 하나를 고른다.

| 명령 | 하는 일 |
|---|---|
| `clew approve <ID>` | 적용하고 커밋한다 |
| `clew edit <ID>` | 본문을 고친 뒤 승인한다 |
| `clew reject <ID>` | 지운다 |
| `clew later <ID> --days 3` | 알림을 미룬다 (1 ~ 30일) |
| `clew rollback` | 최근 승인 1건을 되돌린다 |

- `approve` · `edit` · `reject` · `rollback`은 사람의 확인(터미널의 `y` 또는 확인 창 `confirm_window`)이 필요하다. 파이프 입력은 받지 않는다.
- 승인한 규칙은 로컬 git 프로필(`~/.clew/profile`)에 커밋된다.
- `clew sync`는 각 에이전트의 전역 지시 파일(`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`)에서 관리 구간만 다시 쓴다.
- 그 밖: `clew status`(한 줄 상태), `clew report --weeks 4`(주간 승인 수 · 토큰).

### 2. 멀티 에이전트 메인 지정 · 역할 배정표

```powershell
clew init --main-agent claude
clew init --main-agent antigravity --role "화면 검증=Codex"
```

- `--main-agent <claude|antigravity|codex>`는 `--orca`를 포함한다. 메인 에이전트를 기준으로 역할 5개의 배정표(`orca.roles`)를 만들어 미리 보인다.
- 대화형 터미널에서는 미리보기 직후 역할을 조정한다. `--role "역할=값"`(여러 번 지정 가능)으로 특정 역할만 덮어쓴다.

`--main-agent claude`이고 에이전트 3개가 모두 설치된 경우의 배정표:

| 역할 | 배정 |
|---|---|
| 총괄 | Claude |
| 설계 · 조사 | Claude → Antigravity |
| 구현 | Claude → Codex |
| 리뷰 · 통합 검증 | Antigravity 또는 Codex (구현자 외) |
| 화면 검증 | Antigravity |

### 3. 토큰 가시화 · 제어 관문

```powershell
clew cost            # 에이전트별 관리 구간 · 파일 전체의 바이트와 근사 토큰
clew cost --detail   # 설치된 스킬 · 에이전트 description의 개별 내역까지
```

- `clew cost`는 현재 폴더에서 `project-rules` 훅이 넣는 승인 규칙의 토큰도 따로 합산해 보인다.
- 토큰 수는 근사치다 (ASCII 4자 = 1토큰, 그 밖 1자 = 1토큰). 한국어는 실제 BPE 토크나이저(`tiktoken cl100k_base` 기준)보다 약 20% 낮게 나올 수 있다.

선택 기능은 `--with` · `--without`으로 켜고 끈다. 예: `clew init --with reply-guard,agents` (또는 `.\install.cmd --with reply-guard,agents`)

| 이름 | 하는 일 | 기본 |
|---|---|---|
| `codex-rules` | Codex에 확인만 더하는 규칙 4개 ([한계](docs/core/Codex_규칙_한계.md)) | 켬 |
| `reply-guard` | Claude의 마지막 답이 영어 위주면 한국어로 다시 쓰게 한다 | 끔 |
| `compact-handoff` | Claude 컴팩트 뒤에 `HANDOFF.compact.md` 또는 `HANDOFF.md`를 읽게 한다 | 끔 |
| `token-gate-claude` | `sleep` 폴링 루프 · 금지된 워커 모델 호출을 사전 차단하는 토큰 관문 훅 (Claude) | 끔 |
| `token-gate-codex` | `sleep` 폴링 루프 · 금지된 워커 모델 호출을 사전 차단하는 토큰 관문 훅 (Codex) | 끔 |
| `token-gate-antigravity` | `sleep` 폴링 루프 · 금지된 워커 모델 호출을 사전 차단하는 토큰 관문 훅 (Antigravity, **미검증**) | 끔 |
| `session-length-claude` | 대화 기록이 1.5MB를 넘으면 컴팩트 · 새 세션을 안내하는 세션 길이 알림 훅 (Claude) | 끔 |
| `session-length-codex` | 대화 기록이 1.5MB를 넘으면 컴팩트 · 새 세션을 안내하는 세션 길이 알림 훅 (Codex) | 끔 |
| `verify-gate` | Claude `Stop` 시점에 수정한 `.py` 파일의 구문을 사전 점검한다 (`py_compile`, 앞 20개, 넘으면 경고 1줄). 시험은 실행하지 않는다 | 끔 |
| `project-rules` | Claude 세션 시작(`SessionStart`) 때 현재 프로젝트의 `clew project` 규칙을 넣어 준다 | 끔 |
| `clew-sh` | 고속 POSIX 셸 MCP(`run` · `run_batch` · `session`)를 등록해 Windows 고아 파이프 멈춤을 막는다 | 끔 |
| `agents` | 하위 에이전트 정의 파일을 설치한다 | 끔 |

### 4. 스킬 팩 · 임의 GitHub 팩 설치

```powershell
clew packs                                       # 목록과 설치 상태
clew packs install <이름>                        # 매니페스트에 등록된 팩 설치
clew packs install <owner/repo>                  # 임의 GitHub 저장소의 스킬 설치
clew packs install <owner/repo> --path <subpath> # 저장소 안 하위 폴더의 스킬 설치
clew packs remove <이름>
```

| 구분 | 팩 이름 | 하는 일 |
|---|---|---|
| 검증 · 공학 | `assay` · `stem` · `anvil` · `ship` · `wire` | 논문 출처 · 철회 대조(H1~H7), SI 차원 · 단위 검증, 실패 테스트 우선 TDD, 푸시 전 점검, STM32 배선 검사 |
| 설계 · 시각 | `blueprint` · `spec` · `clash` · `anatomy` · `folio` · `stageshow` | 4대 지배력 아키텍처 계약, 구현 전 스펙, 3시안 경쟁, 등각 SVG·WebGL·3D 기술 도면, 학술 PDF 조판, 제품 UI 데모 |
| 협업 · 인계 | `maestro` · `handoff` · `refresh` | 멀티 에이전트 총괄 조율, 증거 기반 인계(`HANDOFF.md`), 로드맵 갱신 · 병렬 재개 |
| 지식 · 문체 | `recall` · `harvest` · `graphify` · `comb` · `tone` | Obsidian 볼트 3단계 조회 · 수확, 지식 그래프, 지시 파일 문구 점검, 한국어 글투 다듬기 |
| 외부 팩 | `humanizer` · `improve` · `nothing-design` | 영어 글투 다듬기, 코드베이스 감사 계획, Nothing 스타일 UI (고정 커밋 설치) |

- 매니페스트 밖의 임의 GitHub 저장소(`<owner/repo>`, 하위 폴더는 `--path <subpath>`)는 원격 최신 커밋의 40자리 SHA를 먼저 조회해 출처와 SHA를 미리 보인다. 사람이 직접 확인한 뒤(`--yes` 불가, 터미널 `y` 또는 확인 창) 그 SHA로 고정 설치한다.
- 같은 이름의 폴더가 이미 있고 clew가 만든 것이 아니면 건너뛴다. 같은 버전의 변경 없는 재설치는 생략한다.
- 재설치 · 제거 때 사용자가 추가하거나 고친 파일이 있으면 폴더를 통째 `~/.clew/backup/packs/`로 옮기고 경로를 알린다.

`clew packs`가 설치하지 않는 선택 플러그인(직접 설치): [agent-guard](packs/agent-guard/README.md), [agent-band](packs/agent-band/README.md), [clew-band](packs/claude-plugins/clew-band/README.md).

### 5. 세컨드 브레인 양방향 지식 루프

| 방향 | 도구 | 하는 일 |
|---|---|---|
| 쓰기 (세션 → 볼트) | `harvest` 팩 | 세션에서 얻은 지식을 Obsidian 방식 노트로 정리한다 |
| 읽기 (볼트 → 세션) | `recall` 팩 | 볼트 위키를 3단계로 읽기 전용 조회한다 |
| 전문 검색 | `clew vault search <질의> [--limit N] [--no-sync]` | `wiki` · `project` · `archive` 문서를 SQLite FTS5 `trigram` 파생 인덱스로 증분 검색한다 |
| 재색인 | `clew vault reindex` | 인덱스를 강제로 다시 만든다 (볼트 파일은 바꾸지 않는다) |
| 의미 검색 | `tobi/qmd` MCP | [MCP 카탈로그 안내](docs/core/mcp_카탈로그_안내.md)의 레시피로 연결한다 |

볼트 경로는 `clew init --orca-vault <경로>`로 정한다 (`orca.vault`).

### 6. MCP 허브 · 프로젝트별 격리 규칙

```powershell
clew mcp print .mcp.json --agent codex
clew mcp apply .mcp.json --agent claude --dry-run
clew mcp remove .mcp.json --agent claude
clew project add test-first "수정 전에 관련 테스트를 먼저 읽는다"
clew project list
```

- `clew mcp print` / `apply` / `remove`: 평문 토큰 · 개인키 · 비밀 대입 3종을 먼저 차단하고, 에이전트 설정 파일을 직접 덮어쓰지 않고 공식 CLI(`claude` · `codex`)에 위임한다.
- `clew project`: 프로젝트별 모듈형 규칙을 사용자 로컬 격리 폴더(`projects/<proj-hash-12>/rules/`)에 둔다. 팀 Git 저장소에는 파일이 생기지 않는다.

### 7. 크로스플랫폼 · 영문 CLI

| 항목 | 내용 |
|---|---|
| OS | Windows (`install.cmd`) · macOS · Linux (`sh install.sh`), 또는 `uv` · `pipx` |
| 수집 신호 위치 | Windows `%LOCALAPPDATA%\clew\signals`, macOS `~/Library/Application Support/clew/signals`, Linux `~/.local/share/clew/signals` |
| CLI 출력 언어 | 기본은 한국어다. `CLEW_LANG=en` 환경변수 또는 `profile.json`의 `"language": "en"`으로 영문 출력으로 바꾼다 |

## 설치

### 요구 사항

- Windows · macOS · Linux (주 개발 · 시험 환경은 Windows 11)
- 64비트 Python 3.11 이상
- git
- Claude Code, Codex, Antigravity 중 1개 이상 (`~/.claude`, `~/.codex`, `~/.gemini/config`로 탐지)

### 방법 1: 1줄 설치 (`uv` 또는 `pipx`, 권장)

[빠른 시작](#빠른-시작)의 명령을 쓴다. 저장소 폴더를 따로 관리할 필요가 없다.

### 방법 2: 저장소 clone 후 설치

```sh
git clone https://github.com/DotoriLab/clew clew
cd clew

# Windows (CLI만)
.\install.cmd

# Windows (CLI + 바탕화면에 clew.exe 내려받기)
.\install.cmd --with-gui

# macOS / Linux
sh install.sh
```

- 바꿀 파일 목록을 먼저 보이고, 승인(`y`)한 뒤에만 쓴다.
- `~/.clew`를 만들고, 훅과 `evolve` 스킬을 등록하며 `~/.clew/bin`을 사용자 PATH에 더한다.
- 마지막에 신호 수집 동의를 묻는다. 동의하지 않으면 수집하지 않는다.
- **clone 방식으로 설치한 뒤에는 저장소 폴더를 옮기거나 지우지 않는다.** 훅과 `clew` 명령이 이 폴더의 코드를 실행한다.
- 저장소 경로에 `` % $ " ` ! `` 글자(와 둥근 큰따옴표)가 있으면 설치하지 않는다.

### 에이전트에게 설치를 맡길 때

아래 명령은 **PowerShell에서 실행한다** (Git Bash에서는 `cmd /c`와 `.\install.cmd`가 경로 변환 때문에 동작하지 않는다).

1. 지우거나 옮기지 않을 폴더에 clone한다 (임시 폴더 금지).
2. PowerShell에서 입력을 주지 않고 한 번 실행한다: `cmd /c ".\install.cmd < NUL"`. 바꿀 파일 목록만 보이고 취소(종료 코드 1)되며 아무것도 바뀌지 않는다.
3. 그 목록을 사용자에게 보여 주고 동의를 받는다. 동의 없이 다음 단계로 가지 않는다.
4. PowerShell에서 `.\install.cmd --yes`로 설치한다 (`--with-gui`, `--orca`, `--with` 등 같은 옵션 유지).
5. 새 터미널에서 `clew doctor`를 실행한다.

## 훅과 수집하는 데이터

설치하면 에이전트마다 턴 시작 · 끝 훅 2개를 등록한다. 대기 제안이 있으면 Claude의 턴 시작 때 1줄을 알린다.

신호는 **동의한 경우에만** 저장한다.

- 저장: 형식 버전, 시각, 에이전트, 종류, 프로젝트 폴더의 salt 해시 8자. 에이전트에 따라 `permission_mode`, `terminationReason`, `executionNum`, 오류 분류 이름
- 저장하지 않음: 대화 원문, 경로, 세션 ID
- 보존: 60일 (로컬에만 저장하며 PC 밖으로 보내지 않는다)

| 하려는 일 | 명령 |
|---|---|
| 수집 멈춤 · 다시 켜기 | `clew privacy pause` · `clew privacy resume` |
| 동의 · 거부 | `clew privacy consent` · `clew privacy consent --no` |
| 저장한 것 보기 | `clew privacy show` |
| 수집 데이터 지우기 | `clew privacy wipe` |
| 선택 훅 끄기 | `clew init --without reply-guard,compact-handoff` |
| 훅 전부 없애기 | `clew uninstall` |

## 업데이트 · 제거

```powershell
clew update       # clone 설치: 받을 커밋을 보이고, 승인하면 fast-forward 뒤 sync
clew uninstall
```

- `uv` · `pipx` 설치 갱신: `uv tool upgrade clew` (또는 `pipx upgrade clew`) 뒤 `clew sync` (또는 `clew init`)를 실행한다.
- `uv` · `pipx` 설치 제거: 반드시 `clew uninstall`을 먼저 실행해 에이전트 훅 · 관리 구간을 정리한 뒤 `uv tool uninstall clew` (또는 `pipx uninstall clew`)를 실행한다.
- 프로필(`~/.clew/profile`), 수집 데이터, 백업(`~/.clew/backup/`)은 남는다. 데이터를 지우려면 **먼저** `clew privacy wipe`를 실행한다.

## 기존 wisp에서 옮기기

1. **먼저** 옛 설치를 정리한다 (`wisp uninstall`). 이미 코드가 `clew`로 바뀌었다면 `git checkout 5727566^`로 되살려 정리한 뒤 `git checkout main`으로 돌아온다.
2. `~/.wisp`를 `~/.clew`로 복사한다 (`bin\`, `runtime.json`, `wisp.lock` 제외).
3. `%LOCALAPPDATA%\wisp`를 `%LOCALAPPDATA%\clew`로 복사한다.
4. `clew`를 설치하고 `clew init`, `clew doctor`, `clew privacy resume`을 실행한다.

## 알려진 한계

- macOS · Linux 크로스플랫폼 설치와 경로 처리를 지원하지만, 주 실환경 검증은 Windows 11에서 수행했다.
- `clew.exe` GUI 바이너리는 Windows WebView2 전용이다.
- Codex 훅은 검증하지 않았다. Codex는 훅 신뢰 승인 전에는 훅을 실행하지 않는다.
- 훅 알림은 Claude만 쓴다. 다른 에이전트는 `clew pending` · `clew status`로 확인한다.
- 제안은 `/evolve`를 실행해야 생긴다.
- 선택 훅, 에이전트 정의, 선택 플러그인 3개의 실제 에이전트 환경 동작과 Codex · Antigravity의 팩 스킬 동작은 확인하지 않았다.
- 선택 플러그인의 `secret-guard`는 `Grep`의 `path`가 비밀 파일일 때만 막는다.

## 라이선스

[MIT](LICENSE). 팩이 가져온 남의 코드 · 글은 각 팩 폴더의 `LICENSE` · `NOTICE`를 따른다. 외부 팩은 원본 저장소의 라이선스를 따른다.
