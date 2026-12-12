// 필터 조작과 목록. 필터 규칙은 Rust(`ui_state`)가 가진다. 화면은 보낸 뒤 결과를 그린다.
"use strict";

let report = { items: [], warnings: [] };
let counts = null;
let filter = { agent: "All", category: "All", search: "", only_disabled: false };
let visible = null; // null이면 목록을 반드시 다시 만든다.
let selectedId = null;

const itemOf = (id) => report.items.find((item) => item.id === id);

function setFilter(change) {
  filter = { ...filter, search: $("search").value, ...change };
  send("SetFilter", filter);
}

function openExtras() {
  $("search").value = "";
  send("OpenExtras");
}

function select(id) {
  selectedId = id;
  for (const row of $("list").children) row.classList.toggle("selected", row.dataset.id === id);
  renderRail(itemOf(id), openExtras);
}

function row(item) {
  const pick = el("button", { type: "button", class: "pick" },
    el("span", { class: "title" }, el("strong", {}, item.name), el("small", {}, item.summary)),
    el("span", {}, AGENTS[item.agent]),
    el("span", {}, ORIGINS[item.origin]));
  pick.addEventListener("click", () => select(item.id));
  const state = el("div", { class: item.enabled ? "status on" : "status" },
    el("span", { class: "state-text" }, stateLabel(item.enabled)));
  if (item.toggleable) {
    const toggle = el("button", {
      type: "button", class: "switch", role: "switch",
      "aria-checked": String(item.enabled), "aria-label": item.name,
    });
    toggle.addEventListener("click", () => {
      select(item.id);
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
  // 입력할 때마다 목록 전체를 다시 만들지 않도록, 보이는 항목이 같으면 둔다.
  const next = report.items.filter((item) => shown.has(item.id));
  if (!visible || next.length !== visible.length || next.some((item, i) => item !== visible[i])) {
    visible = next;
    $("list").replaceChildren(...visible.map(row));
    $("list").scrollTop = 0;
  }
  $("list").classList.toggle("empty", visible.length === 0);
  $("shown").textContent = `${visible.length}개 표시`;
}

function renderCounts() {
  $("total").textContent = `전체 자산 ${counts.total}`;
  $("states").textContent = `활성 ${counts.enabled} · 비활성 ${counts.disabled}`;
  for (const [origin, count] of [["ClewManaged", counts.managed], ["UserAdded", counts.user]]) {
    const button = document.querySelector(`[data-origin="${origin}"]`);
    button.textContent = `${ORIGINS[origin]} ${count}`;
    button.style.flexGrow = count;
  }
  for (const tab of $("tabs").children) {
    tab.lastChild.textContent = counts.categories[tab.dataset.value];
  }
  $("warning-button").textContent = `경고 보기 ${counts.warnings}`;
  $("warning-button").classList.toggle("some", counts.warnings > 0);
  const lines = report.warnings.map((warning) =>
    el("p", {}, warning.message, el("code", {}, warning.source_path)));
  $("warnings").replaceChildren(...(lines.length ? lines : [el("p", {}, "경고가 없습니다.")]));
}

const handlers = {
  Report(message) {
    const first = counts === null;
    ({ report, counts } = message);
    renderCounts();
    if (first) $("search").value = message.view.search;
    visible = null;
    const top = $("list").scrollTop;
    renderView(message.view);
    $("list").scrollTop = top;
    select(selectedId);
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
  Applying: () => setRunning(true),
  Cancelled() {},
  Error(message) {
    $("confirm").close();
    toast(false, message.message);
  },
};

window.clewReceive = (base64) => {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const message = JSON.parse(new TextDecoder().decode(bytes));
  handlers[message.type]?.(message);
};

function readTheme() {
  try {
    return localStorage.getItem("theme") === "dark" ? "dark" : "light";
  } catch {
    return "light";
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
}

for (const [value, label] of Object.entries(CATEGORIES)) {
  const tab = el("button", { type: "button" }, label, el("span", { class: "badge" }));
  tab.dataset.value = value;
  tab.addEventListener("click", () => setFilter({ category: value }));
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
$("search").addEventListener("input", () => setFilter({}));
$("only-disabled").addEventListener("change", (event) => setFilter({ only_disabled: event.target.checked }));
$("refresh").addEventListener("click", () => {
  $("toast").hidden = true;
  send("Scan");
});
$("warning-button").addEventListener("click", () => {
  $("warnings").hidden = !$("warnings").hidden;
  $("warning-button").setAttribute("aria-expanded", String(!$("warnings").hidden));
});
document.addEventListener("keydown", (event) => {
  if (event.ctrlKey && event.key.toLowerCase() === "k" && !$("confirm").open) {
    event.preventDefault();
    $("search").focus();
  }
});

setTheme(readTheme());
send("Scan");
