# examples

이 폴더는 모드별 참고 구현이다 (읽기용). 필요한 함수만 참고해 새 코드를 쓰고, 코드를 가져오면 `../NOTICE`의 anatomy MIT 고지를 파일 머리에 남긴다.

- **`arch.js`, `arch.css`** — **Mode B (소프트웨어 아키텍처 · 데이터 흐름)** 참고 구현. 계층판, 서비스 블록, 큐 트레이, 저장소 원통, 직교 흐름선, 외곽 콜아웃 지시선, 단계 재생(`setStep`)을 포함한다.
- **`replay.js`, `replay.css`** — **Mode A (실측 경로 다시 보기)** 참고 구현. 방·벽·기둥·궤도형 로봇·경로 시간 자·오도메트리를 포함한다.

> **주의 (Mode B · Mode C 작업 시):** 아래 표의 **Mode A 전용 함수**(로봇, 벽, 기둥, 주행 띠)는 소프트웨어 아키텍처나 하드웨어 분해도에서 가져오지 않는다. Mode B는 `arch.js`·`arch.css`를 우선 참고한다.

## 1. Mode B 참고 함수 (`arch.js`)

| 규칙 | 함수 | 용도 |
|---|---|---|
| 계층판 · 구역 머리표 | `drawSlab` | 얇은 등각 계층판 + 빈 모서리 짧은 식별자 |
| 모듈 · 큐 · 저장소 | `drawModule`, `drawStorage` | 서비스 블록(`black body` 초점), 슬롯 큐 트레이, 원통 DB |
| 직교 데이터 흐름 | `drawConduit` | 블록 면/포트에 닿는 X/Y/Z 직교 흐름선 + 화살표 |
| 외곽 콜아웃 · 지시선 | `drawCallout` | 좌/우 레인 정렬 텍스트 + 1번 꺾임 지시선 + 앵커 점 |
| 단계 재생 (상태 기반) | `renderArchitecture`, `setStep` | CSS keyframe 없이 DOM 재사용으로 활성 모듈·흐름 갱신 |

## 2. 모든 모드 공통 투영 · 입체 함수 (`arch.js` / `replay.js`)

| 규칙 | 함수 | 용도 |
|---|---|---|
| 카메라 · 투영 | `cameraOf`, `iso`, `depthOf`, `towardViewer` | 방위 80°·고도 42° 등각 투영과 깊이 계산 |
| 입체 그리기 | `drawSolid`, `extrude`, `cylinder`, `prism`, `roundedPlan`, `stadium` | 블록·계층판·원통·경사면 생성 및 4톤 음영 |
| 앞뒤 정렬 | `inFront`, `orderShapes` | 화가 알고리즘 깊이 정렬 |
| 그림판 프레임 | `frameOf`, `boundsOf` | viewBox 자동 계산 (`replay.js`) |
| CSP 안전 DOM · 재사용 | `el`, `sv`, `redraw`, `line`, `dot` | 인라인 스타일/`innerHTML` 없는 SVG 생성 및 갱신 |

## 3. Mode A 전용 함수 (`replay.js` — 실측 공간 · 주행 리플레이)

| 규칙 | 함수 | 비고 |
|---|---|---|
| 받침판 · 눈금 자 | `drawBase` | 실측 방 바닥·1 m 격자·눈금자 |
| 기둥 · 벽 | `pillar`, `wall`, `isoShapes`, `planShapes` | 충돌 장애물·낮은 턱 cutaway |
| 궤도형 로봇 | `chassisOf`, `robotIso`, `robotPlan`, `tread` | Mode B/C 사용 금지 |
| 경로 시간 자 | `trailOf`, `drawTrail`, `layTrail`, `drawGoal` | 이동체 폭 기반 띠·1 s 가로대 |
| 오도메트리 · 보간 | `poseAt`, `odometryOf`, `readOut`, `tick` | 주행 자세 보간 및 표본 표시 |

## CSS 변수 대응

색 변수는 `arch.css` / `replay.css`가 쓰는 역할 토큰 이름(`--card`, `--grid`, `--field`, `--fill`, `--line`, `--line-strong`, `--sub`, `--gray`, `--ink`, `--text`, `--accent`, `--accent-ink`, `--accent-soft`, `--hair`, `--bg`, `--muted`, `--mono`)을 대상 프로젝트의 CSS 변수로 바꿔 쓴다.
