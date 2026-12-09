[English](README.en.md) | 한국어

# clew (실뭉치)

<p align="center">
  <img src="assets/clew-mascot.jpg" alt="clew (실뭉치)" width="180" />
</p>

Claude Code · Codex · Antigravity의 설정(하네스)을 한 곳에서 관리하는 **진화형 하네스** 도구다.

- **진화형 하네스 (`/evolve` → 사람 승인 → `rollback`)**: 에이전트가 `/evolve`로 새 규칙을 제안하면, 사람이 터미널 `y` 또는 확인 창(`confirm_window`, 파이프 입력 차단)으로 승인한 것만 로컬 git 프로필(`~/.clew/profile`)에 커밋하고 언제든 `clew rollback`으로 되돌린다.
- **비침습 관리 구간 (`<!-- BEGIN CLEW -->` ~ `<!-- END CLEW -->`)**: 각 에이전트의 전역 지시 파일(`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) 안에서 마커 사이만 동기화하고, 구간 밖의 기존 글은 건드리지 않는다.
- **매 턴 고정 토큰 비용 측정 (`clew cost`)**: 에이전트별 관리 구간과 파일 전체는 물론 설치된 스킬 · 에이전트 `description`의 바이트 · 근사 토큰 비용까지 바로 확인(`--detail`로 개별 내역 출력)해 지시 파일 비대화를 막는다.
- CLI 출력 언어 기본값은 한국어이며, `CLEW_LANG=en` 환경변수 또는 `profile.json`의 `"language": "en"`으로 영문 출력으로 전환할 수 있다.

## 동작 흐름

```mermaid
flowchart LR
    A["로컬 신호 수집 (동의 시)"] --> B["/evolve 규칙 제안 (pending/)"]
    B --> C["사람 승인 게이트 (터미널 y / 확인 창, 파이프 차단)"]
    C --> D["~/.clew/profile/ 로컬 git 커밋"]
    D --> E["clew sync (비침습 구간 동기화)"]
    D --> F["clew rollback (최근 승인 되돌리기)"]
    E --> G["clew cost (매 턴 고정 토큰 비용)"]
```

## 요구 사항

- Windows · macOS · Linux (주 개발 · 시험 환경은 Windows 11)
- 64비트 Python 3.11 이상
- git
- Claude Code, Codex, Antigravity 중 1개 이상 (설정 폴더 `~/.claude`, `~/.codex`, `~/.gemini/config`로 찾는다)

## 설치

### 방법 1: 1줄 설치 (`uv` 또는 `pipx`, 권장 — Windows · macOS · Linux)

저장소 폴더를 따로 관리할 필요 없이 설치한다(clone 폴더 이동 · 삭제 제약 없음).

```sh
# uv
uv tool install git+https://github.com/DotoriLab/clew
clew init

# 또는 pipx
pipx install git+https://github.com/DotoriLab/clew
clew init
```

### 방법 2: 저장소 clone 후 설치

```sh
git clone https://github.com/DotoriLab/clew clew
cd clew

# Windows
.\install.cmd

# macOS / Linux
sh install.sh
```

- 바꿀 파일 목록을 먼저 보이고, 승인(`y`)한 뒤에만 쓴다.
- `~/.clew`를 만들고, 훅과 `evolve` 스킬을 등록하며 `~/.clew/bin`을 사용자 PATH에 더한다. (`uv`/`pipx`가 이미 `clew`를 PATH에 두었다면 앞쪽 명령 경고가 보일 수 있다.)
- 마지막에 신호 수집 동의를 묻는다. 동의하지 않으면 수집하지 않는다.
- **clone 방식으로 설치한 뒤에는 저장소 폴더를 옮기거나 지우지 않는다.** 훅과 `clew` 명령이 이 폴더의 코드를 실행한다.
- 저장소 경로에 `% $ " ` !` 글자(와 둥근 큰따옴표)가 있으면 설치하지 않는다.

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
| `verify-gate` | Claude `Stop` 시점에 수정된 `.py` 파일의 구문을 검증하는 선택 훅 | 끔 |
| `agents` | 하위 에이전트 정의 파일을 설치한다 | 끔 |

Orca를 쓰면 `--orca` 또는 `--orca-vault <경로>`를 더한다.

멀티 에이전트 초기 설정이 필요하면 `--main-agent`를 함께 쓴다:

```powershell
clew init --main-agent claude
clew init --main-agent antigravity --role "화면 검증=Codex"
```

- `--main-agent <claude|antigravity|codex>`는 `--orca`를 포함하며, 지정한 메인 에이전트 중심으로 5개 역할 배정표(`orca.roles`)를 자동 작성해 미리 보여 준다.
- 대화형 터미널에서는 미리보기 직후 역할을 세부 조정할 수 있고, `--role "역할=값"`(여러 번 지정 가능)으로 언제든 특정 역할만 덮어쓸 수 있다.

### 에이전트에게 설치를 맡길 때

아래 명령은 **PowerShell에서 실행한다** (Git Bash에서는 `cmd /c`와 `.\install.cmd`가 경로 변환 때문에 동작하지 않는다).

1. 지우거나 옮기지 않을 폴더에 clone한다 (임시 폴더 금지).
2. PowerShell에서 입력을 주지 않고 한 번 실행한다: `cmd /c ".\install.cmd < NUL"`. 바꿀 파일 목록만 보이고 취소(종료 코드 1)되며 아무것도 바뀌지 않는다. 종료 코드 1과 `취소했다` 줄이 보이지 않으면 멈추고 사용자에게 알린다.
3. 그 목록을 사용자에게 보여 주고 동의를 받는다. 동의 없이 다음 단계로 가지 않는다.
4. PowerShell에서 `.\install.cmd --yes`로 설치한다. 2단계에서 다른 옵션(`--orca`, `--with` 등)을 썼으면 같은 옵션을 쓴다.
5. 새 터미널에서 `clew doctor`를 실행한다 (같은 터미널에서는 사용자 PATH가 아직 반영되지 않으므로 PowerShell은 `& "$env:USERPROFILE\.clew\bin\clew.cmd" doctor`, cmd는 `"%USERPROFILE%\.clew\bin\clew.cmd" doctor`를 실행한다).

- `--yes`로 설치하면 수집은 꺼진 채로 남는다. 켜려면 사용자가 직접 `clew privacy consent`를 실행한다 (비대화형 터미널에서는 90초 `clew 수집 동의` 확인 창이 뜨며, 거부는 `clew privacy consent --no`로 기록한다).

## 확인 · 실행 예시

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
선택 파일 agents 꺼짐 · codex-rules 설치됨
claude: 알림 훅 알림 · 훅 알 수 없음 (수집 꺼짐)
codex: 알림 폴백 · 훅 미검증
antigravity: 알림 폴백 · 훅 알 수 없음 (수집 꺼짐)
대기 제안 1건

> clew cost
claude: 관리 구간 6607바이트 ≈ 2099토큰 · 파일 전체 6681바이트 ≈ 2118토큰
codex: 관리 구간 6849바이트 ≈ 2171토큰 · 파일 전체 6887바이트 ≈ 2180토큰
antigravity: 관리 구간 7100바이트 ≈ 2261토큰 · 파일 전체 7138바이트 ≈ 2271토큰
합계 (관리 구간): 약 6531토큰/턴 (근사: ASCII 4자 = 1토큰, 그 밖 1자 = 1토큰)

> clew pending
20261209T093000Z-0b7ab3  add_rule  all  2026-12-09T09:30:00Z  수정 전 관련 테스트 파일 먼저 확인
대기 1건
```

`clew doctor`는 문제 · 경고마다 고치는 명령을 함께 보인다.

## 사용

1. 에이전트에게 `/evolve`를 직접 입력한다. 제안이 대기 목록에 쌓인다.
2. `clew pending`으로 목록을 본다. `clew pending --show <ID>`로 미리 본다.
3. 아래 중 1개를 고른다.

| 명령 | 하는 일 |
|---|---|
| `clew approve <ID>` | 적용하고 커밋한다 |
| `clew edit <ID>` | 본문을 고친 뒤 승인한다 |
| `clew reject <ID>` | 지운다 |
| `clew later <ID> --days 3` | 알림을 미룬다 (1 ~ 30일) |
| `clew rollback` | 최근 승인 1건을 되돌린다 |

`approve` · `edit` · `reject` · `rollback`은 사람의 확인(터미널의 `y` 또는 확인 창)이 필요하다. 파이프 입력은 받지 않는다.

그 밖:
- `clew status`: 한 줄 상태
- `clew sync`: 관리 구간 다시 쓰기
- `clew cost` / `clew cost --detail`: 관리 구간 · 파일 전체와 함께 설치된 스킬 · 에이전트 `description` 바이트 · 근사 토큰을 계측 (`--detail`은 개별 내역 표시)
- `clew report --weeks 4`: 주간 승인 수 · 토큰
- `clew mcp print <카탈로그> [--agent claude|codex|antigravity]`: 표준 `.mcp.json` 카탈로그에서 에이전트별 MCP 설정 조각을 **출력만** 한다(에이전트 설정 파일 읽기 · 쓰기 없음, 평문 토큰 · 개인키 · 비밀 대입 3종 차단). Obsidian 볼트 시맨틱 검색(`tobi/qmd`) 레시피는 [MCP 카탈로그 안내](docs/core/mcp_카탈로그_안내.md)를 참고한다.
- `clew mcp apply <카탈로그> [--agent claude|codex] [--dry-run]`: `.mcp.json` 카탈로그의 비밀값 3종을 검사한 뒤 사람 확인 창 승인 후 공식 CLI(`claude` · `codex`)에 위임 실행한다(에이전트 설정 파일 직접 쓰기 없음; Windows `.cmd` shim은 안전상 자동 실행 대신 수동 명령을 안내한다).
- `clew vault search <질의> [--limit N]` / `clew vault reindex`: Obsidian 볼트(`orca.vault`)의 `wiki` · `project` · `archive` 문서를 읽기 전용 SQLite FTS5 trigram 파생 인덱스로 증분 검색 · 강제 재색인한다(볼트 파일 무변경).
- `clew project add/list/show/remove/path [--cwd <폴더>]`: 팀 Git 저장소를 오염시키지 않고 사용자 로컬 격리 폴더(`projects/<proj-hash-12>/rules/`)에 프로젝트별 모듈형 규칙을 관리한다(`add` · `remove`는 미리보기 · 사람 승인 필요).

## 팩

```powershell
clew packs                                       # 목록과 설치 상태
clew packs install <이름>                        # 매니페스트에 등록된 팩 설치
clew packs install <owner/repo>                  # 임의 GitHub 저장소의 스킬 설치
clew packs install <owner/repo> --path <subpath> # 저장소 안 하위 폴더의 스킬 설치
clew packs remove <이름>
```

| 이름 | 출처 | 하는 일 |
|---|---|---|
| `humanizer` | [blader/humanizer](https://github.com/blader/humanizer) (MIT) | AI 같은 영어 글 다듬기 |
| `improve` | [shadcn/improve](https://github.com/shadcn/improve) (MIT) | 코드베이스 점검과 구현 계획 |
| `nothing-design` | [dominikmartn/nothing-design-skill](https://github.com/dominikmartn/nothing-design-skill) (MIT) | Nothing 스타일 UI |
| `stageshow` | [benjitaylor/skills](https://github.com/benjitaylor/skills) (MIT. 앱 아이콘 · 상표는 제외) | 가짜 제품 UI · 커서 데모 |
| `harvest` | 이 저장소 | Obsidian 방식 노트 정리 |
| `design-clash` | 이 저장소 | 디자인 시안 3개 비교 |
| `prompt-check` | 이 저장소 | 지시 파일의 문구 점검 |
| `refresh` | 이 저장소 | 로드맵 갱신과 세션 정리 |
| `handoff` | 이 저장소 | `HANDOFF.md` 작성 |
| `ship` | 이 저장소 | 커밋 · push 전 점검 |
| `data-iso` | 이 저장소 (일부는 [anatomy](https://github.com/wheresryan22/anatomy), MIT) | 측정 자료의 등각 SVG 그림 |
| `humanizer-ko` | 이 저장소 (`blader/humanizer` · `IsaacEryn/humanizer-ko` · `rkttu/humanizer-ko` 참고, MIT) | AI 같은 한국어 글 다듬기 (32패턴 + SNS 기준) |
| `spec` | 이 저장소 | 코드 작성 전 명세 규율 (목표 · 비목표 · 범위 · 실패 한계 · 검증 명령) |
| `tdd-debug` | 이 저장소 | Red-Green-Refactor TDD와 근본 원인 디버깅 (합리화 방지 표 포함) |
| `recall` | 이 저장소 | 코딩 세션용 Obsidian 볼트 위키 3단계 읽기 전용 조회 |
| `collab-lead` | 이 저장소 | 멀티 에이전트 총괄 조율 절차 (위임 · 지시서 · 동시성 · 멈춤 처리) |
| `paper-report` | 이 저장소 | IEEE Transactions / Science 2단 학술지 양식의 기술 · 연구 보고서(PDF) 조판 |

기본 매니페스트에는 외부 팩 4종과 로컬 스킬 팩 13종(총 17종)이 들어 있다. 외부 팩은 고정한 커밋을 내려받는다. 매니페스트 밖의 임의 GitHub 저장소(`<owner/repo>`, 하위 폴더는 `--path <subpath>`)를 지정하면 원격 최신 커밋 SHA를 먼저 조회해 출처와 SHA를 미리 보이고, 사람이 직접 확인한 뒤(`--yes` 불가, 터미널 `y` 또는 확인 창) 해당 SHA로 고정 설치한다. 같은 이름의 폴더가 이미 있고 clew가 만든 것이 아니면 건너뛴다. 같은 버전의 변경 없는 재설치는 생략하며, 재설치 · 제거(`clew packs remove <이름>`) 때 사용자가 추가하거나 고친 파일(또는 판정할 수 없는 파일)이 있으면 폴더를 통째 `~/.clew/backup/packs/`로 옮기고 경로를 알린다.

`clew packs`가 설치하지 않는 선택 플러그인(직접 설치): [agent-guard](packs/agent-guard/README.md), [agent-band](packs/agent-band/README.md), [clew-band](packs/claude-plugins/clew-band/README.md).

## 훅과 수집하는 데이터

설치하면 에이전트마다 턴 시작 · 끝 훅 2개를 등록한다. 대기 제안이 있으면 Claude의 턴 시작 때 1줄을 알린다. 선택 훅(`reply-guard`, `compact-handoff`, `verify-gate`, `token-gate-*`)은 아무것도 저장하지 않으며, `session-length-*`는 중복 알림 방지용 구간 번호만 임시 폴더에 기록한다(대화 내용은 읽지 않는다).

신호는 **동의한 경우에만** 저장한다.

- 저장: 형식 버전, 시각, 에이전트, 종류, 프로젝트 폴더의 salt 해시 8자. 에이전트에 따라 `permission_mode`, `terminationReason`, `executionNum`, 오류 분류 이름
- 저장하지 않음: 대화 원문, 경로, 세션 ID
- 위치: Windows `%LOCALAPPDATA%\clew\signals`, macOS `~/Library/Application Support/clew/signals`, Linux `~/.local/share/clew/signals` (PC 밖으로 보내지 않는다)
- 보존: 60일. 삭제는 `clew pending`, `clew evolve`, `clew later`, 또는 승인 확정(`approve` · `reject` · `edit`)을 실행할 때 한다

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
# uv / pipx 설치: uv tool upgrade clew 또는 pipx upgrade clew
clew uninstall
```

- `clew update`가 "스킬을 갱신한다"고 알리면 `clew init`을 다시 실행한다.
- `uv` · `pipx` 설치 갱신: `uv tool upgrade clew` (또는 `pipx upgrade clew`) 뒤 `clew sync` (또는 `clew init`)를 실행한다.
- `uv` · `pipx` 설치 제거: 반드시 `clew uninstall`을 먼저 실행해 에이전트 훅 · 관리 구간을 정리한 뒤 `uv tool uninstall clew` (또는 `pipx uninstall clew`)를 실행한다.
- 팩은 `clew packs install <이름>`으로 다시 설치해 갱신한다 (사용자가 추가 · 수정한 파일이 있으면 기존 폴더를 통째 `~/.clew/backup/packs/`로 옮긴다). 스킬 폴더가 다른 드라이브로 가는 정션이라 옮길 수 없으면, 같은 드라이브의 실제 스킬 폴더 옆 `clew-pack-backup/`으로 옮기고 경로를 알린다.
- `evolve` 스킬, Codex 규칙, 에이전트 정의 파일을 고쳤으면 `clew init` · `clew uninstall`이 덮거나 지우기 전에 `~/.clew/backup/files/`에 사본을 남기고 경로를 알린다.
- `clew uninstall`은 훅, `evolve` 스킬, 관리 구간, 설치한 팩, `clew` 명령, PATH 항목, `.clew-bak` 백업을 지운다. 중간에 실패하면 `clew` 명령과 PATH 항목을 남긴다. 원인을 고친 뒤 `clew uninstall`을 다시 실행한다.
- 프로필(`~/.clew/profile`), 수집 데이터, 백업(`~/.clew/backup/`, `clew-pack-backup/`)은 남는다. 데이터를 지우려면 **먼저** `clew privacy wipe`를 실행한다.

## 기존 wisp에서 옮기기

1. **먼저** 옛 설치를 정리한다. **코드를 갱신하기 전에 한다.**
   - A. 옛 판을 아직 실행할 수 있으면 `wisp uninstall`을 실행한다.
   - B. 코드가 이미 `clew`로 바뀌었으면 `git checkout 5727566^`로 옛 판을 되살려 `wisp uninstall`을 실행한 뒤 `git checkout main`으로 돌아온다. 또는 아래 항목을 직접 지운다: 에이전트 설정의 `wisp-hook.py` 훅 항목, `CLAUDE.md` · `AGENTS.md` · `GEMINI.md`의 `<!-- BEGIN WISP -->`~`<!-- END WISP -->`, `~/.codex/rules/wisp.rules`, `<!-- wisp-skill -->`가 든 `evolve` 스킬 폴더, `wisp-agent` 표시가 든 에이전트 정의 파일.
2. `~/.wisp`를 `~/.clew`로 복사한다. `bin\`, `runtime.json`, `wisp.lock`은 복사하지 않는다 (승인한 규칙이 든 `profile\`과 대기 제안 `pending\`이 핵심이다).
3. `%LOCALAPPDATA%\wisp`를 `%LOCALAPPDATA%\clew`로 복사한다 (수집 동의와 신호).
4. uv 또는 pipx로 설치했다면 `uv tool uninstall wisp` 또는 `pipx uninstall wisp`를 실행한다.
5. `clew`를 설치하고 `clew init`, `clew doctor`를 실행한다.
6. `clew privacy resume`을 실행한다 (옛 `wisp uninstall`이 수집을 일시정지로 남기고, 3단계에서 `state.json`이 함께 복사된다).

- 옛 설치가 남아 있으면 `clew init`은 아무것도 쓰지 않고 멈추고, `clew doctor`가 문제로 알린다.
- 옛 승인은 `clew rollback`으로 계속 되돌릴 수 있다.
- 수동 설치한 `wisp-band` 플러그인은 지우고 `clew-band`를 새로 설치한다 (플러그인 이름이 바뀌었다).

## 알려진 한계

- macOS · Linux 크로스플랫폼 설치(`install.sh` · `uv`/`pipx`)와 경로 처리를 지원하지만, 주 실환경 검증은 Windows 11에서 수행했다.
- Codex 훅은 검증하지 않았다. Codex는 훅 신뢰 승인 전에는 훅을 실행하지 않는다.
- 훅 알림은 Claude만 쓴다. 다른 에이전트는 `clew pending` · `clew status`로 확인한다.
- 제안은 `/evolve`를 실행해야 생긴다.
- 선택 훅, 에이전트 정의, 선택 플러그인 3개의 실제 에이전트 환경 동작은 확인하지 않았다.
- Codex · Antigravity에서 팩 스킬의 동작은 확인하지 않았다.
- `py` 실행기가 없고 `%LOCALAPPDATA%` · `%USERPROFILE%`로 줄여도 ASCII가 아닌 Python 경로에서는 `clew.cmd` shim을 만들지 않는다.
- 만료 신호 정리 중에는 새 신호 1건이 기록되지 않을 수 있다.
- 팩 내려받기의 전송량 · 임시 디스크에는 상한이 없다 (크기 검사는 받은 뒤 한다).
- 선택 플러그인의 `secret-guard`는 `Grep`의 `path`가 비밀 파일일 때만 막는다. 폴더 전체 검색이나 `glob`으로 비밀 파일을 고르는 검색은 막지 못한다.

## 라이선스

[MIT](LICENSE). 팩이 가져온 남의 코드 · 글은 각 팩 폴더의 `LICENSE` · `NOTICE`를 따른다. 외부 팩은 원본 저장소의 라이선스를 따른다.
