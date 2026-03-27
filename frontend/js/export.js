/** Export + final plan rendering. */
import * as api from "./api.js";

const $overlay = document.getElementById("plan-overlay");
const $content = document.getElementById("plan-content");
const $close   = document.getElementById("btn-plan-close");

$close.addEventListener("click", () => $overlay.classList.add("hidden"));

export function initExportButtons(sessionId) {
  const _set = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
  _set("btn-export-json",      () => api.exportJson(sessionId));
  _set("btn-context-portable", () => api.exportMd(sessionId));
  _set("btn-push-github", async () => {
    try {
      const result = await api.pushGitHub(sessionId);
      alert(`Poussé vers GitHub ✓\n${result.repo_url}\nCommit: ${result.commit_sha.slice(0,7)}`);
    } catch (e) {
      alert(`Erreur GitHub: ${e.message}`);
    }
  });
}

export function showPlan(markdown) {
  $content.innerHTML = _mdToHtml(markdown);
  $overlay.classList.remove("hidden");
}

// ── Markdown renderer (line-by-line, no encoding before parsing) ───────────

function _esc(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function _inline(s) {
  return s
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/\*(.+?)\*/g, "<em>$1</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
}

function _mdToHtml(md) {
  const lines = md.split("\n");
  let html = "";
  let inCode = false;
  let codeLines = [];
  let listItems = [];
  let inTable = false;
  let tableRows = [];

  const flushList = () => {
    if (!listItems.length) return;
    html += `<ul>${listItems.map(li => `<li>${li}</li>`).join("")}</ul>`;
    listItems = [];
  };

  const flushTable = () => {
    if (!tableRows.length) return;
    const [header, , ...body] = tableRows;
    const ths = header.split("|").filter(c => c.trim()).map(c => `<th>${_inline(_esc(c.trim()))}</th>`).join("");
    const trs = body.map(row =>
      "<tr>" + row.split("|").filter(c => c.trim()).map(c => `<td>${_inline(_esc(c.trim()))}</td>`).join("") + "</tr>"
    ).join("");
    html += `<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`;
    tableRows = []; inTable = false;
  };

  for (const line of lines) {
    if (line.startsWith("```")) {
      if (inCode) {
        html += `<pre><code>${_esc(codeLines.join("\n"))}</code></pre>`;
        codeLines = []; inCode = false;
      } else { flushList(); flushTable(); inCode = true; }
      continue;
    }
    if (inCode) { codeLines.push(line); continue; }

    // Table rows
    if (line.startsWith("|")) {
      inTable = true;
      tableRows.push(line);
      continue;
    } else if (inTable) {
      flushTable();
    }

    if      (line.startsWith("### ")) { flushList(); html += `<h3>${_inline(_esc(line.slice(4)))}</h3>`; }
    else if (line.startsWith("## "))  { flushList(); html += `<h2>${_inline(_esc(line.slice(3)))}</h2>`; }
    else if (line.startsWith("# "))   { flushList(); html += `<h1>${_inline(_esc(line.slice(2)))}</h1>`; }
    else if (/^[-*] /.test(line))     { listItems.push(_inline(_esc(line.slice(2)))); }
    else if (/^\d+\. /.test(line))    { listItems.push(_inline(_esc(line.replace(/^\d+\. /, "")))); }
    else if (line.trim() === "")      { flushList(); }
    else { flushList(); html += `<p>${_inline(_esc(line))}</p>`; }
  }

  flushList();
  flushTable();
  if (inCode) html += `<pre><code>${_esc(codeLines.join("\n"))}</code></pre>`;
  return html;
}
