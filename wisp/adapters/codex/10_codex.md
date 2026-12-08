## Codex
- 지시 파일 이름은 `AGENTS.md`다.
- 파일 수정은 `apply_patch`로 한다. `sed -i`나 스크립트 문자열 치환으로 소스를 고치지 않는다 (줄바꿈 · 인코딩이 깨진다).
- 위험 명령(재귀 삭제, `git reset --hard`, `git clean`, 강제 push)은 승인을 받는다. 명령 모양을 바꿔 승인 규칙을 피하지 않는다.
- 작업자 실행의 기본값: `--ask-for-approval on-request` + `--sandbox workspace-write` (또는 Codex CLI 기본 승인 모드).
- 노력 수준은 `model_reasoning_effort`다.
