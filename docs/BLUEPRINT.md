# BLUEPRINT — 심층 분석 스킬 묶음 (`assay` + `stem`) 검증 오라클

`packs/ship/SKILL.md` 출하 점검 시 아래 계약표의 검증 오라클 명령을 실행해 모두 통과(exit 0)해야 한다.

## 1. 핵심 불변식
1. 확정 문장(`confirmed`)은 결정론 CLI 게이트(`gate.py` H1–H7)와 비대칭 사전식 집계(`aggregate.py`)만 생성한다.
2. `clew` 본체 외부 의존성 0개(`pyproject.toml:12`)를 유지한다. `stem` Tier 1(Pint·SymPy)은 격리 환경(`CLEW_STEM_PYTHON`)에서만 실행하며 미설치 시 `exit 2`로 중단한다.
3. `clew/core/packs.py`는 `__pycache__` 일반 파일 해시만 무시하되 캐시 하위 심볼릭 링크·정션 검사는 유지한다.
4. `assay` + `stem` 2팩의 정적 상시 토큰 합계는 120토큰 미만이어야 한다.

## 2. 4열 계약 및 검증 오라클

| 입력 | 출력 | 불변식 | 검증 오라클 |
|---|---|---|---|
| `evidence.jsonl`, `claims.jsonl`, `checks.jsonl`, `fetch_log.jsonl`, `raw/` | `gate.py` JSON(`exit 0/1`), `aggregated_claims.jsonl`, 마크다운 보고 블록 | H1–H7 통과 없이 `confirmed` 불가; 동일 입력 2회 실행 해시 일치; E/C 위반 전파; 시크릿 로그 유출 0건 | `python -B -m unittest tests.test_assay -q` |
| 등식·단위 JSON (`si_dim.py`, `tier1.py`) | `C` 레코드 JSON (`sanity_checked` / `pass` / `fail`) | Tier 0 최대 `sanity_checked`; `sympify()` 금지(AST 화이트리스트); `radian/second` vs `hertz` 차단; 미설치 `exit 2` | `python -B -m unittest tests.test_stem -q` (격리 venv 시 `CLEW_STEM_PYTHON` 지정) |
| `packs/manifest.json`, `packs/{assay,stem}/` | 로컬 팩 설치·제거 상태 | `__pycache__` 무시 + 링크/정션 검사 유지; 파일 500개·5 MiB 이하; 상시 토큰 120 미만 | `python -B -m unittest tests.test_packs -q` |
| 저장소 전체 변경분 | 개인정보·시크릿 검사 결과 | 비밀값·이메일·개인 경로 유출 0건 | `python -B tools/pre_commit.py --all` |
