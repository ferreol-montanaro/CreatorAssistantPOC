/**
 * meeting.js — "Call a Meeting" tab.
 *
 * Group chat where the user sends a message and all 5 agent personas respond.
 * Each persona streams its response sequentially.
 */

import { meetingMessage } from "./api.js";

// ── State ──────────────────────────────────────────────────────────────────

let _sessionId = null;
let _streaming = false;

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

// ── DOM helpers ────────────────────────────────────────────────────────────

function $id(id) { return document.getElementById(id); }

// ── Init ───────────────────────────────────────────────────────────────────

export function initMeeting() {
  $id("btn-meeting-send").addEventListener("click", _onSend);
  $id("meeting-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); _onSend(); }
  });
}

export function setSession(sessionId) {
  _sessionId = sessionId;
  $id("meeting-messages").innerHTML = "";
  _streaming = false;
  _setInputEnabled(true);
}

// ── Actions ────────────────────────────────────────────────────────────────

async function _onSend() {
  if (_streaming || !_sessionId) return;
  const input = $id("meeting-input");
  const msg = input.value.trim();
  if (!msg) return;

  input.value = "";
  _streaming = true;
  _setInputEnabled(false);

  // Append user bubble
  _appendUserBubble(msg);

  try {
    await _streamMeeting(msg);
  } catch (e) {
    _appendSystemMsg("✗ Erreur : " + e.message);
  } finally {
    _streaming = false;
    _setInputEnabled(true);
  }
}

async function _streamMeeting(userMsg) {
  return new Promise((resolve) => {
    const controller = meetingMessage(_sessionId, userMsg, {
      onAgentStart: (role) => _startAgentBubble(role),
      onAgentToken: (role, delta) => _appendAgentToken(role, delta),
      onAgentEnd:   (role) => _finalizeAgentBubble(role),
      onMeetingEnd: () => resolve(),
      onError:      (msg) => { _appendSystemMsg("✗ SSE erreur : " + msg); resolve(); },
    });
    controller._resolve = resolve;
  });
}

// ── Render helpers ─────────────────────────────────────────────────────────

function _appendUserBubble(text) {
  const container = $id("meeting-messages");
  const div = document.createElement("div");
  div.className = "meeting-bubble user";
  div.textContent = text;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

let _currentAgentBubble = null;
let _currentAgentRole   = null;

function _startAgentBubble(role) {
  const container = $id("meeting-messages");
  const wrapper = document.createElement("div");
  wrapper.className = "meeting-bubble-wrapper";

  const label = document.createElement("div");
  label.className = "meeting-agent-label";
  label.style.color = ROLE_COLORS[role] || "#888";
  label.textContent = ROLE_LABELS[role] || role;

  const bubble = document.createElement("div");
  bubble.className = "meeting-bubble agent";
  bubble.style.borderLeftColor = ROLE_COLORS[role] || "#888";

  wrapper.appendChild(label);
  wrapper.appendChild(bubble);
  container.appendChild(wrapper);
  container.scrollTop = container.scrollHeight;

  _currentAgentBubble = bubble;
  _currentAgentRole   = role;
}

function _appendAgentToken(role, delta) {
  if (_currentAgentRole !== role || !_currentAgentBubble) return;
  _currentAgentBubble.textContent += delta;
  const container = $id("meeting-messages");
  container.scrollTop = container.scrollHeight;
}

function _finalizeAgentBubble(role) {
  _currentAgentBubble = null;
  _currentAgentRole   = null;
}

function _appendSystemMsg(text) {
  const container = $id("meeting-messages");
  const div = document.createElement("div");
  div.className = "meeting-system";
  div.textContent = text;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

function _setInputEnabled(enabled) {
  const input = $id("meeting-input");
  const btn   = $id("btn-meeting-send");
  if (input) input.disabled = !enabled;
  if (btn)   btn.disabled   = !enabled;
}
