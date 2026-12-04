"use strict";
// Flowline editor: canvas, palette, inspector and run viewer. Talks to flowline.py over /api.

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const snap = v => Math.round(v / 4) * 4;
const plural = (n, w) => `${(n ?? 0).toLocaleString()} ${n === 1 ? w : w + "s"}`;
const fmtMs = ms => ms == null ? "" : ms < 1000 ? `${ms} ms` : ms < 60000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.floor(ms / 60000)} min ${Math.round(ms % 60000 / 1000)} s`;
function ago(iso) {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso)) / 1000;
  return s < 45 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;
}

const ICONS = {
  play: '<path d="M7 4v16l13-8z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  plug: '<path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v4a6 6 0 0 1-12 0V8z"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M12 3a14 14 0 0 0 0 18 14 14 0 0 0 0-18"/><path d="M3 12h18"/>',
  rss: '<path d="M4 11a9 9 0 0 1 9 9"/><path d="M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1"/>',
  message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/><path d="M8 8h8"/><path d="M8 12h5"/>',
  pencil: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  "list-tree": '<path d="M21 12h-8"/><path d="M21 6H8"/><path d="M21 18h-8"/><path d="M3 6v4a2 2 0 0 0 2 2h3"/><path d="M3 10v6a2 2 0 0 0 2 2h3"/>',
  "list-end": '<path d="M16 12H3"/><path d="M16 6H3"/><path d="M10 18H3"/><path d="M21 6v10a2 2 0 0 1-2 2h-5"/><path d="m16 16-2 2 2 2"/>',
  "arrow-up-down": '<path d="m21 16-4 4-4-4"/><path d="M17 20V4"/><path d="m3 8 4-4 4 4"/><path d="M7 4v16"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M4 16a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
  scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M7 9h10"/><path d="M7 13h7"/>',
  branch: '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="9" r="2.5"/><path d="M6 8.5v7"/><path d="M18 11.5c0 3-3 4-9.5 5"/>',
  hourglass: '<path d="M5 22h14"/><path d="M5 2h14"/><path d="M17 22v-4.2a2 2 0 0 0-.6-1.4L12 12l-4.4 4.4a2 2 0 0 0-.6 1.4V22"/><path d="M7 2v4.2a2 2 0 0 0 .6 1.4L12 12l4.4-4.4a2 2 0 0 0 .6-1.4V2"/>',
  "file-down": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v5h6"/><path d="M12 18v-6"/><path d="m9 15 3 3 3-3"/>',
  "file-text": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v5h6"/><path d="M16 13H8"/><path d="M16 17H8"/><path d="M10 9H8"/>',
  plus: '<path d="M12 5v14"/><path d="M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/>',
  fit: '<path d="M3 8V5a2 2 0 0 1 2-2h3"/><path d="M16 3h3a2 2 0 0 1 2 2v3"/><path d="M21 16v3a2 2 0 0 1-2 2h-3"/><path d="M8 21H5a2 2 0 0 1-2-2v-3"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  box: '<rect x="4" y="4" width="16" height="16" rx="2"/>',
};
const icon = (n, s = 16) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[n] || ICONS.box}</svg>`;

const NW = 240, NH = 64;
const S = {
  specs: {}, groups: [], port: 8705, models: [], list: [], wf: null, sel: null, selEdge: null, run: null, runs: [],
  view: { x: 0, y: 0, z: 1 }, drag: null, pal: null, polling: null, outView: "table", outPort: null, lastField: null,
};

const api = {
  async get(u) { const r = await fetch(u); const b = await r.json(); if (!r.ok) throw new Error(b.error || r.statusText); return b; },
  async post(u, body = {}) {
    const r = await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const b = await r.json(); if (!r.ok) throw new Error(b.error || r.statusText); return b;
  },
};

let toastTimer;
function toast(msg, bad = false) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast on" + (bad ? " bad" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove("on"), bad ? 5000 : 2200);
}

// ------------------------------------------------------------ model helpers

const spec = n => S.specs[n.type];
const nodeById = id => S.wf?.nodes.find(n => n.id === id);
const params = n => Object.fromEntries(spec(n).params.map(p => [p.key, n.params?.[p.key] ?? p.default]));
const summary = n => { const p = params(n); return spec(n).summary.replace(/\{(\w+)\}/g, (_, k) => String(p[k] ?? "").split("\n")[0]).trim(); };
const portY = (n, port) => { const o = spec(n).outputs; return o.length === 1 ? NH / 2 : NH / 2 + (o.indexOf(port) === 0 ? -12 : 12); };
const portPos = (n, side, port = "out") => side === "in" ? [n.x, n.y + NH / 2] : [n.x + NW, n.y + portY(n, port)];
function curve([x1, y1], [x2, y2]) {
  const dx = Math.max(48, Math.abs(x2 - x1) * 0.5);
  return [`M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`, [(x1 + 3 * (x1 + dx) + 3 * (x2 - dx) + x2) / 8, (y1 + y2) / 2]];
}
function reaches(a, b) {
  const seen = new Set(), stack = [a];
  while (stack.length) {
    const x = stack.pop(); if (x === b) return true; if (seen.has(x)) continue; seen.add(x);
    S.wf.edges.forEach(e => { if (e.from === x) stack.push(e.to); });
  }
  return false;
}

// ------------------------------------------------------------ saving

let saveTimer;
function save() { clearTimeout(saveTimer); saveTimer = setTimeout(flushSave, 450); }
async function flushSave() {
  clearTimeout(saveTimer);
  if (!S.wf) return;
  try {
    const saved = await api.post("/api/workflows", S.wf);
    S.wf.id = saved.id; S.wf.updated = saved.updated;
    const row = S.list.find(w => w.id === saved.id);
    if (row && (row.name !== saved.name || row.active !== saved.active || row.nodes !== saved.nodes.length)) {
      Object.assign(row, { name: saved.name, active: saved.active, nodes: saved.nodes.length }); renderList();
    }
  } catch (e) { toast("Couldn't save: " + e.message, true); }
}

// ------------------------------------------------------------ sidebar

async function refreshList() { S.list = await api.get("/api/workflows"); renderList(); }
function renderList() {
  $("#wfList").innerHTML = S.list.map(w => {
    const meta = (w.active ? `<span class="dot ok"></span>On · ` : "") +
      (w.last ? `${w.last.status === "error" ? "Failed" : "Ran"} ${ago(w.last.started)}` : plural(w.nodes, "step"));
    return `<button class="wfrow ${S.wf?.id === w.id ? "on" : ""}" data-id="${esc(w.id)}"><span class="wfname">${esc(w.name)}</span><span class="wfmeta">${meta}</span></button>`;
  }).join("") || `<div class="empty" style="padding:8px">No workflows yet</div>`;
}

async function openWf(id) {
  await flushSave();
  clearTimeout(S.polling); S.polling = null;
  S.wf = await api.get(`/api/workflows/${id}`);
  S.sel = null; S.selEdge = null; S.run = null; S.outPort = null;
  localStorage.setItem("flowline.open", id);
  $("#wfName").value = S.wf.name; $("#active").checked = !!S.wf.active;
  await loadRuns();
  if (S.runs[0]) S.run = await api.get(`/api/runs/${S.runs[0].id}?wf=${S.wf.id}`).catch(() => null);
  renderList(); render(); fit();
}
async function loadRuns() { S.runs = S.wf ? await api.get(`/api/workflows/${S.wf.id}/runs`) : []; }

// ------------------------------------------------------------ canvas

function applyView() {
  const { x, y, z } = S.view, c = $("#canvas");
  $("#world").style.transform = `translate(${x}px, ${y}px) scale(${z})`;
  c.style.backgroundSize = `${20 * z}px ${20 * z}px`;
  c.style.backgroundPosition = `${x}px ${y}px`;
  $("#zoomPct").textContent = Math.round(z * 100) + "%";
}
function toWorld(cx, cy) { const r = $("#canvas").getBoundingClientRect(); return [(cx - r.left - S.view.x) / S.view.z, (cy - r.top - S.view.y) / S.view.z]; }
function fit() {
  const r = $("#canvas").getBoundingClientRect();
  if (!S.wf?.nodes.length) { S.view = { x: 80, y: r.height / 2 - NH, z: 1 }; return applyView(); }
  const xs = S.wf.nodes.map(n => n.x), ys = S.wf.nodes.map(n => n.y);
  const minX = Math.min(...xs), minY = Math.min(...ys), w = Math.max(...xs) + NW - minX, h = Math.max(...ys) + NH + 28 - minY;
  const fitZ = Math.min((r.width - 160) / w, (r.height - 160) / h);
  // Below 60% step labels are unreadable: show the start of a long flow at a readable size instead.
  const z = clamp(fitZ, 0.6, 1);
  S.view = { z, x: fitZ >= 0.6 ? (r.width - w * z) / 2 - minX * z : 48 - minX * z, y: (r.height - h * z) / 2 - minY * z };
  applyView();
}
function zoomAt(z, mx, my) {
  z = clamp(z, 0.3, 2);
  S.view.x = mx - (mx - S.view.x) * z / S.view.z; S.view.y = my - (my - S.view.y) * z / S.view.z; S.view.z = z; applyView();
}

function nodeStatus(n) {
  const r = S.run?.nodes?.[n.id];
  if (!r) return "";
  if (r.status === "ok") return `<span class="dot ok"></span>${plural(Object.values(r.counts || {}).reduce((a, b) => a + b, 0), "item")} · ${fmtMs(r.ms)}`;
  if (r.status === "error") return `<span class="dot err"></span>${esc(r.error)}`;
  if (r.status === "running") return `<span class="spin"></span>Running`;
  if (r.status === "skipped") return "Skipped";
  return "Waiting";
}
function renderNodes() {
  if (!S.wf) { $("#nodes").innerHTML = ""; return; }
  $("#nodes").innerHTML = S.wf.nodes.map(n => {
    const sp = spec(n), st = S.run?.nodes?.[n.id]?.status, multi = sp.outputs.length > 1;
    const cls = ["node", sp.inputs ? "" : "trigger", multi ? "multi" : "", S.sel === n.id ? "sel" : "", st ? "st-" + st : ""].join(" ");
    const outs = sp.outputs.map(p => `<div class="port out" data-port="${p}" style="top:${portY(n, p)}px" title="Drag to connect"></div>` +
      (multi ? `<span class="plabel" style="top:${portY(n, p)}px">${p}</span>` : "")).join("");
    const stat = nodeStatus(n);
    return `<div class="${cls}" data-id="${esc(n.id)}" style="left:${n.x}px;top:${n.y}px">
      ${sp.inputs ? `<div class="port in"></div>` : ""}
      <div class="nicon">${icon(sp.icon, 18)}</div>
      <div class="ntext"><b>${esc(n.label || sp.label)}</b><span>${esc(summary(n) || sp.label)}</span></div>
      ${outs}${stat ? `<div class="nstat" title="${esc(S.run?.nodes?.[n.id]?.error || "")}">${stat}</div>` : ""}</div>`;
  }).join("");
  const empty = $("#canvasEmpty");
  if (!S.wf.nodes.length && !empty) $("#canvas").insertAdjacentHTML("beforeend",
    `<div class="canvas-empty" id="canvasEmpty"><h2>Start with a trigger</h2><div>A trigger decides when the workflow runs</div>
     <button class="btn2" data-action="add">${icon("plus")}Add a trigger</button></div>`);
  else if (S.wf.nodes.length && empty) empty.remove();
}
function renderEdges() {
  if (!S.wf) return;
  let paths = "", labels = "";
  S.wf.edges.forEach((e, i) => {
    const a = nodeById(e.from), b = nodeById(e.to); if (!a || !b) return;
    const [d, mid] = curve(portPos(a, "out", e.port), portPos(b, "in"));
    const cnt = S.run?.nodes?.[e.from]?.counts?.[e.port || "out"];
    paths += `<path class="edge ${cnt > 0 ? "live" : ""} ${S.selEdge === i ? "sel" : ""}" d="${d}"/><path class="edge-hit" data-edge="${i}" d="${d}"/>`;
    if (cnt != null) labels += `<div class="elabel ${cnt ? "" : "zero"}" style="left:${mid[0]}px;top:${mid[1]}px">${plural(cnt, "item")}</div>`;
  });
  if (S.drag?.kind === "connect") paths += `<path class="edge temp" d="${curve(S.drag.from, S.drag.to)[0]}"/>`;
  $("#edges").innerHTML = paths; $("#labels").innerHTML = labels;
}
function renderRunState() {
  const el = $("#runState"), r = S.run;
  el.className = "runstate";
  if (!r) { el.innerHTML = ""; return; }
  const all = Object.values(r.nodes || {}), done = all.filter(x => ["ok", "error", "skipped"].includes(x.status)).length;
  if (r.status === "running") el.innerHTML = `<span class="spin"></span>Running · ${done} of ${all.length} steps`;
  else if (r.status === "error") { el.classList.add("err"); el.textContent = `Failed ${ago(r.started)}`; }
  else el.innerHTML = `<span class="dot ok"></span>Finished in ${fmtMs(r.ms)} · ${ago(r.started)}`;
}
function render() { renderNodes(); renderEdges(); renderRunState(); renderInspector(); }

// ------------------------------------------------------------ editing actions

function select(id) { S.sel = id; S.selEdge = null; S.outPort = null; renderNodes(); renderEdges(); renderInspector(); }
function deleteNode(id) {
  S.wf.nodes = S.wf.nodes.filter(n => n.id !== id);
  S.wf.edges = S.wf.edges.filter(e => e.from !== id && e.to !== id);
  if (S.sel === id) S.sel = null;
  save(); render();
}
function deleteEdge(i) { S.wf.edges.splice(i, 1); S.selEdge = null; save(); renderEdges(); }
function connect(from, port, to) {
  const t = nodeById(to);
  if (!t || from === to) return false;
  if (!spec(t).inputs) { toast("Triggers start a workflow, so nothing can connect into them", true); return false; }
  if (S.wf.edges.some(e => e.from === from && (e.port || "out") === port && e.to === to)) return false;
  if (reaches(to, from)) { toast("That would make the workflow go in a circle", true); return false; }
  S.wf.edges.push({ from, port, to }); save(); return true;
}
function addNode(type, at, link) {
  const sp = S.specs[type];
  const id = type + "-" + Math.random().toString(36).slice(2, 6);
  const n = { id, type, label: sp.label, x: snap(at[0]), y: snap(at[1]), params: {} };
  S.wf.nodes.push(n);
  if (link && sp.inputs) connect(link.from, link.port, id);
  S.sel = id; save(); render();
}

// ------------------------------------------------------------ pointer and keyboard

const canvas = $("#canvas");
canvas.addEventListener("pointerdown", e => {
  if (e.button !== 0 || !S.wf) return;
  closePalette();
  const outPort = e.target.closest(".port.out"), nodeEl = e.target.closest(".node"), hit = e.target.closest(".edge-hit");
  if (e.target.closest("[data-action=add]")) return;
  if (outPort) {
    const n = nodeById(nodeEl.dataset.id), from = portPos(n, "out", outPort.dataset.port);
    S.drag = { kind: "connect", node: n.id, port: outPort.dataset.port, from, to: from };
    canvas.classList.add("connecting");
  } else if (nodeEl) {
    const n = nodeById(nodeEl.dataset.id);
    if (S.sel !== n.id) select(n.id);
    S.drag = { kind: "node", id: n.id, sx: e.clientX, sy: e.clientY, ox: n.x, oy: n.y, moved: false };
  } else if (hit) {
    S.selEdge = +hit.dataset.edge; S.sel = null; renderNodes(); renderEdges(); renderInspector(); return;
  } else {
    S.drag = { kind: "pan", sx: e.clientX, sy: e.clientY, ox: S.view.x, oy: S.view.y, moved: false };
    canvas.classList.add("panning");
  }
  canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener("pointermove", e => {
  const d = S.drag; if (!d) return;
  if (d.kind === "node") {
    const n = nodeById(d.id);
    n.x = snap(d.ox + (e.clientX - d.sx) / S.view.z); n.y = snap(d.oy + (e.clientY - d.sy) / S.view.z);
    d.moved ||= Math.abs(e.clientX - d.sx) + Math.abs(e.clientY - d.sy) > 2;
    const el = $(`.node[data-id="${CSS.escape(n.id)}"]`); el.style.left = n.x + "px"; el.style.top = n.y + "px";
    renderEdges();
  } else if (d.kind === "pan") {
    S.view.x = d.ox + e.clientX - d.sx; S.view.y = d.oy + e.clientY - d.sy;
    d.moved ||= Math.abs(e.clientX - d.sx) + Math.abs(e.clientY - d.sy) > 3;
    applyView();
  } else if (d.kind === "connect") {
    d.to = toWorld(e.clientX, e.clientY); renderEdges();
  }
});
canvas.addEventListener("pointerup", e => {
  const d = S.drag; S.drag = null;
  canvas.classList.remove("panning", "connecting");
  if (!d) return;
  if (d.kind === "node" && d.moved) save();
  if (d.kind === "pan" && !d.moved && (S.sel || S.selEdge != null)) { S.sel = null; S.selEdge = null; render(); }
  if (d.kind === "connect") {
    const target = document.elementFromPoint(e.clientX, e.clientY)?.closest(".node");
    if (target && target.dataset.id !== d.node) connect(d.node, d.port, target.dataset.id);
    else if (!target) openPalette(e.clientX, e.clientY, toWorld(e.clientX, e.clientY - NH / 2), { from: d.node, port: d.port });
    renderEdges();
  }
});
canvas.addEventListener("dblclick", e => {
  if (!S.wf || e.target.closest(".node, .zoombar, .canvas-empty")) return;
  const [x, y] = toWorld(e.clientX, e.clientY);
  openPalette(e.clientX, e.clientY, [x - 20, y - NH / 2]);
});
canvas.addEventListener("wheel", e => {
  e.preventDefault();
  const r = canvas.getBoundingClientRect();
  zoomAt(S.view.z * Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
}, { passive: false });
canvas.addEventListener("click", e => { if (e.target.closest("[data-action=add]")) openPaletteFromToolbar(); });

document.addEventListener("keydown", e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  const mod = e.ctrlKey || e.metaKey;
  if (mod && e.key === "Enter") { e.preventDefault(); runWf(); return; }
  if (mod && e.key.toLowerCase() === "s") { e.preventDefault(); flushSave().then(() => toast("Saved")); return; }
  if (e.key === "Escape") { if (!$("#palette").hidden) closePalette(); else if (!typing) { S.sel = null; S.selEdge = null; render(); } return; }
  if (typing || !S.wf) return;
  if (e.key === "Delete" || e.key === "Backspace") {
    e.preventDefault();
    if (S.sel) deleteNode(S.sel); else if (S.selEdge != null) deleteEdge(S.selEdge);
  }
  if (e.key === "f") fit();
  if (e.key === "Tab") { e.preventDefault(); openPaletteFromToolbar(); }
});

// ------------------------------------------------------------ palette

function openPalette(cx, cy, at, link = null) {
  S.pal = { at, link, i: 0 };
  const p = $("#palette"); p.hidden = false;
  p.style.left = clamp(cx, 8, innerWidth - 368) + "px"; p.style.top = clamp(cy, 8, innerHeight - 448) + "px";
  $("#palQ").value = ""; renderPalette(); $("#palQ").focus();
}
function openPaletteFromToolbar() {
  if (!S.wf) return;
  const sel = S.sel && nodeById(S.sel), r = canvas.getBoundingClientRect();
  if (sel) {
    const out = spec(sel).outputs[0];
    const taken = S.wf.edges.filter(e => e.from === sel.id).length;
    openPalette(r.left + r.width / 2 - 180, r.top + 80, [sel.x + NW + 80, sel.y + taken * 100], { from: sel.id, port: out });
  } else {
    openPalette(r.left + r.width / 2 - 180, r.top + 80, toWorld(r.left + r.width / 2 - NW / 2, r.top + r.height / 2 - NH / 2));
  }
}
function closePalette() { $("#palette").hidden = true; S.pal = null; }
function palItems() {
  const q = $("#palQ").value.trim().toLowerCase();
  return Object.values(S.specs)
    .filter(s => !(S.pal?.link && !s.inputs))
    .filter(s => !q || `${s.label} ${s.desc} ${s.group}`.toLowerCase().includes(q))
    .sort((a, b) => S.groups.indexOf(a.group) - S.groups.indexOf(b.group));
}
function renderPalette() {
  const items = palItems(); S.pal.i = clamp(S.pal.i, 0, Math.max(items.length - 1, 0));
  let group = "", html = "";
  items.forEach((s, i) => {
    if (s.group !== group) { group = s.group; html += `<div class="pgroup">${esc(group)}</div>`; }
    html += `<button class="pitem ${i === S.pal.i ? "on" : ""}" data-type="${s.type}"><span class="nicon">${icon(s.icon)}</span><b>${esc(s.label)}</b><span>${esc(s.desc)}</span></button>`;
  });
  $("#palList").innerHTML = html || `<div class="empty" style="padding:12px">No step matches that</div>`;
  $(".pitem.on")?.scrollIntoView({ block: "nearest" });
}
$("#palQ").addEventListener("input", () => { S.pal.i = 0; renderPalette(); });
$("#palQ").addEventListener("keydown", e => {
  const items = palItems();
  if (e.key === "ArrowDown") { e.preventDefault(); S.pal.i = Math.min(S.pal.i + 1, items.length - 1); renderPalette(); }
  if (e.key === "ArrowUp") { e.preventDefault(); S.pal.i = Math.max(S.pal.i - 1, 0); renderPalette(); }
  if (e.key === "Enter" && items[S.pal.i]) { e.preventDefault(); const { at, link, i } = S.pal; closePalette(); addNode(items[i].type, at, link); }
});
$("#palList").addEventListener("click", e => {
  const b = e.target.closest(".pitem"); if (!b) return;
  const { at, link } = S.pal; closePalette(); addNode(b.dataset.type, at, link);
});
document.addEventListener("pointerdown", e => { if (!$("#palette").hidden && !e.target.closest("#palette, #addStep")) closePalette(); });

// ------------------------------------------------------------ inspector

function field(d, v) {
  const id = "p-" + d.key, help = d.help ? `<div class="help">${esc(d.help)}</div>` : "";
  const tpl = ["template", "code"].includes(d.kind) ? "data-tpl" : "";
  let control;
  if (d.kind === "bool") return `<div class="f"><label class="check"><input type="checkbox" data-key="${d.key}" ${v ? "checked" : ""}><span class="box"></span>${esc(d.label)}</label>${help}</div>`;
  if (d.kind === "select" || d.kind === "model") {
    const opts = d.kind === "model" ? [...new Set([v, ...S.models])].filter(Boolean) : d.options;
    control = `<select id="${id}" data-key="${d.key}">${opts.map(o => `<option ${o === v ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  } else if (d.kind === "code") {
    const rows = clamp(String(v).split("\n").length, 2, 10);
    control = `<textarea id="${id}" class="mono" rows="${rows}" data-key="${d.key}" ${tpl} spellcheck="false">${esc(v)}</textarea>`;
  } else {
    const type = d.kind === "number" ? `type="number" ${d.min != null ? `min="${d.min}"` : ""} ${d.max != null ? `max="${d.max}"` : ""} step="${d.step ?? 1}"` : 'type="text"';
    control = `<input id="${id}" ${type} class="${d.kind === "template" ? "mono" : ""}" data-key="${d.key}" ${tpl} value="${esc(v)}" spellcheck="false">`;
  }
  return `<div class="f"><label for="${id}">${esc(d.label)}</label>${control}${help}</div>`;
}
function upstreamFields(n) {
  const keys = new Set();
  S.wf.edges.filter(e => e.to === n.id).forEach(e =>
    (S.run?.nodes?.[e.from]?.output?.[e.port || "out"] || []).slice(0, 5).forEach(it => Object.keys(it).forEach(k => keys.add(k))));
  return [...keys].slice(0, 30);
}
function outputHtml(n) {
  const sp = spec(n), r = S.run?.nodes?.[n.id];
  let head = `<h3>Output</h3>`, body;
  if (!r) body = `<div class="empty">Run the workflow to see what this step produces</div>`;
  else if (r.status === "error") body = `<div class="errbox">${esc(r.error)}</div>`;
  else if (r.status === "skipped") body = `<div class="empty">Skipped: no items reached this step</div>`;
  else if (r.status !== "ok") body = `<div class="empty">${r.status === "running" ? "Running" : "Waiting for earlier steps"}</div>`;
  else {
    const port = S.outPort && r.output?.[S.outPort] ? S.outPort : sp.outputs[0];
    const items = r.output?.[port] || [];
    head += `<span class="meta num">${plural(r.counts?.[port] ?? items.length, "item")} · ${fmtMs(r.ms)}</span>`;
    if (sp.outputs.length > 1) head += `<span class="seg">${sp.outputs.map(p => `<button data-port="${p}" class="${p === port ? "on" : ""}">${p} ${r.counts?.[p] ?? 0}</button>`).join("")}</span>`;
    head += `<span class="seg"><button data-view="table" class="${S.outView === "table" ? "on" : ""}">Table</button><button data-view="json" class="${S.outView === "json" ? "on" : ""}">JSON</button></span>`;
    body = !items.length ? `<div class="empty">Nothing came out${sp.outputs.length > 1 ? ` on ${port}` : ""}</div>`
      : S.outView === "json" ? `<pre class="json">${esc(JSON.stringify(items, null, 2).slice(0, 80000))}</pre>` : table(items);
  }
  return `<div class="isec-h">${head}</div>${body}`;
}
function table(items) {
  const rows = items.slice(0, 50), cols = [...new Set(rows.flatMap(it => Object.keys(it)))].slice(0, 10);
  const cell = v => v == null || v === "" ? `<span class="nil">–</span>` : typeof v === "object"
    ? `<span class="obj">${Array.isArray(v) ? `[${v.length}]` : "{…}"}</span>` : esc(String(v).slice(0, 160));
  const title = v => esc(typeof v === "object" && v ? JSON.stringify(v).slice(0, 400) : String(v ?? ""));
  return `<div class="tablewrap"><table><thead><tr><th>#</th>${cols.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${rows.map((it, i) =>
    `<tr><td class="num">${i + 1}</td>${cols.map(c => `<td title="${title(it[c])}">${cell(it[c])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function renderInspector() {
  const el = $("#inspector");
  if (!S.wf) { el.innerHTML = ""; return; }
  const n = S.sel && nodeById(S.sel);
  if (!n) return renderRuns(el);
  const sp = spec(n), p = params(n), fields = sp.inputs ? upstreamFields(n) : [];
  const hook = sp.type === "webhook" ? `<div class="callout">Listening at <code>http://127.0.0.1:${S.port}/hook/${esc(String(p.path).replace(/^\/+/, ""))}</code>${S.wf.active ? "" : " once the workflow is switched on"}</div>` : "";
  el.innerHTML = `
    <div class="ihead"><div class="nicon">${icon(sp.icon, 18)}</div>
      <div class="ititle"><input class="ilabel" id="nLabel" value="${esc(n.label || sp.label)}" aria-label="Step name" spellcheck="false"><span>${esc(sp.label)}</span></div>
      <button class="iconbtn" id="nDel" title="Delete step (Del)">${icon("trash")}</button></div>
    <p class="idesc">${esc(sp.desc)}</p>${hook}
    <div class="params">${sp.params.map(d => field(d, p[d.key])).join("") || `<div class="empty">Nothing to set up</div>`}</div>
    ${sp.inputs ? `<div class="fields"><h3>Fields from the previous step</h3>${fields.length
      ? `<div class="chips">${fields.map(k => `<button class="chip" data-insert="${esc(k)}">${esc(k)}</button>`).join("")}</div><div class="help">Click one to insert it into the field you last edited, as {{ name }}</div>`
      : `<div class="help" style="margin-top:8px">Run the workflow once to see the fields this step receives</div>`}</div>` : ""}
    <div class="isec" id="iout">${outputHtml(n)}</div>`;

  $("#nLabel").addEventListener("input", e => { n.label = e.target.value; renderNodes(); save(); });
  $("#nDel").addEventListener("click", () => deleteNode(n.id));
  $$("[data-key]", el).forEach(inp => {
    const kind = sp.params.find(d => d.key === inp.dataset.key).kind;
    const apply = () => {
      n.params ||= {};
      n.params[inp.dataset.key] = inp.type === "checkbox" ? inp.checked : kind === "number" ? (inp.value === "" ? "" : Number(inp.value)) : inp.value;
      renderNodes(); renderEdges(); save();
      if (sp.type === "webhook" && inp.dataset.key === "path") $(".callout code", el).textContent = `http://127.0.0.1:${S.port}/hook/${inp.value.replace(/^\/+/, "")}`;
    };
    inp.addEventListener(inp.tagName === "SELECT" || inp.type === "checkbox" ? "change" : "input", apply);
    if (inp.dataset.tpl !== undefined) inp.addEventListener("focus", () => { S.lastField = inp; });
  });
  wireOutput();
}
function wireOutput() {
  const box = $("#iout"); if (!box) return;
  box.onclick = e => {
    const v = e.target.closest("[data-view]"), p = e.target.closest("[data-port]");
    if (v) S.outView = v.dataset.view;
    if (p) S.outPort = p.dataset.port;
    if (v || p) box.innerHTML = outputHtml(nodeById(S.sel));
  };
}
$("#inspector").addEventListener("click", e => {
  const chip = e.target.closest("[data-insert]"); if (!chip) return;
  const target = S.lastField && document.body.contains(S.lastField) ? S.lastField : $("[data-tpl]", $("#inspector"));
  if (!target) return;
  const ins = `{{ ${chip.dataset.insert} }}`, s = target.selectionStart ?? target.value.length, en = target.selectionEnd ?? s;
  target.value = target.value.slice(0, s) + ins + target.value.slice(en);
  target.focus(); target.setSelectionRange(s + ins.length, s + ins.length);
  target.dispatchEvent(new Event("input"));
});
function renderRuns(el) {
  const trig = { manual: "Manual", schedule: "Schedule", webhook: "Webhook" };
  el.innerHTML = `<div class="ihead"><h2>Runs</h2></div>
    <div class="callout">${S.wf.active ? `<span class="dot ok"></span>&nbsp; On: schedules and webhooks run this workflow by themselves`
      : "Off: it only runs when you press Run. Switch on Active to let schedules and webhooks start it."}</div>
    ${S.runs.length ? `<ul class="runs">${S.runs.map(r => `<li><button class="runrow ${S.run?.id === r.id ? "on" : ""}" data-run="${r.id}">
      <span class="dot ${r.status === "ok" ? "ok" : r.status === "error" ? "err" : ""}"></span><span>${trig[r.trigger] || r.trigger}</span>
      <span class="rw">${ago(r.started)}</span><span class="num">${fmtMs(r.ms)}</span></button>${r.error ? `<div class="rerr" title="${esc(r.error)}">${esc(r.error)}</div>` : ""}</li>`).join("")}</ul>`
      : `<div class="empty" style="margin-top:16px">No runs yet. Press Run to try it.</div>`}
    <div class="tips"><p>Select a step to set it up and see its output.</p><p>Steps pass <b>items</b> along the connections; the number on each connection is how many went through on the selected run.</p>
      <p>Use <code>{{ field }}</code> in a setting to insert a value from the item, like <code>{{ title | upper }}</code>.</p></div>`;
  $$("[data-run]", el).forEach(b => b.addEventListener("click", async () => {
    S.run = await api.get(`/api/runs/${b.dataset.run}?wf=${S.wf.id}`); render();
  }));
}

// ------------------------------------------------------------ running

async function runWf() {
  if (!S.wf || S.polling) return;
  await flushSave();
  try {
    const { run_id } = await api.post(`/api/workflows/${S.wf.id}/run`, {});
    poll(run_id);
  } catch (e) { toast(e.message, true); }
}
function poll(id) {
  const wid = S.wf.id, btn = $("#runBtn");
  btn.disabled = true;
  const tick = async () => {
    if (S.wf?.id !== wid) { S.polling = null; btn.disabled = false; return; }
    try { S.run = await api.get(`/api/runs/${id}?wf=${wid}`); } catch { S.polling = setTimeout(tick, 600); return; }
    renderNodes(); renderEdges(); renderRunState();
    if (S.sel) { const box = $("#iout"); if (box) { box.innerHTML = outputHtml(nodeById(S.sel)); } }
    if (S.run.status === "running") { S.polling = setTimeout(tick, 300); return; }
    S.polling = null; btn.disabled = false;
    await loadRuns(); await refreshList();
    if (S.sel) renderInspector(); else renderRuns($("#inspector"));
    if (S.run.status === "error") toast(S.run.error, true);
  };
  tick();
}

// ------------------------------------------------------------ top bar and boot

$("#newWf").innerHTML = `${icon("plus")}New workflow`;
$("#addStep").innerHTML = `${icon("plus")}Add step`;
$("#runBtn").innerHTML = `${icon("play", 14)}Run`;
$("#delWf").innerHTML = icon("trash");
$("#zoomIn").innerHTML = icon("plus"); $("#zoomOut").innerHTML = icon("minus"); $("#zoomFit").innerHTML = icon("fit");
$("#palIcon").innerHTML = icon("search");

$("#wfList").addEventListener("click", e => { const b = e.target.closest(".wfrow"); if (b && b.dataset.id !== S.wf?.id) openWf(b.dataset.id); });
$("#wfName").addEventListener("input", e => { if (!S.wf) return; S.wf.name = e.target.value; const row = S.list.find(w => w.id === S.wf.id); if (row) { row.name = e.target.value; renderList(); } save(); });
$("#wfName").addEventListener("keydown", e => { if (e.key === "Enter") e.target.blur(); });
$("#active").addEventListener("change", async e => { S.wf.active = e.target.checked; await flushSave(); await refreshList(); if (!S.sel) renderInspector(); toast(S.wf.active ? "Switched on" : "Switched off"); });
$("#runBtn").addEventListener("click", runWf);
$("#addStep").addEventListener("click", openPaletteFromToolbar);
$("#zoomIn").addEventListener("click", () => { const r = canvas.getBoundingClientRect(); zoomAt(S.view.z * 1.2, r.width / 2, r.height / 2); });
$("#zoomOut").addEventListener("click", () => { const r = canvas.getBoundingClientRect(); zoomAt(S.view.z / 1.2, r.width / 2, r.height / 2); });
$("#zoomFit").addEventListener("click", fit);
$("#newWf").addEventListener("click", async () => {
  await flushSave();
  const wf = await api.post("/api/workflows", { name: "Untitled workflow", active: false,
    nodes: [{ id: "start", type: "manual", label: "Manual trigger", x: 80, y: 200, params: {} }], edges: [] });
  await refreshList(); await openWf(wf.id); $("#wfName").select();
});
$("#delWf").addEventListener("click", async () => {
  if (!S.wf || !confirm(`Delete "${S.wf.name}"? Its run history is deleted too. Files it wrote stay in the output folder.`)) return;
  clearTimeout(saveTimer);
  await api.post(`/api/workflows/${S.wf.id}/delete`);
  S.wf = null; await refreshList();
  if (S.list[0]) openWf(S.list[0].id); else { render(); $("#wfName").value = ""; }
});
addEventListener("resize", () => { if (S.wf && !S.wf.nodes.length) fit(); });
setInterval(() => { renderList(); if (S.run && !S.polling) renderRunState(); }, 30000);

(async () => {
  const cat = await api.get("/api/nodes");
  cat.nodes.forEach(s => { S.specs[s.type] = s; }); S.groups = cat.groups; S.port = cat.port;
  api.get("/api/models").then(m => {
    S.models = m.models;
    $("#ollama").innerHTML = m.models.length ? `<span class="dot ok"></span>Ollama · ${plural(m.models.length, "model")}` : `<span class="dot"></span>Ollama isn't running`;
  });
  await refreshList();
  const last = localStorage.getItem("flowline.open");
  const first = S.list.find(w => w.id === last) || S.list[0];
  if (first) openWf(first.id); else render();
})();
