---
name: stem
description: 공학·물리·수학 주장의 SI 차원(Tier 0)과 Pint·SymPy 단위·기호(Tier 1)를 결정론으로 검증한다.
---

# stem — 공학 · 물리 · 수학 결정론 검사 팩

`assay` 코어 팩과 파일(`references/assay_domain.json`)로 연동해 계산 검사 기록(`checks.jsonl`)을 생성한다.

## 검사기 실행
1. **Tier 0 (SI 차원, stdlib 전용, 항상 실행)**:
   `python -B scripts/si_dim.py --expr "<lhs = rhs>" --units '<json>' --claim-id <CL-id>`
   - 차원이 일치해도 최대 `sanity_checked`만 낸다(`pass` 불가).
2. **Tier 1 (Pint · SymPy 필수)**:
   `${CLEW_STEM_PYTHON:-python} -B scripts/tier1.py --mode {unit|sympy} --input '<json>' --claim-id <CL-id>`
   - Pint · SymPy 미설치 시 설치 안내와 함께 `exit 2`로 중단한다.
   - `sympy` 모드는 AST 화이트리스트 검증 후 `parse_expr(..., evaluate=False)`만 허용한다.
   - `unit` 모드는 아핀 온도 덧셈, `rad/s` vs `Hz`, SI/CGS 혼용을 차단한다.

## 규칙
- 검사 결과 JSON은 `assay`의 `ledger.py append-check`로 `<project>/evidence/checks.jsonl`에 기록한다.
- 분야 선언(`claim_types`, `checkers`, `risk_words`)은 `references/assay_domain.json`을 참조한다.

## 검증 오라클 (완료 판정 명령)
1. **Tier 0 오라클**: `python -B scripts/si_dim.py --expr "<lhs = rhs>" --units '<json>'` → `exit 0` (`"result": "sanity_checked"`). 실패(`exit 1`) 시 즉시 `C-fail`로 기록한다.
2. **Tier 1 오라클**: `${CLEW_STEM_PYTHON:-python} -B scripts/tier1.py --mode {unit|sympy} --input '<json>'` → `exit 0` (`"result": "pass"`). `exit 2`이면 Pint·SymPy 미설치 상태이므로 건너뛰지 말고 중단·안내한다.
