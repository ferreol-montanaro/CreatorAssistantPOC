/** D3.js graph engine with details panel, auto-layout, and full interaction. */
import * as api from "./api.js";
import * as nodes from "./nodes.js";

// ── State ──────────────────────────────────────────────────────────────────
let _sessionId   = null;
let _nodeData    = [];   // { id, type, label, data, x, y, created_by }
let _edgeData    = [];   // { id, source_id, target_id, type, label }
let _selectedId  = null;

// D3 selections
let _svg, _gMain, _gEdges, _gNodes, _zoom;

// Shift+drag state
let _drag = { active: false, sourceId: null, line: null };

// ── Init ───────────────────────────────────────────────────────────────────
export function init(sessionId) {
  _sessionId = sessionId;
  _nodeData  = [];
  _edgeData  = [];
  _selectedId = null;

  _svg = d3.select("#graph-svg");
  _svg.selectAll("*").remove();

  // Arrow marker
  const defs = _svg.append("defs");
  defs.append("marker")
    .attr("id", "arrowhead")
    .attr("viewBox", "0 -5 10 10")
    .attr("refX", 12).attr("refY", 0)
    .attr("markerWidth", 6).attr("markerHeight", 6)
    .attr("orient", "auto")
    .append("path").attr("d", "M0,-5L10,0L0,5").attr("fill", "#3a4560");

  _gMain  = _svg.append("g");
  _gEdges = _gMain.append("g");
  _gNodes = _gMain.append("g");

  // Zoom / pan
  _zoom = d3.zoom().scaleExtent([0.15, 4])
    .on("zoom", (e) => _gMain.attr("transform", e.transform));
  _svg.call(_zoom)
    .on("click", (e) => { if (e.target.tagName === "svg") _closeDetails(); });

  const _wire = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  _wire("btn-graph-reset",  _resetView);
  _wire("btn-graph-layout", _autoLayout);
}

export async function load(sessionId) {
  init(sessionId);
  const data = await api.getGraph(sessionId);
  _nodeData = data.nodes || [];
  _edgeData = data.edges || [];
  _render();
}

// ── SSE graph action handlers ──────────────────────────────────────────────

export function addNodeFromAction(action) {
  if (action.existing) return;  // skip duplicates
  if (_nodeData.find(n => n.id === action.id)) return;
  _nodeData.push({
    id: action.id, type: action.type || "idee",
    label: action.label || "", data: action.data || null,
    x: action.x || _defaultX(action.type),
    y: action.y || _defaultY(action.type),
    created_by: "ai",
  });
  _render();
}

export function addEdgeFromAction(action) {
  if (_edgeData.find(e => e.id === action.id)) return;
  _edgeData.push(action);
  _render();
}

export function applyAction(action) {
  if (action.op === "add_node")    addNodeFromAction(action);
  else if (action.op === "add_edge")    addEdgeFromAction(action);
  else if (action.op === "update_node") _applyUpdateNode(action);
  else if (action.op === "remove_node") _applyRemoveNode(action);
}

function _applyUpdateNode(action) {
  const node = _nodeData.find(n => n.id === action.id);
  if (!node) return;
  if (action.label)  node.label = action.label;
  if (action.type)   node.type  = action.type;
  if (action.data)   node.data  = action.data;
  _render();
  if (_selectedId === node.id) _openDetails(node);
}

function _applyRemoveNode(action) {
  _nodeData = _nodeData.filter(n => n.id !== action.id);
  _edgeData = _edgeData.filter(e => e.source_id !== action.id && e.target_id !== action.id);
  if (_selectedId === action.id) _closeDetails();
  _render();
}

// ── Render ─────────────────────────────────────────────────────────────────

function _render() {
  _renderEdges();
  _renderNodes();
}

function _renderEdges() {
  const sel = _gEdges.selectAll(".edge-group").data(_edgeData, d => d.id);
  sel.exit().remove();

  const enter = sel.enter().append("g").attr("class", "edge-group");
  enter.append("path").attr("class", "edge");
  enter.append("text").attr("class", "edge-label");

  _gEdges.selectAll(".edge-group").each(function(d) {
    const src = _nodeData.find(n => n.id === d.source_id);
    const tgt = _nodeData.find(n => n.id === d.target_id);
    if (!src || !tgt) return;
    const [sx, sy, tx, ty] = _edgeEndpoints(src, tgt);
    const g = d3.select(this);
    g.select(".edge").attr("d", `M${sx},${sy} L${tx},${ty}`);
    const mx = (sx + tx) / 2, my = (sy + ty) / 2;
    g.select(".edge-label").attr("x", mx).attr("y", my - 7)
      .text(_edgeLabel(d));
  });
}

function _renderNodes() {
  const sel = _gNodes.selectAll(".node").data(_nodeData, d => d.id);
  sel.exit().remove();

  const enter = sel.enter().append("g")
    .attr("class", "node")
    .call(_dragBehavior())
    .on("click",    _onClick)
    .on("dblclick", _onDblClick)
    .on("mousedown", _onMousedown)
    .on("mouseup",  _onEdgeMouseup);

  const all = enter.merge(sel);
  all.attr("transform", d => `translate(${d.x},${d.y})`);
  all.classed("selected", d => d.id === _selectedId);
  all.each(function(d) { nodes.renderShape(d3.select(this), d); });
}

// ── Interactions ───────────────────────────────────────────────────────────

function _dragBehavior() {
  let timer = null;
  return d3.drag()
    .filter(e => !e.shiftKey)
    .on("drag", function(e, d) {
      d.x = e.x; d.y = e.y;
      d3.select(this).attr("transform", `translate(${d.x},${d.y})`);
      _renderEdges();
    })
    .on("end", (e, d) => {
      clearTimeout(timer);
      timer = setTimeout(() => api.updateNode(d.id, { x: d.x, y: d.y }).catch(console.error), 400);
    });
}

function _onClick(event, d) {
  event.stopPropagation();
  if (_selectedId === d.id) { _closeDetails(); return; }
  _selectedId = d.id;
  _renderNodes();
  _openDetails(d);
}

function _onDblClick(event, d) {
  event.stopPropagation();
  nodes.openInlineEdit(d3.select(this), d, (updated) => {
    nodes.renderShape(d3.select(this), updated);
    if (_selectedId === updated.id) _openDetails(updated);
  });
}

function _onMousedown(event, d) {
  if (!event.shiftKey) return;
  event.stopPropagation();
  _drag = { active: true, sourceId: d.id };
  const line = _gMain.append("line").attr("class", "temp-edge")
    .attr("x1", d.x).attr("y1", d.y).attr("x2", d.x).attr("y2", d.y);
  _drag.line = line;

  _svg.on("mousemove.draw", (e) => {
    const [mx, my] = d3.pointer(e, _gMain.node());
    line.attr("x2", mx).attr("y2", my);
  });
  _svg.on("mouseup.draw", () => {
    _svg.on("mousemove.draw", null).on("mouseup.draw", null);
    line.remove();
    _drag = { active: false, sourceId: null, line: null };
  });
}

async function _onEdgeMouseup(event, d) {
  if (!_drag.active || d.id === _drag.sourceId) return;
  event.stopPropagation();
  try {
    const edge = await api.createEdge(_sessionId, {
      source_id: _drag.sourceId, target_id: d.id, type: "related_to",
    });
    _edgeData.push(edge);
    _render();
  } catch(e) { console.error("createEdge failed", e); }
}

// ── Details panel ──────────────────────────────────────────────────────────

function _openDetails(d) {
  const panel = document.getElementById("node-details");
  panel.classList.remove("hidden");

  // Type badge
  const cfg = nodes.NODE_TYPES[d.type] || nodes.NODE_TYPES.idee;
  const badge = document.getElementById("node-details-type-badge");
  badge.textContent = cfg.label;
  badge.style.background = cfg.color;

  // Fields
  document.getElementById("node-details-label").value = d.label;
  document.getElementById("node-details-type").value  = d.type;
  const desc = d.data?.description || "";
  document.getElementById("node-details-desc").value  = desc;

  // Connections list
  const connList = document.getElementById("node-details-conn-list");
  connList.innerHTML = "";
  const edges = _edgeData.filter(e => e.source_id === d.id || e.target_id === d.id);
  if (!edges.length) {
    connList.innerHTML = "<li class='no-conn'>Aucune connexion</li>";
  } else {
    for (const e of edges) {
      const otherId = e.source_id === d.id ? e.target_id : e.source_id;
      const other = _nodeData.find(n => n.id === otherId);
      const dir = e.source_id === d.id ? "→" : "←";
      const li = document.createElement("li");
      li.textContent = `${dir} ${other?.label || "?"} (${_edgeLabel(e)})`;
      li.onclick = () => {
        const o = _nodeData.find(n => n.id === otherId);
        if (o) { _selectedId = o.id; _renderNodes(); _openDetails(o); }
      };
      connList.appendChild(li);
    }
  }

  // Save button
  document.getElementById("btn-node-details-save").onclick = async () => {
    const newLabel = document.getElementById("node-details-label").value.trim();
    const newType  = document.getElementById("node-details-type").value;
    const newDesc  = document.getElementById("node-details-desc").value.trim();
    const updates = { label: newLabel, type: newType };
    if (newDesc) updates.data = JSON.stringify({ ...(d.data || {}), description: newDesc });
    try {
      await api.updateNode(d.id, updates);
      d.label = newLabel; d.type = newType;
      if (newDesc) d.data = { ...(d.data || {}), description: newDesc };
      _render();
      _openDetails(d);
    } catch(e) { alert("Erreur: " + e.message); }
  };

  // Delete button
  document.getElementById("btn-node-details-delete").onclick = async () => {
    if (!confirm(`Supprimer "${d.label}" ?`)) return;
    try {
      await api.deleteNode(d.id);
      _nodeData = _nodeData.filter(n => n.id !== d.id);
      _edgeData = _edgeData.filter(e => e.source_id !== d.id && e.target_id !== d.id);
      _closeDetails();
      _render();
    } catch(e) { alert("Erreur: " + e.message); }
  };
}

function _closeDetails() {
  document.getElementById("node-details").classList.add("hidden");
  _selectedId = null;
  _renderNodes();
}

document.getElementById("btn-node-details-close")
  ?.addEventListener("click", _closeDetails);

// ── Auto-layout ────────────────────────────────────────────────────────────

function _autoLayout() {
  if (!_nodeData.length) return;

  // Type → zone center (3 zones: Besoins / Débat / Specs)
  const zones = {
    besoin:     { cx: 180, cy: 250 },
    solution:   { cx: 350, cy: 350 },
    techno:     { cx: 520, cy: 180 },
    ressource:  { cx: 520, cy: 420 },
    etape:      { cx: 350, cy: 120 },
    idee:       { cx: 700, cy: 280 },
    argument:   { cx: 620, cy: 160 },
    contre_arg: { cx: 800, cy: 160 },
    debat:      { cx: 710, cy: 100 },
    objectif:   { cx: 1000, cy: 220 },
    cahier:     { cx: 1100, cy: 350 },
    liberte:    { cx: 1200, cy: 160 },
    obligation: { cx: 1200, cy: 380 },
    contrainte: { cx: 1100, cy: 120 },
  };

  // D3 force simulation
  const simNodes = _nodeData.map(n => ({ ...n }));
  const simEdges = _edgeData
    .map(e => ({
      source: simNodes.findIndex(n => n.id === e.source_id),
      target: simNodes.findIndex(n => n.id === e.target_id),
    }))
    .filter(e => e.source >= 0 && e.target >= 0);

  const sim = d3.forceSimulation(simNodes)
    .force("link",   d3.forceLink(simEdges).distance(160).strength(0.4))
    .force("charge", d3.forceManyBody().strength(-300))
    .force("collide", d3.forceCollide(60))
    .force("cluster", (alpha) => {
      for (const n of simNodes) {
        const z = zones[n.type] || zones.idee || { cx: 500, cy: 300 };
        n.vx += (z.cx - n.x) * alpha * 0.08;
        n.vy += (z.cy - n.y) * alpha * 0.08;
      }
    })
    .stop();

  // Run synchronously
  for (let i = 0; i < 250; i++) sim.tick();

  // Write back positions and save
  for (const sn of simNodes) {
    const node = _nodeData.find(n => n.id === sn.id);
    if (node) { node.x = Math.round(sn.x); node.y = Math.round(sn.y); }
  }
  _render();

  // Persist new positions
  for (const node of _nodeData) {
    api.updateNode(node.id, { x: node.x, y: node.y }).catch(console.error);
  }
}

// ── Helpers ────────────────────────────────────────────────────────────────

function _edgeEndpoints(src, tgt) {
  const dx = tgt.x - src.x, dy = tgt.y - src.y;
  const dist = Math.sqrt(dx*dx + dy*dy) || 1;
  const sr = nodes.nodeRadius(src) + 5;
  const tr = nodes.nodeRadius(tgt) + 5;
  return [
    src.x + dx/dist * sr, src.y + dy/dist * sr,
    tgt.x - dx/dist * tr, tgt.y - dy/dist * tr,
  ];
}

function _edgeLabel(e) {
  return e.label || { depends_on: "dépend", related_to: "", parent_child: "contient", implements: "impl." }[e.type] || "";
}

function _defaultX(type) {
  const xs = {
    besoin: 180, solution: 350, techno: 520, ressource: 520, etape: 350,
    idee: 700, argument: 620, contre_arg: 800, debat: 710,
    objectif: 1000, cahier: 1100, liberte: 1200, obligation: 1200, contrainte: 1100,
  };
  return xs[type] ?? 400 + Math.random() * 200;
}
function _defaultY(type) {
  const ys = {
    besoin: 250, solution: 350, techno: 180, ressource: 420, etape: 120,
    idee: 280, argument: 160, contre_arg: 160, debat: 100,
    objectif: 220, cahier: 350, liberte: 160, obligation: 380, contrainte: 120,
  };
  return ys[type] ?? 200 + Math.random() * 150;
}

function _resetView() {
  _svg.transition().duration(400).call(_zoom.transform, d3.zoomIdentity.translate(40, 40).scale(1));
}
