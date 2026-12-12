// 필터 조작 · 목록 · 모드 전환 · 패널 겹침 및 초점 복귀. 필터 규칙은 Rust(`ui_state`)가 가진다.
"use strict";

let report = { items: [], warnings: [], token_costs: [], pending_count: 0, pending_proposals: [] };
let counts = null;
let filter = { agent: "All", category: "All", search: "", only_disabled: false };
let visible = null;
let selectedId = null;
let corePanelOpen = false;
let evolvePanelOpen = false;
let evolveBusy = false;
let viewMode = "graph";
let lastFocusEl = null;

const itemOf = (id) => report.items.find((item) => item.id === id);

function updatePanelLayout() {
  const open = corePanelOpen || evolvePanelOpen || Boolean(selectedId && itemOf(selectedId));
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const sheetW = $("sheet").getBoundingClientRect().width;
  const overlay = open && (vw < 1000 || vh < 700 || (vw < 1120 && sheetW < 620));
  document.body.classList.toggle("panel-open", open);
  document.body.classList.toggle("panel-overlay", overlay);
  $("scrim").hidden = !overlay;
  $("sheet").inert = overlay;
}

function setMode(mode) {
  viewMode = mode === "list" ? "list" : "graph";
  const isGraph = viewMode === "graph";
  if (!isGraph && corePanelOpen) closePanel();
  document.body.classList.toggle("graph-mode", isGraph);
  $("graph-stage").hidden = !isGraph;
  $("list-wrap").hidden = isGraph;
  const sheet = $("sheet");
  if (isGraph) {
    sheet.removeAttribute("aria-labelledby");
    sheet.setAttribute("aria-label", "실타래 관계도");
  } else {
    sheet.removeAttribute("aria-label");
    sheet.setAttribute("aria-labelledby", "list-title");
  }
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === viewMode));
  }
  ClewGraph.setActive(isGraph);
  if (isGraph) ClewGraph.setData(report.items, report.items.length, selectedId, false, report.token_costs, report.pending_count);
}

function setFilter(change) {
  filter = { ...filter, search: $("search").value, ...change };
  send("SetFilter", filter);
}

function openExtras() {
  $("search").value = "";
  setMode("list");
  send("OpenExtras");
}

function closePanel() {
  if (!selectedId && !corePanelOpen && !evolvePanelOpen) return;
  selectedId = null;
  corePanelOpen = false;
  evolvePanelOpen = false;
  for (const row of $("list").children) row.classList.remove("selected");
  renderRail(null, openExtras, closePanel);
  updatePanelLayout();
  ClewGraph.setData(report.items, report.items.length, null, true, report.token_costs, report.pending_count);
  if (lastFocusEl && document.contains(lastFocusEl) && !lastFocusEl.closest("[hidden]")) {
    lastFocusEl.focus();
  } else if (viewMode === "graph") {
    $("graph-overlay").focus();
  }
}

function handleEvolutionAction(type, fields) {
  if (evolveBusy) return;
  evolveBusy = true;
  if (evolvePanelOpen) {
    renderEvolutionHub(report.pending_proposals, true, handleEvolutionAction, closePanel);
  }
  send(type, fields);
}

function openEvolutionHub(triggerEl) {
  if (triggerEl) lastFocusEl = triggerEl;
  selectedId = null;
  corePanelOpen = false;
  evolvePanelOpen = true;
  for (const row of $("list").children) row.classList.remove("selected");
  renderEvolutionHub(report.pending_proposals, evolveBusy, handleEvolutionAction, closePanel);
  updatePanelLayout();
}

function openCoreArchitecture(triggerEl) {
  if (triggerEl) lastFocusEl = triggerEl;
  selectedId = null;
  evolvePanelOpen = false;
  corePanelOpen = true;
  for (const row of $("list").children) row.classList.remove("selected");
  renderCoreArchitecture(
    report.items,
    (nextFilter) => {
      closePanel();
      setMode("list");
      setFilter(nextFilter);
    },
    () => ClewGraph.resetView(),
    closePanel,
  );
  updatePanelLayout();
}

function select(id, triggerEl) {
  if (triggerEl) lastFocusEl = triggerEl;
  corePanelOpen = false;
  evolvePanelOpen = false;
  selectedId = id && itemOf(id) ? id : null;
  for (const row of $("list").children) row.classList.toggle("selected", row.dataset.id === selectedId);
  renderRail(itemOf(selectedId), openExtras, closePanel);
  updatePanelLayout();
  ClewGraph.setData(report.items, report.items.length, selectedId, true, report.token_costs, report.pending_count);
}

function row(item) {
  const desc = describeItem(item);
  const tokSuffix = item.tokens > 0 ? ` · 약 ${item.tokens.toLocaleString()} tok` : "";
  const pick = el("button", { type: "button", class: "pick" },
    el("span", { class: "title" },
      el("strong", {}, item.name),
      el("small", {}, desc),
      el("span", { class: "meta-inline" }, `${AGENTS[item.agent]} · ${ORIGINS[item.origin]}${tokSuffix}`)),
    el("span", { class: "meta-col" }, AGENTS[item.agent]),
    el("span", { class: "meta-col" }, item.tokens > 0 ? `약 ${item.tokens.toLocaleString()} tok` : ORIGINS[item.origin]));
  pick.addEventListener("click", () => select(item.id, pick));

  const state = el("div", { class: item.enabled ? "status on" : "status" },
    el("span", { class: "state-text" }, stateLabel(item.enabled)));
  if (item.toggleable) {
    const toggle = el("button", {
      type: "button", class: "switch", role: "switch",
      "aria-checked": String(item.enabled), "aria-label": `${item.name} ${stateLabel(item.enabled)}`,
    });
    toggle.addEventListener("click", () => {
      select(item.id, toggle);
      send("PreviewToggle", { id: item.id });
    });
    state.append(toggle);
  } else {
    state.append(el("span", { class: "lock", title: lockedReason(item) }, "잠김"));
  }
  const node = el("li", { class: item.id === selectedId ? "selected" : "" }, pick, state);
  node.dataset.id = item.id;
  return node;
}

function renderView(view) {
  filter = {
    agent: view.agent, category: view.category,
    search: view.search, only_disabled: view.only_disabled,
  };
  for (const button of document.querySelectorAll("[data-origin]")) {
    button.setAttribute("aria-pressed", String(button.dataset.origin === view.origin));
  }
  for (const [group, current] of [["tabs", view.category], ["agents", view.agent]]) {
    for (const button of $(group).children) {
      button.setAttribute("aria-pressed", String(button.dataset.value === current));
    }
  }
  $("only-disabled").checked = view.only_disabled;

  const shown = new Set(view.visible);
  const next = report.items.filter((item) => shown.has(item.id));
  if (selectedId && !shown.has(selectedId)) {
    selectedId = null;
    renderRail(null, openExtras, closePanel);
    updatePanelLayout();
  }
  if (!visible || next.length !== visible.length || next.some((item, i) => item !== visible[i])) {
    visible = next;
    $("list").replaceChildren(...visible.map(row));
    $("list").scrollTop = 0;
  }
  $("list").classList.toggle("empty", visible.length === 0);
  $("shown").textContent = `${visible.length}개 표시`;
  ClewGraph.setData(report.items, report.items.length, selectedId, false, report.token_costs, report.pending_count);
}

function renderCounts() {
  $("total").textContent = `전체 자산 ${counts.total}`;
  $("states").textContent = `켜짐 ${counts.enabled} · 꺼짐 ${counts.disabled}`;
  for (const [origin, count] of [["ClewManaged", counts.managed], ["UserAdded", counts.user]]) {
    const button = document.querySelector(`[data-origin="${origin}"]`);
    button.textContent = `${ORIGINS[origin]} ${count}`;
    button.style.flexGrow = Math.max(1, count);
  }
  for (const tab of $("tabs").children) {
    tab.lastChild.textContent = counts.categories[tab.dataset.value];
  }
  $("warning-button").textContent = `경고 ${counts.warnings}`;
  $("warning-button").classList.toggle("some", counts.warnings > 0);
  const lines = report.warnings.map((warning) =>
    el("p", {}, warning.message, el("code", {}, warning.source_path)));
  $("warnings").replaceChildren(...(lines.length ? lines : [el("p", {}, "경고가 없습니다.")]));

  const pendingN = report.pending_count || 0;
  const label = pendingN > 0 ? `진화 관제소 · ${pendingN}` : "진화 관제소";
  for (const id of ["graph-evolve", "open-evolve"]) {
    const btn = $(id);
    if (btn) {
      btn.textContent = label;
      btn.classList.toggle("has-pending", pendingN > 0);
    }
  }
}

const handlers = {
  Report(message) {
    const first = counts === null;
    ({ report, counts } = message);
    if (message.notice || first) evolveBusy = false;
    renderCounts();
    if (first) $("search").value = message.view.search;
    visible = null;
    const top = $("list").scrollTop;
    renderView(message.view);
    $("list").scrollTop = top;
    if (selectedId) select(selectedId);
    else if (evolvePanelOpen) {
      renderEvolutionHub(report.pending_proposals, false, handleEvolutionAction, closePanel);
    }
    if (message.notice) {
      $("confirm").close();
      toast(...message.notice);
    }
  },
  View: (message) => renderView(message.view),
  Preview(message) {
    const item = itemOf(message.id);
    if (item) openConfirm(item, message.preview);
  },
  Applying() {
    setRunning(true);
    if (evolvePanelOpen) {
      evolveBusy = true;
      renderEvolutionHub(report.pending_proposals, true, handleEvolutionAction, closePanel);
    }
  },
  Cancelled() {},
  Error(message) {
    evolveBusy = false;
    if (evolvePanelOpen) {
      renderEvolutionHub(report.pending_proposals, false, handleEvolutionAction, closePanel);
    }
    $("confirm").close();
    toast(false, message.message);
  },
};

window.clewReceive = (base64) => {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const message = JSON.parse(new TextDecoder().decode(bytes));
  handlers[message.type]?.(message);
};

// 이전 버전의 낮 설정도 유지한다. 저장값이 없으면 관계도와 같은 밤 테마로 연다.
function readTheme() {
  try {
    return localStorage.getItem("theme") === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem("theme", theme);
  } catch {}
  for (const button of document.querySelectorAll("[data-theme-choice]")) {
    button.setAttribute("aria-pressed", String(button.dataset.themeChoice === theme));
  }
  ClewGraph.onThemeChange();
}

for (const [value, label] of Object.entries(CATEGORIES)) {
  const tab = el("button", { type: "button" }, label, el("span", { class: "badge" }));
  tab.dataset.value = value;
  tab.addEventListener("click", () => {
    setFilter({ category: value });
    if (value !== "All") setMode("list");
  });
  $("tabs").append(tab);
}
for (const [value, label] of Object.entries(AGENTS)) {
  const pill = el("button", { type: "button" }, label);
  pill.dataset.value = value;
  pill.addEventListener("click", () => setFilter({ agent: value }));
  $("agents").append(pill);
}
for (const button of document.querySelectorAll("[data-origin]")) {
  button.addEventListener("click", () => send("ToggleOrigin", { origin: button.dataset.origin }));
}
for (const button of document.querySelectorAll("[data-theme-choice]")) {
  button.addEventListener("click", () => setTheme(button.dataset.themeChoice));
}
for (const button of document.querySelectorAll("[data-mode]")) {
  button.addEventListener("click", () => setMode(button.dataset.mode));
}

$("search").addEventListener("input", () => setFilter({}));
$("only-disabled").addEventListener("change", (event) => setFilter({ only_disabled: event.target.checked }));
$("graph-refresh").addEventListener("click", () => $("refresh").click());
$("refresh").addEventListener("click", () => {
  $("toast").hidden = true;
  send("Scan");
});
$("warning-button").addEventListener("click", () => {
  if (viewMode === "graph") setMode("list");
  $("warnings").hidden = !$("warnings").hidden;
  const open = !$("warnings").hidden;
  $("warning-button").setAttribute("aria-expanded", String(open));
  if (open) $("warnings").focus();
});
$("scrim").addEventListener("click", closePanel);
$("graph-labels").addEventListener("click", () => {
  const shown = ClewGraph.toggleLabels();
  $("graph-labels").textContent = shown ? "이름표 숨김" : "이름표 보임";
  $("graph-labels").setAttribute("aria-pressed", String(shown));
});
$("graph-pause").addEventListener("click", () => {
  const isPaused = ClewGraph.togglePause();
  $("graph-pause").textContent = isPaused ? "회전 재생" : "회전 멈춤";
});
$("graph-reset").addEventListener("click", () => ClewGraph.resetView());
$("graph-back").addEventListener("click", () => ClewGraph.exitFocus());
$("graph-to-list").addEventListener("click", () => setMode("list"));
$("graph-evolve").addEventListener("click", () => openEvolutionHub($("graph-evolve")));
$("open-evolve").addEventListener("click", () => openEvolutionHub($("open-evolve")));

window.addEventListener("resize", updatePanelLayout);
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.key.toLowerCase() === "k" && !$("confirm").open) {
    event.preventDefault();
    setMode("list");
    $("search").focus();
  } else if (event.key === "Escape" && !$("confirm").open) {
    if (selectedId || corePanelOpen || evolvePanelOpen) {
      event.preventDefault();
      closePanel();
    } else if (ClewGraph.isFocused()) {
      event.preventDefault();
      ClewGraph.exitFocus();
    }
  }
});

ClewGraph.mount({
  canvas: $("graph-overlay"),
  tooltip: $("graph-tooltip"),
  legend: $("graph-legend"),
  focus: $("graph-focus"),
  zoom: $("graph-zoom"),
  backBtn: $("graph-back"),
  empty: $("graph-empty"),
  emptyMsg: $("graph-empty-msg"),
  emptyBtn: $("graph-empty-action"),
  onSelectItem: (id) => select(id, $("graph-overlay")),
  onOpenList: (nextFilter) => {
    setMode("list");
    setFilter(nextFilter);
  },
  onClearSelection: closePanel,
  onInspectCore: () => openCoreArchitecture($("graph-overlay")),
  onEmptyAction: () => {
    if (report.items.length === 0) {
      send("Scan");
    } else {
      ClewGraph.resetBundles();
      syncBundleChips();
      $("search").value = "";
      document.querySelector('[data-origin][aria-pressed="true"]')?.click();
      setFilter({ agent: "All", category: "All", search: "", only_disabled: false });
    }
  },
});

const BUNDLE_GROUPS = [
  ["Claude", "Claude", "#E8845C"],
  ["Codex", "Codex", "#BBDBFF"],
  ["Antigravity", "Antigravity", "#B092FF"],
  ["Shared", "공유", "#A3D694"],
  ["Constellation", "✦ 별자리", "#D4C6FF"],
];
const BUNDLE_CATS = [
  ["ClewExtra", "선택"],
  ["McpServer", "MCP"],
  ["Hook", "훅"],
  ["Plugin", "플러그인"],
  ["Skill", "스킬"],
  ["Privacy", "수집"],
];

function syncBundleChips() {
  const state = ClewGraph.getBundles();
  for (const chip of document.querySelectorAll("[data-bundle-kind]")) {
    const on = Boolean(state[chip.dataset.bundleKind]?.[chip.dataset.bundleKey]);
    chip.setAttribute("aria-pressed", String(on));
  }
}

function initBundleHud() {
  const host = $("graph-bundles");
  if (!host) return;
  for (const [key, label, dotColor] of BUNDLE_GROUPS) {
    const dot = el("i", { class: "chip-dot" });
    dot.style.background = dotColor;
    const btn = el("button", { type: "button", class: "bundle-chip", "aria-pressed": "true" }, dot, label);
    btn.dataset.bundleKind = "groups";
    btn.dataset.bundleKey = key;
    btn.addEventListener("click", () => {
      const next = btn.getAttribute("aria-pressed") !== "true";
      ClewGraph.setBundle("groups", key, next);
      syncBundleChips();
    });
    host.append(btn);
  }
  host.append(el("span", { class: "bundle-sep", "aria-hidden": "true" }));
  for (const [key, label] of BUNDLE_CATS) {
    const btn = el("button", { type: "button", class: "bundle-chip", "aria-pressed": "true" }, label);
    btn.dataset.bundleKind = "categories";
    btn.dataset.bundleKey = key;
    btn.addEventListener("click", () => {
      const next = btn.getAttribute("aria-pressed") !== "true";
      ClewGraph.setBundle("categories", key, next);
      syncBundleChips();
    });
    host.append(btn);
  }
  const allBtn = el("button", { type: "button", class: "bundle-reset" }, "모두");
  allBtn.addEventListener("click", () => {
    ClewGraph.resetBundles();
    syncBundleChips();
  });
  host.append(allBtn);
}

initBundleHud();
setTheme(readTheme());
setMode("graph");
send("Scan");
