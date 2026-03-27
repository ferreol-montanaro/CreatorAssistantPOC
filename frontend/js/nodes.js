/** Node type definitions, shapes, colors, and inline editing. */
import * as api from "./api.js";

// 14 node types across 3 zones: Besoins, Débat, Specs
export const NODE_TYPES = {
  // ── Zone Besoins (x ≈ 180–520) ──────────────────────────────────────────
  besoin:     { color: "#6366f1", shape: "ellipse",  rx: 52, ry: 30, label: "Besoin" },
  solution:   { color: "#10b981", shape: "rect",     w: 100, h: 44,  label: "Solution" },
  techno:     { color: "#0ea5e9", shape: "diamond",  r: 42,          label: "Techno" },
  ressource:  { color: "#8b5cf6", shape: "rect",     w: 100, h: 44,  label: "Ressource" },
  etape:      { color: "#f59e0b", shape: "chevron",  w: 110, h: 44,  label: "Étape" },
  // ── Zone Débat (x ≈ 600–800) ────────────────────────────────────────────
  idee:       { color: "#6366f1", shape: "circle",   r: 44,          label: "Idée" },
  argument:   { color: "#10b981", shape: "rect",     w: 100, h: 44,  label: "Argument" },
  contre_arg: { color: "#ef4444", shape: "rect",     w: 110, h: 44,  label: "Contre-arg" },
  debat:      { color: "#f59e0b", shape: "diamond",  r: 42,          label: "Débat" },
  // ── Zone Specs (x ≈ 1000–1200) ──────────────────────────────────────────
  objectif:   { color: "#0ea5e9", shape: "ellipse",  rx: 52, ry: 30, label: "Objectif" },
  cahier:     { color: "#8b5cf6", shape: "rect",     w: 110, h: 44,  label: "Cahier" },
  liberte:    { color: "#10b981", shape: "circle",   r: 40,          label: "Liberté" },
  obligation: { color: "#f59e0b", shape: "circle",   r: 40,          label: "Obligation" },
  contrainte: { color: "#ef4444", shape: "ellipse",  rx: 52, ry: 30, label: "Contrainte" },
};

function _hexPoints(r) {
  return Array.from({ length: 6 }, (_, i) => {
    const a = (Math.PI / 3) * i - Math.PI / 6;
    return `${r * Math.cos(a)},${r * Math.sin(a)}`;
  }).join(" ");
}

function _chevronPoints(w, h) {
  const hw = w / 2, hh = h / 2, tip = 18;
  return `${-hw},${-hh} ${hw - tip},${-hh} ${hw},0 ${hw - tip},${hh} ${-hw},${hh}`;
}

function _lighten(hex) {
  const num = parseInt(hex.slice(1), 16);
  const r = Math.min(255, (num >> 16) + 35);
  const g = Math.min(255, ((num >> 8) & 0xff) + 35);
  const b = Math.min(255, (num & 0xff) + 35);
  return `#${((r << 16) | (g << 8) | b).toString(16).padStart(6, "0")}`;
}

/** Wrap a label into multi-line tspan elements inside a <text> selection. */
function _wrapLabel(textEl, label, maxChars = 14) {
  textEl.selectAll("tspan").remove();
  const words = label.split(" ");
  const lines = [];
  let cur = "";
  for (const word of words) {
    const test = cur ? `${cur} ${word}` : word;
    if (test.length > maxChars && cur) { lines.push(cur); cur = word; }
    else cur = test;
  }
  if (cur) lines.push(cur);

  const lineH = 14;
  const totalH = (lines.length - 1) * lineH;
  lines.forEach((line, i) => {
    textEl.append("tspan")
      .attr("x", 0)
      .attr("dy", i === 0 ? `${-totalH / 2}px` : `${lineH}px`)
      .text(line);
  });
}

/** Render the node shape inside a <g> selection. */
export function renderShape(g, d) {
  const cfg = NODE_TYPES[d.type] || NODE_TYPES.idee;
  g.selectAll("*").remove();

  if (cfg.shape === "circle") {
    g.append("circle")
      .attr("r", cfg.r)
      .attr("fill", cfg.color)
      .attr("stroke", _lighten(cfg.color))
      .attr("stroke-width", 2);

  } else if (cfg.shape === "ellipse") {
    g.append("ellipse")
      .attr("rx", cfg.rx).attr("ry", cfg.ry)
      .attr("fill", cfg.color)
      .attr("stroke", _lighten(cfg.color))
      .attr("stroke-width", 2);

  } else if (cfg.shape === "diamond") {
    const p = cfg.r;
    g.append("polygon")
      .attr("points", `0,${-p} ${p},0 0,${p} ${-p},0`)
      .attr("fill", cfg.color)
      .attr("stroke", _lighten(cfg.color))
      .attr("stroke-width", 2);

  } else if (cfg.shape === "rect") {
    g.append("rect")
      .attr("x", -cfg.w / 2).attr("y", -cfg.h / 2)
      .attr("width", cfg.w).attr("height", cfg.h)
      .attr("rx", 8)
      .attr("fill", cfg.color)
      .attr("stroke", _lighten(cfg.color))
      .attr("stroke-width", 2);

  } else if (cfg.shape === "chevron") {
    g.append("polygon")
      .attr("points", _chevronPoints(cfg.w, cfg.h))
      .attr("fill", cfg.color)
      .attr("stroke", _lighten(cfg.color))
      .attr("stroke-width", 2);

  } else if (cfg.shape === "hexagon") {
    g.append("polygon")
      .attr("points", _hexPoints(cfg.r))
      .attr("fill", cfg.color)
      .attr("stroke", _lighten(cfg.color))
      .attr("stroke-width", 2);
  }

  // Multi-line label
  const maxChars = (cfg.shape === "rect" || cfg.shape === "chevron") ? 14 : 11;
  const labelEl = g.append("text").attr("class", "node-label");
  _wrapLabel(labelEl, d.label, maxChars);

  // Type badge below shape
  let badgeY;
  if (cfg.shape === "rect" || cfg.shape === "chevron") badgeY = cfg.h / 2 + 12;
  else if (cfg.shape === "ellipse") badgeY = cfg.ry + 12;
  else badgeY = cfg.r + 12;

  g.append("text")
    .attr("class", "node-type-badge")
    .attr("y", badgeY)
    .text(cfg.label.toUpperCase());
}

/** Open an inline SVG editor on double-click. */
export function openInlineEdit(g, d, onUpdate) {
  const cfg = NODE_TYPES[d.type] || NODE_TYPES.idee;
  let w;
  if (cfg.shape === "rect" || cfg.shape === "chevron") w = cfg.w + 20;
  else if (cfg.shape === "ellipse") w = cfg.rx * 2 + 10;
  else w = (cfg.r || 44) * 2.4;
  const h = 28;

  g.selectAll(".node-label, .node-type-badge").remove();

  const fo = g.append("foreignObject")
    .attr("x", -w / 2).attr("y", -h / 2)
    .attr("width", w).attr("height", h);

  const input = fo.append("xhtml:input")
    .attr("class", "node-edit-input")
    .attr("value", d.label)
    .attr("type", "text");

  const el = input.node();
  el.focus();
  el.select();

  const commit = async () => {
    const newLabel = el.value.trim() || d.label;
    fo.remove();
    d.label = newLabel;
    try { await api.updateNode(d.id, { label: newLabel }); }
    catch (e) { console.error("updateNode failed", e); }
    onUpdate(d);
  };

  el.addEventListener("blur", commit);
  el.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); el.blur(); }
    if (e.key === "Escape") { el.value = d.label; el.blur(); }
  });
}

export function nodeRadius(d) {
  const cfg = NODE_TYPES[d.type] || NODE_TYPES.idee;
  if (cfg.shape === "ellipse") return Math.max(cfg.rx, cfg.ry);
  if (cfg.shape === "rect" || cfg.shape === "chevron") return Math.max(cfg.w, cfg.h) / 2;
  return cfg.r || 44;
}
