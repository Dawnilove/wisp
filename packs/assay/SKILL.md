---
name: assay
description: 논문 출처 결속·철회 대조·결정론 CLI 게이트(H1~H7)·사전식 집계로 근거 기반 검증 보고를 만든다.
---

# assay — 결정론 출처 · 주장 검증 코어

확정 문장(`confirmed`)은 결정론 CLI 게이트(`scripts/gate.py`)와 사전식 집계(`scripts/aggregate.py`)만 낸다. 모델 판단은 경보(A1~A6)로만 쓴다.

## 실행 절차
1. **주장 추출**: 검토 대상 문서에서 주장을 뽑아 `scripts/ledger.py append-claim`으로 `<project>/evidence/claims.jsonl`에 기록한다.
2. **배치 수집 (L0)**: `python -B scripts/collect.py --input queries.jsonl --out-dir <project>/evidence [--online] [--reverify]`로 출처 raw와 `fetch_log.jsonl`을 남긴다. (키: `CLEW_OPENALEX_KEY`, `CLEW_ACADEMIC_MAILTO` OS 환경 변수만 사용)
3. **철회 대조 · 정화**: `scripts/retraction.py`로 RW CSV를 대조하고, `scripts/sanitize.py`로 외부 초록·인용문의 제어 문자와 주입 문구를 정화한다.
4. **분야 검사**: 형제 분야 팩(`references/assay_domain.json` 보유, 예: `stem`)의 검사기를 실행해 `evidence/checks.jsonl`에 기록한다.
5. **하드 게이트 (L2)**: `python -B scripts/gate.py --evidence ... --claims ... --checks ... --fetch-log ... --raw-dir ...`로 H1~H7을 검증한다. (T3 `confirmed`는 `--reverify` 필수)
6. **집계 · 렌더 (L3~L4)**: `scripts/aggregate.py`로 `aggregated_claims.jsonl`을 만들고 `scripts/render.py`의 출력만 보고서(`folio` 등)에 넣는다.

## 경보 및 단독 세션 규칙
- 격리 CoVe는 별도 세션에서 1회 수행한다(같은 대화 안 CoVe는 A3).
- T3 주장은 `maestro`로 이질 에이전트 2차 격리 검토(`reviews`)를 거치지 않으면 `미확정`까지만 낸다.
- 세부 스키마 · 규칙 · 출처 제한은 `references/schema_*.json`, `references/risk_rules.json`, `references/sources.md`를 필요할 때 읽는다.

## 검증 오라클 (완료 판정 명령)
작업 완료를 보고하기 전에 아래 결정론 오라클을 직접 실행해 `exit 0`을 확인한다.
1. **하드 게이트 통과**: `python -B scripts/gate.py --evidence <dir>/evidence.jsonl --claims <dir>/claims.jsonl --checks <dir>/checks.jsonl --fetch-log <dir>/fetch_log.jsonl --raw-dir <dir>/raw` → `exit 0` 및 `"passed": true` 확인.
2. **집계 · 결정론 렌더**: `scripts/aggregate.py` 실행 후 `scripts/render.py`를 2회 실행해 출력이 동일한지 확인하고, 보고서에는 렌더 출력만 인용한다.
3. **출하 연동(`/ship`)**: 대상 프로젝트에 `docs/BLUEPRINT.md`가 있으면 `examples/BLUEPRINT_oracle_snippet.md` 형식으로 위 `gate.py` 명령을 오라클로 등록한다.
