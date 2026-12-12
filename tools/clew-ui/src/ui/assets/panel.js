// 표시 문구 · DOM 도우미 · 조작 패널 · 확인 창 · 알림. 데이터는 textContent로만 넣는다.
"use strict";

const AGENTS = { All: "전체", Claude: "Claude", Codex: "Codex", Antigravity: "Antigravity", Shared: "공유" };
const CATEGORIES = {
  All: "전체", ClewExtra: "선택 기능", Skill: "스킬", Plugin: "플러그인",
  McpServer: "MCP", Hook: "훅", Privacy: "수집",
};
const ORIGINS = { ClewManaged: "clew 관리", UserAdded: "사용자 추가" };

const $ = (id) => document.getElementById(id);
const send = (type, fields = {}) => window.ipc.postMessage(JSON.stringify({ type, ...fields }));
const stateLabel = (enabled) => (enabled ? "켜짐" : "꺼짐");

function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

const managedByExtras = (item) =>
  !item.toggleable && item.origin === "ClewManaged" && item.category === "Hook";
const lockedReason = (item) =>
  managedByExtras(item) ? "clew 선택 기능에서 켜고 끕니다." : "이 항목은 여기서 바꿀 수 없습니다.";

function renderRail(item, onOpenExtras, onClose) {
  const rail = $("rail");
  if (!item) {
    rail.hidden = true;
    rail.replaceChildren();
    return;
  }
  rail.hidden = false;

  const closeBtn = el("button", { type: "button", class: "rail-close", "aria-label": "조작 패널 닫기" }, "닫기");
  closeBtn.addEventListener("click", onClose);
  const head = el("div", { class: "rail-head" },
    el("span", { class: "rail-meta" }, `${AGENTS[item.agent]} · ${ORIGINS[item.origin]} · ${CATEGORIES[item.category]}`),
    closeBtn);

  const next = item.toggleable ? !item.enabled : item.enabled;
  const descWrap = el("div", { class: "desc-box" }, el("p", {}, describeItem(item)));
  const orig = originalSkillSummary(item);
  if (orig) descWrap.append(el("p", { class: "orig-desc" }, orig));

  const body = el("div", { class: "rail-body" },
    el("h2", {}, item.name),
    descWrap,
    el("div", { class: item.toggleable ? "transition" : "transition locked" },
      stateBox("현재", item.enabled),
      el("span", { class: "arrow", "aria-hidden": "true" }, "→"),
      stateBox(item.toggleable ? "전환 후" : "전환 불가", next)),
    el("h3", {}, "대상 경로"),
    el("code", {}, item.source_path),
  );
  if (item.tokens > 0) {
    body.append(
      el("h3", {}, "턴당 고정 비용 (근사)"),
      el("code", {}, `약 ${item.tokens.toLocaleString()} tok / 턴 (SKILL.md description)`),
    );
  }
  if (item.detail) {
    const title = item.category === "McpServer" ? "상세 (비밀값은 ***)" : "상세";
    body.append(el("h3", {}, title), el("code", {}, item.detail));
  }

  const foot = el("div", { class: "rail-foot" });
  if (item.toggleable) {
    const label = item.enabled ? "끄기 미리보기" : "켜기 미리보기";
    const button = el("button", { type: "button", class: "primary" }, label);
    button.addEventListener("click", () => send("PreviewToggle", { id: item.id }));
    foot.append(button);
  } else {
    foot.append(el("p", { class: "muted" }, lockedReason(item)));
    if (managedByExtras(item)) {
      const button = el("button", { type: "button", class: "primary" }, "선택 기능 탭으로 이동 →");
      button.addEventListener("click", onOpenExtras);
      foot.append(button);
    }
  }
  rail.replaceChildren(head, body, foot);
}

function stateBox(caption, enabled) {
  return el("div", { class: "state" }, el("span", {}, caption), el("strong", {}, stateLabel(enabled)));
}

function renderCoreArchitecture(items, onOpenFilter, onResetView, onClose) {
  const rail = $("rail");
  rail.hidden = false;

  const list = items || [];
  const countOf = (pred) => {
    const matched = list.filter(pred);
    const on = matched.filter((i) => i.enabled).length;
    return `${on} / ${matched.length}`;
  };

  const closeBtn = el("button", { type: "button", class: "rail-close", "aria-label": "구조 패널 닫기" }, "닫기");
  closeBtn.addEventListener("click", onClose);
  const head = el("div", { class: "rail-head" },
    el("span", { class: "rail-meta" }, "clew v1.3 · 5계층 모듈 아키텍처"),
    closeBtn);

  const layers = [
    {
      tier: "L0", title: "코어 규칙 · 보안 계약",
      modules: "rules/ · BLUEPRINT.md · pre_commit.py",
      stat: `수집 ${countOf((i) => i.category === "Privacy")}`,
      desc: "전역 협업·안전 규칙과 비밀값 마스킹 불변식을 보관하는 최하위 기준 계층입니다.",
      filter: { category: "Privacy" },
    },
    {
      tier: "L1", title: "CLI · 동기화 · 선택 기능 엔진",
      modules: "clew/cli.py · core/install.py · core/extras.py",
      stat: `선택 기능 ${countOf((i) => i.category === "ClewExtra")}`,
      desc: "도구별 설정 배포(sync)와 12종 선택 기능 토글을 담당하는 엔진 계층입니다.",
      filter: { category: "ClewExtra" },
    },
    {
      tier: "L2", title: "훅 · 가드 모듈 (5종)",
      modules: "core/hook.py · core/hooks/{token_gate, session_length, verify_gate, reply_guard, compact_handoff}",
      stat: `훅 ${countOf((i) => i.category === "Hook")}`,
      desc: "토큰 절감, 세션 길이 감시, 완료 전 검증, 압축 인계를 담당하는 독립 훅 모듈입니다.",
      filter: { category: "Hook" },
    },
    {
      tier: "L3", title: "에이전트 행성계 · 성좌 자산",
      modules: "Claude · Codex · Antigravity · 공유 (스킬 · MCP · 플러그인)",
      stat: `스킬 ${countOf((i) => i.category === "Skill")} · MCP ${countOf((i) => i.category === "McpServer")} · 플러그인 ${countOf((i) => i.category === "Plugin")}`,
      desc: "각 AI 에이전트에 배포된 위성 묶음과 외곽에서 기운을 주는 독립 사용자 성좌입니다.",
      filter: { category: "All" },
    },
    {
      tier: "L4", title: "네이티브 GUI · WebGL2 시각화",
      modules: "tools/clew-ui (scanner · toggle · bridge) · shaders.js · graph.js · panel.js",
      stat: `전체 ${countOf(() => true)}`,
      desc: "읽기 전용 디스크 스캔, 가역 토글 브리지, 3D 털실 행성계 렌더러로 분리된 UI 계층입니다.",
      filter: null,
    },
  ];

  const cards = layers.map((layer) => {
    const card = el("div", { class: "arch-card" },
      el("div", { class: "arch-head" },
        el("span", { class: "arch-tier" }, layer.tier),
        el("strong", {}, layer.title),
        el("span", { class: "arch-stat" }, layer.stat)),
      el("p", { class: "arch-desc" }, layer.desc),
      el("code", { class: "arch-mod" }, layer.modules));
    if (layer.filter) {
      const btn = el("button", { type: "button", class: "arch-go" }, "항목 목록 보기 →");
      btn.addEventListener("click", () => onOpenFilter(layer.filter));
      card.append(btn);
    }
    return card;
  });

  const body = el("div", { class: "rail-body" },
    el("h2", {}, "clew 항성 · 계층 모듈 구조"),
    el("div", { class: "desc-box" },
      el("p", {}, "clew는 규칙·동기화·훅 가드·에이전트 자산·GUI를 5개 계층으로 분리해 서로 독립적으로 교체·검증할 수 있습니다.")),
    el("div", { class: "arch-layers" }, ...cards),
  );

  const resetBtn = el("button", { type: "button", class: "primary" }, "행성계 시점 초기화");
  resetBtn.addEventListener("click", () => {
    onResetView();
    onClose();
  });
  const foot = el("div", { class: "rail-foot" }, resetBtn);
  rail.replaceChildren(head, body, foot);
}

const PROPOSAL_KINDS = { append: "추가", replace: "수정", remove: "삭제" };

function renderDiffPreview(preview) {
  const pre = el("pre", { class: "evo-diff" });
  const lines = String(preview || "").split("\n");
  for (const line of lines) {
    let cls = "diff-ctx";
    if (line.startsWith("+")) cls = "diff-add";
    else if (line.startsWith("-")) cls = "diff-del";
    else if (line.startsWith("!")) cls = "diff-warn";
    pre.append(el("span", { class: cls }, line), "\n");
  }
  return pre;
}

function renderEvolutionHub(proposals, busy, onAction, onClose) {
  const rail = $("rail");
  rail.hidden = false;
  const list = proposals || [];

  const closeBtn = el("button", { type: "button", class: "rail-close", "aria-label": "진화 관제소 닫기" }, "닫기");
  closeBtn.addEventListener("click", onClose);
  const head = el("div", { class: "rail-head" },
    el("span", { class: "rail-meta" }, `항성 진화 관제소 · 대기 ${list.length}건`),
    closeBtn);

  const scanBtn = el(
    "button",
    { type: "button", class: "primary evo-scan-btn", ...(busy ? { disabled: "" } : {}) },
    busy ? "신호 분석 · 처리 중..." : "최근 14일 신호 자동 분석 · 제안 생성",
  );
  scanBtn.addEventListener("click", () => onAction("EvolveAuto", {}));

  const intro = el("div", { class: "desc-box" },
    el("p", {}, "터미널 명령 없이 최근 14일 로컬 신호(반복 오류 · 빠른 재시도 · 토큰 초과)를 분석해 규칙 후보를 생성합니다. 승인 · 거절 시 OS 확인 창이 열립니다."),
    scanBtn,
  );

  const cardsWrap = el("div", { class: "evo-list" });
  if (list.length === 0) {
    cardsWrap.append(
      el("div", { class: "evo-empty" },
        el("strong", {}, "대기 중인 제안이 없습니다."),
        el("p", {}, "위 [최근 14일 신호 자동 분석 · 제안 생성] 버튼을 눌러 새 개선 후보를 찾아보세요.")),
    );
  } else {
    for (const p of list) {
      const kindLabel = PROPOSAL_KINDS[p.kind] || p.kind;
      const snoozeNote = p.snoozed_until ? ` · 보류(~${p.snoozed_until.slice(0, 10)})` : "";
      const approveBtn = el("button", { type: "button", class: "primary evo-btn", ...(busy ? { disabled: "" } : {}) }, "승인");
      const laterBtn = el("button", { type: "button", class: "ghost evo-btn", ...(busy ? { disabled: "" } : {}) }, "7일 보류");
      const rejectBtn = el("button", { type: "button", class: "ghost evo-btn danger", ...(busy ? { disabled: "" } : {}) }, "거절");

      approveBtn.addEventListener("click", () => onAction("ApproveProposal", { id: p.id }));
      laterBtn.addEventListener("click", () => onAction("SnoozeProposal", { id: p.id, days: 7 }));
      rejectBtn.addEventListener("click", () => onAction("RejectProposal", { id: p.id }));

      const card = el("article", { class: "evo-card" },
        el("div", { class: "evo-head" },
          el("span", { class: `evo-kind kind-${p.kind}` }, kindLabel),
          el("span", { class: "evo-agent" }, p.agent),
          el("span", { class: "evo-date" }, `${(p.created || "").slice(0, 10)}${snoozeNote}`)),
        el("h3", { class: "evo-summary" }, p.summary || p.id),
        renderDiffPreview(p.preview),
        el("div", { class: "evo-actions" }, approveBtn, laterBtn, rejectBtn),
      );
      cardsWrap.append(card);
    }
  }

  const body = el("div", { class: "rail-body" },
    el("h2", {}, "규칙 진화 · 승인 큐"),
    intro,
    cardsWrap,
  );
  const foot = el("div", { class: "rail-foot" },
    el("p", { class: "muted" }, "승인된 규칙은 로컬 profile Git에 커밋되며 `clew rollback`으로 언제든 되돌릴 수 있습니다."));
  rail.replaceChildren(head, body, foot);
}

function openConfirm(item, preview) {
  $("confirm-change").textContent = `${item.name}  ${stateLabel(item.enabled)} → ${stateLabel(!item.enabled)}`;
  $("confirm-path").textContent = item.source_path;
  $("confirm-preview").textContent = preview;
  $("confirm").dataset.id = item.id;
  setRunning(false);
  $("confirm").showModal();
  $("confirm-cancel").focus();
}

function setRunning(running) {
  const dialog = $("confirm");
  dialog.classList.toggle("running", running);
  $("confirm-run").disabled = running;
  $("confirm-cancel").disabled = running;
  $("confirm-run").textContent = running ? "확인 중" : "변경 실행";
}

let toastTimer;
function toast(ok, text) {
  clearTimeout(toastTimer);
  $("toast-text").textContent = text;
  $("toast").classList.toggle("error", !ok);
  $("toast").hidden = false;
  if (ok) toastTimer = setTimeout(() => { $("toast").hidden = true; }, 6000);
}

$("toast-close").addEventListener("click", () => { $("toast").hidden = true; });
$("confirm-run").addEventListener("click", () => {
  setRunning(true);
  send("ApplyToggle", { id: $("confirm").dataset.id });
});
$("confirm-cancel").addEventListener("click", () => {
  $("confirm").close();
  send("CancelToggle");
});
$("confirm").addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  event.preventDefault();
  if (!$("confirm-cancel").disabled) $("confirm-cancel").click();
});
