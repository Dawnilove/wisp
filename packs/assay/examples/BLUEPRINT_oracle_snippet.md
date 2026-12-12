# 대상 프로젝트 `docs/BLUEPRINT.md`용 `assay` 검증 오라클 스니펫

연구·공학 프로젝트의 `docs/BLUEPRINT.md` 계약표에 아래 행을 복사해 넣으면 `/ship` 출하 점검 시 `assay` 결정론 게이트가 자동 실행된다.

```markdown
| 입력 | 출력 | 불변식 | 검증 오라클 |
|---|---|---|---|
| `evidence/*.jsonl`, `evidence/raw/` | 게이트 통과(`exit 0`) 및 결정론 보고 블록 | H1–H7 위반 0건, `verbatim_quote ⊂ raw`, T3 `--reverify` 필수 | `python -B ~/.claude/skills/assay/scripts/gate.py --evidence evidence/evidence.jsonl --claims evidence/claims.jsonl --checks evidence/checks.jsonl --fetch-log evidence/fetch_log.jsonl --raw-dir evidence/raw` |
```
