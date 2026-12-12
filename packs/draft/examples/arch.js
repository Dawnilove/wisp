// Adapted isometric projection & extrusion primitives from anatomy (MIT, see ../NOTICE).
// Mode B reference: software architecture & data flow (plain SVG + CSS, CSP-safe).
// No robots, no collision walls, no pillars, no CSS keyframe animations.

const SVG_NS = "http://www.w3.org/2000/svg";
const DEG = Math.PI / 180;
const AZIMUTH = 80 * DEG;
const ELEVATION = 42 * DEG;
const SHADES = 4;

const num = (v) => String(Math.round(v * 100) / 100 || 0);

function cameraOf({ scale = 1, azimuth = AZIMUTH, elevation = ELEVATION } = {}) {
  return {
    scale,
    cosA: Math.cos(azimuth),
    sinA: Math.sin(azimuth),
    cosE: Math.cos(elevation),
    sinE: Math.sin(elevation),
  };
}

function iso([x, y, z], pr) {
  const { scale, cosA, sinA, cosE, sinE } = pr;
  return [
    scale * (x * -sinA + y * cosA),
    scale * ((x * cosA + y * sinA) * sinE - z * cosE),
  ];
}

function towardViewer(pr) {
  return [pr.cosA * pr.cosE, pr.sinA * pr.cosE];
}

function depthOf([x, y, z], pr) {
  return (x * pr.cosA + y * pr.sinA) * pr.cosE + z * pr.sinE;
}

function pathOf(points, closed = false) {
  if (!points.length) return "";
  const head = `M${num(points[0][0])} ${num(points[0][1])}`;
  const body = points.slice(1).map(([x, y]) => `L${num(x)} ${num(y)}`).join("");
  return closed ? `${head}${body}Z` : `${head}${body}`;
}

function rectRing(x, y, w, d) {
  return [[x, y], [x + w, y], [x + w, y + d], [x, y + d]];
}

function circleRing(cx, cy, r, steps = 28) {
  return Array.from({ length: steps }, (_, i) => {
    const a = (i / steps) * Math.PI * 2;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  });
}

function extrude(ring, z, h, pr) {
  const [vx, vy] = towardViewer(pr);
  const top = ring.map(([x, y]) => iso([x, y, z + h], pr));
  const bot = ring.map(([x, y]) => iso([x, y, z], pr));
  const buckets = Array.from({ length: SHADES }, () => []);
  const edges = [];

  for (let i = 0; i < ring.length; i++) {
    const j = (i + 1) % ring.length;
    const dx = ring[j][0] - ring[i][0];
    const dy = ring[j][1] - ring[i][1];
    const len = Math.hypot(dx, dy) || 1;
    const nx = dy / len;
    const ny = -dx / len;
    if (nx * vx + ny * vy <= 1e-9) continue;

    const lit = (nx * -pr.sinA + ny * pr.cosA + 1) / 2;
    const shade = Math.min(SHADES - 1, Math.max(0, Math.floor(lit * SHADES)));
    buckets[shade].push(pathOf([top[i], top[j], bot[j], bot[i]], true));
    edges.push(pathOf([bot[i], bot[j]]));
  }

  return {
    roof: pathOf(top, true),
    shades: buckets.map((parts) => parts.join("")),
    outline: edges.join(""),
  };
}

function sv(tag, attrs, parent, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v !== undefined && v !== null && v !== "") node.setAttribute(k, String(v));
  }
  if (text !== undefined) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}

function drawSolid(parent, solid, cls = "", tone = "mid") {
  const g = sv("g", { class: cls }, parent);
  solid.shades.forEach((d, idx) => {
    if (d) sv("path", { class: "arch-shade", "data-shade": idx, d }, g);
  });
  sv("path", { class: "arch-roof", "data-tone": tone, d: solid.roof }, g);
  if (solid.outline) {
    sv("path", { class: "arch-line", "data-tone": tone, d: solid.outline }, g);
  }
  return g;
}

// Mode B primitives: slab, service block, queue tray, DB cylinder
function drawSlab(parent, { x, y, w, d, z, h = 6, label }, pr) {
  const solid = extrude(rectRing(x, y, w, d), z - h, h, pr);
  const g = drawSolid(parent, solid, "arch-slab", "lo");
  if (label) {
    const [lx, ly] = iso([x + 8, y + d - 8, z], pr);
    sv("text", { class: "arch-zone", x: num(lx), y: num(ly) }, g, label);
  }
  return g;
}

function drawModule(parent, m, pr) {
  const solid = extrude(rectRing(m.x, m.y, m.w, m.d), m.z, m.h, pr);
  const cls = m.focal ? "arch-node arch-black" : "arch-node";
  const g = drawSolid(parent, solid, cls, m.focal ? "hi" : "mid");
  g.setAttribute("data-id", m.id);

  if (m.kind === "queue") {
    for (let k = 1; k <= 3; k++) {
      const qx = m.x + (m.w * k) / 4;
      const d = pathOf([iso([qx, m.y + 4, m.z + m.h], pr), iso([qx, m.y + m.d - 4, m.z + m.h], pr)]);
      sv("path", { class: "arch-line", "data-tone": "faint", d }, g);
    }
  }
  return g;
}

function drawStorage(parent, m, pr) {
  const r = Math.min(m.w, m.d) / 2;
  const cx = m.x + m.w / 2;
  const cy = m.y + m.d / 2;
  const solid = extrude(circleRing(cx, cy, r), m.z, m.h, pr);
  const g = drawSolid(parent, solid, "arch-node arch-db", "mid");
  g.setAttribute("data-id", m.id);
  return g;
}

// Principle 4: every conduit starts & ends on an actual block face/port
function drawConduit(parent, flow, pr) {
  const pts = flow.points.map((pt) => iso(pt, pr));
  const g = sv("g", {
    class: flow.primary ? "arch-flow arch-flow-primary" : "arch-flow arch-flow-sub",
    "data-step": flow.step,
  }, parent);
  sv("path", { class: "arch-flow-line", d: pathOf(pts) }, g);

  const n = pts.length;
  if (n >= 2) {
    const [x1, y1] = pts[n - 2];
    const [x2, y2] = pts[n - 1];
    const a = Math.atan2(y2 - y1, x2 - x1);
    const sz = flow.primary ? 5.5 : 4;
    const tip = [x2, y2];
    const p1 = [x2 - sz * Math.cos(a - 0.45), y2 - sz * Math.sin(a - 0.45)];
    const p2 = [x2 - sz * Math.cos(a + 0.45), y2 - sz * Math.sin(a + 0.45)];
    sv("path", { class: "arch-arrow", d: pathOf([p1, tip, p2], true) }, g);
  }
  return g;
}

// Outer callout lane + 1-bend leader line touching the target face
function drawCallout(parent, { anchor, laneX, label, align = "start" }, pr) {
  const [ax, ay] = iso(anchor, pr);
  const kneeX = align === "start" ? laneX - 10 : laneX + 10;
  const g = sv("g", { class: "arch-callout" }, parent);
  sv("path", {
    class: "arch-leader",
    d: pathOf([[ax, ay], [kneeX, ay], [laneX, ay]]),
  }, g);
  sv("circle", { class: "arch-anchor", cx: num(ax), cy: num(ay), r: "1.8" }, g);
  sv("text", {
    class: "arch-label",
    x: num(align === "start" ? laneX + 5 : laneX - 5),
    y: num(ay + 3),
    "text-anchor": align,
  }, g, label);
  return g;
}

// Sample Mode B scene: Client -> Gateway -> Orchestrator (focal) -> Queue -> Storage
export function renderArchitecture(svg, { step = 4 } = {}) {
  const pr = cameraOf({ scale: 1 });
  svg.replaceChildren();
  svg.setAttribute("viewBox", "-260 -130 520 260");

  const root = sv("g", { class: "arch-scene" }, svg);
  drawSlab(root, { x: -120, y: -90, w: 240, d: 180, z: 0, label: "Runtime Plane" }, pr);

  const nodes = [
    { id: "gw", kind: "box", x: -95, y: -60, w: 46, d: 44, z: 0, h: 24, label: "API Gateway" },
    { id: "core", kind: "box", x: -20, y: -25, w: 56, d: 52, z: 0, h: 36, focal: true, label: "Orchestrator" },
    { id: "queue", kind: "queue", x: 55, y: -55, w: 48, d: 34, z: 0, h: 14, label: "Event Queue" },
    { id: "db", kind: "db", x: 52, y: 20, w: 44, d: 44, z: 0, h: 32, label: "State Store" },
  ];

  // Painter's order (back to front)
  const ordered = [...nodes].sort(
    (a, b) => depthOf([a.x + a.w / 2, a.y + a.d / 2, a.z], pr) - depthOf([b.x + b.w / 2, b.y + b.d / 2, b.z], pr)
  );
  const nodeEls = new Map();
  for (const m of ordered) {
    const el = m.kind === "db" ? drawStorage(root, m, pr) : drawModule(root, m, pr);
    nodeEls.set(m.id, el);
  }

  const flows = [
    { step: 1, primary: true, points: [[-49, -38, 12], [-20, -38, 12], [-20, -10, 12]] },
    { step: 2, primary: true, points: [[36, -12, 12], [55, -12, 12], [55, -38, 12]] },
    { step: 3, primary: true, points: [[79, -21, 7], [79, 20, 7]] },
    { step: 4, primary: false, points: [[52, 42, 16], [8, 42, 16], [8, 27, 16]] },
  ];
  const flowEls = flows.map((f) => drawConduit(root, f, pr));

  // Callouts placed in left/right outer lanes (no crossing lines)
  drawCallout(root, { anchor: [-95, -38, 24], laneX: -170, align: "end", label: "01 API Gateway" }, pr);
  drawCallout(root, { anchor: [8, -25, 36], laneX: -170, align: "end", label: "02 Orchestrator" }, pr);
  drawCallout(root, { anchor: [103, -38, 14], laneX: 165, align: "start", label: "03 Event Queue" }, pr);
  drawCallout(root, { anchor: [96, 42, 32], laneX: 165, align: "start", label: "04 State Store" }, pr);

  // Deterministic state update (reuses DOM, no CSS keyframe animations)
  function setStep(currentStep) {
    const activeByStep = ["", "gw", "core", "queue", "db"];
    const activeId = activeByStep[currentStep] || "";
    for (const [id, el] of nodeEls) {
      el.setAttribute("data-active", id === activeId ? "true" : "false");
    }
    for (const el of flowEls) {
      const s = Number(el.getAttribute("data-step"));
      el.setAttribute("data-state", s <= currentStep ? "done" : "rest");
    }
  }

  setStep(step);
  return { setStep };
}
