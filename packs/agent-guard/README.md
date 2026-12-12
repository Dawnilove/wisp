# Guard

Orca에서 도는 에이전트의 도구 호출을 실행 전에 보고 막는다 (`agent.tool.before` 훅). clew-band(`packs/claude-plugins/clew-band/`)의 edit-guard와 secret-guard와 같은 규칙이다.

- 막는 것: `sed -i`, heredoc으로 파일 쓰기, python·PowerShell 문자열 치환 후 덮어쓰기 (edit-guard). `.env`·`.credentials.json`·개인 키 읽기 (secret-guard).
- 막지 않는 것: `rm -rf`, `git reset --hard` 같은 삭제·git 명령. 그 확인은 Claude의 `permissions.ask` 규칙이 맡는다.
- **켜기·끄기:** Orca의 Settings > Plugins > Guard에서 두 가드를 따로 켜고 끈다 (둘 다 기본 켬). 설정을 못 읽으면 켜진 채로 둔다. 플러그인 전체는 Settings > Plugins에서 끄거나 `orca plugin disable local.agent-guard`.
- **겹침:** clew-band를 켠 Claude에서는 같은 가드가 두 번 막는다. 둘 다 켜면 같은 사유로 두 번 거부한다. 하나만 켠다.
- **한계:** Claude Code는 훅의 답을 기다려서 거부가 듣는다. 다른 에이전트(Codex 등)는 호출을 알리기만 해서 거부가 무시된다.
- **한계:** `grep`의 검색어가 `id_rsa` 같은 비밀 파일 이름이면 읽기로 오판해 막는다 (안전 쪽 오판).
- 문서에는 "Orca 터미널의 에이전트"라고 적혀 있다. chat UI에서 훅이 도는지는 설치한 뒤 `orca plugin logs local.agent-guard`로 확인한다 (미확인).
- **규칙 정본:** `src/edit-rules.ts`, `src/secret-rules.ts`, `src/clew-sh.ts`(clew-sh MCP 인자에서 명령 꺼내기)가 정본이다. `packs/claude-plugins/clew-band/hooks/`가 같은 이름의 바이트 복사본을 가진다. 규칙을 고치면 복사본도 고치고 `tests/test_guard_rules_copy.py`를 돌린다.

## 설치 (수동)

clew 팩 설치(`clew packs`)는 이 플러그인을 설치하지 않는다. 사용자가 직접 설치한다.

- 필요한 Orca: `>=1.4.248` (`orca-plugin.json`의 `engines.orca`)
- 실행 방식: `trusted-worker`. 코드를 실행하므로 설치할 때 지문 승인이 필요하다.
- 권한: `settings:own` (자기 설정 읽기)
- 설정 항목: `editGuard`(파일을 깨뜨리는 명령 거부, 기본 켬), `secretGuard`(비밀 파일 읽기 거부, 기본 켬)

1. 이 폴더에서 시험한다: `orca plugin test .` 그리고 `orca plugin validate .`
2. `.orca/`가 있으면 지운다. 설치 지문이 바뀐다. `.orca/`는 커밋하지 않는다.
3. `orca plugin install <이 폴더의 절대 경로>`를 실행한다. 승인이 필요하면 종료 코드 3 (`approval_required`)으로 끝나고, 부여될 권한과 `--approve <지문>`이 붙은 명령을 출력한다 (`orca plugin install --help`로 확인).
4. 권한(`settings:own`)을 확인한다. 괜찮으면 출력된 명령을 다시 실행한다.
5. Orca의 Settings > Plugins > Guard에서 두 가드를 켜고 끈다.

개발용으로 폴더를 바로 올리려면 `orca plugin dev load .`를 쓴다 (이것도 `--approve <지문>`이 필요하다).

`--approve`를 붙인 실제 설치 성공과 설치 뒤 거부 동작은 이 저장소에서 확인하지 못했다 (미확인).

## 되돌리기

- 끄기: `orca plugin disable local.agent-guard` (또는 Settings > Plugins > Guard).
- 지우기: `orca plugin uninstall local.agent-guard` (명령 이름은 `orca plugin --help`로 확인한다).
- 이 폴더를 지워도 Orca에 설치된 복사본은 남는다. 위 명령으로 따로 지운다.

## `.orca/` 폴더

`tsconfig.json`은 `./.orca/types/tsconfig.json`을 상속한다. 이 폴더는 저장소에 없다. `orca plugin types .`가 만든다. `orca plugin test`도 만든다. `.orca/`는 스스로를 Git에서 제외한다. 커밋하지 않는다.
