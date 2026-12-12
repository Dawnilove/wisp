// clew v1.2 털실 행성계(Yarn Planetary System) — 항성 · 행성 4종 · 위성 6종 · 위성의 위성 · 배경 성좌.
// 두 캔버스(WebGL2 + 2D 오버레이)가 순수 3D 계층 투영 좌표를 공유해 점프·꿈틀거림 없이 공전한다.
"use strict";

const ClewGraph = (() => {
  const AGENT_ORDER = ["Claude", "Codex", "Antigravity", "Shared"];
  const CAT_ORDER = ["ClewExtra", "McpServer", "Hook", "Plugin", "Skill", "Privacy"];
  const DEG = Math.PI / 180;
  const TAU = Math.PI * 2;
  const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // 행성별 고유 1차 공전 궤도 및 특색 팔레트 (행성:위성 반경비 ~2.3:1 위계 확립)
  const PLANET_CFG = {
    Claude: {
      r: 0.58, inc: -15 * DEG, phi: -12 * DEG, twist: -9 * DEG, omega: 0.055, baseR: 35,
      rgb: [0.91, 0.52, 0.36], ringRgb: [1.0, 0.89, 0.72], style: "terracotta-saturn",
      desc: "테라코타·호박 가스 털실 행성 + 이중 크림 토성 고리",
    },
    Codex: {
      r: 0.68, inc: 9 * DEG, phi: 18 * DEG, twist: 9 * DEG, omega: -0.045, baseR: 30,
      rgb: [0.68, 0.82, 0.98], altRgb: [0.44, 0.64, 0.85], ringRgb: [0.82, 0.92, 1.0], style: "silver-geodesic",
      desc: "은빛·청백 정밀 격자 털실 행성 + 기하학 궤도 링",
    },
    Antigravity: {
      r: 0.81, inc: 5 * DEG, phi: -24 * DEG, twist: 10 * DEG, omega: 0.036, baseR: 27,
      rgb: [0.74, 0.64, 1.0], ringRgb: [0.52, 0.90, 0.98], style: "aurora-gyro",
      desc: "라벤더·인디고 오로라 반중력 행성 + 수직 교차 이중 자이로 실고리",
    },
    Shared: {
      r: 0.94, inc: 8 * DEG, phi: 27 * DEG, twist: -13 * DEG, omega: -0.029, baseR: 31,
      rgb: [0.64, 0.86, 0.58], ringRgb: [0.90, 0.96, 0.82], style: "sage-woven",
      desc: "세이지·올리브·크림 직조 구름 행성 + 이중 리본 링",
    },
  };

  // 카테고리 위성별 60° 색상환 균등 분리 팔레트 & 형태
  const MOON_CFG = {
    ClewExtra: { rgb: [0.78, 0.89, 0.42], accent: [0.96, 0.98, 0.78], style: "switch-relay", baseR: 9.2 },
    McpServer: { rgb: [0.32, 0.86, 0.91], accent: [0.84, 0.98, 1.0], style: "beacon-crystal", baseR: 9.4 },
    Hook: { rgb: [0.95, 0.42, 0.31], accent: [1.0, 0.78, 0.64], style: "hook-knot", baseR: 9.4 },
    Plugin: { rgb: [0.82, 0.48, 1.0], accent: [0.94, 0.82, 1.0], style: "hex-dock", baseR: 9.2 },
    Skill: { rgb: [0.95, 0.73, 0.36], accent: [1.0, 0.92, 0.76], style: "bobbin-spool", baseR: 9.6 },
    Privacy: { rgb: [0.36, 0.90, 0.72], accent: [0.92, 0.99, 0.95], style: "shield-pearl", baseR: 9.0 },
  };

  // 외부 독립 2대 성운 — 상단 좌·우 빈 하늘에 대칭 배치해 하단 행성계(Antigravity · Codex)와 겹침 0% 달성
  const EXTERNAL_NEBULAE = {
    Plugin: {
      ax: 0.84, ay: 0.21, name: "외부 플러그인 성운", rot: -0.35,
      nebula: [0.92, 0.22, 0.46], outer: [0.26, 0.70, 0.94], star: [1.0, 0.86, 0.74],
    },
    McpServer: {
      ax: 0.15, ay: 0.22, name: "외부 MCP 성운", rot: 0.32,
      nebula: [0.16, 0.74, 0.92], outer: [0.58, 0.38, 0.96], star: [0.76, 0.92, 1.0],
    },
  };

  const GOLD = [229 / 255, 166 / 255, 87 / 255];
  const WOOL = [1, 233 / 255, 194 / 255];
  const ROSE = [185 / 255, 107 / 255, 69 / 255];
  const SAGE = [0.78, 0.88, 0.59];
  const OFF = [0.58, 0.54, 0.52];
  const ESPRESSO = [0.22, 0.12, 0.08];
  const ICE = [0.72, 0.88, 1.0];
  const LAVENDER = [0.78, 0.69, 1.0];
  const HONEY = GOLD.map((v, i) => 0.65 * v + 0.35 * WOOL[i]);

  let canvas = null;
  let ctx = null;
  let tooltip = null;
  let legendEl = null;
  let focusEl = null;
  let zoomEl = null;
  let emptyEl = null;
  let emptyMsgEl = null;
  let emptyBtnEl = null;
  let backBtnEl = null;
  let resizeObs = null;
  let hudBoxes = [];

  let visibleItems = [];
  let tokenCosts = [];
  let pendingCount = 0;
  let totalItemsCount = 0;
  let selectedId = null;
  let kbdFocusId = null;
  let expandedMoonId = null; // 클릭해 펼친 위성 (위성의 위성 더 많이 표시)
  let focusedPlanetId = null; // 행성 클릭 시 해당 행성계 줌인 포커스
  let focusBlend = 0;
  let focusWorld = { x: 0, y: 0, z: 0 };
  let onSelectItem = () => {};
  let onOpenList = () => {};
  let onClearSelection = () => {};
  let onEmptyAction = () => {};
  let onInspectCore = () => {};

  // 묶음별 ON/OFF 보기 필터
  let bundles = {
    groups: { Claude: true, Codex: true, Antigravity: true, Shared: true, Constellation: true },
    categories: { ClewExtra: true, McpServer: true, Hook: true, Plugin: true, Skill: true, Privacy: true },
  };

  let pal = null;
  let active = true;
  let showLabels = true;
  let userPaused = REDUCED;
  let hoverPaused = false;
  let hoverTimer = 0;
  let leaveTimer = 0;
  let rafId = 0;
  let lastTs = 0;
  let time = 0;
  const INITIAL_YAW = 0;
  const INITIAL_PITCH = 42 * DEG;
  let yaw = INITIAL_YAW;
  let pitch = INITIAL_PITCH;
  let vx = 0;
  let vy = 0;
  let gpu = null;
  let camera = [1, 0, 0, 0, 1, 0, 0, 0, 1];
  let zoom = 1.0;
  let drag = null;
  let hovered = null;
  let hoverPull = 0;

  let topoNodes = [];
  let topoLinks = [];
  let activePlanets = [];
  let constellationGroups = [];
  let projected = [];
  let labelCache = new Map();

  function hashNum(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function hashSign(str) {
    return (hashNum(str) & 1) === 0 ? 1 : -1;
  }

  function refreshPalette() {
    const s = getComputedStyle(canvas.parentElement);
    const get = (k, fb) => (s.getPropertyValue(k) || "").trim() || fb;
    pal = {
      sheet: get("--sheet", "#18131A"),
      line: get("--line", "#594638"),
      lineStrong: get("--line-strong", "#AE9580"),
      ink: get("--ink", "#FFF1DC"),
      muted: get("--muted", "#D9C4AD"),
      focus: get("--focus", "#F4B66D"),
      coreGlow: get("--core-glow", "rgba(255,173,72,0.34)"),
      threadOn: get("--thread-on", "#C6D997"),
      threadOff: get("--thread-off", "#AE9580"),
      threadUser: get("--thread-user", "#FFAD94"),
    };
  }

  function createRenderer(surface) {
    return typeof ClewShader !== "undefined" ? ClewShader.createRenderer(surface) : null;
  }

  function rotate2D(a, b, ang) {
    const c = Math.cos(ang);
    const s = Math.sin(ang);
    return [a * c - b * s, a * s + b * c];
  }

  // 경사 궤도 위의 로컬 3D 벡터 계산
  function orbitVec(r, inc, phi, twist, theta, ecc = 0) {
    const a = r;
    const b = r * (1 - ecc);
    const u = a * Math.cos(theta) - a * ecc * 0.55;
    const v = b * Math.sin(theta) * Math.cos(inc);
    let z = b * Math.sin(theta) * Math.sin(inc);
    let [x, y] = rotate2D(u, v, phi);
    [x, z] = rotate2D(x, z, twist);
    return { x, y, z };
  }

  // 3D 월드 좌표 → 2D 화면 좌표 + 깊이 (행성 포커스 줌인 보간 반영)
  function sceneZoom() {
    return zoom * (1 + focusBlend * 1.85);
  }

  function projectXYZ(x, y, z, cx, cy, A, B) {
    const px = x - focusWorld.x * focusBlend;
    const py = y - focusWorld.y * focusBlend;
    const pz = z - focusWorld.z * focusBlend;
    const m = camera;
    const rx = m[0] * px + m[1] * py + m[2] * pz;
    const ry = m[3] * px + m[4] * py + m[5] * pz;
    const rz = m[6] * px + m[7] * py + m[8] * pz;
    const effZoom = sceneZoom();
    const k = 4 / Math.max(0.95, 4 - rz * 1.48);
    return {
      wx: x, wy: y, wz: z,
      sx: cx + effZoom * k * A * rx,
      sy: cy + effZoom * k * B * ry,
      z: rz,
      k: k * (1 + focusBlend * 0.75),
    };
  }

  function isConstellationCandidate(item) {
    // 실제 사용 기준: 외부에서 독립 설치한 사용자 추가 플러그인 · MCP만 수호 성운의 별로 배치 (훅·스킬은 각 행성 위성 유지)
    if (item.origin !== "UserAdded") return false;
    return item.category === "Plugin" || item.category === "McpServer";
  }

  function buildTopology(preservePhase) {
    const prevTheta = new Map();
    if (preservePhase) {
      for (const n of topoNodes) prevTheta.set(n.id, n.theta0);
    }

    const nodes = [];
    const links = [];
    activePlanets = [];
    constellationGroups = [];

    const totalOn = visibleItems.filter((i) => i.enabled).length;
    nodes.push({
      id: "core",
      kind: "core",
      label: "clew 항성",
      sub: `켜짐 ${totalOn} / ${visibleItems.length}`,
      desc: "황금 털실 항성 코어 — 클릭하면 clew 5계층 모듈 아키텍처와 실시간 현황을 봅니다.",
      ratio: visibleItems.length ? totalOn / visibleItems.length : 0,
      enabled: totalOn > 0,
      baseR: 48,
      theta0: 0,
    });

    if (visibleItems.length === 0) {
      topoNodes = nodes;
      topoLinks = links;
      updateLegend(0);
      return;
    }

    // 1. 배경 수호 성운(Constellation) 항목 분리 — 실제 외부 플러그인 · MCP 전수 포함 (확장 상한 없음)
    const starIds = new Set();
    const starItems = [];
    if (bundles.groups.Constellation) {
      for (const item of visibleItems) {
        if (!isConstellationCandidate(item) || !bundles.categories[item.category]) continue;
        starIds.add(item.id);
        starItems.push(item);
      }
    }

    // 2. 행성계 (에이전트별 1차 궤도) → 위성 (카테고리 2차 궤도) → 위성의 위성 (항목 3차 궤도)
    let shownItemCount = starItems.length;
    const byAgent = new Map();
    for (const item of visibleItems) {
      if (starIds.has(item.id)) continue;
      if (!bundles.groups[item.agent]) continue;
      if (!bundles.categories[item.category]) continue;
      if (!byAgent.has(item.agent)) byAgent.set(item.agent, []);
      byAgent.get(item.agent).push(item);
    }

    const INIT_ANGLES = { Claude: -0.51, Codex: 2.02, Antigravity: 1.04, Shared: 3.43 };
    const agents = AGENT_ORDER.filter((a) => byAgent.has(a));
    if (focusedPlanetId && !agents.some((a) => `planet:${a}` === focusedPlanetId)) {
      focusedPlanetId = null;
      if (backBtnEl) backBtnEl.hidden = true;
    }

    agents.forEach((agent, ai) => {
      const cfg = PLANET_CFG[agent] || PLANET_CFG.Shared;
      const list = byAgent.get(agent);
      const onCount = list.filter((i) => i.enabled).length;
      const pId = `planet:${agent}`;
      const isFocusedPlanet = focusedPlanetId === pId;
      const pTheta = prevTheta.has(pId) ? prevTheta.get(pId) : (INIT_ANGLES[agent] ?? (ai / Math.max(1, agents.length)) * TAU);

      const costEntry = tokenCosts.find((c) => c.agent === agent);
      const costLine = costEntry && costEntry.total_tokens > 0
        ? ` · 약 ${costEntry.total_tokens.toLocaleString()} tok/턴`
        : "";
      const costDetail = costEntry && costEntry.total_tokens > 0
        ? ` [지시 파일 ${costEntry.file_tokens.toLocaleString()} + 활성 스킬 ${costEntry.skill_tokens.toLocaleString()} tok]`
        : "";
      activePlanets.push({ id: pId, agent, cfg, enabled: onCount > 0 });
      nodes.push({
        id: pId,
        kind: "planet",
        agent,
        cfg,
        label: AGENTS[agent] || agent,
        sub: `행성 · 켜짐 ${onCount} / ${list.length}${costLine}`,
        desc: isFocusedPlanet
          ? `${cfg.desc}.${costDetail} 다시 클릭하면 ${AGENTS[agent] || agent} 목록으로 이동합니다.`
          : `${cfg.desc}.${costDetail} 클릭하면 이 행성계로 줌인해 위성을 자세히 봅니다.`,
        ratio: list.length ? onCount / list.length : 0,
        enabled: onCount > 0,
        baseR: cfg.baseR,
        theta0: pTheta,
      });
      links.push({ id: `core->${pId}`, kind: "core", from: "core", to: pId, enabled: onCount > 0, rgb: cfg.rgb });

      // 2차 위성 (이 행성에 속한 카테고리들)
      const byCat = new Map();
      for (const item of list) {
        if (!byCat.has(item.category)) byCat.set(item.category, []);
        byCat.get(item.category).push(item);
      }
      const cats = CAT_ORDER.filter((c) => byCat.has(c));
      cats.forEach((cat, ci) => {
        const cList = byCat.get(cat);
        const cOn = cList.filter((i) => i.enabled).length;
        const mCfg = MOON_CFG[cat] || MOON_CFG.Skill;
        const mId = `moon:${agent}:${cat}`;
        const mTheta = prevTheta.has(mId) ? prevTheta.get(mId) : (ci / cats.length) * TAU + 0.72 + ai * 0.27;
        const mOrbit = {
          r: 0.21 + (ci % 2) * 0.055,
          inc: (-22 + (ci % 3) * 8) * DEG,
          phi: (ci % 2 ? -7 : 7) * DEG,
          twist: (ai - 1.5) * 9 * DEG,
          omega: (ci % 2 === 0 ? 1 : -1) * (0.21 + (ci % 3) * 0.05),
        };
        const scaledBaseR = 7.4 + Math.min(3.6, Math.sqrt(cList.length) * 0.72);

        nodes.push({
          id: mId,
          kind: "moon",
          agent,
          category: cat,
          parentId: pId,
          planetRgb: cfg.rgb,
          mCfg,
          orbit: mOrbit,
          label: `${CATEGORIES[cat]} ${cList.length}`,
          sub: `${AGENTS[agent]} 위성 · 켜짐 ${cOn} / ${cList.length}`,
          desc: `${CATEGORY_HINTS[cat] || ""} 클릭하면 하위 위성(항목)을 펼치거나 목록을 봅니다.`,
          ratio: cList.length ? cOn / cList.length : 0,
          enabled: cOn > 0,
          expanded: expandedMoonId === mId,
          baseR: expandedMoonId === mId ? scaledBaseR * 1.18 : scaledBaseR,
          theta0: mTheta,
        });
        links.push({ id: `${pId}->${mId}`, kind: "moon", from: pId, to: mId, enabled: cOn > 0, rgb: mCfg.rgb });

        // 3차 위성의 위성 (Moonlet — 개별 항목 매듭, 3차 궤도 링과 동일한 평면 위를 공전)
        const subCap = expandedMoonId === mId ? 9 : isFocusedPlanet ? Math.min(6, cList.length) : Math.min(3, cList.length);
        const ordered = cList.slice().sort((a, b) => (b.id === selectedId ? 1 : 0) - (a.id === selectedId ? 1 : 0));
        const subItems = ordered.slice(0, subCap);
        shownItemCount += subItems.length;

        // 동명 항목(예: SessionStart 3개) 자동 구분자 준비
        const nameCounts = new Map();
        for (const it of subItems) nameCounts.set(it.name, (nameCounts.get(it.name) || 0) + 1);
        const nameSeen = new Map();

        subItems.forEach((item, si) => {
          const sId = `item:${item.id}`;
          const isSel = item.id === selectedId;
          const sTheta = prevTheta.has(sId) ? prevTheta.get(sId) : (si / Math.max(1, subItems.length)) * TAU + ci * 0.9;
          const sOrbit = {
            r: 0.062 + (si >= 5 ? 0.022 : 0),
            inc: 24 * DEG,
            phi: mOrbit.phi + 0.8,
            twist: mOrbit.twist,
            omega: (ci % 2 === 0 ? 1 : -1) * 0.46,
          };
          let subLabel = item.name;
          if ((nameCounts.get(item.name) || 0) > 1) {
            const idx = (nameSeen.get(item.name) || 0) + 1;
            nameSeen.set(item.name, idx);
            const rawHint = (item.detail || item.source_path || "").replace(/\\/g, "/");
            const m = rawHint.match(/([a-z0-9_-]{3,20})(?:\.(?:py|sh|js|json|toml))?$/i);
            const tag = m && m[1].toLowerCase() !== item.name.toLowerCase() ? m[1] : `#${idx}`;
            subLabel = `${item.name} · ${tag}`;
          }
          nodes.push({
            id: sId,
            kind: "submoon",
            item,
            parentId: mId,
            planetId: pId,
            planetRgb: cfg.rgb,
            orbit: sOrbit,
            rgb: item.origin === "UserAdded" ? ROSE : mCfg.rgb,
            label: subLabel,
            sub: `${AGENTS[item.agent]} › ${CATEGORIES[item.category]} · ${stateLabel(item.enabled)}`,
            desc: describeItem(item),
            enabled: item.enabled,
            userAdded: item.origin === "UserAdded",
            selected: isSel,
            baseR: isSel ? 8.4 : 5.0,
            theta0: sTheta,
          });
          links.push({
            id: `${mId}->${sId}`,
            kind: "submoon",
            from: mId,
            to: sId,
            enabled: item.enabled,
            userAdded: item.origin === "UserAdded",
            rgb: item.origin === "UserAdded" ? ROSE : mCfg.rgb,
            itemId: item.id,
          });
        });
      });
    });

    // 3. 외부 독립 2대 성운(플러그인 · MCP) + 동적 별자리 (항목 추가 시 해당 성운 안에 별이 하나씩 태어나 확장)
    const starByCat = new Map();
    for (const item of starItems) {
      const key = EXTERNAL_NEBULAE[item.category] ? item.category : "Plugin";
      if (!starByCat.has(key)) starByCat.set(key, []);
      starByCat.get(key).push(item);
    }

    const BASE_STAR_ARC = [
      [-0.075, -0.025], [-0.032, -0.062], [0.024, -0.044],
      [0.068, 0.008], [0.018, 0.056], [-0.048, 0.046],
    ];
    for (const [catKey, list] of starByCat.entries()) {
      const eCfg = EXTERNAL_NEBULAE[catKey] || EXTERNAL_NEBULAE.Plugin;
      const memberIds = [];

      list.forEach((item, si) => {
        const sId = `item:${item.id}`;
        const isSel = item.id === selectedId;
        const h = hashNum(item.id);
        const targetId = agents.includes(item.agent) ? `planet:${item.agent}` : "core";
        let ox;
        let oy;
        if (si < BASE_STAR_ARC.length) {
          [ox, oy] = BASE_STAR_ARC[si];
        } else {
          // 7개 이상으로 확장되면 황금각 나선으로 성운 외곽까지 자동 확장
          const extra = si - BASE_STAR_ARC.length + 1;
          const ang = extra * 2.39996 + eCfg.rot;
          const dist = 0.072 + Math.sqrt(extra) * 0.024;
          ox = Math.cos(ang) * dist;
          oy = Math.sin(ang) * dist * 0.76;
        }
        const jx = (((h & 15) / 15) - 0.5) * 0.012;
        const jy = ((((h >> 4) & 15) / 15) - 0.5) * 0.012;
        const targetPlanet = PLANET_CFG[item.agent];
        const starRgb = targetPlanet ? targetPlanet.ringRgb : eCfg.star;
        const shortName = item.name.split("@")[0];
        const trimmedName = shortName.length > 20 ? `${shortName.slice(0, 19)}…` : shortName;
        memberIds.push(sId);

        nodes.push({
          id: sId,
          kind: "constellation",
          item,
          catKey,
          targetId,
          nx: Math.max(0.05, Math.min(0.95, eCfg.ax + ox + jx)),
          ny: Math.max(0.11, Math.min(0.86, eCfg.ay + oy + jy)),
          rgb: starRgb,
          outerRgb: eCfg.outer,
          label: `✦ ${trimmedName}`,
          sub: `${eCfg.name} → ${AGENTS[item.agent]} 연결 · ${stateLabel(item.enabled)}`,
          desc: describeItem(item),
          enabled: item.enabled,
          userAdded: true,
          selected: isSel,
          baseR: isSel ? 9.5 : 6.6,
          theta0: (h % 360) * DEG,
        });
      });

      constellationGroups.push({
        catKey,
        name: eCfg.name,
        ax: eCfg.ax,
        ay: eCfg.ay,
        rot: eCfg.rot,
        nebulaRgb: eCfg.nebula,
        outerRgb: eCfg.outer,
        rgb: eCfg.star,
        memberIds,
      });
    }

    topoNodes = nodes;
    topoLinks = links;
    updateLegend(shownItemCount);
  }

  function updateLegend(shownItems) {
    if (legendEl) {
      const enabledCount = visibleItems.filter((i) => i.enabled).length;
      const totalTok = tokenCosts.reduce((acc, c) => acc + (c.total_tokens || 0), 0);
      const tokPart = totalTok > 0 ? ` · 약 ${totalTok.toLocaleString()} tok/턴` : "";
      const pendPart = pendingCount > 0 ? ` · 대기 제안 ${pendingCount}` : "";
      legendEl.textContent = `행성계 ${activePlanets.length} · 표시 ${shownItems} / 전체 ${visibleItems.length} · 켜짐 ${enabledCount}${tokPart}${pendPart}`;
    }
    if (emptyEl) {
      const noNodes = topoNodes.length <= 1;
      emptyEl.hidden = !noNodes;
      if (noNodes && emptyMsgEl && emptyBtnEl) {
        if (totalItemsCount === 0) {
          emptyMsgEl.textContent = "스캔된 하네스 항목이 없습니다.";
          emptyBtnEl.textContent = "새로고침";
        } else {
          emptyMsgEl.textContent = "켜진 묶음이나 필터 조건에 맞는 항목이 없습니다.";
          emptyBtnEl.textContent = "묶음 · 필터 초기화";
        }
      }
    }
  }

  function fog(z) {
    const t = Math.max(0, Math.min(1, (z + 0.9) / 1.8));
    return 0.30 + 0.72 * Math.pow(t, 1.4);
  }

  function strand(x, y, x2, y2, rgb, gain, width, distance, twisted = false) {
    gpu.emit(x, y, x2, y2, rgb, gain, width, twisted ? 4 + distance : -distance);
    return distance + Math.hypot(x2 - x, y2 - y);
  }

  function spot(x, y, radius, rgb, gain) {
    gpu.emit(x, y, x, y, rgb, gain, radius, 2);
  }

  // 3D 털실 구체 (pattern: "yarn" | "banded" | "geodesic" | "aurora")
  function windBall(cx, cy, r, tint, power, spin, opts = {}) {
    const { core = false, small = false, loose = false, pattern = "yarn", altRgb = HONEY } = opts;
    const bands = core ? 12 : loose ? 4 : small ? 5 : pattern === "geodesic" ? 8 : 7;
    const plies = core ? 6 : loose ? 1 : small ? 2 : 3;
    const steps = core && gpu ? 84 : small ? 14 : r > 40 ? 56 : 32;
    const m = camera;
    const c = Math.cos(spin);
    const s = Math.sin(spin);
    if (gpu) {
      const baseRgb = loose ? OFF : core ? ESPRESSO : tint.map((v) => v * 0.56);
      gpu.emit(cx, cy, cx, cy, baseRgb, loose ? 0.14 : power, r, 3);
    }
    for (let i = 0; i < bands; i++) {
      let angle;
      let tilt;
      if (pattern === "banded") {
        // Claude 가스 행성: 수평에 가까운 부드러운 털실 띠
        angle = (i / bands) * 0.45 - 0.22;
        tilt = 0.25 + (i / bands) * 0.25;
      } else if (pattern === "geodesic") {
        // Codex 정밀 격자: 경도·위도 직교 감김
        angle = i < bands / 2 ? (i / (bands / 2)) * Math.PI : Math.PI * 0.5;
        tilt = i < bands / 2 ? 0.12 : 1.48;
      } else {
        angle = i * 2.4;
        tilt = 0.46 + ((i * 1.73) % 1) * 1.04;
      }
      const ca = Math.cos(angle);
      const sa = Math.sin(angle);
      const ct = Math.cos(tilt);
      const st = Math.sin(tilt);
      for (let j = 0; j < plies; j++) {
        const offset = loose
          ? 0.42 * Math.sin(i * 2.4 + 1)
          : pattern === "banded"
            ? Math.sin(((i + (j + .5) / plies) / bands - .5) * Math.PI)
            : (j - (plies - 1) / 2) * (core ? 0.081 : small ? 0.36 : 0.26);
        const clamped = Math.max(-0.996, Math.min(0.996, offset));
        const radius = Math.sqrt(1 - clamped * clamped);
        const rgb = (i + j) % 2 === 0 ? tint : altRgb;
        let px = 0;
        let py = 0;
        let distance = 0;
        for (let k = 0; k <= steps; k++) {
          const t = (TAU * k) / steps;
          const u = radius * Math.cos(t);
          const v = radius * Math.sin(t);
          const h = v * ct - clamped * st;
          const d = v * st + clamped * ct;
          const side = ca * u - sa * h;
          const x = c * side - s * d;
          const y = sa * u + ca * h;
          const z = s * side + c * d;
          const depth = m[6] * x + m[7] * y + m[8] * z;
          const dx = m[0] * x + m[2] * z;
          const dy = m[3] * x + m[4] * y + m[5] * z;
          const sx = cx + r * dx;
          const sy = cy + r * dy;
          if (k && depth > -0.025) {
            const light = Math.max(.14, .24 + .69 * depth - .23 * dx - .32 * dy);
            const width = (core ? 0.044 : loose ? 0.11 : small ? 0.19 : 0.135) * r * (0.72 + 0.32 * depth);
            if (gpu) {
              distance = strand(px, py, sx, sy, rgb, power * light, Math.max(0.55, width), distance);
            } else {
              ctx.strokeStyle = `rgb(${rgb.map((ch) => Math.round(255 * ch * light)).join(",")})`;
              ctx.lineWidth = width * 1.7;
              ctx.beginPath();
              ctx.moveTo(px, py);
              ctx.lineTo(sx, sy);
              ctx.stroke();
            }
          } else if (k) {
            distance += Math.hypot(sx - px, sy - py);
          }
          px = sx;
          py = sy;
        }
      }
    }
  }

  function drawRingArc(x, y, rx, ry, rgb, power, angle, front, width = 1.1, twisted = false) {
    let px = 0;
    let py = 0;
    let distance = 0;
    for (let i = 0; i <= 24; i++) {
      const t = Math.PI * (i / 24 + (front ? 0 : 1));
      const [dx, dy] = rotate2D(rx * Math.cos(t), ry * Math.sin(t), angle);
      if (i) {
        if (gpu) {
          distance = strand(px, py, x + dx, y + dy, rgb, power * (front ? 1.15 : 0.48), width, distance, twisted);
        } else {
          ctx.strokeStyle = `rgba(${rgb.map((v) => Math.round(v * 255)).join(",")},${front ? 0.78 : 0.32})`;
          ctx.lineWidth = width * 1.4;
          ctx.beginPath();
          ctx.moveTo(px, py);
          ctx.lineTo(x + dx, y + dy);
          ctx.stroke();
        }
      }
      px = x + dx;
      py = y + dy;
    }
  }

  // 행성 4종 특색 외관
  function drawPlanet(n, lit, r, power) {
    const { sx: x, sy: y, cfg } = n;
    const spin = time * 0.16 + n.theta0;
    const tilt = spin * 0.35 + yaw;
    const rgb = n.enabled ? cfg.rgb : OFF;
    const ringRgb = n.enabled ? cfg.ringRgb : OFF;

    if (gpu) spot(x, y, r * (lit ? 2.6 : 2.1), lit ? SAGE : rgb, power * (lit ? 0.56 : 0.36));

    if (cfg.style === "terracotta-saturn") {
      // Claude: 이중 크림 토성 고리 + 테라코타·호박 줄무늬 가스 행성
      drawRingArc(x, y, r * 1.95, r * 0.58, ringRgb, power * 0.9, 0.34 + yaw * 0.2, false, Math.max(0.9, r * 0.08), true);
      drawRingArc(x, y, r * 1.56, r * 0.45, rgb, power * 0.8, 0.34 + yaw * 0.2, false, Math.max(0.8, r * 0.065));
      windBall(x, y, r, rgb, power, spin, { pattern: "banded", altRgb: ringRgb, loose: !n.enabled });
      if (gpu) gpu.emit(x, y, x, y, ringRgb, power * 0.85, r, 1);
      drawRingArc(x, y, r * 1.56, r * 0.45, rgb, power * 0.85, 0.34 + yaw * 0.2, true, Math.max(0.8, r * 0.065));
      drawRingArc(x, y, r * 1.95, r * 0.58, ringRgb, power * 0.95, 0.34 + yaw * 0.2, true, Math.max(0.9, r * 0.08), true);
    } else if (cfg.style === "silver-geodesic") {
      // Codex: 은빛·스틸블루 정밀 지오데식 격자 행성 + 기하학 링 + 4방위 비콘 점 (백색 클리핑 방지)
      const alt = n.enabled ? (cfg.altRgb || ringRgb) : OFF;
      drawRingArc(x, y, r * 1.74, r * 0.56, ringRgb, power * 0.85, -0.45 + yaw * 0.3, false, Math.max(0.9, r * 0.06));
      windBall(x, y, r, rgb, power * 0.92, spin, { pattern: "geodesic", altRgb: alt, loose: !n.enabled });
      if (gpu) gpu.emit(x, y, x, y, ringRgb, power * 0.55, r, 1);
      drawRingArc(x, y, r * 1.74, r * 0.56, ringRgb, power * 0.95, -0.45 + yaw * 0.3, true, Math.max(0.9, r * 0.06));
      if (gpu) {
        for (let i = 0; i < 4; i++) {
          const a = i * (Math.PI * 0.5) + time * 0.4;
          const [dx, dy] = rotate2D(r * 1.74 * Math.cos(a), r * 0.56 * Math.sin(a), -0.45 + yaw * 0.3);
          spot(x + dx, y + dy, 3.0, ICE, power * 0.95);
        }
      }
    } else if (cfg.style === "aurora-gyro") {
      // Antigravity: 라벤더 오로라 반중력 행성 + 시안·크림금 수직 교차 이중 자이로 실고리
      const goldRing = n.enabled ? WOOL : OFF;
      drawRingArc(x, y, r * 1.68, r * 0.44, ringRgb, power * 0.85, tilt, false, Math.max(0.85, r * 0.07), true);
      drawRingArc(x, y, r * 1.68, r * 0.44, goldRing, power * 0.85, tilt + 1.32, false, Math.max(0.85, r * 0.07));
      windBall(x, y, r, rgb, power, spin, { pattern: "yarn", altRgb: ringRgb, loose: !n.enabled });
      if (gpu) gpu.emit(x, y, x, y, ringRgb, power * 0.88, r, 1);
      drawRingArc(x, y, r * 1.68, r * 0.44, ringRgb, power * 0.95, tilt, true, Math.max(0.85, r * 0.07), true);
      drawRingArc(x, y, r * 1.68, r * 0.44, goldRing, power * 0.95, tilt + 1.32, true, Math.max(0.85, r * 0.07));
    } else {
      // Shared: 세이지·올리브 직조 구름 행성 + 이중 교차 리본 링
      drawRingArc(x, y, r * 1.72, r * 0.58, ringRgb, power * 0.88, 0.22, false, Math.max(0.95, r * 0.085), true);
      drawRingArc(x, y, r * 1.48, r * 0.46, rgb, power * 0.78, -0.22, false, Math.max(0.85, r * 0.07));
      windBall(x, y, r, rgb, power, spin, { pattern: "yarn", altRgb: ringRgb, loose: !n.enabled });
      if (gpu) gpu.emit(x, y, x, y, ringRgb, power * 0.82, r, 1);
      drawRingArc(x, y, r * 1.48, r * 0.46, rgb, power * 0.85, -0.22, true, Math.max(0.85, r * 0.07));
      drawRingArc(x, y, r * 1.72, r * 0.58, ringRgb, power * 0.98, 0.22, true, Math.max(0.95, r * 0.085), true);
    }
  }

  // 위성 6종 특색 외관
  function drawMoon(n, lit, r, power) {
    const { sx: x, sy: y, mCfg } = n;
    const rgb = n.enabled ? mCfg.rgb : OFF;
    const acc = n.enabled ? mCfg.accent : OFF;
    const spin = time * 0.24 + n.theta0;

    if (gpu) spot(x, y, r * (lit ? 2.4 : 1.8), lit ? SAGE : rgb, power * (lit ? 0.5 : 0.3));

    if (mCfg.style === "beacon-crystal") {
      // MCP: 송신 비콘 결정 + 절제된 전파 파동 링 2겹 (모행성 위계 보호)
      windBall(x, y, r * 0.92, rgb, power, spin, { small: true, altRgb: acc, loose: !n.enabled });
      if (gpu) {
        const pulse1 = (time * 0.55 + n.theta0) % 1;
        const pulse2 = (pulse1 + 0.5) % 1;
        drawRingArc(x, y, r * (1.05 + pulse1 * 0.48), r * (1.05 + pulse1 * 0.48), acc, power * (1 - pulse1) * 0.42, 0, true, 0.85);
        drawRingArc(x, y, r * (1.05 + pulse2 * 0.48), r * (1.05 + pulse2 * 0.48), rgb, power * (1 - pulse2) * 0.36, 0, true, 0.75);
        spot(x, y, r * 0.48, WOOL, power * 0.72);
      }
    } else if (mCfg.style === "hex-dock") {
      // Plugin: 육각 도킹 크리스탈 프레임 + 꼭짓점 도킹 핀
      windBall(x, y, r * 0.82, rgb, power, spin, { small: true, altRgb: acc, loose: !n.enabled });
      if (gpu) {
        let px = 0;
        let py = 0;
        let dist = 0;
        for (let i = 0; i <= 6; i++) {
          const a = (i / 6) * TAU + time * 0.18;
          const nx = x + Math.cos(a) * r * 1.38;
          const ny = y + Math.sin(a) * r * 1.38;
          if (i) {
            dist = strand(px, py, nx, ny, acc, power * 0.92, 1.3, dist);
            spot(nx, ny, 1.8, WOOL, power * 0.85);
          }
          px = nx;
          py = ny;
        }
      }
    } else if (mCfg.style === "bobbin-spool") {
      // Skill: 다층 실타래 실패(보빈) — 위·아래 플랜지 링 + 중앙 감긴 황금 털실
      drawRingArc(x, y - r * 0.55, r * 1.15, r * 0.34, acc, power * 0.85, 0.15, true, 1.0);
      windBall(x, y, r * 0.92, rgb, power, spin, { pattern: "banded", small: true, altRgb: acc, loose: !n.enabled });
      drawRingArc(x, y + r * 0.55, r * 1.15, r * 0.34, acc, power * 0.85, 0.15, true, 1.0);
    } else if (mCfg.style === "hook-knot") {
      // Hook: 갈고리 매듭 + 양쪽 갈고리 아크
      windBall(x, y, r * 0.9, rgb, power, spin, { small: true, altRgb: acc, loose: !n.enabled });
      drawRingArc(x, y, r * 1.45, r * 0.48, acc, power * 0.9, 0.65, true, 1.1, true);
      drawRingArc(x, y, r * 1.45, r * 0.48, rgb, power * 0.85, -0.65, false, 1.0);
    } else if (mCfg.style === "shield-pearl") {
      // Privacy: 진주빛 코어 + 맑은 청록 보호막(실드) 링
      windBall(x, y, r * 0.85, acc, power, spin, { small: true, altRgb: rgb, loose: !n.enabled });
      if (gpu) {
        gpu.emit(x, y, x, y, rgb, power * 0.95, r * 1.32, 1);
        drawRingArc(x, y, r * 1.35, r * 1.35, rgb, power * 0.75, 0, true, 0.95);
      }
    } else {
      // ClewExtra: 황금 스위치 릴레이 이중 동심 링
      drawRingArc(x, y, r * 1.45, r * 0.52, acc, power * 0.9, -0.25, false, 1.0, true);
      windBall(x, y, r * 0.92, rgb, power, spin, { small: true, altRgb: acc, loose: !n.enabled });
      drawRingArc(x, y, r * 1.45, r * 0.52, acc, power * 0.95, -0.25, true, 1.0, true);
    }
    if (gpu) gpu.emit(x, y, x, y, rgb, power * (lit ? 0.75 : 0.54), r, 1);
  }

  // 수호 성운 안의 개별 별 (외부 MCP · 플러그인 1개 = 다이아몬드 별빛 1개)
  function drawConstellationStar(n, lit, r, power) {
    const { sx: x, sy: y, rgb, outerRgb } = n;
    const starRgb = n.enabled ? rgb : OFF;
    const outRgb = n.enabled ? (outerRgb || starRgb) : OFF;
    const twinkle = 0.86 + 0.14 * Math.sin(time * 1.5 + n.theta0);
    const p = power * twinkle;

    if (gpu) {
      spot(x, y, r * (lit ? 4.4 : 3.2), starRgb, p * (lit ? 0.68 : 0.40));
      spot(x, y, r * 1.45, WOOL, p * (n.enabled ? 0.98 : 0.45));
      if (lit) {
        drawRingArc(x, y, r * 2.2, r * 2.2, outRgb, p * 0.72, 0, true, 0.75);
      }
      const arm = r * (lit ? 3.1 : 2.15) * twinkle;
      const diag = arm * 0.52;
      strand(x - arm, y, x + arm, y, WOOL, p * 0.88, 0.82, 0, false);
      strand(x, y - arm, x, y + arm, WOOL, p * 0.88, 0.82, 0, false);
      strand(x - diag, y - diag, x + diag, y + diag, starRgb, p * 0.54, 0.58, 0, false);
      strand(x - diag, y + diag, x + diag, y - diag, outRgb, p * 0.54, 0.58, 0, false);
    } else {
      ctx.fillStyle = n.enabled ? "#FFF6E5" : "#9E9AA8";
      ctx.beginPath();
      ctx.arc(x, y, r * 0.6, 0, TAU);
      ctx.fill();
    }
  }

  // 외부 독립 2대 천체 성운(FBM) + 내부 별자리 선 + 각 별에서 실제 연결 행성으로 흐르는 별빛 기운
  function drawConstellations(byId, focus) {
    if (!constellationGroups.length) return;
    for (const grp of constellationGroups) {
      const members = grp.memberIds.map((id) => byId.get(id)).filter(Boolean);
      if (!members.length) continue;
      const anyOn = members.some((m) => m.enabled);
      const anyMatchFocusPlanet = !focusedPlanetId || members.some((m) => m.targetId === focusedPlanetId);
      const grpFocus = focus && members.some(
        (m) => m.id === focus.id || focus.id === m.targetId || focus.parentId === m.targetId,
      );
      const dim = anyMatchFocusPlanet ? 1 : (1 - 0.68 * focusBlend);

      // 성운 중심 (소속 별들의 중심)
      let gx = 0;
      let gy = 0;
      for (const m of members) {
        gx += m.sx;
        gy += m.sy;
      }
      gx /= members.length;
      gy /= members.length;

      // 1) 외부 독립 대형 천체 사진풍 성운 (2겹 도메인 워핑 FBM + 암흑 먼지 기둥 + 보색 반사 성운)
      const nebRad = (112 + Math.min(36, members.length * 6)) * (grpFocus ? 1.12 : 1.0);
      grp.screenCenter = { x: gx, y: gy, r: nebRad, count: members.length, dim };
      if (gpu) {
        const seedLen = 18 + (hashNum(grp.catKey) % 40);
        const rot = grp.rot || 0;
        const nebGain = (anyOn ? (grpFocus ? 0.82 : 0.62) : 0.28) * dim;
        gpu.emit(gx, gy, gx + Math.cos(rot) * seedLen, gy + Math.sin(rot) * seedLen, grp.nebulaRgb, nebGain, nebRad, 2.5);
        const [ox, oy] = rotate2D(nebRad * 0.24, -nebRad * 0.15, rot);
        gpu.emit(
          gx + ox, gy + oy,
          gx + ox + Math.cos(rot + 1.15) * (seedLen * 0.72),
          gy + oy + Math.sin(rot + 1.15) * (seedLen * 0.72),
          grp.outerRgb, nebGain * 0.44, nebRad * 0.78, 2.5,
        );
        // 성운 속 보석 성진 가루 16개
        for (let d = 0; d < 16; d++) {
          const a = d * 2.39996 + rot;
          const dist = 16 + ((d * 13.7) % (nebRad * 0.68));
          const [dx, dy] = rotate2D(Math.cos(a) * dist * 1.28, Math.sin(a) * dist * 0.82, rot);
          const dt = 0.55 + 0.45 * Math.sin(time * 2.0 + d * 1.9);
          spot(gx + dx, gy + dy, 1.1 + (d % 2) * 0.45, d % 2 === 0 ? WOOL : grp.outerRgb, 0.48 * dt * dim);
        }
      }

      // 2) 성운 안의 개별 외부 항목(별)들을 잇는 천구 성도 스타일 별자리 선
      for (let i = 0; i < members.length - 1; i++) {
        const a = members[i];
        const b = members[i + 1];
        const lineRgb = a.enabled || b.enabled ? grp.rgb : OFF;
        const gain = (grpFocus ? 0.72 : 0.48) * dim;
        if (gpu) {
          const mx = (a.sx + b.sx) * 0.5;
          const my = (a.sy + b.sy) * 0.5;
          const width = grpFocus ? 1.16 : 0.94;
          const dist = strand(a.sx, a.sy, mx, my, lineRgb, gain, width, 0, false);
          strand(mx, my, b.sx, b.sy, grp.outerRgb, gain * 0.85, width, dist, false);
        } else {
          ctx.strokeStyle = `rgba(212,198,255,${gain})`;
          ctx.lineWidth = 0.9;
          ctx.beginPath();
          ctx.moveTo(a.sx, a.sy);
          ctx.lineTo(b.sx, b.sy);
          ctx.stroke();
        }
      }

      // 3) 개별 켜진 별에서 자신이 실제로 연결된 에이전트 행성으로 내려주는 별빛 기운(Blessing Aura)
      for (const m of members) {
        if (!m.enabled) continue;
        const target = byId.get(m.targetId) || byId.get("core");
        if (!target) continue;
        const mDim = focusedPlanetId && m.targetId !== focusedPlanetId ? (1 - 0.74 * focusBlend) : 1;
        const mFocus = focus && (focus.id === m.id || focus.id === m.targetId || focus.parentId === m.targetId);
        const dx = target.sx - m.sx;
        const dy = target.sy - m.sy;
        const len = Math.hypot(dx, dy);
        if (len < 16) continue;
        const nx = -dy / len;
        const ny = dx / len;
        const bend = hashSign(m.id) * Math.min(44, len * 0.12);
        const mx = (m.sx + target.sx) * 0.5 + nx * bend;
        const my = (m.sy + target.sy) * 0.5 + ny * bend;

        const streamGain = (mFocus ? 0.52 : 0.15) * mDim;
        let px = m.sx;
        let py = m.sy;
        let dist = 0;
        for (let j = 1; j <= 20; j++) {
          const t = j / 20;
          const u = 1 - t;
          const qx = u * u * m.sx + 2 * u * t * mx + t * t * target.sx;
          const qy = u * u * m.sy + 2 * u * t * my + t * t * target.sy;
          const env = Math.sin(t * Math.PI);
          if (gpu) {
            dist = strand(px, py, qx, qy, m.rgb, streamGain * (0.3 + 0.7 * env), mFocus ? 1.2 : 0.92, dist, false);
          }
          px = qx;
          py = qy;
        }

        if (gpu) {
          for (let k = 0; k < 2; k++) {
            const ph = (time * 0.14 + k * 0.5 + (hashNum(m.id) % 10) * 0.1) % 1;
            const u = 1 - ph;
            const qx = u * u * m.sx + 2 * u * ph * mx + ph * ph * target.sx;
            const qy = u * u * m.sy + 2 * u * ph * my + ph * ph * target.sy;
            const fade = Math.sin(ph * Math.PI);
            spot(qx, qy, (mFocus ? 3.0 : 2.1) * (0.6 + 0.5 * fade), WOOL, (mFocus ? 0.82 : 0.48) * fade * mDim);
            spot(qx, qy, (mFocus ? 5.8 : 4.2) * (0.6 + 0.5 * fade), m.rgb, (mFocus ? 0.30 : 0.16) * fade * mDim);
          }
        }
      }
    }
  }

  function focusDim(n) {
    if (!focusedPlanetId || focusBlend <= 0.01) return 1;
    if (n.kind === "core") return 1 - 0.42 * focusBlend;
    if (
      n.id === focusedPlanetId
      || n.parentId === focusedPlanetId
      || n.planetId === focusedPlanetId
      || (n.kind === "constellation" && n.targetId === focusedPlanetId)
    ) {
      return 1;
    }
    return 1 - 0.70 * focusBlend;
  }

  function isLinkRelated(link, focusNode) {
    if (!focusNode) return false;
    if (focusNode.id === "core") return link.from === "core";
    if (link.from === focusNode.id || link.to === focusNode.id) return true;
    if (focusNode.kind === "submoon" && (link.to === focusNode.parentId || link.to === focusNode.planetId)) return true;
    if (focusNode.kind === "moon" && link.to === focusNode.parentId) return true;
    return false;
  }

  function drawOrbitRing3D(orbit, centerW, cx, cy, A, B, rgb, gain, width, steps = 96, ecc = 0) {
    let prev = null;
    let dist = 0;
    for (let i = 0; i <= steps; i++) {
      const v = orbitVec(orbit.r, orbit.inc, orbit.phi, orbit.twist, (TAU * i) / steps, ecc);
      const p = projectXYZ(centerW.x + v.x, centerW.y + v.y, centerW.z + v.z, cx, cy, A, B);
      if (prev) {
        if (gpu) {
          dist = strand(prev.sx, prev.sy, p.sx, p.sy, rgb, gain * fog(p.z), width * p.k, dist, true);
        } else {
          ctx.strokeStyle = `rgba(${rgb.map((c) => Math.round(c * 255)).join(",")},${gain * 0.5})`;
          ctx.lineWidth = width;
          ctx.beginPath();
          ctx.moveTo(prev.sx, prev.sy);
          ctx.lineTo(p.sx, p.sy);
          ctx.stroke();
        }
      }
      prev = p;
    }
  }

  function drawScene(byId, focus, cx, cy, A, B, R) {
    const { emit } = gpu;
    // 1. 심우주 인디고·바이올렛·딥틸 성운 배경
    emit(0, 0, 0, 0, [camera[2] * 0.017, camera[5] * 0.014, 0], 1, 1, 1.5);

    // 2. 3D 시차 별빛 입자 (금색을 빼고 웜화이트·아이스·라벤더로 통일해 금색 위성과 혼동 방지)
    const stars = [[1.0, 0.95, 0.88], ICE, LAVENDER, WOOL, ICE];
    for (let i = 1; i <= 1800; i++) {
      const depth = (i * 0.75487766) % 1;
      const drift = 0.012 + 0.056 * depth * depth;
      const x = ((1 + i * 0.618034 + camera[2] * drift) % 1) * 2 * cx;
      const y = ((1 + i * 0.414214 + camera[5] * drift) % 1) * 2 * cy;
      const twinkle = 0.78 + 0.22 * Math.sin(i * 13.7 + time * (0.46 + depth));
      const bright = i % 53 === 0;
      const tint = stars[i % stars.length];
      const size = 0.55 + depth * depth * 1.25;
      spot(x, y, size, tint, twinkle * (bright ? 0.92 : 0.08 + 0.28 * depth));
      if (bright) emit(x, y, x, y, tint, twinkle * .62, size * 2.8, 3.5);
    }

    // 2.5 배경 성좌 연결선 및 별빛 기운 스트림
    drawConstellations(byId, focus);

    // 3. 1차 행성 털실 궤도 · 2차 위성 궤도 · 3차 위성의 위성 궤도 (궤도 자체가 소속을 입증)
    const origin = { x: 0, y: 0, z: 0 };
    for (const pl of activePlanets) {
      const pRgb = pl.enabled ? pl.cfg.rgb : OFF;
      const pDim = focusedPlanetId && pl.id !== focusedPlanetId ? (1 - 0.74 * focusBlend) : 1;
      const isFocusPlanet = focus && (focus.id === pl.id || focus.parentId === pl.id || focus.planetId === pl.id);
      drawOrbitRing3D(
        pl.cfg,
        origin,
        cx, cy, A, B,
        isFocusPlanet ? pl.cfg.ringRgb : pRgb,
        (isFocusPlanet ? 0.8 : 0.47) * pDim,
        isFocusPlanet ? 1.6 : 1.05,
        208,
        0,
      );
      // 1차 행성 궤도 위를 따라 흐르는 빛방울 2개 (공전 방향성 강조)
      if (pl.enabled && pDim > 0.35) {
        const pn = byId.get(pl.id);
        const baseTheta = (pn ? pn.theta0 : 0) + pl.cfg.omega * time;
        for (let k = 0; k < 2; k++) {
          const v = orbitVec(pl.cfg.r, pl.cfg.inc, pl.cfg.phi, pl.cfg.twist, baseTheta - (k + 1) * 0.18 - k * 2.8);
          const q = projectXYZ(v.x, v.y, v.z, cx, cy, A, B);
          spot(q.sx, q.sy, 2.6 * q.k, pl.cfg.ringRgb, 0.72 * fog(q.z) * pDim);
        }
      }
    }

    // 2차 위성 궤도 (각 위성이 부모 행성 주위를 공전하는 실제 궤도) + 3차 위성의 위성 궤도
    for (const n of projected) {
      if (n.kind === "moon") {
        const pw = byId.get(n.parentId);
        if (!pw) continue;
        const mDim = focusDim(n);
        const mLit = (focusedPlanetId && n.parentId === focusedPlanetId)
          || (focus && (focus.id === n.id || focus.parentId === n.id || focus.id === n.parentId));
        drawOrbitRing3D(
          n.orbit,
          { x: pw.wx, y: pw.wy, z: pw.wz },
          cx, cy, A, B,
          n.enabled ? n.mCfg.rgb : OFF,
          (mLit ? 0.68 : 0.38) * mDim,
          mLit ? 1.2 : 0.85,
          56,
          0,
        );
        // 이 위성 아래 위성의 위성이 있고 줌인/확장 상태일 때만 3차 미니 궤도 링 표시 (손자 위성과 동일 평면)
        const showSubOrbit = focusBlend > 0.25 || zoom > 1.25 || n.expanded;
        const hasSub = showSubOrbit && topoNodes.some((s) => s.kind === "submoon" && s.parentId === n.id);
        if (hasSub) {
          drawOrbitRing3D(
            { r: 0.062, inc: 24 * DEG, phi: n.orbit.phi + 0.8, twist: n.orbit.twist },
            { x: n.wx, y: n.wy, z: n.wz },
            cx, cy, A, B,
            n.enabled ? n.mCfg.accent : OFF,
            (mLit ? 0.54 : 0.26) * mDim,
            0.65,
            36,
            0,
          );
        }
      }
    }

    // 4. 호버 · 선택 시에만 소속 경로(인연의 실) 1가닥을 팽팽하게 강조 (평상시에는 궤도만 보여 행성계 느낌 극대화)
    if (focus && focus.kind !== "core") {
      topoLinks.forEach((link, i) => {
        if (!isLinkRelated(link, focus)) return;
        const a = byId.get(link.from);
        const b = byId.get(link.to);
        if (!a || !b) return;
        const tint = !link.enabled ? OFF : (link.userAdded ? ROSE : (link.rgb || GOLD));
        const dx = b.sx - a.sx;
        const dy = b.sy - a.sy;
        const len = Math.hypot(dx, dy);
        if (len < 2) return;
        const s = hashSign(link.id);
        const nx = -dy / len;
        const ny = dx / len;
        const bend = s * Math.min(18, len * 0.09) * (1 - 0.45 * hoverPull);
        const mx = (a.sx + b.sx) * 0.5 + nx * bend;
        const my = (a.sy + b.sy) * 0.5 + ny * bend;

        let px = a.sx;
        let py = a.sy;
        let dist = 0;
        for (let j = 1; j <= 24; j++) {
          const t = j / 24;
          const u = 1 - t;
          const qx = u * u * a.sx + 2 * u * t * mx + t * t * b.sx;
          const qy = u * u * a.sy + 2 * u * t * my + t * t * b.sy;
          const z = a.z + (b.z - a.z) * t;
          const safeZ = Math.max(-1, Math.min(1, z));
          const width = 1.65 / (1 - safeZ * 0.35);
          if (link.enabled || j % 2 === 1) {
            dist = strand(px, py, qx, qy, tint, 1.15 * fog(z), width, dist, true);
          }
          px = qx;
          py = qy;
        }
        if (link.enabled) {
          const phase = (time * 0.28 + i * 0.37) % 1;
          const u = 1 - phase;
          const qx = u * u * a.sx + 2 * u * phase * mx + phase * phase * b.sx;
          const qy = u * u * a.sy + 2 * u * phase * my + phase * phase * b.sy;
          spot(qx, qy, 3.2, WOOL, 0.95);
        }
      });
    }

    // 5. 깊이(Z) 순으로 천체 그리기 (뒤 → 앞)
    for (const n of projected) {
      const lit = n.selected || (focus && n.id === focus.id);
      const dim = focusDim(n);
      const power = (lit ? 1.32 : fog(n.z) * (n.enabled ? 1.15 : 0.78)) * dim;
      if (n.kind === "core") {
        const cr = R * n.k;
        // 순수 앰버 · 골드 3단 플라즈마 코로나 (분홍/보라 오염 제거)
        emit(n.sx, n.sy, n.sx, n.sy, [1, .47, .12], dim, cr, 3.25);
        spot(n.sx, n.sy, cr * 1.9, [1.0, 0.66, 0.20], 0.44 * dim);
        windBall(n.sx, n.sy, cr, GOLD, dim, time * 0.09, { core: true, altRgb: HONEY });
        emit(n.sx, n.sy, n.sx, n.sy, WOOL, 0.62 * dim, cr, 1);
      } else if (n.kind === "planet") {
        drawPlanet(n, lit, n.baseR * n.k, power);
      } else if (n.kind === "moon") {
        drawMoon(n, lit, n.baseR * n.k, power);
      } else if (n.kind === "constellation") {
        drawConstellationStar(n, lit, n.baseR, power);
      } else {
        // 위성의 위성 (LOD: 전체 뷰에서는 경량 별사탕 매듭, 줌인/확장 시 입체 털실 매듭)
        const rgb = !n.enabled ? OFF : n.rgb || GOLD;
        const detailed = lit || focusBlend > 0.25 || zoom > 1.25 || expandedMoonId === n.parentId;
        if (!detailed) {
          const sr = Math.max(2.6, 3.0 * n.k);
          spot(n.sx, n.sy, sr * 2.1, rgb, power * 0.36);
          spot(n.sx, n.sy, sr, WOOL, power * (n.enabled ? 0.68 : 0.4));
        } else {
          const r = Math.max(4.0, n.baseR * n.k);
          spot(n.sx, n.sy, r * 1.8, lit ? SAGE : rgb, power * (lit ? 0.55 : 0.24));
          windBall(n.sx, n.sy, r, rgb, power, time * 0.25 + n.theta0, { small: true, loose: !n.enabled });
          emit(n.sx, n.sy, n.sx, n.sy, rgb, power * (n.enabled ? 0.72 : 0.36), r, 1);
        }
      }
    }
    gpu.flush();
  }

  function boxesOverlap(a, b, pad) {
    return !(a.x + a.w + pad < b.x || b.x + b.w + pad < a.x || a.y + a.h + pad < b.y || b.y + b.h + pad < a.y);
  }

  function rgbCss(rgb, alpha) {
    const c = rgb || GOLD;
    return `rgba(${Math.round(c[0] * 255)},${Math.round(c[1] * 255)},${Math.round(c[2] * 255)},${alpha})`;
  }

  function drawLabels(w, h, coreNode, R) {
    if (!showLabels) return;
    const cap = w < 700 ? 8 : w < 960 ? 12 : focusedPlanetId ? 16 : 12;
    const placed = hudBoxes.slice();

    ctx.save();
    // 0. 외부 독립 2대 성운 워터마크 타이틀 (상시 표시, 이름표 숨김 시 함께 숨김)
    for (const grp of constellationGroups) {
      const sc = grp.screenCenter;
      if (!sc || sc.dim < 0.4) continue;
      const title = `✦ ${grp.name} · ${sc.count}`;
      ctx.font = '600 12px "Segoe UI", "Malgun Gothic", sans-serif';
      const tw = ctx.measureText(title).width;
      const tx = Math.max(18, Math.min(w - tw - 18, sc.x - tw * 0.5));
      const box = { x: tx - 9, y: Math.max(72, sc.y - sc.r * 0.62 - 12), w: tw + 18, h: 24 };
      for (const p of placed) {
        if (boxesOverlap(box, p, 7)) box.y = p.y + p.h + 9;
      }
      if (box.y + box.h > h - 86) continue;
      placed.push(box);
      ctx.fillStyle = "rgba(12, 15, 32, 0.82)";
      ctx.strokeStyle = rgbCss(grp.rgb, 0.36 * sc.dim);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(box.x, box.y, box.w, box.h, 7);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = rgbCss(grp.rgb, 0.90 * sc.dim);
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(title, tx, box.y + box.h / 2);
    }

    const candidates = projected.filter((n) => n.kind !== "core" && focusDim(n) > 0.5 &&
      (n.kind !== "constellation" || n.selected || hovered?.id === n.id || kbdFocusId === n.id));

    candidates.sort((a, b) => {
      const rank = (n) => {
        if (n.selected) return 0;
        if ((hovered && hovered.id === n.id) || (kbdFocusId && kbdFocusId === n.id)) return 1;
        if (focusedPlanetId) {
          if (n.id === focusedPlanetId) return 2;
          if (n.kind === "moon" && n.parentId === focusedPlanetId) return 3;
          if (n.kind === "submoon" && n.planetId === focusedPlanetId) return 4;
          if (n.kind === "constellation") return 5;
          return 6;
        }
        if (n.kind === "planet") return 2;
        if (n.kind === "moon") return 4;
        if (n.kind === "constellation") return 5;
        return 6;
      };
      const dr = rank(a) - rank(b);
      return dr !== 0 ? dr : b.z - a.z;
    });

    const coreR = R * coreNode.k;
    const obstacles = [{ x: coreNode.sx - coreR - 6, y: coreNode.sy - coreR - 6, w: (coreR + 6) * 2, h: (coreR + 6) * 2 }];
    for (const n of projected) {
      if (n.kind === "core") continue;
      const nr = n.baseR * n.k * (n.kind === "planet" ? 1.45 : 1) + 2;
      obstacles.push({ x: n.sx - nr, y: n.sy - nr, w: nr * 2, h: nr * 2, id: n.id });
    }

    const minY = 66;
    const maxY = h - 86;
    let count = 0;

    for (const n of candidates) {
      if (count >= cap) break;
      const isPlanet = n.kind === "planet";
      const isMoon = n.kind === "moon";
      const fontSize = isPlanet ? 16 : 12;
      const weight = isPlanet || n.selected ? "700" : isMoon ? "600" : "500";
      ctx.font = `${weight} ${fontSize}px "Segoe UI", "Malgun Gothic", sans-serif`;
      const textW = ctx.measureText(n.label).width;
      const leadPad = isPlanet ? 14 : isMoon ? 8 : 0;
      const boxW = textW + 16 + leadPad;
      const boxH = fontSize + (isPlanet ? 12 : 10);
      const r = n.baseR * n.k;
      const outward = n.sx >= coreNode.sx ? 1 : -1;

      const testBox = (dir, yOff, reach) => {
        const elbowX = n.sx + dir * (r + reach);
        const elbowY = n.sy + yOff;
        const bx = dir > 0 ? elbowX + 10 : elbowX - 10 - boxW;
        const by = elbowY - boxH * 0.5;
        if (bx < 12 || bx + boxW > w - 12 || by < minY || by + boxH > maxY) return null;
        const box = { x: bx, y: by, w: boxW, h: boxH, dir, elbowX, elbowY };
        const leader = {
          x: Math.min(n.sx + dir * r, bx + (dir > 0 ? 0 : boxW)),
          y: Math.min(n.sy, elbowY), w: reach + 10, h: Math.abs(yOff),
        };
        for (const p of placed) {
          if (boxesOverlap(box, p, 6) || boxesOverlap(leader, p, 1)) return null;
        }
        for (const ob of obstacles) {
          if (ob.id === n.id) continue;
          if (boxesOverlap(box, ob, 4)) return null;
        }
        return box;
      };

      const prev = labelCache.get(n.id);
      let chosen = prev ? testBox(prev.dir, prev.yOff, prev.reach) : null;
      if (!chosen) {
        const reaches = isPlanet ? [Math.max(16, r * .8), 12] : n.kind === "constellation" ? [12, 46, 84] : [12];
        outer: for (const reach of reaches) {
          for (const dir of [outward, -outward]) {
            for (const yOff of [0, -28, 28, -52, 52]) {
              const box = testBox(dir, yOff, reach);
              if (box) {
                chosen = box;
                labelCache.set(n.id, { dir, yOff, reach });
                break outer;
              }
            }
          }
        }
      }
      if (!chosen) continue;

      placed.push(chosen);
      count++;

      const nodeRgb = isPlanet ? n.cfg.rgb : isMoon ? n.mCfg.rgb : (n.rgb || GOLD);
      const startX = n.sx + chosen.dir * (r + 1);
      const startY = n.sy;

      const active = n.selected || hovered?.id === n.id || kbdFocusId === n.id;
      ctx.lineJoin = "round";
      ctx.strokeStyle = active ? pal.focus : rgbCss(nodeRgb, isPlanet ? .86 : .52);
      ctx.lineWidth = active ? 1.8 : 1;
      ctx.beginPath();
      ctx.moveTo(startX, startY);
      ctx.lineTo(chosen.elbowX, chosen.elbowY);
      ctx.lineTo(chosen.dir > 0 ? chosen.x : chosen.x + chosen.w, chosen.elbowY);
      ctx.stroke();

      ctx.fillStyle = n.selected ? pal.focus : rgbCss(nodeRgb, 0.95);
      ctx.beginPath();
      ctx.arc(startX, startY, active ? 2.8 : 2, 0, TAU);
      ctx.fill();

      // 3단 계층 라벨 칩
      ctx.fillStyle = active ? "#20253b" : isPlanet ? "rgba(6, 12, 28, .94)" : "rgba(5, 11, 26, .72)";
      ctx.strokeStyle = active
        ? pal.focus
        : isPlanet
          ? rgbCss(nodeRgb, .56)
          : rgbCss(nodeRgb, .16);
      ctx.lineWidth = active ? 1.4 : 1;
      ctx.beginPath();
      ctx.roundRect(chosen.x, chosen.y, chosen.w, chosen.h, isPlanet ? 14 : 5);
      ctx.fill();
      ctx.stroke();

      if (isPlanet) {
        ctx.fillStyle = rgbCss(nodeRgb, 1);
        ctx.beginPath();
        ctx.arc(chosen.x + 11, chosen.y + chosen.h * 0.5, 3.6, 0, TAU);
        ctx.fill();
      } else if (isMoon && n.planetRgb) {
        ctx.fillStyle = rgbCss(nodeRgb, 0.9);
        ctx.beginPath();
        ctx.roundRect(chosen.x + 4, chosen.y + 4, 3, chosen.h - 8, 1.5);
        ctx.fill();
      }

      ctx.fillStyle = n.enabled || n.selected ? (isPlanet ? rgbCss(nodeRgb, 1) : "#E2E9F6") : "#A6A2B4";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(n.label, chosen.x + 8 + leadPad, chosen.y + chosen.h * 0.5 + 0.5);
    }
    ctx.restore();
  }

  function renderFrame() {
    if (!canvas || !ctx || !active) return;
    if (!pal) refreshPalette();
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    const percent = `${Math.round(sceneZoom() * 100)}%`;
    if (zoomEl && zoomEl.textContent !== percent) zoomEl.textContent = percent;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cw = Math.round(rect.width * dpr);
    const ch = Math.round(rect.height * dpr);
    if (canvas.width !== cw || canvas.height !== ch) {
      canvas.width = cw;
      canvas.height = ch;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const w = rect.width;
    const h = rect.height;
    const H = Math.max(180, h - 110);
    const cx = w * 0.5;
    const cy = 48 + H * 0.5;
    const A = Math.min(0.41 * w, 0.82 * H);
    const B = Math.min(0.46 * H, A);
    const R = Math.max(20, Math.min(72, 0.085 * H, 0.068 * w)) * zoom;

    const elevation = pitch;
    const c = Math.cos(yaw);
    const s = Math.sin(yaw);
    const u = Math.cos(elevation);
    const v = Math.sin(elevation);
    camera = [c, 0, -s, -v * s, u, -v * c, u * s, v, u * c];

    ctx.clearRect(0, 0, w, h);
    if (gpu) gpu.begin(cw, ch, w, h);
    if (topoNodes.length <= 1) {
      projected = [];
      return;
    }

    // 3단 계층 3D 좌표 계산 (항성 → 행성 → 위성 → 위성의 위성) + 배경 성좌
    const worldPos = new Map();
    const byId = new Map();
    worldPos.set("core", { x: 0, y: 0, z: 0 });

    // 행성 → 위성 → 위성의 위성 순으로 부모 3D 좌표를 먼저 확보
    for (const n of topoNodes) {
      if (n.kind === "planet") {
        const vec = orbitVec(n.cfg.r, n.cfg.inc, n.cfg.phi, n.cfg.twist, n.theta0 + n.cfg.omega * time);
        worldPos.set(n.id, vec);
      }
    }
    if (focusedPlanetId && worldPos.has(focusedPlanetId)) {
      const fw = worldPos.get(focusedPlanetId);
      focusWorld = { x: fw.x, y: fw.y, z: fw.z };
    }
    for (const n of topoNodes) {
      if (n.kind === "moon") {
        const pw = worldPos.get(n.parentId) || { x: 0, y: 0, z: 0 };
        const o = n.orbit;
        const lv = orbitVec(o.r, o.inc, o.phi, o.twist, n.theta0 + o.omega * time);
        worldPos.set(n.id, { x: pw.x + lv.x, y: pw.y + lv.y, z: pw.z + lv.z });
      }
    }
    for (const n of topoNodes) {
      if (n.kind === "submoon") {
        const mw = worldPos.get(n.parentId) || { x: 0, y: 0, z: 0 };
        const o = n.orbit;
        const lv = orbitVec(o.r, o.inc, o.phi, o.twist, n.theta0 + o.omega * time);
        worldPos.set(n.id, { x: mw.x + lv.x, y: mw.y + lv.y, z: mw.z + lv.z });
      }
    }

    projected = topoNodes.map((n) => {
      let p;
      if (n.kind === "constellation") {
        p = {
          wx: 0, wy: 0, wz: -2,
          sx: n.nx * w + camera[2] * 26,
          sy: n.ny * h + camera[5] * 20,
          z: -0.85,
          k: 1,
        };
      } else {
        const wp = worldPos.get(n.id) || { x: 0, y: 0, z: 0 };
        p = projectXYZ(wp.x, wp.y, wp.z, cx, cy, A, B);
      }
      const entry = { ...n, ...p, baseR: n.kind === "core" ? R : n.baseR };
      byId.set(entry.id, entry);
      return entry;
    });

    projected.sort((a, b) => a.z - b.z);
    const coreNode = byId.get("core");
    const focusNode = hovered || byId.get(kbdFocusId) || byId.get(`item:${selectedId}`);

    if (gpu) {
      drawScene(byId, focusNode, cx, cy, A, B, R);
      drawLabels(w, h, coreNode, R);
      return;
    }

    // 2D 폴백
    ctx.fillStyle = "#080B18";
    ctx.fillRect(0, 0, w, h);
    drawConstellations(byId, focusNode);
    for (const pl of activePlanets) {
      drawOrbitRing3D(pl.cfg, { x: 0, y: 0, z: 0 }, cx, cy, A, B, pl.cfg.rgb, 0.4, 0.9, 96, 0);
    }
    for (const n of projected) {
      if (n.kind === "core") windBall(n.sx, n.sy, R * n.k, GOLD, 1, time * 0.09, { core: true });
      else if (n.kind === "planet") drawPlanet(n, false, n.baseR * n.k, 1);
      else if (n.kind === "moon") drawMoon(n, false, n.baseR * n.k, 1);
      else if (n.kind === "constellation") drawConstellationStar(n, false, n.baseR, 1);
      else windBall(n.sx, n.sy, Math.max(4, n.baseR * n.k), n.rgb || GOLD, 1, time * 0.2, { small: true });
    }
    drawLabels(w, h, coreNode, R);
  }

  function loop(ts) {
    rafId = 0;
    if (!active) return;
    const dt = lastTs ? Math.min(0.05, (ts - lastTs) / 1000) : 0.016;
    lastTs = ts;

    const moving = topoNodes.length > 1 && !userPaused && !hoverPaused && !document.hidden && !drag;
    if (moving) {
      time += dt;
    }
    const drifting = moving && !REDUCED && Math.hypot(vx, vy) > 0.0002;
    if (drifting) {
      yaw += vx * dt * 60;
      pitch = Math.max(-1.35, Math.min(1.35, pitch + vy * dt * 60));
      vx *= Math.exp(-6 * dt);
      vy *= Math.exp(-6 * dt);
    }
    const targetPull = hovered ? 1 : 0;
    if (hoverPull !== targetPull) {
      const step = dt / 0.16;
      hoverPull = targetPull > hoverPull ? Math.min(1, hoverPull + step) : Math.max(0, hoverPull - step);
    }
    const targetFocus = focusedPlanetId ? 1 : 0;
    const focusing = Math.abs(focusBlend - targetFocus) > 0.002;
    if (focusing) {
      focusBlend += (targetFocus - focusBlend) * (1 - Math.exp(-7 * dt));
      if (Math.abs(focusBlend - targetFocus) <= 0.002) focusBlend = targetFocus;
    }

    renderFrame();
    if (moving || drifting || hoverPull !== targetPull || focusing) {
      rafId = requestAnimationFrame(loop);
    } else {
      lastTs = 0;
    }
  }

  function ensureRunning() {
    if (!active) return;
    if (!rafId) rafId = requestAnimationFrame(loop);
  }

  function hitTest(mx, my) {
    for (let i = projected.length - 1; i >= 0; i--) {
      const n = projected[i];
      const hitR = Math.max(12, n.baseR * n.k + 5);
      const dx = mx - n.sx;
      const dy = my - n.sy;
      if (dx * dx + dy * dy <= hitR * hitR) return n;
    }
    return null;
  }

  function updateTooltip(node, mx, my) {
    if (!tooltip) return;
    if (!node) {
      tooltip.hidden = true;
      return;
    }
    tooltip.replaceChildren(
      el("strong", {}, node.label),
      el("span", { class: "tip-sub" }, node.sub || ""),
      el("p", {}, node.desc || ""),
    );
    tooltip.hidden = false;
    const rect = canvas.getBoundingClientRect();
    const tw = Math.min(320, tooltip.offsetWidth || 280);
    const th = tooltip.offsetHeight || 96;
    let left = mx + 14;
    let top = my + 14;
    if (left + tw > rect.width - 12) left = Math.max(12, mx - tw - 14);
    if (top + th > rect.height - 12) top = Math.max(12, my - th - 14);
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
  }

  function setZoom(next) {
    zoom = Math.max(0.7, Math.min(1.8, next));
    renderFrame();
  }

  function updateFocusText() {
    if (!focusEl) return;
    const activeNode = selectedId
      ? topoNodes.find((n) => n.id === `item:${selectedId}`)
      : kbdFocusId
        ? topoNodes.find((n) => n.id === kbdFocusId)
        : null;
    focusEl.textContent = activeNode ? `· 선택: ${activeNode.label}` : "";
  }

  function moveKeyboardFocus(dx, dy) {
    const list = projected.filter((n) => n.kind !== "core");
    if (!list.length) return;
    const cur = list.find((n) => n.id === (kbdFocusId || (selectedId && `item:${selectedId}`))) || list[0];
    let best = null;
    let bestScore = Infinity;
    for (const n of list) {
      if (n.id === cur.id) continue;
      const vx0 = n.sx - cur.sx;
      const vy0 = n.sy - cur.sy;
      const proj = vx0 * dx + vy0 * dy;
      if (proj <= 0) continue;
      const dist = Math.hypot(vx0, vy0);
      const score = dist + (dist - proj) * 1.5;
      if (score < bestScore) {
        bestScore = score;
        best = n;
      }
    }
    const target = best || list[0];
    kbdFocusId = target.id;
    updateFocusText();
    updateTooltip(target, target.sx, target.sy);
    renderFrame();
  }

  function enterFocus(planetId) {
    focusedPlanetId = planetId;
    if (backBtnEl) backBtnEl.hidden = false;
    labelCache.clear();
    buildTopology(true);
    renderFrame();
    ensureRunning();
  }

  function exitFocus() {
    if (!focusedPlanetId) return;
    focusedPlanetId = null;
    expandedMoonId = null;
    if (backBtnEl) backBtnEl.hidden = true;
    labelCache.clear();
    buildTopology(true);
    renderFrame();
    ensureRunning();
  }

  function isFocused() {
    return Boolean(focusedPlanetId);
  }

  function activateNode(node) {
    if (!node) {
      if (focusedPlanetId) exitFocus();
      onClearSelection();
      return;
    }
    if (node.kind === "submoon" || node.kind === "constellation") {
      onSelectItem(node.item.id);
    } else if (node.kind === "moon") {
      // 위성 클릭: 1회 클릭 시 위성의 위성 확장, 이미 펼쳐져 있으면 해당 목록으로 이동
      if (expandedMoonId === node.id) {
        onOpenList({ agent: node.agent, category: node.category });
      } else {
        expandedMoonId = node.id;
        buildTopology(true);
        renderFrame();
      }
    } else if (node.kind === "planet") {
      // 행성 클릭: 1회 클릭 시 해당 행성계 줌인 포커스, 이미 포커스 중이면 목록으로 이동
      if (focusedPlanetId === node.id) {
        onOpenList({ agent: node.agent, category: "All" });
      } else {
        enterFocus(node.id);
      }
    } else if (node.kind === "core") {
      exitFocus();
      onInspectCore();
    }
  }

  function bindEvents() {
    canvas.addEventListener("pointerdown", (e) => {
      vx = vy = 0;
      drag = { x: e.clientX, y: e.clientY, startX: e.clientX, startY: e.clientY, moved: false, id: e.pointerId };
    });

    canvas.addEventListener("pointermove", (e) => {
      kbdFocusId = null;
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;

      if (drag) {
        if (!drag.moved && Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) >= 5) {
          drag.moved = true;
          try { canvas.setPointerCapture(drag.id); } catch {}
        }
        if (drag.moved) {
          clearTimeout(hoverTimer);
          hovered = null;
          hoverPaused = false;
          vx = (e.clientX - drag.x) * 0.005;
          vy = (e.clientY - drag.y) * 0.005;
          yaw += vx;
          pitch = Math.max(-1.35, Math.min(1.35, pitch + vy));
          drag.last = e.timeStamp;
          drag.x = e.clientX;
          drag.y = e.clientY;
          updateTooltip(null);
          renderFrame();
          return;
        }
      }

      const hit = hitTest(mx, my);
      const changed = (hit && hit.id) !== (hovered && hovered.id);
      hovered = hit;
      canvas.style.cursor = hit ? "pointer" : "grab";
      updateTooltip(hit, mx, my);

      if (changed) {
        clearTimeout(hoverTimer);
        clearTimeout(leaveTimer);
        if (hit) {
          hoverTimer = setTimeout(() => { hoverPaused = true; vx = vy = 0; }, 100);
          ensureRunning();
        } else {
          leaveTimer = setTimeout(() => {
            hoverPaused = false;
            ensureRunning();
          }, 300);
          ensureRunning();
        }
      }
    });

    const endDrag = (e, cancelled) => {
      const wasDrag = drag && drag.moved;
      if (drag && wasDrag) {
        try { canvas.releasePointerCapture(drag.id); } catch {}
      }
      if (cancelled || e.timeStamp - (drag?.last || 0) > 80) vx = vy = 0;
      drag = null;
      ensureRunning();
      if (cancelled || wasDrag) return;
      const rect = canvas.getBoundingClientRect();
      activateNode(hitTest(e.clientX - rect.left, e.clientY - rect.top));
    };

    canvas.addEventListener("pointerup", (e) => endDrag(e, false));
    canvas.addEventListener("pointercancel", (e) => endDrag(e, true));
    canvas.addEventListener("lostpointercapture", () => { drag = null; ensureRunning(); });
    canvas.addEventListener("pointerleave", () => {
      hovered = null;
      updateTooltip(null);
      clearTimeout(hoverTimer);
      clearTimeout(leaveTimer);
      leaveTimer = setTimeout(() => {
        hoverPaused = false;
        ensureRunning();
      }, 300);
      ensureRunning();
    });

    canvas.addEventListener("wheel", (e) => {
      if (e.ctrlKey) return;
      e.preventDefault();
      setZoom(zoom * (e.deltaY > 0 ? 0.92 : 1.08));
    }, { passive: false });

    canvas.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight") { e.preventDefault(); moveKeyboardFocus(1, 0); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); moveKeyboardFocus(-1, 0); }
      else if (e.key === "ArrowDown") { e.preventDefault(); moveKeyboardFocus(0, 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); moveKeyboardFocus(0, -1); }
      else if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        const cur = projected.find((n) => n.id === kbdFocusId);
        if (cur) activateNode(cur);
      } else if (e.key === "+" || e.key === "=") { e.preventDefault(); setZoom(zoom * 1.1); }
      else if (e.key === "-") { e.preventDefault(); setZoom(zoom * 0.9); }
    });

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) ensureRunning();
    });
  }

  function mount(options) {
    canvas = options.canvas;
    tooltip = options.tooltip;
    legendEl = options.legend;
    focusEl = options.focus;
    zoomEl = options.zoom;
    emptyEl = options.empty;
    emptyMsgEl = options.emptyMsg;
    emptyBtnEl = options.emptyBtn;
    backBtnEl = options.backBtn || null;
    onSelectItem = options.onSelectItem;
    onOpenList = options.onOpenList;
    onClearSelection = options.onClearSelection;
    onEmptyAction = options.onEmptyAction;
    onInspectCore = options.onInspectCore || (() => {});
    ctx = canvas.getContext("2d");

    const surface = document.getElementById("graph-gl");
    function init() {
      try { gpu = createRenderer(surface); }
      catch (error) { console.warn("WebGL2 초기화 실패", error); gpu = null; }
      surface.hidden = !gpu;
      ensureRunning();
    }
    surface.addEventListener("webglcontextlost", (event) => {
      event.preventDefault();
      gpu = null;
      surface.hidden = true;
      ensureRunning();
    });
    surface.addEventListener("webglcontextrestored", init);
    init();
    if (userPaused) {
      const btn = document.getElementById("graph-pause");
      if (btn) btn.textContent = "회전 재생";
    }
    if (emptyBtnEl) emptyBtnEl.addEventListener("click", () => onEmptyAction());

    refreshPalette();
    bindEvents();

    if (window.ResizeObserver) {
      const hud = [...canvas.parentElement.querySelectorAll(".hud")];
      resizeObs = new ResizeObserver(() => {
        const origin = canvas.getBoundingClientRect();
        hudBoxes = hud.map((el) => {
          const rect = el.getBoundingClientRect();
          return { x: rect.left - origin.left, y: rect.top - origin.top, w: rect.width, h: rect.height };
        });
        labelCache.clear();
        renderFrame();
      });
      resizeObs.observe(canvas.parentElement);
      for (const el of hud) resizeObs.observe(el);
    }
    ensureRunning();
  }

  function setData(nextVisible, totalCount, nextSelectedId, selectionOnly, nextTokenCosts, nextPendingCount) {
    visibleItems = nextVisible || [];
    if (Array.isArray(nextTokenCosts)) tokenCosts = nextTokenCosts;
    if (typeof nextPendingCount === "number") pendingCount = nextPendingCount;
    totalItemsCount = totalCount || 0;
    selectedId = nextSelectedId;
    if (selectionOnly) {
      for (const n of topoNodes) {
        if (n.kind === "submoon" || n.kind === "constellation") {
          n.selected = n.item.id === selectedId;
          n.baseR = n.selected
            ? (n.kind === "constellation" ? 9.5 : 9.0)
            : (n.kind === "constellation" ? 6.4 : 5.6);
        }
      }
    } else {
      hovered = null;
      hoverPaused = false;
      kbdFocusId = null;
      clearTimeout(hoverTimer);
      updateTooltip(null);
      buildTopology(true);
    }
    updateFocusText();
    renderFrame();
    ensureRunning();
  }

  function setBundle(kind, key, value) {
    if (bundles[kind] && key in bundles[kind]) {
      bundles[kind][key] = Boolean(value);
      labelCache.clear();
      buildTopology(true);
      renderFrame();
      ensureRunning();
    }
  }

  function resetBundles() {
    for (const k of Object.keys(bundles.groups)) bundles.groups[k] = true;
    for (const k of Object.keys(bundles.categories)) bundles.categories[k] = true;
    focusedPlanetId = null;
    expandedMoonId = null;
    if (backBtnEl) backBtnEl.hidden = true;
    labelCache.clear();
    buildTopology(true);
    renderFrame();
    ensureRunning();
  }

  function getBundles() {
    return {
      groups: { ...bundles.groups },
      categories: { ...bundles.categories },
    };
  }

  function setActive(isActive) {
    active = isActive;
    if (!active) {
      clearTimeout(hoverTimer);
      hoverPaused = false;
      hovered = null;
      updateTooltip(null);
    }
    if (active) {
      renderFrame();
      ensureRunning();
    } else if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
      lastTs = 0;
    }
  }

  function togglePause() {
    userPaused = !userPaused;
    if (!userPaused) ensureRunning();
    else renderFrame();
    return userPaused;
  }

  function toggleLabels() {
    showLabels = !showLabels;
    labelCache.clear();
    renderFrame();
    return showLabels;
  }

  function resetView() {
    vx = vy = 0;
    yaw = INITIAL_YAW;
    pitch = INITIAL_PITCH;
    focusedPlanetId = null;
    expandedMoonId = null;
    if (backBtnEl) backBtnEl.hidden = true;
    setZoom(1.0);
    labelCache.clear();
    buildTopology(true);
    renderFrame();
    ensureRunning();
  }

  function onThemeChange() {
    refreshPalette();
    renderFrame();
  }

  return {
    mount, setData, setActive, togglePause, toggleLabels, resetView, onThemeChange,
    setBundle, resetBundles, getBundles, exitFocus, isFocused,
  };
})();
