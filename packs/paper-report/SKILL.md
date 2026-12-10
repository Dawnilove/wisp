---
name: paper-report
description: Typesets formal technical, research, and policy PDF reports in 3 selectable mega-journal formats: IEEE/ACM (2-col), Nature/Science/Cell (discovery), or NEJM/Lancet/AER (1-col).
---

# 논문형 보고서 작성 스킬 (`paper-report`)

정식 결과 보고서, 아키텍처·성능 분석서, 경영·정책 리서치, 종합 백서 및 PDF 산출물을 **세계 최상위 학술지(Mega-Journal) 조판 규격**으로 작성한다. 대시보드풍 배너, 둥근 카드 박스, 네온 그라데이션, 글머리표만 나열한 슬라이드식 상자를 금지한다.

---

## 1. 초기 설정 및 양식 선택 절차 (필수)

### 1-1. 최초 실행 또는 양식 미지정 시
보고서 작성을 처음 시작할 때 사용자가 양식을 미리 지정하지 않았다면, 아래 **3가지 초대형 저널 양식 묶음**을 먼저 제시하고 선택을 받는다.

| 선택 | 양식명 | 대표 출처 저널 | 핵심 특징 | 추천 사용처 |
| :---: | :--- | :--- | :--- | :--- |
| **A** | **정통 공학 · 전산 2단 흑백** | *IEEE Transactions*, *ACM Transactions*, *CVPR / NeurIPS* | 2단 명조 조판, 흑백·빗금 벡터 도식, 3선식 표, 로마 숫자 대절(`I.`~`VII.`), 정리(`Proposition`) 블록 | 시스템 아키텍처, 벤치마크·성능 분석, AI/알고리즘 기술 백서, R&D 최종 보고서 |
| **B** | **종합 과학 · 고임팩트 디스커버리** | *Nature*, *Science*, *Cell*, *PNAS* | 산세리프 헤드라인 + 한 줄 핵심 요약(Standfirst), 단일 학술 포인트 컬러 + 색각 안전 차트, 결과 전면·방법 후치(`Methods`) | 경영진·대외 공개 R&D 브리핑, 신기술 성과 리포트, 데이터·바이오·융합 연구, 시각 설득형 백서 |
| **C** | **1단 정밀 분석 · 정책 · 임상 · 수리** | *NEJM*, *The Lancet*, *AER*, *Econometrica*, *JMLR* | 1단 넓은 여백, 구조화 초록(배경·방법·결과·시사점), 넓은 다열 표·긴 수식 최적화, 저자-연도 인용 | 경제·시장·정책 보고서, 임상·안전성 검증, 대규모 통계·재무 분석, 장문 전략·이론 문서 |

사용자에게 다음처럼 짧게 묻는다.
- `"원하는 저널 양식을 골라 주세요: A (IEEE/ACM), B (Nature/Science/Cell), C (NEJM/Lancet/AER), 또는 '자동'(주제에 맞춰 자동 선택). 이 선택을 기본 양식으로 고정할지도 알려 주세요."`

### 1-2. 자동 선택 규칙 (사용자가 '자동'을 택하거나 즉시 작성을 요청한 경우)
아래 기준으로 가장 적합한 양식 1개를 고르고, **선택한 양식과 이유를 1줄로 알린 뒤** 바로 작성한다.

1. **양식 A (`IEEE / ACM`)**: 코드·시스템·하드웨어·네트워크·AI 모델 구조·벤치마크·정형 명세가 중심일 때.
2. **양식 B (`Nature / Science / Cell`)**: 핵심 발견(Key Findings)과 다중 패널 데이터 시각화로 비전문가·의사결정권자·타 분야 독자를 빠르게 설득해야 할 때.
3. **양식 C (`NEJM / Lancet / AER`)**: 5열 이상의 넓은 비교표·재무표·회귀표, 긴 수식, 정책·임상·법률·전략 장문 서술이 많아 2단에서 가독성이 깨질 때.

---

## 2. 3대 초대형 저널 양식 상세 규격

### 양식 A — 정통 공학 · 전산 2단 흑백 규격 (`IEEE / ACM` 계열)

- **대표 출처**: *IEEE Transactions* (TPAMI, TSE, TC 등), *ACM Transactions* (TOCS, TOG), *Proceedings of the IEEE*, *CVPR / NeurIPS / ICML*
- **묶음 이유**: 공학·전산 최상위 저널 및 학회지는 모두 **고밀도 2단 명조 조판, 흑백·그레이스케일 중심의 정밀 도식, 3선식 `booktabs` 표, 번호식 대괄호 인용(`[1]`)**이라는 엄격한 기술 문서 문법을 공유한다.
- **추천 사용처**: 아키텍처 설계서, 성능·지연·비용 벤치마크 보고서, 알고리즘·모델 기술 백서, 엔지니어링 R&D 최종 보고서, 표준·특허 기술 명세서.
- **기본 템플릿**: `references/ieee_2col_template.html`이 있으면 이를 복사해 쓰고, 없으면 4절의 `.theme-ieee` CSS 골격으로 작성한다.
- **조판 규격**:
  1. **페이지·그리드**: `A4 portrait`, 여백 `13.8mm 13mm 14mm 13mm`. 1쪽 상단은 전폭(1단, 좌우 여백 `3mm`)으로 **저널 마스트헤드 · 제목(2줄 이내 균형 줄바꿈) · 영문 이탤릭 부제 · 저자/소속 · 초록(`초록 (Abstract)—`) · 색인어(`색인어 (Index Terms)—`)**를 배치하고, 하단 실선(`0.6pt solid #111`) 아래 `I. 서론`부터 **2단 본문(`column-count: 2`, `column-gap: 6.4mm`, `column-fill: balance`)**을 시작한다.
  2. **타이포그래피**: 본문 명조(`Noto Serif KR`, `Times New Roman`, `8.4~8.6pt`, 행간 `1.47~1.50`, `text-align: justify`). 대절은 로마 숫자 중앙 정렬(`I. 서 론`), 소절은 이탤릭 좌측 정렬(`A.`). `I. 서론` 첫 글자에 2줄 Drop Cap(`.dropcap`) 적용. 코드 식별자(`<code>`)는 회색 배경 없는 깔끔한 고정폭(`JetBrains Mono`, `Consolas`).
  3. **색상**: **흑백·그레이스케일 기본(`#000`~`#f7f7f7`)**. 데이터 계열 구분은 명도 대비(`#111`, `#666`, `#ccc`, `#fff`), SVG 빗금·격자 패턴(`<pattern>`), 실선/파선/점선, 기하 마커(`●`, `○`, `□`, `△`)로 표현한다.
  4. **특수 요소**: 핵심 아키텍처 불변식은 상하 실선 정리 블록(`설계 명제 1` / `Proposition 1`)으로 정식화한다.
  5. **표·그림·인용**: 표 캡션 상단 중앙(`TABLE I`), 그림 캡션 하단 좌측(`Fig. 1.`, 패널 `(a)`, `(b)`). 인용은 본문 `[1]`, 말미 2단 번호식 참고문헌(내어쓰기 그리드).

---

### 양식 B — 종합 과학 · 고임팩트 디스커버리 규격 (`Nature / Science / Cell` 계열)

- **대표 출처**: *Nature*, *Science*, *Cell*, *PNAS* (Proceedings of the National Academy of Sciences)
- **묶음 이유**: 세계 최고 권위의 종합 과학 저널군은 **핵심 발견을 1쪽 상단에서 즉시 전달**하고, **다중 패널 정량 피규어를 서사의 중심**에 두며, **세부 방법론(`Methods`)을 뒤쪽으로 분리**하는 고임팩트 매거진-저널 하이브리드 구조를 공유한다.
- **추천 사용처**: 신기술·신제품 핵심 성과 발표 리포트, 경영진·투자자·대외 공개용 R&D 브리핑, 데이터 사이언스·바이오·융합 연구 종합 보고서, 권위와 시각적 직관성이 함께 필요한 백서.
- **조판 규격**:
  1. **페이지·그리드**: `A4 portrait`, 여백 `14mm 14mm 15mm 14mm`. 1쪽 상단 전폭(좌측 정렬)에 **분야 카테고리 태그(소형 대문자 포인트 컬러) · 굵은 산세리프 대제목 · 볼드 리드 문단(Standfirst, 3~4줄 핵심 결론 요약) · 저자/소속/날짜**를 배치하고, 포인트 컬러 구분선 아래 **2단 본문(`column-count: 2`, `column-gap: 7mm`)**을 시작한다.
  2. **타이포그래피**: 제목·소제목·차트 라벨은 산세리프(`Pretendard`, `Noto Sans KR`, `Inter`), 본문은 명조 또는 휴머니스트 산세리프(`8.8pt`, 행간 `1.52`, 양쪽 정렬). 절 번호 없이 **볼드 산세리프 서술형 소제목**을 사용한다.
  3. **색상**: 무채색 베이스 위에 **절제된 학술 포인트 컬러 1종**(*Nature* 크림슨 `#9E1B32` 또는 *Science* 딥 네이비 `#1B365D` 중 택 1)만 제목 태그·구분선·강조 수치에 사용한다. 데이터 차트는 **색각 이상 안전 팔레트(Okabe-Ito: `#0072B2`, `#D55E00`, `#009E73`, `#CC79A7`, `#4D4D4D`)** 중 최대 4색 이내로 제한한다.
  4. **문서 구조**: `배경 및 핵심 질문` → `주요 발견 (Results, 그림 중심)` → `논의 및 시사점 (Discussion)` → `방법론 및 검증 조건 (Methods, 소형 폰트 7.6~7.8pt 2단 후치)` 순서로 구성한다.
  5. **표·그림·인용**: 그림이 중심이며 패널 라벨은 **굵은 소문자(`a`, `b`, `c`)**를 각 패널 좌상단에 둔다. 캡션은 볼드 첫 문장(핵심 결론) + 일반체 설명(`Fig. 1 | 핵심 결론 문장. 세부 설명...`). 인용은 본문 위첨자(`¹`, `²`), 말미 간결한 번호식 참고문헌.

---

### 양식 C — 1단 정밀 분석 · 정책 · 임상 · 수리 규격 (`NEJM / Lancet / AER` 계열)

- **대표 출처**: *The New England Journal of Medicine (NEJM)*, *The Lancet*, *American Economic Review (AER)*, *Econometrica*, *JMLR / arXiv* 1단 프리프린트
- **묶음 이유**: 의학·경제·정책·수리 분야 최상위 저널은 **넓은 다변량 통계·재무·임상 비교표와 긴 수식, 치밀한 논증 문단**이 2단 레이아웃에서 잘리지 않도록 **여유로운 1단(Single-column) 넓은 여백 조판과 구조화 초록**을 공유한다.
- **추천 사용처**: 경제·시장·산업·정책 분석 보고서, 임상·의료·안전성 검증 보고서, 대규모 회귀·재무·통계 분석서, 장문 전략 리서치, 긴 수식과 5열 이상 대형 표가 많은 이론·모델링 문서.
- **조판 규격**:
  1. **페이지·그리드**: `A4 portrait`, **1단 본문**, 넉넉한 여백(`19~20mm 22mm`, 최적 가독 행폭 65~75자). 상단에 **문서 분류 라벨 · 제목 · 저자/소속/날짜**를 두고, 그 아래 **구조화 초록(Structured Abstract)** 박스(연한 배경 `#F7F8FA`, 상하 실선)를 `배경(Background) · 방법(Methods) · 결과(Findings) · 해석 및 시사점(Interpretation)` 4항목으로 조판한다.
  2. **타이포그래피**: 본문 명조(`Noto Serif KR`, `Georgia`, `9.4~9.6pt`, 행간 `1.56~1.58`, 양쪽 정렬). 대절은 아라비아 숫자(`1. 서론`, `2. 분석 모형`), 소절은 `2.1`, `2.2` 계층 번호를 사용한다.
  3. **색상**: 클래식 모노크롬 또는 딥 슬레이트/잉크 블루(`#1E3A5F`) 1색만 제목·구분선·핵심 요약 박스 테두리에 사용한다.
  4. **특수 요소**: 의사결정권자를 위한 **`핵심 요약 (Research in Context / Policy Takeaways)`** 박스를 서론 직후 또는 결론 앞에 1회 배치할 수 있다. 긴 수식은 중앙 정렬 + 우측 식 번호 `(1)`로 표기한다.
  5. **표·그림·인용**: 5~8열 넓은 `booktabs` 표를 단 깨짐 없이 전폭 배치한다(표 캡션 상단 좌측 `Table 1.`, 하단 주석 `Note:`에 단위·통계 유의성 `*p < 0.05` 표기). 그림 캡션은 하단 좌측(`Figure 1.`). 인용은 본문 저자-연도식(`(Kim & Lee, 2026)`) 또는 각주, 말미 알파벳순 참고문헌.

---

## 3. 공통 학술 품질 원칙 (3가지 양식 모두 필수)

1. **비학술 UI 요소 금지**: 대시보드풍 배너, 둥근 모서리 카드, 네온 그라데이션, 그림자 상자, 글머리표만 나열한 슬라이드식 박스를 금지한다.
2. **세로선 없는 3선식 학술 표 (`booktabs`)**:
   - 모든 세로줄을 금지한다. 상단 굵은 실선(`1.1pt`), 헤더 구분선(`0.6pt`), 하단 굵은 실선(`1.1pt`)만 쓴다.
   - 수치 열은 우측 정렬(`text-align: right`, `font-variant-numeric: tabular-nums`)하고 단위와 소수점 자릿수를 통일한다.
   - 2단 양식(A·B)에서 2~3열 요약표는 단폭(`.col-float`), 4열 이상 상세 비교표는 전폭(`.span-float`, `column-span: all`)으로 둔다. 전폭 요소 두 개를 본문 문단 없이 연달아 붙이지 않는다.
3. **실제 시각 도식 · 정량 벡터 SVG 필수 ("글상자 나열 금지")**:
   - 보고서에는 반드시 **2개 이상의 벡터 SVG 도식(`Fig. 1`~`N`)**을 넣는다. 사각형 안에 글머리표 문장만 적은 텍스트 박스를 그림이라 부르지 않는다.
   - 주제에 맞는 실제 시각 도해(계층 스택, 바이트 스팬/메모리 단면도, 게이트·파이프라인, 노드-엣지 토폴로지)와 정량 데이터 차트(막대·선·산점도/파레토 전선·포레스트 플롯·레이더 차트)를 직접 좌표 계산해 SVG로 그린다.
4. **러닝 헤더 및 쪽 번호**: `@page` 규칙으로 2쪽부터 상단 1줄 러닝 헤더(줄바꿈 금지)와 하단 쪽 번호를 출력하고, `@page :first`에서는 상단 러닝 헤더를 숨긴다.

---

## 4. 자체 완결형 HTML/CSS 기본 골격

외부 템플릿 없이 HTML을 작성할 때 아래 CSS 골격을 기반으로 선택한 양식 클래스(`.theme-ieee` / `.theme-nsc` / `.theme-monograph`)를 `<body>`에 적용한다.

```css
@page {
  size: A4 portrait;
  margin: 14mm 13mm 14mm 13mm;
  @top-left { content: var(--running-left, ""); font-size: 7.5pt; color: #555; }
  @top-right { content: var(--running-right, ""); font-size: 7.5pt; color: #555; }
  @bottom-center { content: counter(page); font-size: 8pt; color: #333; }
}
@page :first { @top-left { content: none; } @top-right { content: none; } }

* { box-sizing: border-box; }
body { margin: 0; color: #111; background: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
code { font-family: "JetBrains Mono", "Consolas", monospace; font-size: 0.9em; background: none; padding: 0; }
p { margin: 0 0 0.55em 0; text-align: justify; word-break: keep-all; overflow-wrap: anywhere; }
h1, h2, h3 { word-break: keep-all; }

table.booktabs { width: 100%; border-collapse: collapse; border-top: 1.1pt solid #111; border-bottom: 1.1pt solid #111; font-size: 8pt; margin: 4pt 0 6pt; }
table.booktabs th { border-bottom: 0.6pt solid #111; padding: 3.5pt 4pt; text-align: left; font-weight: 700; }
table.booktabs td { padding: 3pt 4pt; vertical-align: top; }
table.booktabs .num { text-align: right; font-variant-numeric: tabular-nums; }
.span-float { column-span: all; margin: 8pt 0; break-inside: avoid; }
.col-float { margin: 6pt 0; break-inside: avoid; }
figure { margin: 6pt 0; break-inside: avoid; }
figcaption { font-size: 7.8pt; line-height: 1.4; margin-top: 4pt; color: #222; }

body.theme-ieee { font-family: "Noto Serif KR", "Times New Roman", serif; font-size: 8.5pt; line-height: 1.48; }
body.theme-ieee .two-col { column-count: 2; column-gap: 6.4mm; column-fill: balance; }
body.theme-ieee h2 { font-size: 9.2pt; text-align: center; letter-spacing: 0.04em; margin: 10pt 0 4pt; break-after: avoid; }
body.theme-ieee h3 { font-size: 8.6pt; font-style: italic; font-weight: 600; margin: 7pt 0 3pt; break-after: avoid; }
body.theme-ieee .dropcap::first-letter { float: left; font-size: 2.5em; line-height: 0.85; padding-right: 3pt; font-weight: 700; }
body.theme-ieee .proposition { border-top: 0.8pt solid #111; border-bottom: 0.8pt solid #111; padding: 5pt 4pt; margin: 6pt 0; break-inside: avoid; }

body.theme-nsc { --accent: #1B365D; font-family: "Noto Serif KR", "Georgia", serif; font-size: 8.8pt; line-height: 1.52; }
body.theme-nsc .masthead-tag { font-family: "Noto Sans KR", "Inter", sans-serif; font-size: 7.5pt; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; color: var(--accent); }
body.theme-nsc h1 { font-family: "Noto Sans KR", "Inter", sans-serif; font-size: 16.5pt; line-height: 1.24; margin: 4pt 0 6pt; text-align: left; }
body.theme-nsc .standfirst { font-family: "Noto Sans KR", "Inter", sans-serif; font-size: 9.3pt; font-weight: 600; line-height: 1.45; border-left: 2.2pt solid var(--accent); padding-left: 8pt; margin: 6pt 0 10pt; color: #222; }
body.theme-nsc .two-col { column-count: 2; column-gap: 7mm; column-fill: balance; }
body.theme-nsc h2 { font-family: "Noto Sans KR", "Inter", sans-serif; font-size: 9.8pt; font-weight: 700; color: var(--accent); margin: 10pt 0 4pt; break-after: avoid; }
body.theme-nsc .methods { font-size: 7.7pt; line-height: 1.42; border-top: 0.8pt solid #bbb; margin-top: 10pt; padding-top: 6pt; }

body.theme-monograph { --accent: #1E3A5F; font-family: "Noto Serif KR", "Georgia", serif; font-size: 9.5pt; line-height: 1.56; max-width: 166mm; margin: 0 auto; }
body.theme-monograph .structured-abstract { background: #F7F8FA; border-top: 1.2pt solid var(--accent); border-bottom: 1.2pt solid var(--accent); padding: 9pt 11pt; margin: 10pt 0 14pt; font-size: 8.6pt; line-height: 1.5; }
body.theme-monograph h2 { font-size: 11pt; color: var(--accent); border-bottom: 0.5pt solid #d0d7de; padding-bottom: 2pt; margin: 14pt 0 6pt; break-after: avoid; }
body.theme-monograph h3 { font-size: 9.6pt; font-weight: 700; margin: 10pt 0 4pt; break-after: avoid; }
body.theme-monograph .takeaways { border-left: 2.5pt solid var(--accent); background: #F8FAFC; padding: 8pt 10pt; margin: 10pt 0; break-inside: avoid; }
```

---

## 5. PDF 렌더링 및 전 페이지 시각 검수 절차 (생략 금지)

1. 임시 작업 폴더에 HTML을 작성한 뒤, 기존 브라우저 세션과 충돌하지 않도록 **격리된 임시 `--user-data-dir`**과 임시 출력 PDF 경로(`--print-to-pdf`), `--headless=new`, `--virtual-time-budget=3500`, `--no-pdf-header-footer` 옵션으로 Chrome 또는 Edge Headless를 실행한다(Windows PowerShell 5.1에서는 인자 따옴표 분리를 막기 위해 `Start-Process -Wait -PassThru -NoNewWindow`를 쓰고 생성된 파일의 `LastWriteTime`과 크기를 반드시 확인한 뒤 목적지로 이동하고 임시 프로필을 삭제한다).
2. 생성된 PDF를 이미지/PDF 읽기 도구로 열어 **1쪽부터 마지막 쪽까지 모든 페이지를 눈으로 검수**한다:
   - 제목이나 상단 러닝 헤더가 어색하게 두 줄로 꺾이거나 한글 단어 중간에서 끊기지 않았는가?
   - 단폭 표나 참고문헌에서 긴 코드 경로가 오른쪽 단 경계를 뚫고 잘리지 않았는가?
   - SVG 도식 안의 글자와 원·화살표·축 라벨이 서로 겹치지 않는가?
   - 마지막 쪽에 참고문헌 몇 줄만 넘어가 페이지 대부분이 비는 **꼬리 넘침(Orphan Tail Page)**이 없는가? (있으면 여백·행간을 미세 조정해 꽉 찬 페이지로 맞춘다.)
3. 검수를 통과한 뒤에만 선택한 양식명과 결과 PDF 경로를 사용자에게 보고한다.
