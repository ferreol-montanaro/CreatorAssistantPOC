/** Chat panel rendering and interaction. */

const $messages = document.getElementById("messages");
const $input    = document.getElementById("chat-input");
const $send     = document.getElementById("btn-send");

let _onSend = null;
let _streaming = false;

export function init(onSendCallback) {
  _onSend = onSendCallback;
  $send.addEventListener("click", _handleSend);
  $input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); _handleSend(); }
  });
}

function _handleSend() {
  if (_streaming) return;
  const text = $input.value.trim();
  if (!text) return;
  $input.value = "";
  _onSend?.(text);
}

export function setStreaming(val) {
  _streaming = val;
  $send.disabled = val;
  $input.disabled = val;
}

export function clear() { $messages.innerHTML = ""; }

export function appendMessage(role, content) {
  const div = document.createElement("div");
  div.className = `message ${role}`;
  if (role === "assistant") {
    div.innerHTML = _mdToHtml(content);
  } else {
    div.textContent = content;
  }
  $messages.appendChild(div);
  _scrollBottom();
  return div;
}

export function appendThinking() {
  const div = document.createElement("div");
  div.className = "thinking";
  div.innerHTML = "<span></span><span></span><span></span>";
  $messages.appendChild(div);
  _scrollBottom();
  return div;
}

export function removeThinking(el) { el?.remove(); }

/** Start a streaming bubble. Returns { appendToken, finalize } */
export function startStreamBubble() {
  const div = document.createElement("div");
  div.className = "message assistant streaming-cursor";
  $messages.appendChild(div);
  _scrollBottom();

  let _raw = "";
  return {
    appendToken(token) {
      _raw += token;
      div.innerHTML = _mdToHtml(_raw);
      _scrollBottom();
    },
    finalize() {
      div.classList.remove("streaming-cursor");
      div.innerHTML = _mdToHtml(_raw);
    },
  };
}

function _scrollBottom() {
  $messages.scrollTop = $messages.scrollHeight;
}

export function loadHistory(messages) {
  clear();
  for (const msg of messages) {
    if (msg.role === "system") continue;
    appendMessage(msg.role, msg.content);
  }
}

// ── Minimal markdown renderer ──────────────────────────────────────────────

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

  const flushList = () => {
    if (!listItems.length) return;
    html += `<ul>${listItems.map(li => `<li>${li}</li>`).join("")}</ul>`;
    listItems = [];
  };

  for (const line of lines) {
    if (line.startsWith("```")) {
      if (inCode) {
        html += `<pre><code>${_esc(codeLines.join("\n"))}</code></pre>`;
        codeLines = []; inCode = false;
      } else { flushList(); inCode = true; }
      continue;
    }
    if (inCode) { codeLines.push(line); continue; }

    if      (line.startsWith("### ")) { flushList(); html += `<h3>${_inline(_esc(line.slice(4)))}</h3>`; }
    else if (line.startsWith("## "))  { flushList(); html += `<h2>${_inline(_esc(line.slice(3)))}</h2>`; }
    else if (line.startsWith("# "))   { flushList(); html += `<h1>${_inline(_esc(line.slice(2)))}</h1>`; }
    else if (/^[-*] /.test(line))     { listItems.push(_inline(_esc(line.slice(2)))); }
    else if (/^\d+\. /.test(line))    { listItems.push(_inline(_esc(line.replace(/^\d+\. /, "")))); }
    else if (line.trim() === "")      { flushList(); }
    else { flushList(); html += `<p>${_inline(_esc(line))}</p>`; }
  }

  flushList();
  if (inCode) html += `<pre><code>${_esc(codeLines.join("\n"))}</code></pre>`;
  return html;
}
