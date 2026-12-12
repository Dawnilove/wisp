// clew (실타래) v1.2 — 아리아드네 금실, 4장 관측 도판 전환, 한/영 전환, 복사, 단축키
(() => {
  "use strict";

  const root = document.documentElement;
  const svg = document.getElementById("thread");
  const path = svg.querySelector("path");
  const toast = document.getElementById("toast");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  let len = 0, yStart = 0, yEnd = 1;

  const SCENES = [
    {
      code: "Fig. 1-A",
      src: "assets/clew-full.png",
      altKo: "clew-ui 전체 화면. 행성계 4개, 항목 140개 중 137개 켜짐.",
      altEn: "clew-ui full view showing 4 planetary systems and 137 of 140 active items.",
      capKo: "전체 보기 — 행성계 4, 표시 34 / 전체 140, 켜짐 137. 하단 독으로 에이전트·종류별 필터를 바로 겁니다.",
      capEn: "Full view — 4 systems, 34 shown of 140, 137 enabled. Filter by agent or kind from the bottom dock."
    },
    {
      code: "Fig. 1-B",
      src: "assets/clew-focus-claude.png",
      altKo: "Claude 행성에 285% 초점을 맞춘 화면. 훅 25, 스킬 22, MCP 1 위성이 공전한다.",
      altEn: "Claude planet focused at 285% zoom with 25 hooks, 22 skills and 1 MCP satellite.",
      capKo: "Claude 285% 확대 — 행성을 클릭하면 위성과 개별 훅 손자 위성이 궤도별로 펼쳐집니다.",
      capEn: "Claude 285% focus — click any planet to inspect its satellites and individual hook moons."
    },
    {
      code: "Fig. 1-C",
      src: "assets/clew-core-arch.png",
      altKo: "황금 털실 항성을 누르면 열리는 5계층 모듈 아키텍처 패널.",
      altEn: "Five-layer module architecture panel opened by clicking the golden yarn star.",
      capKo: "항성 5계층 패널 — 중앙 황금 항성을 누르면 L0~L4 모듈 구조와 항목 필터가 열립니다.",
      capEn: "5-layer core panel — click the golden star to open L0–L4 architecture and list filters."
    },
    {
      code: "Fig. 1-D",
      src: "assets/clew-nolabel.png",
      altKo: "이름표를 숨긴 순수 WebGL2 털실 행성계 화면.",
      altEn: "Label-free WebGL2 yarn planetary system view.",
      capKo: "이름표 숨김 모드 — 외부 라이브러리 없이 순수 WebGL2 셰이더로 털실 결·코로나·성운을 그립니다.",
      capEn: "Labels off — pure WebGL2 procedural shaders render yarn fibers, corona and nebulae with zero external libraries."
    }
  ];

  const isEn = () => root.lang === "en";

  /* ── 1. 아리아드네의 금실 ─────────────────── */
  function knotPoints() {
    return [...document.querySelectorAll("[data-knot]")].map((el) => {
      const r = el.getBoundingClientRect();
      const inline = el.classList.contains("knot-anchor");
      return {
        x: inline ? r.left : Math.max(8, r.left - 18),
        y: r.top + scrollY + (inline ? 0 : r.height / 2)
      };
    });
  }

  function buildThread() {
    const pts = knotPoints();
    const w = root.clientWidth;
    const h = document.body.scrollHeight;
    svg.setAttribute("height", h);
    svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
    if (pts.length < 2) return;
    const cx = (x) => Math.min(w - 12, Math.max(12, x));
    let d = `M${pts[0].x},${pts[0].y}`;
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i], dy = b.y - a.y;
      const swing = (i % 2 ? 1 : -1) * w * 0.24;
      d += ` C${cx(a.x + swing)},${a.y + dy * 0.35} ${cx(b.x - swing * 0.6)},${b.y - dy * 0.4} ${b.x},${b.y}`;
    }
    path.setAttribute("d", d);
    len = path.getTotalLength();
    path.style.strokeDasharray = `${len}`;
    yStart = pts[0].y;
    yEnd = pts[pts.length - 1].y;
    drawThread();
  }

  function drawThread() {
    const f = reduceMotion.matches
      ? 1
      : Math.min(1, Math.max(0, (scrollY + innerHeight * 0.75 - yStart) / (yEnd - yStart || 1)));
    path.style.strokeDashoffset = `${len * (1 - f)}`;
  }

  /* ── 2. 도판 I: 4장 관측 무대 전환 (시안 A 장점) ── */
  let currentScene = 0;
  let sceneTimer = null;
  const stageImg = document.getElementById("stage-img");
  const stageFigCode = document.getElementById("stage-fig-code");
  const stageCapKo = document.getElementById("stage-caption-ko");
  const stageCapEn = document.getElementById("stage-caption-en");
  const scenePlayBtn = document.getElementById("scene-play");

  function setScene(idx) {
    const i = ((idx % SCENES.length) + SCENES.length) % SCENES.length;
    currentScene = i;
    const sc = SCENES[i];
    if (stageImg) {
      stageImg.src = sc.src;
      stageImg.alt = isEn() ? sc.altEn : sc.altKo;
    }
    if (stageFigCode) stageFigCode.textContent = sc.code;
    if (stageCapKo) stageCapKo.textContent = sc.capKo;
    if (stageCapEn) stageCapEn.textContent = sc.capEn;
    document.querySelectorAll(".stage-tabs [data-scene]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(Number(btn.dataset.scene) === i));
    });
    document.querySelectorAll(".film-thumb[data-scene]").forEach((btn) => {
      btn.setAttribute("aria-current", String(Number(btn.dataset.scene) === i));
    });
    requestAnimationFrame(buildThread);
  }

  function stopScenePlay() {
    if (sceneTimer) {
      clearInterval(sceneTimer);
      sceneTimer = null;
    }
    if (scenePlayBtn) scenePlayBtn.setAttribute("aria-pressed", "false");
  }

  document.querySelectorAll("[data-scene]").forEach((btn) => {
    btn.addEventListener("click", () => {
      stopScenePlay();
      setScene(Number(btn.dataset.scene));
    });
  });

  if (scenePlayBtn) {
    scenePlayBtn.addEventListener("click", () => {
      if (sceneTimer) {
        stopScenePlay();
      } else {
        scenePlayBtn.setAttribute("aria-pressed", "true");
        setScene(currentScene + 1);
        sceneTimer = setInterval(() => setScene(currentScene + 1), 3200);
      }
    });
  }

  /* ── 3. 알림 · 한/영 전환 · 복사 · 단축키 ─── */
  function say(msg) {
    toast.textContent = msg;
    toast.classList.add("on");
    clearTimeout(say.t);
    say.t = setTimeout(() => toast.classList.remove("on"), 1800);
  }

  function setLang(lang) {
    root.lang = lang;
    const btn = document.getElementById("lang");
    btn.innerHTML = lang === "en" ? "KR / <b>EN</b>" : "<b>KR</b> / EN";
    btn.setAttribute("aria-label", lang === "en" ? "한국어로 보기" : "Switch to English");
    const toc = document.querySelector(".toc");
    if (toc) toc.setAttribute("aria-label", lang === "en" ? "Plates" : "도판 목록");
    const frontisImg = document.getElementById("frontis-img");
    if (frontisImg) {
      frontisImg.alt = lang === "en"
        ? "clew-ui yarn orrery view: Claude, Codex and Antigravity yarn planets orbiting the central golden star."
        : "clew-ui 행성계 화면. 가운데 황금 털실 항성 주위를 Claude, Codex, Antigravity 털실 행성이 돈다.";
    }
    const tabs = document.getElementById("stage-tabs");
    if (tabs) tabs.setAttribute("aria-label", lang === "en" ? "Select clew-ui capture" : "clew-ui 화면 장면 선택");
    const strip = document.getElementById("film-strip");
    if (strip) strip.setAttribute("aria-label", lang === "en" ? "Plate 1 thumbnails" : "도판 1 썸네일");
    setScene(currentScene);
    try { localStorage.setItem("clew-lang", lang); } catch { /* 무시 */ }
    requestAnimationFrame(buildThread);
  }

  async function copyFrom(selector) {
    const text = document.querySelector(selector).textContent.trim();
    const okMsg = isEn() ? `Copied: ${text}` : `복사함: ${text}`;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        say(okMsg);
        return;
      }
    } catch { /* 폴백 진행 */ }
    const ta = document.createElement("textarea");
    try {
      ta.value = text;
      ta.setAttribute("readonly", "readonly");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      if (ok) {
        say(okMsg);
      } else {
        say(isEn() ? "Copy blocked. Select and copy manually." : "복사가 막혔습니다. 직접 선택해 복사하세요.");
      }
    } catch {
      say(isEn() ? "Copy blocked. Select and copy manually." : "복사가 막혔습니다. 직접 선택해 복사하세요.");
    } finally {
      if (ta.parentNode) ta.parentNode.removeChild(ta);
    }
  }

  function jumpPlate(step) {
    const plates = [document.getElementById("top"), ...document.querySelectorAll(".plate")];
    const now = plates.findIndex((p) => p.getBoundingClientRect().top > 80) - 1;
    const cur = now < 0 ? plates.length - 1 : now;
    const next = plates[Math.min(plates.length - 1, Math.max(0, cur + step))];
    next.scrollIntoView({ behavior: reduceMotion.matches ? "auto" : "smooth" });
    next.setAttribute("tabindex", "-1");
    next.focus({ preventScroll: true });
  }

  document.getElementById("lang").addEventListener("click", () => setLang(isEn() ? "ko" : "en"));
  document.querySelectorAll("[data-copy]").forEach((b) => b.addEventListener("click", () => copyFrom(b.dataset.copy)));

  addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest("button, a, input, textarea, select, [contenteditable]")) return;
    const k = e.key.toLowerCase();
    if (k === "l") setLang(isEn() ? "ko" : "en");
    else if (k === "c") copyFrom("#install-cmd");
    else if (k === "j") jumpPlate(1);
    else if (k === "k") jumpPlate(-1);
    else if (k >= "1" && k <= "4") {
      stopScenePlay();
      setScene(Number(k) - 1);
    }
  });

  addEventListener("scroll", () => requestAnimationFrame(drawThread), { passive: true });
  addEventListener("resize", () => requestAnimationFrame(buildThread));
  addEventListener("load", buildThread);
  if (typeof ResizeObserver === "function") {
    const ro = new ResizeObserver(() => requestAnimationFrame(buildThread));
    const mainEl = document.getElementById("main");
    if (mainEl) ro.observe(mainEl);
  }
  if (document.fonts) document.fonts.ready.then(buildThread);
  reduceMotion.addEventListener?.("change", drawThread);

  let saved = null;
  try { saved = localStorage.getItem("clew-lang"); } catch { /* 무시 */ }
  setLang(saved === "en" ? "en" : "ko");
})();
