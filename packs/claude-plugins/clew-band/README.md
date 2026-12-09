# clew-band

Claude Code의 입력창 위에 글자 띠 한 줄을 단다. `/compact` 앞에 인계 문서를 먼저 쓰게 하고, 파일을 깨뜨리는 명령과 비밀 파일 읽기를 실행 전에 막는다.

clew 팩 설치(`clew packs`)와 `clew init`은 이 플러그인을 설치하지 않는다. 사용자가 직접 복사한다 (아래 "설치"). 설치기 코드는 없다.

## 하는 일

| 기능 | 뜻 | 비용 |
|---|---|---|
| 띠 | `하위 n │ 컨텍스트 ▰▰▱▱▱▱ n% │ 주 n% │ 턴 │ 캐시 │ 추이`. 창이 좁으면 번호가 큰 칸부터 숨긴다. 이상 값(컨텍스트 70% 이상 · 캐시 만료 임박)은 `⚠` `✗`와 색으로 보인다 | 프로세스를 띄우지 않는다. 5초마다 하위 에이전트 목록을 읽는다 |
| `인계 ▸` 단추 | 컨텍스트가 50%를 넘으면 띠 오른쪽에 나온다. 누르면 `/handoff` 명령을 부른다 | 누를 때만 LLM 턴 1개 |
| `/compact` 흐름 | 사용자가 `/compact`를 치면 컴팩트를 건너뛰고 `/handoff compact`로 `HANDOFF.compact.md`를 먼저 쓴다. 그 턴이 끝나면 자동으로 컴팩트한다 | `/compact`를 칠 때만 LLM 턴 1개 |
| edit-guard | `sed -i`, heredoc으로 파일 쓰기, python · PowerShell 문자열 치환 후 덮어쓰기를 거부한다 | 정규식 검사 |
| secret-guard | `.env` · `.credentials.json` · 개인 키 · `*.pem` 읽기를 거부한다. `.example` 같은 예시 파일은 지나간다 | 정규식 검사 |

- **자동 인계는 없다.** 컨텍스트가 80%에 차도 스스로 `/handoff`를 시작하지 않는다 (토큰을 몰래 쓰지 않는다). 엔진의 자동 컴팩트(`auto`)도 막지 않는다 (막으면 넘칠 수 있다).
- **검증 칸이 없다.** 고친 파일을 `py_compile` · `tsc`로 검사하지 않는다 (사용자 저장소에 파일을 만들 수 있어서 뺐다).
- **같은 소스에서 뺀 것:** 캐릭터 그림, 세션 보드 패널, 다른 세션의 대화 기록 읽기, 결재 알약, 노력 수준 힌트, 오늘 권장 사용량 · 페이스 칸, 상세 펼침.
- `/handoff` 명령이 필요하다. `packs/handoff` 스킬을 설치했으면 `handoff` 또는 `<이름>:handoff`로 찾는다. 명령 목록에 없으면 토스트로 알리고 띠로 돌아간다. 스킬이 Claude의 명령 목록에 나오는지는 설치한 뒤 `인계 ▸`를 눌러 확인한다 (미확인).

## 컴팩트 상태 기계

`idle` → (`/compact`, trigger `manual`) → `queued` → (인계 턴 시작) → `running` → (턴 끝) → `compacting` → (성공 또는 재시도 10회째 실패) → `idle`.

- `compacting` 동안은 컴팩트 훅이 항상 통과시킨다. 엔진이 우리가 부른 컴팩트를 `manual`로 보내도 다시 가로채지 않는다 (가로채면 인계가 반복된다).
- 턴 끝 직후에는 엔진이 컴팩트를 거절할 수 있다. 1초 간격으로 최대 10번 다시 부른다. 모두 실패하면 알림 토스트를 띄우고 `idle`로 돌아간다. 인계 문서는 `HANDOFF.compact.md`에 남는다.
- 사용자가 `/handoff`로 쓴 `HANDOFF.md`는 덮지 않는다.
- `queued`(와 인계 단추의 `sent`)는 턴이 없는 채로 2분이 지나면 `idle`로 돌아간다 (보낸 인계를 알아보지 못해 멈추지 않게). 인계로 인정하는 프롬프트는 `/handoff`로 시작하는 글과 이 플러그인(`clew-band`)이 보낸 프롬프트뿐이다.

## 가드 규칙 (정본과 복사본)

규칙 정본은 `packs/agent-guard/src/edit-rules.ts` · `secret-rules.ts`다. 이 폴더의 `hooks/edit-rules.ts` · `hooks/secret-rules.ts`는 정본의 바이트 복사본이다 (플러그인은 폴더 단위로 설치되어 다른 폴더를 import하지 못한다). `.gitattributes`의 `* -text`가 줄바꿈 변환을 막는다.

- 규칙을 고치려면 정본을 고치고 복사본에 다시 복사한다. 복사본을 직접 고치지 않는다.
- `py -3 -m unittest tests.test_guard_rules_copy`가 두 파일의 sha256과 거부 문구(`guard.ts` · `secrets.ts` ↔ 정본 `worker.ts`)가 같은지 본다.
- **겹침:** Orca에서 `packs/agent-guard`도 켜면 같은 가드가 두 번 막는다. 하나만 켠다.
- **한계:** 정규식 방식이다. 실수로 파일을 깨뜨리는 명령을 막는 안전장치이고, 일부러 우회하는 입력을 막는 보안 장치가 아니다.
- **한계:** `grep`의 검색어가 `id_rsa` 같은 비밀 파일 이름이면 읽기로 오판해 막는다 (안전 쪽 오판).

## 설치 (수동, 기존 플러그인 폴더에 복사)

사용자 승인이 필요한 일이다. 이 저장소의 어떤 명령도 사용자 PC에 설치하지 않는다. `CLAUDE_CODE_PLUGIN_DIRS`는 바꾸지 않는다.

1. 이 폴더에서 시험한다: `claude plugin test .` 그리고 `claude plugin validate .`
2. `.claude-plugin/types/`가 있으면 지운다 (시험이 만드는 생성물이다. 복사하지 않는다).
3. 이 폴더(`clew-band`)를 **이미 쓰는 로컬 플러그인 폴더 안에** 폴더째 복사한다.
   - `claude plugin init --help`는 로컬 플러그인 위치를 `~/.claude/skills/<이름>/`이라고 쓴다 (`<이름>@skills-dir`로 다음 세션에 자동으로 읽힌다). 이 폴더를 쓰면 `~/.claude/skills/clew-band/`가 된다.
   - `CLAUDE_CODE_PLUGIN_DIRS`를 이미 쓰고 있으면, 그 변수가 가리키는 폴더 안에 복사한다. 이 변수는 플러그인 폴더들의 **부모 폴더**를 가리킨다.
4. Claude Code를 새 세션으로 시작한다.

미확인: `~/.claude/skills/` 아래의 플러그인이 `hooks/hooks.json`의 `modules`(TS 모드)까지 읽는지는 이 저장소에서 확인하지 못했다. `claude plugin validate`는 훅 모듈 `index.ts`를 읽어 훅 목록을 보여 준다 (통과함). 설치한 뒤 `/compact` 흐름과 가드 거부 1건을 눈으로 확인한다. 위 방식이 안 되면 `CLAUDE_CODE_PLUGIN_DIRS` 쪽 폴더에 복사한다.

## 켜기 · 끄기 · 되돌리기

- 끄기: `claude plugin disable clew-band` (이름이 `clew-band@skills-dir`로 보이면 그 이름을 쓴다. `claude plugin list`로 확인한다).
- 되돌리기: 복사한 `clew-band` 폴더를 지운다. 이 폴더 밖에는 아무것도 쓰지 않았다.
- 원본 `session-board`와 같이 켜지 않는다. 이름이 달라 같이 로드될 수는 있지만 가드와 띠가 두 번 보인다.

## 시험

```
claude plugin test <이 폴더>        # TS 시험 12개 (compact 상태 기계: 수동 · 자동 · 재시도, 가드 규칙, 인계 단추)
py -3 -m unittest tests.test_guard_rules_copy   # 정본 ↔ 복사본 같음 (저장소 루트에서)
```

`claude plugin test`는 `.claude-plugin/types/`를 만든다. 이 폴더는 `.gitignore`에 들어 있어 커밋하지 않는다. 저장소 안에서 돌리면 폴더가 남으니 임시 복사본에서 돌리는 편이 깨끗하다.
