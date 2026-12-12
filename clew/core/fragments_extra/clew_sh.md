## 고속 셸 (clew-sh MCP)
- 셸 · 파일 탐색 · 로그 분석 · 웹 조회는 `clew-sh` MCP(`run` · `run_batch` · `session`)를 우선 쓴다.
- 독립 명령 2개 이상은 `run_batch`(`cwd` + `cmds` 또는 `jobs` DAG)로 1회에 병렬 실행한다.
- 코드 탐색은 `rg --counts` · `fd` · `outline` · `slice a:1-80` · `awk` · `jq` 내장 명령을 우선 쓴다 (`python -c` 반복 호출 금지).
- 웹 조회는 `fetch <url>`로 구조 맵(`L...`)을 먼저 받고 `--query` · `--section` · `--lines`로 필요한 부분만 읽는다.
- `clew-sh`가 `shell parse error`나 미지원 플래그를 내면 기본 셸로 폴백한다. 내장 가드는 30초 이상 전면 `sleep`과 흔한 비밀 파일 읽기를 막는다. 샌드박스가 아니므로 비밀 파일을 읽는 명령을 만들지 않는다.
