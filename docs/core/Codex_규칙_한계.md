# Codex 위험 명령 규칙 (`clew.rules`)의 한계

`clew init`은 Codex가 설치 대상이면 `~/.codex/rules/clew.rules`를 쓴다 (선택 기능 `codex-rules`, **기본 켬**). 파일은 위험한 명령 4종을 실행 전에 **확인**(`decision = "prompt"`)으로 바꾼다. 허용(`allow`)은 쓰지 않는다.

## 걸리는 명령 (`codex execpolicy check`로 확인함)

| 직접 명령 | 판정 |
|---|---|
| `rm -rf …` · `rm -fr …` · `rm -r …` | 확인 |
| `git reset --hard` | 확인 |
| `git clean …` | 확인 |
| `git push --force …` · `git push -f …` | 확인 |

## 한계

- 규칙은 명령의 **앞부분 토큰**만 맞춘다. `powershell -Command "git reset --hard"`, `pwsh -Command "git reset --hard"`, `bash -lc "git reset --hard"`처럼 **셸로 감싼 명령은** `codex execpolicy check`에서 규칙에 걸리지 않았다 (규칙 없음).
- 실제 Codex가 셸 스크립트 안의 명령을 풀어 이 규칙을 적용하는지는 **확인하지 못했다** (미확인). 그래서 이 규칙을 안전 장치로 믿지 않는다. 사고를 줄이는 보조 장치다.
- 감싼 형태의 규칙은 넣지 않았다 (결재: "그대로 넣고 한계를 문서에 쓴다").
- Codex가 이 폴더의 규칙 파일을 실제로 읽는지도 이 PC에서 확인하지 못했다.

## 끄는 방법

1. `clew init --without codex-rules`를 실행한다. clew 표시(첫 줄 `# clew-rules`)가 있는 `clew.rules`만 지운다. `rules` 폴더가 비면 폴더도 지운다.
2. 끈 상태는 `profile.json`의 `extras`에 남는다. 다시 켜려면 `clew init --with codex-rules`를 실행한다.
3. `clew uninstall`도 같은 파일을 지운다.

## 같은 이름의 사용자 파일

표시가 없는 `~/.codex/rules/clew.rules`가 이미 있으면 clew는 덮어쓰지 않는다. 경고 1줄을 쓰고 건너뛴다. `clew doctor`는 이를 정보 줄(`건너뜀`)로 보이고 문제로 세지 않는다. `default.rules`(Codex가 사용자의 "항상 허용"을 적는 파일)와 `config.toml`은 읽지도 쓰지도 않는다.

## Codex 에이전트 정의에는 도구 · 쓰기 제한이 없다

`clew init --with agents`가 `~/.codex/agents/`에 쓰는 정의에는 도구 · 쓰기 제한이 없다. **본문 지시로만 막는다.** `summarizer` · `relay-design` · `relay-review`도 부모 세션의 샌드박스 · 승인 설정을 그대로 받는다.

- 근거 (Codex 공식 문서 Subagents, 2026-12-07 확인): "A custom agent file can’t replace those settings." / "`sandbox_mode`, `approval_policy` … don’t override the parent configuration when placed in a custom agent file." / "Custom agent instructions can ask an agent to avoid edits, but they don’t create a separate read-only sandbox."
- 그래서 정의에 `sandbox_mode = "read-only"`를 넣지 않는다. 넣어도 효과가 없고, 막힌다고 오해하게 만든다.
- 쓰기를 막아야 하면 위임하기 전에 **부모 세션**을 read-only로 바꾼다 (`/permissions`). read-only에서는 파일을 쓰는 시험이 실패할 수 있으므로 `relay-review`의 시험 실행에는 맞지 않을 수 있다 (실행해 확인하지 않았다).
