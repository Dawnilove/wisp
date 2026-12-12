// 각 하네스 항목의 간략한 한국어 역할 설명 생성기. 비밀값이나 경로나 상세를 설명으로 재활용하지 않는다.
"use strict";

const EXTRA_DESCRIPTIONS = {
  "reply-guard": "Claude 응답이 한국어·간결 문체 규칙을 따랐는지 종료 시점에 점검합니다.",
  "compact-handoff": "자동 컴팩트 직후 HANDOFF.compact.md를 읽어 문맥을 이어받습니다.",
  "token-gate-claude": "Claude에서 30초 이상 전면 대기나 과대 출력 명령을 실행 전 차단합니다.",
  "token-gate-codex": "Codex에서 30초 이상 전면 대기나 과대 출력 명령을 실행 전 차단합니다.",
  "token-gate-antigravity": "Antigravity에서 긴 대기·과대 출력 셸 명령을 실행 전 차단합니다.",
  "session-length-claude": "Claude 세션이 길어지면 인계·컴팩트를 안내합니다 (30분 쿨다운).",
  "session-length-codex": "Codex 세션이 길어지면 인계·새 세션 전환을 안내합니다.",
  "verify-gate": "Claude 턴 종료 시 수정된 Python 파일의 구문 오류를 자동 검사합니다.",
  "project-rules": "팀 Git을 오염시키지 않는 사용자 전용 프로젝트 규칙을 자동 주입합니다.",
  "clew-sh": "고속 Rust 셸 MCP(clew-sh) 우선 사용 규칙과 가드 안내를 주입합니다.",
  "codex-rules": "Codex 실행 안전 규칙(clew.rules)을 설치해 위험 명령을 제한합니다.",
  agents: "공통 보조 에이전트 정의 파일을 에이전트 설정 폴더에 설치합니다.",
};

const HOOK_EVENTS = {
  SessionStart: "세션 시작 시",
  SessionEnd: "세션 종료 시",
  UserPromptSubmit: "프롬프트 전송 시",
  PreToolUse: "도구 실행 전",
  PostToolUse: "도구 실행 후",
  PostToolUseFailure: "도구 실패 시",
  PostToolBatch: "도구 묶음 완료 후",
  Stop: "응답 종료 시",
  StopFailure: "응답 실패 시",
  PreInvocation: "호출 시작 전",
  PostInvocation: "호출 완료 후",
  PostCompact: "컴팩트 완료 후",
  PermissionRequest: "권한 요청 시",
  SubagentStart: "하위 에이전트 시작 시",
  SubagentStop: "하위 에이전트 종료 시",
  TeammateIdle: "협업 에이전트 대기 시",
  Elicitation: "입력 요청 시",
  ElicitationResult: "입력 응답 후",
  Interrupt: "중단 시",
};

const CATEGORY_HINTS = {
  ClewExtra: "clew가 관리하는 선택 규칙과 안전 훅 묶음입니다.",
  Skill: "특정 작업 절차를 수행하는 재사용 스킬입니다.",
  Plugin: "에이전트 기능을 확장하는 설치 플러그인입니다.",
  McpServer: "외부 도구·셸·API를 연결하는 MCP 서버입니다.",
  Hook: "세션·도구 실행 시점에 자동 발동하는 훅입니다.",
  Privacy: "로컬 훅 신호 수집 및 프라이버시 제어입니다.",
};

const HAS_KOREAN = /[가-힣]/;
const cleanSpaces = (text) => String(text || "").replace(/\s+/g, " ").trim();

function describeHook(item) {
  const when = HOOK_EVENTS[item.name] || `${item.name} 이벤트 시`;
  const raw = `${item.summary || ""} ${item.detail || ""}`.toLowerCase();
  if (raw.includes("clew-hook.py") || raw.includes("clew.hook")) {
    if (raw.includes("token_gate")) return `${when} 긴 대기·과대 출력 명령을 차단하는 clew 토큰 관문입니다.`;
    if (raw.includes("session_length")) return `${when} 세션 길이를 점검해 인계·컴팩트를 안내합니다.`;
    if (raw.includes("verify_gate")) return `${when} 수정된 Python 파일의 구문 오류를 검사합니다.`;
    if (raw.includes("project_rules")) return `${when} 현재 프로젝트의 격리 규칙을 주입합니다.`;
    if (raw.includes("turn_start")) return `${when} clew 신호 기록과 대기 알림을 확인합니다.`;
    if (raw.includes("turn_end")) return `${when} 턴 종료 신호를 기록해 규칙 진화에 활용합니다.`;
    if (raw.includes("reply_guard")) return `${when} 응답 문체·언어 규칙 준수를 점검합니다.`;
    if (raw.includes("compact")) return `${when} 컴팩트 직후 인계 문서를 읽어 문맥을 복구합니다.`;
    return `${when} 실행되는 clew 관리 훅입니다.`;
  }
  if (raw.includes("korean-reply-guard")) return `${when} 한국어 답변 규칙을 검사하는 사용자 훅입니다.`;
  if (raw.includes("read-handoff-after-compact")) return `${when} 컴팩트 후 인계 문서를 자동으로 읽습니다.`;
  if (raw.includes("reminder.txt")) return `${when} 세션 시작 리마인더 문구를 출력합니다.`;
  if (raw.includes("agent-hooks") || raw.includes("orca")) return `${when} Orca 세션 상태와 이벤트를 동기화하는 훅입니다.`;
  return `${when} 실행되는 사용자 훅입니다.`;
}

function describeMcp(item) {
  const key = (item.name || "").toLowerCase();
  if (key.includes("clew-sh")) return "고속 Rust 셸 MCP입니다. rg·fd·jq·run_batch 내장과 비밀 파일 가드를 제공합니다.";
  if (key.includes("beot")) return "Beot 협업 서버와 작업·문서·채팅을 연동하는 MCP 서버입니다.";
  if (key.includes("vercel")) return "Vercel 프로젝트와 배포 상태를 조회하는 원격 MCP 서버입니다.";
  if (key.includes("qmd")) return "Obsidian 볼트 시맨틱 검색을 제공하는 로컬 MCP 서버입니다.";
  const sum = cleanSpaces(item.summary);
  if (sum.startsWith("remote")) return "원격 HTTP 방식으로 외부 도구를 연결하는 MCP 서버입니다.";
  if (sum.startsWith("stdio")) return "로컬 프로세스 방식으로 도구를 연결하는 MCP 서버입니다.";
  return "외부 도구를 연결하는 MCP 서버입니다.";
}

function describePlugin(item) {
  const key = (item.name || "").toLowerCase();
  if (key.includes("egm")) return "설계·계획 문서를 다각도로 심층 검토하는 EGM 리뷰 플러그인입니다.";
  if (key.includes("frontend-design")) return "웹 화면·UI 컴포넌트 디자인 품질을 높이는 공식 프론트엔드 플러그인입니다.";
  if (key.includes("ponytail")) return "작업 흐름 보조 및 확장 도구를 제공하는 사용자 플러그인입니다.";
  if (key.includes("clew-band") || key.includes("agent-guard")) return "비밀 파일 읽기·위험 편집을 차단하는 clew 가드 플러그인입니다.";
  if (key.includes("obsidian")) return "Obsidian 볼트·Markdown·Canvas·Bases 작업을 지원하는 플러그인입니다.";
  return `${AGENTS[item.agent] || item.agent} 확장 플러그인입니다.`;
}

function originalSkillSummary(item) {
  if (!item || item.category !== "Skill") return "";
  const raw = cleanSpaces(item.summary);
  if (!raw || HAS_KOREAN.test(raw)) return "";
  return raw;
}

function describeItem(item) {
  if (!item) return "";
  switch (item.category) {
    case "ClewExtra":
      return EXTRA_DESCRIPTIONS[item.name] || "clew가 제공하는 선택 기능(규칙·훅)입니다.";
    case "Hook":
      return describeHook(item);
    case "McpServer":
      return describeMcp(item);
    case "Plugin":
      return describePlugin(item);
    case "Privacy":
      return item.enabled
        ? "로컬 전용 훅 신호를 수집 중입니다. 외부 전송 없이 PC 내부(~/.clew)에만 저장됩니다."
        : "로컬 신호 수집이 일시 중지된 상태입니다. 원할 때 다시 켤 수 있습니다.";
    case "Skill": {
      const raw = cleanSpaces(item.summary);
      if (!raw) return "SKILL.md에 요약 설명이 없는 스킬입니다. 대상 경로에서 본문을 확인하세요.";
      if (!HAS_KOREAN.test(raw)) return "에이전트가 작업할 때 참고하는 스킬입니다.";
      return raw;
    }
    default:
      return "하네스 관리 항목입니다.";
  }
}
