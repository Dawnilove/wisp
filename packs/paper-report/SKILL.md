---
name: paper-report
description: Typesets formal technical, research, and analysis reports (especially PDF deliverables) in IEEE Transactions / Science two-column academic journal format with booktabs tables and vector figures.
---

# IEEE / Science 2단 학술 논문형 보고서 조판 (`paper-report`)

정식 결과 보고서, 아키텍처·성능 분석 보고서, 종합 백서 및 PDF 보고서를 작성할 때 이 스킬을 따른다. 대시보드풍 배너, 둥근 카드 박스, 네온 그라데이션, 글머리표만 나열한 슬라이드식 상자를 쓰지 않고 **IEEE Transactions / *Science* 학술지 조판 규격**으로 문서를 설계한다.

기본 HTML·CSS·SVG 골격은 `references/ieee_2col_template.html`을 복사해 내용과 수치를 채운다.

## 1. 조판 및 레이아웃 규격 (필수)

1. **2단 저널 그리드 (`column-count: 2`)**:
   - 용지는 `A4 portrait` (`margin: 13.8mm 13mm 14mm 13mm`), 본문 단 간격은 `column-gap: 6.4mm`(`column-fill: balance`)로 둔다.
   - 1쪽 상단에는 전폭(`full-width`) 1단으로 **저널 마스트헤드(Masthead) · 논문 제목(2줄 이내 균형 줄바꿈) · 이탤릭 영문 부제 · 저자 및 소속 · 초록(Abstract) · 색인어(Index Terms)**를 배치하고, 얇은 구분선(`0.6pt solid #111111`) 아래 **`I. 서론`부터 2단 본문(`.two-col`)**을 시작한다.
   - 2쪽부터는 `@page`의 `@top-left`·`@top-right`에 **1줄짜리 러닝 헤더**(줄바꿈 금지)와 `@bottom-center`에 쪽 번호를 출력하며, `@page :first`에서는 상단 러닝 헤더를 숨긴다.
2. **학술 논문 필수 문단 구조**:
   - 제목 · 저자 · 초록(`초록 (Abstract)—`) · 색인어(`색인어 (Index Terms)—`)는 상단 1단(전폭, 좌우 여백 `3mm`, 하단 구분선 `0.6pt solid #111111`)으로 조판하고, 구분선 아래 2단 본문은 `I. 서론`부터 시작한다.
   - 대절은 로마 숫자 중앙 정렬(`I. 서 론 (INTRODUCTION)` ~ `VII. 결 론`), 소절은 이탤릭 좌측 정렬(`A.`, `B.`, `C.`)을 쓴다. `I. 서론` 첫 문단 첫 글자에는 2줄 Drop Cap(`.dropcap`)을 적용한다.
   - 본문 글꼴은 명조(`Noto Serif KR`, `Times New Roman`, `8.4~8.6pt`, `line-height: 1.47~1.50`, `text-align: justify`)를 쓰고, 코드 식별자(`<code>`)는 회색 배경 상자 없는 깔끔한 고정폭(`\texttt` 스타일, `JetBrains Mono`)으로 표기한다.
   - 핵심 아키텍처 불변식은 상하 실선 정리 블록(`설계 명제 1` / `Proposition 1`)으로 정식화하고, 문서 끝에는 2단 번호식 **참고문헌 (`[1]`~`[N]`, 내어쓰기 그리드)**을 둔다.

## 2. 3선식 학술 표(`booktabs`)와 과학 벡터 도식(`Fig.`) 규칙

1. **세로선 없는 3선식 표 (`table.ieee`)**:
   - 모든 세로줄을 금지한다. 상단 굵은 실선(`1.1pt`), 헤더 구분선(`0.6pt`), 하단 굵은 실선(`1.1pt`)만 쓴다.
   - 표 캡션은 표 위 중앙에 `TABLE I` + 제목으로 둔다. 2~3열 요약표는 단일 컬럼 안(`.col-float`)에 두고, 4열 이상 상세 비교표는 전폭(`.span-float`, `column-span: all`)으로 배치한다.
   - 전폭 요소(`.span-float`) 두 개를 본문 문단 없이 연달아 붙이지 않는다(사이에 최소 2~4문단의 2단 본문을 두어 양쪽 단 높이를 균등하게 채운다).
2. **실제 시각 도식·정량 차트 필수 ("글상자 나열 금지")**:
   - 보고서에는 반드시 **2개 이상의 다중 패널(`(a)`, `(b)`) 벡터 SVG 도식(`Fig. 1`~`N`)**을 넣는다. 사각형 안에 글머리표 문장만 적은 텍스트 박스를 그림(`Fig.`)이라 부르지 않는다.
   - 주제에 맞는 **실제 시각 도해와 정량 그래프**를 직접 좌표 계산해 SVG로 그린다:
     - **시스템·메커니즘 구조도**: 계층 스택, 바이트 스팬/메모리 슬라이싱 단면도, 게이트·잠금·파이프라인, 노드-엣지 그래프 토폴로지.
     - **정량 데이터 차트**: 축·눈금·격자선이 있는 누적/비교 막대그래프, 다축 육각형 레이더 차트(Radar Plot), 2차원 파레토 전선 산점도/버블 차트(Scatter Plot).
   - 색상은 **정통 학술지 흑백·그레이스케일 인쇄 원칙(`#000000`~`#f7f7f7`)**을 기본으로 한다("논문은 색을 많이 쓰는 게 아니다"). 알록달록한 파스텔 배경(빨강·노랑·초록·파랑·보라 다색 상자)을 금지하며, 데이터 계열과 영역 구분은 **그레이스케일 명도 대비(`#111`, `#999`, `#eaeaea`, `#fff`)**, **SVG 빗금·격자 패턴(`<pattern>` diagonal/cross-hatch)**, **선 굵기 및 파선/점선(`solid`, `dashed`, `dotted`)**, **기하 마커(`●`, `○`, `□`, `◎`)**로 표현한다. 그림 캡션은 그림 아래 좌측 정렬(`Fig. 1. ...`)로 쓴다.

## 3. PDF 렌더링 및 전 페이지 시각 검수 절차 (생략 금지)

1. 임시 작업 폴더에 HTML을 작성한 뒤, 기존 브라우저 세션과 충돌하지 않도록 **격리된 임시 `--user-data-dir`**과 임시 출력 PDF 경로(`--print-to-pdf`), `--headless=new`, `--virtual-time-budget=3500`, `--no-pdf-header-footer` 옵션으로 Chrome 또는 Edge Headless를 실행한다(Windows PowerShell 5.1에서는 인자 따옴표 분리를 막기 위해 `Start-Process -Wait -PassThru -NoNewWindow`를 쓰고 생성된 파일의 `LastWriteTime`과 크기를 반드시 확인한 뒤 목적지로 이동하고 임시 프로필을 삭제한다).
2. 생성된 PDF를 반드시 이미지/PDF 읽기 도구로 열어 **1쪽부터 마지막 쪽까지 모든 페이지를 눈으로 검수**한다:
   - 제목이나 상단 러닝 헤더가 어색하게 두 줄로 꺾이지 않았는가?
   - 단폭 표나 참고문헌에서 긴 코드 경로가 오른쪽 단 경계를 뚫고 잘리지 않았는가?
   - SVG 도식 안의 글자와 원·화살표·축 라벨이 서로 겹치지 않는가?
   - 마지막 쪽에 참고문헌 몇 줄만 넘어가 페이지 80%가 비는 꼬리 넘침(Orphan Tail Page)이 없는가? (있으면 여백·행간을 미세 조정해 꽉 찬 페이지로 맞춘다.)
3. 검수를 통과한 뒤에만 결과 PDF 경로를 사용자에게 보고한다.
