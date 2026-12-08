[English](README.en.md) | 한국어

# wisp

Claude Code · Codex · Antigravity의 설정(하네스)을 한 곳에서 관리하는 도구다.

- 각 에이전트의 전역 지시 파일(`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`)에 **WISP 관리 구간**을 쓴다. 구간 밖의 글은 바꾸지 않는다.
- `/evolve`로 새 규칙을 제안받는다. 사용자가 승인한 것만 반영하고, 되돌릴 수 있다.
- 프로필(`~/.wisp/profile`)은 로컬 git 저장소다.
- 명령의 출력 문구는 한국어다.

## 요구 사항

- Windows (개발 · 시험 환경은 Windows 11)
- 64비트 Python 3.11 이상
- git
- Claude Code, Codex, Antigravity 중 1개 이상 (설정 폴더 `~/.claude`, `~/.codex`, `~/.gemini/config`로 찾는다)

## 설치

```powershell
git clone https://github.com/Dawnilove/wisp wisp
cd wisp
.\install.cmd
```

- 바꿀 파일 목록을 먼저 보이고, 승인(`y`)한 뒤에만 쓴다.
- `~/.wisp`를 만들고, 훅과 `evolve` 스킬을 등록하고, 사용자 PATH에 `wisp` 명령을 더한다.
- 마지막에 신호 수집 동의를 묻는다. 동의하지 않으면 수집하지 않는다.
- **설치한 뒤 저장소 폴더를 옮기거나 지우지 않는다.** 훅과 `wisp` 명령이 이 폴더의 코드를 실행한다.
- 저장소 경로에 `% $ " ` !` 글자(와 둥근 큰따옴표)가 있으면 설치하지 않는다.

선택 기능은 `--with` · `--without`으로 켜고 끈다. 예: `.\install.cmd --with reply-guard,agents`

| 이름 | 하는 일 | 기본 |
|---|---|---|
| `codex-rules` | Codex에 확인만 더하는 규칙 4개 ([한계](docs/core/Codex_규칙_한계.md)) | 켬 |
| `reply-guard` | Claude의 마지막 답이 영어 위주면 한국어로 다시 쓰게 한다 | 끔 |
| `compact-handoff` | Claude 컴팩트 뒤에 `HANDOFF.compact.md` 또는 `HANDOFF.md`를 읽게 한다 | 끔 |
| `agents` | 하위 에이전트 정의 파일을 설치한다 | 끔 |

Orca를 쓰면 `--orca` 또는 `--orca-vault <경로>`를 더한다.

## 확인

새 터미널에서 실행한다.

```powershell
wisp doctor
```

문제마다 고치는 명령을 보인다.

## 사용

1. 에이전트에게 `/evolve`를 직접 입력한다. 제안이 대기 목록에 쌓인다.
2. `wisp pending`으로 목록을 본다. `wisp pending --show <ID>`로 미리 본다.
3. 아래 중 1개를 고른다.

| 명령 | 하는 일 |
|---|---|
| `wisp approve <ID>` | 적용하고 커밋한다 |
| `wisp edit <ID>` | 본문을 고친 뒤 승인한다 |
| `wisp reject <ID>` | 지운다 |
| `wisp later <ID> --days 3` | 알림을 미룬다 (1 ~ 30일) |
| `wisp rollback` | 최근 승인 1건을 되돌린다 |

`approve` · `edit` · `reject` · `rollback`은 사람의 확인(터미널의 `y` 또는 확인 창)이 필요하다. 파이프 입력은 받지 않는다.

그 밖: `wisp status` (한 줄 상태), `wisp sync` (관리 구간 다시 쓰기), `wisp cost` (매 턴 고정 비용), `wisp report --weeks 4` (주간 승인 수 · 토큰).

## 팩

```powershell
wisp packs                  # 목록과 설치 상태
wisp packs install <이름>
wisp packs remove <이름>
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
| `humanizer-ko` | 이 저장소 (blader/humanizer의 한국어 판, MIT) | AI 같은 한국어 글 다듬기 |

외부 팩은 고정한 커밋을 내려받는다. 같은 이름의 폴더가 이미 있고 wisp가 만든 것이 아니면 건너뛴다. 같은 버전의 변경 없는 재설치는 생략하며, 재설치 · 제거 때 사용자가 추가하거나 고친 파일(또는 판정할 수 없는 파일)이 있으면 폴더를 통째 `~/.wisp/backup/packs/`로 옮기고 경로를 알린다.

`wisp packs`가 설치하지 않는 선택 플러그인(직접 설치): [agent-guard](packs/agent-guard/README.md), [agent-band](packs/agent-band/README.md), [wisp-band](packs/claude-plugins/wisp-band/README.md).

## 훅과 수집하는 데이터

설치하면 에이전트마다 턴 시작 · 끝 훅 2개를 등록한다. 대기 제안이 있으면 Claude의 턴 시작 때 1줄을 알린다. 선택 훅(`reply-guard`, `compact-handoff`)은 아무것도 저장하지 않는다.

신호는 **동의한 경우에만** 저장한다.

- 저장: 형식 버전, 시각, 에이전트, 종류, 프로젝트 폴더의 salt 해시 8자. 에이전트에 따라 `permission_mode`, `terminationReason`, `executionNum`, 오류 분류 이름
- 저장하지 않음: 대화 원문, 경로, 세션 ID
- 위치: `%LOCALAPPDATA%\wisp\signals` (PC 밖으로 보내지 않는다)
- 보존: 60일. 삭제는 `wisp pending`, `wisp evolve`, `wisp later`, 또는 승인 확정(`approve` · `reject` · `edit`)을 실행할 때 한다

| 하려는 일 | 명령 |
|---|---|
| 수집 멈춤 · 다시 켜기 | `wisp privacy pause` · `wisp privacy resume` |
| 동의 · 거부 | `wisp privacy consent` · `wisp privacy consent --no` |
| 저장한 것 보기 | `wisp privacy show` |
| 수집 데이터 지우기 | `wisp privacy wipe` |
| 선택 훅 끄기 | `wisp init --without reply-guard,compact-handoff` |
| 훅 전부 없애기 | `wisp uninstall` |

## 업데이트 · 제거

```powershell
wisp update       # 받을 커밋을 보이고, 승인하면 fast-forward 뒤 sync
wisp uninstall
```

- `wisp update`가 "스킬을 갱신한다"고 알리면 `wisp init`을 다시 실행한다.
- 팩은 `wisp packs install <이름>`으로 다시 설치해 갱신한다 (사용자가 추가 · 수정한 파일이 있으면 기존 폴더를 통째 `~/.wisp/backup/packs/`로 옮긴다). 스킬 폴더가 다른 드라이브로 가는 정션이라 옮길 수 없으면, 같은 드라이브의 실제 스킬 폴더 옆 `wisp-pack-backup/`으로 옮기고 경로를 알린다.
- `evolve` 스킬, Codex 규칙, 에이전트 정의 파일을 고쳤으면 `wisp init` · `wisp uninstall`이 덮거나 지우기 전에 `~/.wisp/backup/files/`에 사본을 남기고 경로를 알린다.
- `wisp uninstall`은 훅, `evolve` 스킬, 관리 구간, 설치한 팩, `wisp` 명령, PATH 항목, `.wisp-bak` 백업을 지운다. 중간에 실패하면 `wisp` 명령과 PATH 항목을 남긴다. 원인을 고친 뒤 `wisp uninstall`을 다시 실행한다.
- 프로필(`~/.wisp/profile`), 수집 데이터, 백업(`~/.wisp/backup/`, `wisp-pack-backup/`)은 남는다. 데이터를 지우려면 **먼저** `wisp privacy wipe`를 실행한다.

## 알려진 한계

- Windows만 지원한다.
- Codex 훅은 검증하지 않았다. Codex는 훅 신뢰 승인 전에는 훅을 실행하지 않는다.
- 훅 알림은 Claude만 쓴다. 다른 에이전트는 `wisp pending` · `wisp status`로 확인한다.
- 제안은 `/evolve`를 실행해야 생긴다.
- 선택 훅, 에이전트 정의, 선택 플러그인 3개의 실제 에이전트 환경 동작은 확인하지 않았다.
- Codex · Antigravity에서 팩 스킬의 동작은 확인하지 않았다.
- `py` 실행기가 없고 `%LOCALAPPDATA%` · `%USERPROFILE%`로 줄여도 ASCII가 아닌 Python 경로에서는 `wisp.cmd` shim을 만들지 않는다.
- 만료 신호 정리 중에는 새 신호 1건이 기록되지 않을 수 있다.
- 팩 내려받기의 전송량 · 임시 디스크에는 상한이 없다 (크기 검사는 받은 뒤 한다).

## 라이선스

[MIT](LICENSE). 팩이 가져온 남의 코드 · 글은 각 팩 폴더의 `LICENSE` · `NOTICE`를 따른다. 외부 팩은 원본 저장소의 라이선스를 따른다.
