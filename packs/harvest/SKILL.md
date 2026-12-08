---
name: harvest
description: >-
  Run a second-brain harvest pipeline on an Obsidian-style vault: read-only
  sync of Orca projects into project/, triage inbox/, distill verified
  knowledge from finished project/ and output/ notes into wiki/, archive
  finished projects, lint the vault, and update _index.md and _log.md. Use when
  the user asks to harvest, sync Orca projects into the vault, triage inbox
  notes, extract wiki knowledge, or lint the vault.
---

# Harvest — 세컨드 브레인 수확 · 오르카 프로젝트 동기화

이 스킬은 옵시디언 볼트에서 아래 파이프라인을 실행한다.
오르카 프로젝트 읽기 전용 동기화 → inbox 분류 → 완료 결과물에서 wiki 추출 → archive 정리 → lint 점검 → `_index.md` · `_log.md` 갱신.

## 전제

- 현재 작업 폴더가 볼트 루트다. 이 문서의 모든 경로는 볼트 루트 기준이다.
- 볼트 루트의 규칙 파일(`CLAUDE.md` · `AGENTS.md` 등, 있는 것)이 이 문서보다 앞선다. 충돌하면 규칙 파일을 따른다.
- 볼트 구조가 아래 "필요한 볼트 구조"와 다르면 멈추고 사용자에게 알린다. 폴더를 임의로 만들지 않는다.

## 기본 원칙

- **제안 후 승인 (Proposal-First)**: 사용자가 즉시 적용을 말하지 않는 한(예: "바로 적용", `--apply`), 파일을 만들거나 옮기거나 지우기 전에 변경 계획을 표로 보고하고 승인을 받는다.
- **외부 프로젝트 읽기 전용**: 볼트 밖의 오르카 프로젝트 폴더는 읽기만 한다. 파일을 만들거나 고치거나 지우지 않는다. 상태를 바꾸는 Git 명령도 쓰지 않는다.
- **삭제 보호**: 즉시 적용을 요청받아도 파일 삭제는 별도로 사용자 확인을 받는다.
- **엄격한 Wiki 게이트**: `inbox/`의 미검증 메모와 외부 프로젝트의 미완성 작업은 `wiki/`로 직행시키지 않는다. `wiki/`는 완료 · 검증된 `project/` · `output/`에서만 추출한다.

## 범위 정하기

사용자가 범위를 말하면 그것을 쓴다. 말하지 않으면 `all`이다.

| 범위 | 실행하는 단계 |
| :--- | :--- |
| `all` (기본) | 단계 1 ~ 7 전체 |
| `sync` | 단계 2, 6, 7 |
| `inbox` | 단계 3, 6, 7 |
| `wiki` | 단계 4, 5, 6, 7 |
| `lint` | 단계 6의 점검과 수정 제안만 |

단계 1(사전 로드)은 모든 범위에서 먼저 한다.

## 필요한 볼트 구조

### 폴더

| 폴더 | 용도 |
| :--- | :--- |
| `inbox/` | 분류 전 원자료 · 임시 메모 |
| `project/` | 진행 중인 프로젝트. 프로젝트당 파일 1개 (하위 폴더 없음) |
| `output/` | 발행된 결과물 |
| `wiki/` | 검증된 지식. 주제당 원자적 문서 1개 |
| `archive/` | 끝났거나 중단된 프로젝트 |
| `_templates/` | `project.md` · `wiki.md` 템플릿 (읽기만 한다. lint 대상 아님) |

- 루트와 각 폴더(`inbox/` `project/` `output/` `wiki/` `archive/`)에 `_index.md`(파일 목록 표)가 있다.
- 루트에 `_log.md`(실행 이력, 아래로 계속 추가)가 있다.

### 프론트매터 필드

| 위치 | 필드 | 뜻 |
| :--- | :--- | :--- |
| `project/` | `status` | `active` · `done` · `dropped` |
| `project/` | `updated` | 마지막 갱신 날짜 (`YYYY-MM-DD`) |
| `project/` | `orca_repo` | 이 노트가 대응하는 오르카 프로젝트 이름 |
| `project/` | `last_synced_commit` | 마지막으로 동기화한 커밋 SHA |
| `output/` | `harvested` | `true` · `false`. wiki 추출이 끝났는지 |
| `wiki/` | `category` · `sources` | 분류와 출처 |

- `project/` 노트에는 `## 오르카 현황 (Orca Sync)` · `## 작업 로그` · `## 참고 자료 & 링크` 절을 둔다.
- `wiki/` 노트 끝에는 양방향 링크용 `## 관련 노트` 절을 둔다.
- YAML 안의 `[[wikilink]]`는 반드시 따옴표로 감싼다. 예: `"[[archive/foo]]"`.
- 템플릿이 없거나 필드가 다르면 가진 템플릿을 따르고, 보고에 차이를 쓴다.

## 실행 단계

### 1. 사전 로드

볼트 루트의 규칙 파일, 루트 `_index.md`, 각 폴더의 `_index.md`를 먼저 읽는다.

### 2. 오르카 프로젝트 동기화 스캔 (`sync`, 읽기 전용)

볼트 자신의 Orca 프로젝트를 제외한, 오르카에 등록된 모든 외부 프로젝트를 스캔한다.

1. Orca CLI의 `repo list --json`과 `worktree list --json`으로 등록 프로젝트와 활성 워크트리를 얻는다. CLI 실행 파일 경로를 알려 주는 환경 변수가 있으면 그것을 쓰고, 없으면 `PATH`의 `orca`를 쓴다.
2. **Orca CLI가 없거나 실행되지 않으면 이 단계를 건너뛰고, 건너뛴 사실과 이유를 보고에 쓴다.** 나머지 단계는 계속한다.
3. 각 외부 프로젝트에서 아래만 수집한다. 수정은 하지 않는다.
   - `git` 프로젝트: 현재 브랜치, 최신 커밋 SHA, 최근 커밋 목록(`last_synced_commit` 이후 전부, 최초 동기화는 최근 5 ~ 10건), 변경 중인 파일 수(`git status -s`), README · 주요 문서 요약, 릴리즈 · 태그 여부
   - `folder` 프로젝트: 최상위 폴더 · 파일 구성, 최근 수정한 주요 파일 상위 10건
4. 볼트의 `project/` · `archive/` 노트(`orca_repo` 일치)와 비교한다.
   - **신규 프로젝트**: `project/<프로젝트명>.md`가 없으면 `_templates/project.md` 기반 생성을 제안한다.
   - **변경 있음**: `last_synced_commit`이 다르거나 폴더에 새 수정이 있으면 `## 오르카 현황 (Orca Sync)` · `## 작업 로그`의 증분 갱신을 제안한다.
   - **완료 · 배포 감지**: 태그 · 릴리즈 · 최종 보고서 · 배포 완료 커밋이 있으면 `output/` 등록 또는 `wiki/` 수확 후보로 따로 표시한다.
   - **변경 없음**: 건너뛰고 요약 표에 `변경 없음`으로 쓴다.

### 3. Inbox 트리아지 (`inbox/`)

`inbox/`의 `_index.md`를 뺀 모든 파일에 아래 4가지 중 1개를 제안한다.

1. **기존 프로젝트 병합**: 관련 `project/<프로젝트명>.md`의 `## 참고 자료 & 링크` 또는 `## 작업 로그`에 통합하고 원본 처리를 제안한다.
2. **새 프로젝트 승격**: 목표가 분명하고 예상 `output/`이 보이면 `_templates/project.md` 기반으로 `project/<프로젝트명>.md` 1개 생성을 제안한다.
3. **보류**: 방향이 미정이면 `inbox/`에 둔다. `inbox/_index.md` 표에만 요약을 올린다.
4. **정리(삭제 제안)**: 이미 해결됐거나 가치 없는 임시 메모. 반드시 사용자 확인 뒤에 삭제한다.

### 4. 완료 결과물에서 Wiki 추출 (`output/` · `project/` → `wiki/`)

1. 대상을 찾는다: `output/`에서 `harvested: false`인 노트, `project/`에서 `status: done`이거나 완료 기준을 채운 노트.
2. 각 대상에서 재사용할 수 있고 검증된 지식만 고른다 (개념, 패턴, 도구 노하우, 성공 · 실패 교훈).
3. `wiki/_index.md`와 관련 문서를 확인해 구분한다.
   - **기존 위키 보강**: 같은 주제가 있으면 새 파일을 만들지 않고 기존 문서의 보강안을 쓴다.
   - **신규 위키**: `_templates/wiki.md` 형식으로 원자적 문서 초안을 설계한다 (`category`, 따옴표를 쓴 `sources`, 양방향 `[[wikilink]]`).
   - **모순 검사**: 기존 `wiki/`와 충돌하는 내용은 경고로 따로 표시한다.

### 5. 완료 프로젝트 아카이브 (`project/` → `archive/`)

1. wiki 추출이 끝난 `status: done` 프로젝트와 `status: dropped` 프로젝트를 `archive/` 이동 대상으로 정한다.
2. 추출이 끝난 `output/` 노트의 `harvested`를 `true`로 바꾸는 계획과, 이동한 프로젝트의 링크(`"[[archive/...]]"`) 동기화 계획을 세운다.

### 6. 볼트 Lint 점검

`_templates/`, `.git/`, `.obsidian/`, `assets/`, 점이 앞에 붙은 에이전트 설정 폴더를 뺀 볼트 전체를 점검한다.

1. **깨진 위키링크**: `[[...]]`가 가리키는 파일이 없다.
2. **고아 wiki 문서**: `wiki/_index.md`에 없거나, 다른 노트가 링크하지 않는다.
3. **프로젝트당 1파일 위반**: `project/`에 하위 폴더가 있거나, 한 프로젝트가 여러 파일로 나뉘어 있다.
4. **장기 정체 프로젝트**: `status: active`인데 `updated`가 14일 넘게 지났다.
5. **프론트매터 · YAML 위반**: `project/` · `output/` · `wiki/`의 필수 필드 누락, YAML 안의 따옴표 없는 `[[wikilink]]`.
6. **인덱스 불일치**: 실제 폴더 파일 목록과 각 `_index.md` 표 사이의 누락 · 잔존 항목.

### 7. 제안 보고 → 승인 → 반영

**승인 전에는 어떤 파일도 고치거나 옮기거나 지우지 않는다.** (즉시 적용을 요청받았으면 이 보고를 생략하고 반영으로 간다. 삭제만 따로 확인한다.)

보고 서식:

```markdown
## harvest 제안 리포트 (YYYY-MM-DD)

### 0. 오르카 프로젝트 동기화 제안 (sync)
| 번호 | 오르카 프로젝트 | 유형 | 제안 액션 | 대상 파일 | 최근 변경 요약 |
| :--- | :--- | :--- | :--- | :--- | :--- |

### 1. Inbox 분류 제안
| 번호 | 원본 파일 | 제안 액션 | 대상 경로 | 이유 |
| :--- | :--- | :--- | :--- | :--- |

### 2. Wiki 추출 제안 (완료 결과물 기반)
| 번호 | 작업 | 대상 Wiki | 출처 | 핵심 정제 요약 |
| :--- | :--- | :--- | :--- | :--- |
- 충돌 · 모순 감지: (없음 또는 상세)

### 3. Project 아카이브 · Output 상태 갱신
- ...

### 4. 볼트 Lint 점검 결과
- 깨진 위키링크: N건
- 고아 wiki 문서: N건
- 프로젝트 1파일 규칙 위반: N건
- 프론트매터 · 인덱스 불일치: N건
(항목마다 경로와 수정 제안)

---
진행할 항목을 알려 주세요. (예: `전체 적용`, `0번만 적용`, `0-1 ~ 0-5 제외하고 적용`)
```

사용자가 승인하면, 승인된 항목만 아래 순서로 반영한다.

1. 승인된 `project/<프로젝트명>.md` 생성 · 증분 갱신(`last_synced_commit` · `updated` 갱신), `inbox/` 승격 · 병합, `wiki/` 생성 · 병합(양방향 `## 관련 노트` 링크 포함), `output/`의 `harvested: true` 갱신, `project/` → `archive/` 이동, Lint 자동 수정.
2. 영향받은 모든 폴더의 `_index.md`와 루트 `_index.md`(`updated` 날짜 포함)를 최신으로 맞춘다.
3. `_log.md` 맨 아래에 실행 이력을 **추가**한다. 기존 줄은 고치지 않는다.

```markdown
## [YYYY-MM-DD] harvest | <한 줄 요약>

- **Orca Sync**: <신규 · 갱신 프로젝트 건수와 목록. 건너뛰었으면 이유>
- **Inbox**: <처리 건수와 이동 내역>
- **Wiki**: <생성 · 병합한 위키 링크 목록>
- **Archive**: <아카이브한 프로젝트 목록>
- **Lint**: <수정한 항목과 남은 경고>
```

4. 최종 반영 결과를 간결하게 보고한다.
