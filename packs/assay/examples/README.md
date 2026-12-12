# assay 최소 오프라인 샘플

`gate.py` 오프라인 실행 예시용 최소 데이터셋이다.

```bash
python -B packs/assay/scripts/gate.py \
  --evidence packs/assay/examples/evidence.jsonl \
  --claims packs/assay/examples/claims.jsonl \
  --checks packs/assay/examples/checks.jsonl \
  --fetch-log packs/assay/examples/fetch_log.jsonl \
  --raw-dir packs/assay/examples/raw
```
