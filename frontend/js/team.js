/**
 * team.js — R&D Team tab.
 *
 * Renders 5 compact agent cards (hex + activity) in #team-agents-grid.
 * Clicking a card opens the detail log panel.
 * "Chat w/ Agent..." opens the right-side #agent-chat-panel.
 */

import { teamStart, teamAbort, steerAgent, streamTeamRun } from "./api.js";

// ── State ──────────────────────────────────────────────────────────────────

let _sessionId    = null;
let _teamRunId    = null;
let _sseController = null;
let _selectedRole = null;
let _chatRole     = null;

// role → { agentRunId, status, tokens, logs, currentTask }
const _agents = {};

const ROLES = ["manager", "chercheur", "architecte", "developpeur", "reviewer"];

const ROLE_LABELS = {
  manager:     "Manager",
  chercheur:   "Chercheur",
  architecte:  "Architecte",
  developpeur: "Développeur",
  reviewer:    "Reviewer",
};

const ROLE_COLORS = {
  manager:     "#6366f1",
  chercheur:   "#10b981",
  architecte:  "#0ea5e9",
  developpeur: "#f59e0b",
  reviewer:    "#ef4444",
};

const STATUS_COLORS = {
  pending:   "#64748b",
  running:   "#2196f3",
  completed: "#4caf50",
  failed:    "#e53935",
  aborted:   "#ff9800",
};

const STATUS_ICONS = {
  pending:   "⏳",
  running:   "●",
  completed: "✓",
  failed:    "✗",
  aborted:   "⊘",
};

// ── DOM helpers ────────────────────────────────────────────────────────────

function $id(id) { return document.getElementById(id); }

// ── Init ───────────────────────────────────────────────────────────────────

export function initTeam() {
  $id("btn-launch-team").addEventListener("click", _onLaunch);
  $id("btn-abort-team").addEventListener("click", _onAbort);
  $id("btn-steer-send").addEventListener("click", _onSteer);
  $id("steer-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); _onSteer(); }
  });

  // Agent chat panel
  $id("btn-agent-chat-close").addEventListener("click", _closeAgentChat);
  $id("btn-agent-chat-send").addEventListener("click", _onAgentChatSend);
  $id("agent-chat-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); _onAgentChatSend(); }
  });
}

export function setSession(sessionId) {
  _sessionId = sessionId;
  _reset();
}

// ── Actions ────────────────────────────────────────────────────────────────

async function _onLaunch() {
  if (!_sessionId) {
    _setStatus("⚠ Aucune session active — ouvre un projet d'abord.");
    return;
  }
  $id("btn-launch-team").disabled = true;
  _setStatus("Démarrage…");

  try {
    const result = await teamStart(_sessionId);
    _teamRunId = result.team_run_id;
    $id("btn-abort-team").classList.remove("hidden");
    _startSSE();
  } catch (e) {
    const msg = e.message || String(e);
    if (msg.includes("400") || msg.includes("final_plan")) {
      _setStatus("⚠ Génère d'abord le plan final (bouton « Terminer & générer le plan »).");
    } else {
      _setStatus("✗ Erreur : " + msg);
    }
    $id("btn-launch-team").disabled = false;
  }
}

async function _onAbort() {
  if (!_teamRunId) return;
  try { await teamAbort(_teamRunId); } catch (_) {}
  _sseController?.abort();
  $id("team-status-text").textContent = "Annulé";
  $id("btn-abort-team").classList.add("hidden");
}

async function _onSteer() {
  const input = $id("steer-input");
  const msg = input.value.trim();
  if (!msg || !_selectedRole) return;
  const agentData = _agents[_selectedRole];
  if (!agentData?.agentRunId) return;
  try {
    await steerAgent(agentData.agentRunId, msg);
    input.value = "";
    _appendDetailLog(_selectedRole, "steer", `→ Steering: ${msg}`);
  } catch (e) {
    console.error("Steer failed:", e);
  }
}

// ── Agent chat panel ───────────────────────────────────────────────────────

export function openAgentChat(role) {
  _chatRole = role;
  const panel = $id("agent-chat-panel");
  panel.classList.remove("hidden");
  $id("agent-chat-title").textContent = `Chat with ${ROLE_LABELS[role]}`;
  $id("agent-chat-messages").innerHTML = "";
  $id("agent-chat-input").focus();
}

function _closeAgentChat() {
  $id("agent-chat-panel").classList.add("hidden");
  _chatRole = null;
}

async function _onAgentChatSend() {
  const input = $id("agent-chat-input");
  const msg = input.value.trim();
  if (!msg || !_chatRole) return;
  input.value = "";

  const container = $id("agent-chat-messages");

  // User bubble
  const userBubble = document.createElement("div");
  userBubble.className = "agent-chat-bubble user";
  userBubble.textContent = msg;
  container.appendChild(userBubble);
  container.scrollTop = container.scrollHeight;

  const data = _agents[_chatRole];
  if (data?.agentRunId && data?.status === "running") {
    // Steer the active agent
    try {
      await steerAgent(data.agentRunId, msg);
      const ack = document.createElement("div");
      ack.className = "agent-chat-bubble agent";
      ack.innerHTML = `<div class="agent-chat-bubble-role">${ROLE_LABELS[_chatRole]}</div>Message transmis à l'agent.`;
      container.appendChild(ack);
    } catch (e) {
      const err = document.createElement("div");
      err.className = "agent-chat-bubble agent";
      err.textContent = "✗ Erreur d'envoi : " + e.message;
      container.appendChild(err);
    }
  } else {
    // Agent idle — show info message
    const info = document.createElement("div");
    info.className = "agent-chat-bubble agent";
    info.innerHTML = `<div class="agent-chat-bubble-role">${ROLE_LABELS[_chatRole]}</div>Agent inactif. Lance l'équipe R&D pour interagir en temps réel, ou utilise l'onglet "Call a Meeting".`;
    container.appendChild(info);
  }
  container.scrollTop = container.scrollHeight;
}

// ── SSE ────────────────────────────────────────────────────────────────────

function _startSSE() {
  _sseController = streamTeamRun(_teamRunId, {
    onAgentCreated: (ev) => _handleAgentCreated(ev),
    onAgentStatus:  (ev) => _handleAgentStatus(ev),
    onToken:        (ev) => _handleToken(ev),
    onToolStart:    (ev) => _handleToolStart(ev),
    onToolEnd:      (ev) => _handleToolEnd(ev),
    onTeamEnd:      (ev) => _handleTeamEnd(ev),
    onDone:         ()   => _handleDone(),
    onError:        (e)  => _setStatus("✗ Erreur SSE: " + e),
  });
}

// ── Event handlers ──────────────────────────────────────────────────────────

function _handleAgentCreated(ev) {
  const { role, agent_run_id } = ev;
  _agents[role] = { agentRunId: agent_run_id, status: "pending", tokens: "", logs: [], currentTask: "Initialisation…" };
  _renderCard(role);
  _setStatus("En cours…");
}

function _handleAgentStatus(ev) {
  const { role, status } = ev;
  if (!_agents[role]) _agents[role] = { status, tokens: "", logs: [], currentTask: "" };
  _agents[role].status = status;
  if (ev.agent_run_id) _agents[role].agentRunId = ev.agent_run_id;
  if (status === "running") _agents[role].currentTask = "En cours…";
  if (status === "completed") _agents[role].currentTask = "Terminé ✓";
  if (status === "failed") _agents[role].currentTask = "Erreur ✗";
  _renderCard(role);
  if (_selectedRole === role) _renderDetailHeader(role);
}

function _handleToken(ev) {
  const { role, delta } = ev;
  if (!_agents[role]) return;
  _agents[role].tokens += delta;
  if (_agents[role].tokens.length > 300) {
    _agents[role].tokens = _agents[role].tokens.slice(-300);
  }
  // Update current task preview with last 60 chars of tokens
  const preview = _agents[role].tokens.slice(-60).replace(/\n/g, " ");
  _agents[role].currentTask = preview || "En cours…";
  _agents[role].logs.push({ type: "token", content: delta });
  _updateCardActivity(role);
  if (_selectedRole === role) _appendDetailLog(role, "token", delta);
}

function _handleToolStart(ev) {
  const { role, tool } = ev;
  if (!_agents[role]) return;
  const label = `🔧 ${tool.name || "tool"}: ${JSON.stringify(tool.input || {}).slice(0, 80)}`;
  _agents[role].logs.push({ type: "tool_start", content: label });
  _agents[role].currentTask = `🔧 ${tool.name || "tool"}`;
  _updateCardActivity(role);
  if (_selectedRole === role) _appendDetailLog(role, "tool_start", label);
}

function _handleToolEnd(ev) {
  const { role, tool } = ev;
  if (!_agents[role]) return;
  const label = `✓ ${tool.name || "tool"} terminé`;
  _agents[role].logs.push({ type: "tool_end", content: label });
  if (_selectedRole === role) _appendDetailLog(role, "tool_end", label);
}

function _handleTeamEnd(ev) {
  _setStatus(ev.status === "completed" ? "✓ Équipe terminée" : `Terminé (${ev.status})`);
  $id("btn-abort-team").classList.add("hidden");
  if (ev.summary) {
    $id("team-summary").textContent = ev.summary;
    $id("team-summary-section").classList.remove("hidden");
  }
}

function _handleDone() {
  _sseController = null;
}

// ── Helpers ────────────────────────────────────────────────────────────────

function _setStatus(text) {
  const el = $id("team-status-text");
  if (el) el.textContent = text;
}

function _hexPoints(cx, cy, r) {
  return Array.from({ length: 6 }, (_, i) => {
    const a = (Math.PI / 3) * i - Math.PI / 6;
    return `${cx + r * Math.cos(a)},${cy + r * Math.sin(a)}`;
  }).join(" ");
}

// ── Render ─────────────────────────────────────────────────────────────────

function _reset() {
  ROLES.forEach(r => { _agents[r] = null; });
  _selectedRole = null;
  _teamRunId = null;
  _chatRole = null;
  const grid = $id("team-agents-grid");
  if (grid) grid.innerHTML = "";
  const summary = $id("team-summary-section");
  if (summary) summary.classList.add("hidden");
  const detail = $id("team-detail-panel");
  if (detail) detail.classList.add("hidden");
  $id("team-status-text").textContent = "Prêt";
  $id("btn-launch-team").disabled = false;
  $id("btn-abort-team").classList.add("hidden");
}

function _renderCard(role) {
  const grid = $id("team-agents-grid");
  let card = $id(`agent-card-${role}`);

  if (!card) {
    card = document.createElement("div");
    card.id = `agent-card-${role}`;
    card.className = "agent-card";
    card.addEventListener("click", (e) => {
      if (e.target.closest(".btn-chat-agent")) {
        openAgentChat(role);
      } else {
        _selectRole(role);
      }
    });
    grid.appendChild(card);
  }

  const data  = _agents[role];
  const status = data?.status || "pending";
  const color  = ROLE_COLORS[role];
  const sColor = STATUS_COLORS[status];
  const hex    = _hexPoints(24, 24, 20);
  const current = data?.currentTask || "—";

  card.className = `agent-card status-${status}${_selectedRole === role ? " selected" : ""}`;
  card.innerHTML = `
    <div class="agent-hex-col">
      <svg width="48" height="48" viewBox="0 0 48 48">
        <polygon points="${hex}" fill="${color}" stroke="${color}cc" stroke-width="2"/>
        <text x="24" y="24" text-anchor="middle" dominant-baseline="central"
              fill="#fff" font-size="8" font-weight="700"
              font-family="Inter,system-ui,sans-serif">${ROLE_LABELS[role].slice(0, 3).toUpperCase()}</text>
        <circle cx="38" cy="10" r="5" fill="${sColor}"/>
      </svg>
    </div>
    <div class="agent-activity-col">
      <div class="agent-activity-role">${ROLE_LABELS[role]}</div>
      <div class="agent-activity-task" id="agent-task-${role}">${_escHtml(current)}</div>
      <button class="btn-chat-agent">Chat w/ Agent</button>
    </div>
  `;
}

function _escHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function _updateCardActivity(role) {
  const el = $id(`agent-task-${role}`);
  if (!el) { _renderCard(role); return; }
  const data = _agents[role];
  el.textContent = (data?.currentTask || "—").slice(-60);
}

function _selectRole(role) {
  _selectedRole = role;
  ROLES.forEach(r => { if (_agents[r]) _renderCard(r); });
  _renderDetailPanel(role);
}

function _renderDetailPanel(role) {
  const panel = $id("team-detail-panel");
  panel.classList.remove("hidden");
  _renderDetailHeader(role);

  const logEl = $id("team-detail-log");
  logEl.innerHTML = "";
  const data = _agents[role];
  if (data?.logs) {
    let tokenBuf = "";
    for (const entry of data.logs) {
      if (entry.type === "token") {
        tokenBuf += entry.content;
      } else {
        if (tokenBuf) { _appendRawLog(logEl, "token", tokenBuf); tokenBuf = ""; }
        _appendRawLog(logEl, entry.type, entry.content);
      }
    }
    if (tokenBuf) _appendRawLog(logEl, "token", tokenBuf);
  }
  logEl.scrollTop = logEl.scrollHeight;
}

function _renderDetailHeader(role) {
  const data   = _agents[role];
  const status = data?.status || "pending";
  $id("team-detail-role").textContent = ROLE_LABELS[role];
  $id("team-detail-status").textContent = `${STATUS_ICONS[status]} ${status}`;
  $id("team-detail-status").className = `agent-status-badge status-${status}`;
}

function _appendDetailLog(role, type, content) {
  if (_selectedRole !== role) return;
  const logEl = $id("team-detail-log");
  _appendRawLog(logEl, type, content);
  logEl.scrollTop = logEl.scrollHeight;
}

function _appendRawLog(container, type, content) {
  if (type === "token") {
    let last = container.lastElementChild;
    if (last && last.dataset.type === "token") {
      last.textContent += content;
      return;
    }
    const span = document.createElement("span");
    span.dataset.type = "token";
    span.className = "log-token";
    span.textContent = content;
    container.appendChild(span);
  } else {
    const div = document.createElement("div");
    div.dataset.type = type;
    div.className = `log-entry log-${type}`;
    div.textContent = content;
    container.appendChild(div);
  }
}
