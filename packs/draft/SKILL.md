---
name: draft
description: Draw true-to-scale or proportionally disciplined isometric technical illustrations in plain SVG + CSS across three modes: (A) measured spatial/trajectory data (robot paths, simulation episodes, sensor logs, floor plans), (B) software architecture and data flows (layered stacks, services, pipelines, queues, topologies), and (C) hardware/system exploded views (enclosures, PCBs, modules, ports, assembly stacks), with optional state-driven time/step/explode sliders. Use whenever the user wants an isometric, axonometric, or "technical drawing" style SVG figure, a system/architecture isometric diagram, an exploded hardware view, a robot/simulation replay, or says "등각 그림", "등각 도면", "기술 도면 스타일", "아키텍처 등각도", "시스템 분해도", "경로 다시 보기", "시간 자". Do NOT use for marketing illustrations, photoreal 3D, statistical charts/plots (use dataviz), ordinary page/app UI layouts (use frontend-design or stageshow), simple 2D flowcharts/ERDs/UML better read in 2D, or exact pin/breadboard electrical wiring (use wire).
---

# draft — 범용 등각 기술 도면 (SVG + CSS)

측정 자료, 소프트웨어 아키텍처·데이터 흐름, 하드웨어·시스템 분해도를 웹(SVG + CSS)에서 읽기 쉬운 등각 기술 도면으로 그린다. 그림은 꾸밈이 아니라 구조·비례·흐름의 정밀한 표현이다.

## 적용 범위 (3가지 모드)

작업 전에 대상이 어느 모드인지 먼저 고른다. **Mode B·C에서 Mode A의 로봇·충돌 벽·기둥 메타포를 절대 빌려 쓰지 않는다.**

| 모드 | 대상 | 핵심 부품 | 금지 메타포 |
|---|---|---|---|
| **Mode A** 실측 공간 · 주행 | 로봇 경로, 시뮬레이션 기록, 센서 로그, 실내 평면·장애물 | 받침판·눈금자, 기둥, 벽(낮은 턱), 이동체, 경로 시간 자 | — |
| **Mode B** 소프트웨어 아키텍처 · 데이터 흐름 | 계층 스택, 서비스·모듈, 요청/이벤트 파이프라인, 큐·DB, 에이전트·훅 구조 | 계층판(slab), 모듈 블록, 원통(DB), 슬롯(큐), 직교 흐름선 | 바퀴 달린 로봇·셔틀, 충돌 벽, 볼트 기둥, 미터 눈금자 |
| **Mode C** 하드웨어 · 시스템 분해도 | 인클로저·PCB·센서·배터리 적층, 기계·전자 부품 분해도, 포트·버스 연결 | Z축 분해 부품, 정렬 보조선(파선), 포트·커넥터 블록 | 로봇 주행 띠, 추상 소프트웨어 구름 아이콘 |

### 비적용 범위 (쓰지 않는다)
- 마케팅·감성 일러스트, 실사 3D·광택·네온·블러 그림자
- 수치 통계 차트·플롯·대시보드 (`dataviz` 사용)
- 일반 웹 페이지·앱 UI 화면 목업 (`frontend-design` 또는 `stageshow` 사용)
- 단순 2D 순서도·ERD·UML이 더 명확한 경우 (억지로 등각화하지 않고 2D 도식을 쓴다)
- 정확한 핀 번호·브레드보드 전기 배선도 (`wire` 사용)

## 공통 원칙 4개

1. **일관된 투영과 방향성.** 한 도면은 단일 카메라(기본 방위 80°·고도 42°)를 쓴다. 위에서 본 평면도(2D)와 등각 보기를 함께 둘 때는 방향을 맞춘다.
2. **근거 있는 크기와 비례.** Mode A·C의 실측 도면은 닿는 크기를 실제 치수 그대로 둔다(기둥 받침 = 충돌 반지름, 부품 크기 = 실측 치수). Mode B의 아키텍처 도면은 역할·계층에 맞는 일관된 격자 비례를 쓰고 임의로 들쭉날쭉하게 그리지 않는다.
3. **종이색 4톤 + 절제된 단일 강조색.** 바탕과 구조물은 종이색 4톤으로 통일한다. 핵심 주인공(이동체, 초점 모듈, 주 데이터 흐름)에만 어두운 톤(`black body`)과 단일 강조색(`accent`)을 쓴다.
4. **선은 반드시 무엇인가에 닿아 끝난다.** 흐름선·정렬 보조선·콜아웃 지시선 모두 허공에서 시작하거나 끝나지 않는다.

그 밖에: 물건 윤곽선은 1종(0.6 px, `vector-effect: non-scaling-stroke`), 그림자 효과(blur)·말풍선·알약 배지 금지. 글자는 입체 면 위에 난잡하게 겹쳐 쓰지 않고 **외곽 콜아웃 레인 + 지시선**, **번호 핀 + 하단 범례**, 또는 **계층판 빈 모서리의 짧은 머리표**로 배치한다 (`references/rules.md` 4절).

CSP가 엄격한 화면에 붙일 때: 인라인 스크립트, `style` 속성, `innerHTML`, 외부 자원을 쓰지 않는다. 스크립트는 별도 파일로 두고 DOM은 `createElementNS`·`setAttribute`·`textContent`로 만든다 (`examples/`가 그 방식이다). CSS도 별도 `.css` 파일로 둔다. 인라인 `<style>`과 CSP `'unsafe-inline'`은 단독 시험용 HTML에만 쓴다.

## 작업 순서

1. **모드 결정 (A / B / C)** 및 비적용 여부 확인. 2D 도식이 더 읽기 쉬우면 `draft`를 쓰지 않는다.
2. **치수 · 구성 명세 먼저 적기.**
   - Mode A: 방·장애물·이동체 실측 크기.
   - Mode B: 계층 목록, 모듈·저장소·큐 역할, 주/보조 데이터 흐름, 격자 비례.
   - Mode C: 부품 목록, 실측(또는 비례) 치수, Z축 분해 순서와 체결 축.
3. `references/rules.md`를 읽는다 (공통 선·면 4톤·콜아웃 배치·모드별 부품 규칙). 색은 **역할 토큰**으로 쓰고, 프로젝트에 이미 색 변수가 있으면 그것에 대응시킨다.
4. 슬라이더·단계 재생·분해 조작이 있으면 `references/motion.md`도 읽는다.
5. 구현할 때 모드에 맞는 참고 예제를 본다 (`examples/README.md`의 구분표 확인):
   - Mode B(아키텍처·데이터 흐름): `examples/arch.js`·`arch.css` 참고 (계층판·블록·큐·DB·직교 흐름선·외곽 콜아웃).
   - Mode A(실측 주행 리플레이): `examples/replay.js`·`replay.css` 참고.
   - Mode C(하드웨어 분해도): 공통 투영·입체 함수와 외곽 콜아웃 패턴만 가져온다. Mode B·C에서는 로봇·벽·기둥 함수를 가져오지 않는다.
   - 코드를 가져오면 `NOTICE`의 MIT 고지를 파일 머리에 남긴다.
6. 결과를 **원칙 4개 + 금지 메타포 미사용 + 콜아웃 가독성** 기준으로 스스로 점검하고, 어떤 크기·비례가 어떤 근거에서 나왔는지 1줄씩 보고한다.

## 파일

- `references/rules.md` — 공통 시각 문법, 콜아웃 규칙, Mode A/B/C 부품 규칙
- `references/motion.md` — 공통 결정론 움직임 원칙 및 Mode A/B/C 상태 연동 규칙
- `examples/` — Mode B(`arch.js`/`arch.css`) 및 Mode A(`replay.js`/`replay.css`) 참고 구현 (읽기용)
- `NOTICE` — anatomy(MIT) 저작권 고지
