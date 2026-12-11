// 표시 문구 · DOM 도우미 · 조작 패널 · 확인 창 · 알림. 데이터는 textContent로만 넣는다.
"use strict";

const AGENTS = { All: "전체", Claude: "Claude", Codex: "Codex", Antigravity: "Antigravity", Shared: "공유" };
const CATEGORIES = {
  All: "전체", ClewExtra: "clew 선택 기능", Skill: "스킬", Plugin: "플러그인",
  McpServer: "MCP 서버", Hook: "훅", Privacy: "수집",
};
const ORIGINS = { ClewManaged: "clew 관리", UserAdded: "사용자 추가" };

const $ = (id) => document.getElementById(id);
const send = (type, fields = {}) => window.ipc.postMessage(JSON.stringify({ type, ...fields }));
const stateLabel = (enabled) => (enabled ? "ON" : "OFF");

function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

// clew가 설치한 훅은 "선택 기능"에서 끈다. 나머지는 이유를 단정하지 않는다.
const managedByExtras = (item) =>
  !item.toggleable && item.origin === "ClewManaged" && item.category === "Hook";
const lockedReason = (item) =>
  managedByExtras(item) ? "clew 선택 기능에서 켜고 끕니다." : "이 항목은 여기서 바꿀 수 없습니다.";

function renderRail(item, onOpenExtras) {
  const rail = $("rail");
  if (!item) {
    rail.replaceChildren(
      el("h2", {}, "조작 패널"),
      el("p", { class: "muted" }, "목록에서 항목을 선택하면 전환을 미리 볼 수 있습니다."),
    );
    return;
  }
  const next = item.toggleable ? !item.enabled : item.enabled;
  const body = el("div", { class: "rail-body" },
    el("p", { class: "muted" }, `${AGENTS[item.agent]} · ${ORIGINS[item.origin]} · ${CATEGORIES[item.category]}`),
    el("h2", {}, item.name),
    el("p", { class: "muted" }, item.summary),
    el("div", { class: item.toggleable ? "transition" : "transition locked" },
      stateBox("현재", item.enabled),
      el("span", { class: "arrow", "aria-hidden": "true" }, "→"),
      stateBox(item.toggleable ? "전환 후" : "전환 불가", next)),
    el("h3", {}, "대상 경로"),
    el("code", {}, item.source_path),
  );
  if (item.detail) {
    // 비밀값은 스캐너가 이미 `***`로 가린 뒤에 넘긴다.
    const title = item.category === "McpServer" ? "상세 (비밀값은 ***)" : "상세";
    body.append(el("h3", {}, title), el("code", {}, item.detail));
  }
  const foot = el("div", { class: "rail-foot" });
  if (item.toggleable) {
    const button = el("button", { type: "button", class: "primary" }, item.enabled ? "끄기 ↗" : "켜기 ↗");
    button.addEventListener("click", () => send("PreviewToggle", { id: item.id }));
    foot.append(button);
  } else {
    foot.append(el("p", { class: "muted" }, lockedReason(item)));
    if (managedByExtras(item)) {
      const button = el("button", { type: "button", class: "primary" }, "clew 선택 기능 탭으로 이동 →");
      button.addEventListener("click", onOpenExtras);
      foot.append(button);
    }
  }
  rail.replaceChildren(body, foot);
}

function stateBox(caption, enabled) {
  return el("div", { class: "state" }, el("span", {}, caption), el("strong", {}, stateLabel(enabled)));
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
  $("confirm-run").textContent = running ? "적용 중" : "변경 실행";
}

let toastTimer;
function toast(ok, text) {
  clearTimeout(toastTimer);
  $("toast-text").textContent = text;
  $("toast").classList.toggle("error", !ok);
  $("toast").hidden = false;
  // 실패 문구는 읽고 닫을 때까지 남긴다.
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
// Esc도 취소와 같다. 적용 중에는 닫지 않는다.
$("confirm").addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  event.preventDefault();
  if (!$("confirm-cancel").disabled) $("confirm-cancel").click();
});
