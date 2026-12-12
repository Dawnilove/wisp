# assay 1판 출처 · 속도 제한 · 호스트 화이트리스트

## 1. 허용 호스트 화이트리스트 (`collect.py`)

| 출처 | 호스트 | 용도 |
|---|---|---|
| Crossref | `api.crossref.org` | DOI 메타데이터 · 철회/정정 공지 |
| OpenAlex | `api.openalex.org` | 논문 메타데이터 · 초록 · 저자 · 출판판 연결 |
| arXiv | `export.arxiv.org`, `arxiv.org` | 프리프린트 메타데이터 · OA 전문(LaTeX/HTML) |
| Retraction Watch CSV | `gitlab.com` | Crossref 공식 CC0 철회 CSV 내려받기 |

- 화이트리스트 외 호스트 요청 및 교차 호스트 리다이렉트는 거부한다.
- 타임아웃: 연결/읽기 15초. 응답 상한: 일반 API 10 MiB, RW CSV 100 MiB.

## 2. 속도 제한 및 재시도

| 출처 | 속도 제한 | 동시성 | 비고 |
|---|---|---|---|
| Crossref (공개 풀) | 5 req/s | 1 | `CLEW_ACADEMIC_MAILTO` 설정 시 polite pool 사용 |
| OpenAlex | 무키 10 req/s / 키 30 req/s | 1 | `CLEW_OPENALEX_KEY` 선택 |
| arXiv | 3초 1회 | 1 | 약관 준수 |
| Retraction Watch CSV | 7일 TTL 캐시 | 1 | `local_dir()/cache/assay/retraction_watch.csv` |

- HTTP 429 응답 시 `Retry-After` 헤더를 따른다.
- 키 · 연락처는 OS 환경 변수로만 읽고 로그 · 캐시 이름 · 오류 문구에서 `<redacted>`로 치환한다.

## 3. 2판 보류 출처 (1판 미포함)

Semantic Scholar(S2), DOAJ, INSPIRE-HEP, NASA ADS, IEEE.
