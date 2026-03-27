/** All network calls to the backend. */

const BASE = "/api";

async function _fetch(path, options = {}) {
  const r = await fetch(BASE + path, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  if (!r.ok) {
    const err = await r.text();
    throw new Error(`${r.status} ${err}`);
  }
  if (r.status === 204) return null;
  return r.json();
}

// --- Projects ---
export const listProjects   = () => _fetch("/projects");
export const createProject  = (name, description) => _fetch("/projects", { method: "POST", body: { name, description } });
export const deleteProject  = (id) => _fetch(`/projects/${id}`, { method: "DELETE" });

// --- Sessions ---
export const createSession  = (projectId) => _fetch(`/projects/${projectId}/sessions`, { method: "POST" });
export const getSession     = (id) => _fetch(`/sessions/${id}`);
export const listSessions   = (projectId) => _fetch(`/projects/${projectId}/sessions`);
export const completeSession = (id) => _fetch(`/sessions/${id}/complete`, { method: "PATCH" });

// --- Messages ---
export const getMessages = (sessionId) => _fetch(`/sessions/${sessionId}/messages`);

// --- Graph ---
export const getGraph    = (sessionId) => _fetch(`/sessions/${sessionId}/graph`);
export const createNode  = (sessionId, node) => _fetch(`/sessions/${sessionId}/nodes`, { method: "POST", body: node });
export const updateNode  = (nodeId, updates) => _fetch(`/nodes/${nodeId}`, { method: "PATCH", body: updates });
export const deleteNode  = (nodeId) => _fetch(`/nodes/${nodeId}`, { method: "DELETE" });
export const createEdge  = (sessionId, edge) => _fetch(`/sessions/${sessionId}/edges`, { method: "POST", body: edge });
export const deleteEdge  = (edgeId) => _fetch(`/edges/${edgeId}`, { method: "DELETE" });

// --- LLM ---
export const generatePlan = (sessionId) => _fetch(`/sessions/${sessionId}/plan/generate`, { method: "POST" });

// --- Export ---
export const exportJson   = (sessionId) => window.open(`${BASE}/sessions/${sessionId}/export/json`);
export const exportMd     = (sessionId) => window.open(`${BASE}/sessions/${sessionId}/export/markdown`);
export const pushGitHub   = (sessionId) => _fetch(`/sessions/${sessionId}/export/github`, { method: "POST" });

// --- Team / Pi Agents ---
export const teamStart     = (sessionId) => _fetch(`/sessions/${sessionId}/team/start`, { method: "POST", body: {} });
export const getTeamRun    = (teamRunId) => _fetch(`/team-runs/${teamRunId}`);
export const teamAbort     = (teamRunId) => _fetch(`/team-runs/${teamRunId}/abort`, { method: "POST", body: {} });
export const steerAgent    = (agentRunId, message) => _fetch(`/agent-runs/${agentRunId}/steer`, { method: "POST", body: { message } });
export const getAgentLogs  = (agentRunId, after = 0) => _fetch(`/agent-runs/${agentRunId}/logs?after=${after}`);

/**
 * Stream a meeting message via SSE (5 personas respond in sequence).
 * callbacks: { onAgentStart(role), onAgentToken(role, delta), onAgentEnd(role), onMeetingEnd(), onError(msg) }
 * Returns a controller with an abort() method.
 */
export function meetingMessage(sessionId, message, callbacks) {
  const controller = new AbortController();

  fetch(`${BASE}/sessions/${sessionId}/meeting/message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message }),
    signal: controller.signal,
  }).then(async (response) => {
    if (!response.ok) { callbacks.onError?.(`HTTP ${response.status}`); controller._resolve?.(); return; }
    const reader  = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        try {
          const ev = JSON.parse(line.slice(6));
          if      (ev.type === "agent_start")  callbacks.onAgentStart?.(ev.role);
          else if (ev.type === "agent_token")  callbacks.onAgentToken?.(ev.role, ev.delta);
          else if (ev.type === "agent_end")    callbacks.onAgentEnd?.(ev.role);
          else if (ev.type === "meeting_end")  { callbacks.onMeetingEnd?.(); break; }
        } catch { /* ignore */ }
      }
    }
    controller._resolve?.();
  }).catch((err) => {
    if (err.name !== "AbortError") callbacks.onError?.(err.message);
    controller._resolve?.();
  });

  return controller;
}

/**
 * Stream team events via SSE.
 * callbacks: { onAgentCreated, onAgentStatus, onToken, onToolStart, onToolEnd, onTeamEnd, onDone, onError }
 */
export function streamTeamRun(teamRunId, callbacks) {
  const controller = new AbortController();

  fetch(`/api/team-runs/${teamRunId}/stream`, { signal: controller.signal })
    .then(async (response) => {
      if (!response.ok) { callbacks.onError?.(`HTTP ${response.status}`); return; }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop();
        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          try {
            const ev = JSON.parse(line.slice(6));
            if      (ev.type === "agent_created") callbacks.onAgentCreated?.(ev);
            else if (ev.type === "agent_status")  callbacks.onAgentStatus?.(ev);
            else if (ev.type === "token")          callbacks.onToken?.(ev);
            else if (ev.type === "tool_start")     callbacks.onToolStart?.(ev);
            else if (ev.type === "tool_end")       callbacks.onToolEnd?.(ev);
            else if (ev.type === "team_end")       callbacks.onTeamEnd?.(ev);
            else if (ev.type === "stream_end")     { callbacks.onDone?.(); break; }
          } catch { /* ignore */ }
        }
      }
    })
    .catch((err) => { if (err.name !== "AbortError") callbacks.onError?.(err.message); });

  return controller;
}

/**
 * Stream a user message via SSE.
 * callbacks: { onToken(text), onGraphAction(action), onDone(messageId), onError(msg) }
 */
export function streamMessage(sessionId, userMessage, callbacks) {
  const controller = new AbortController();

  fetch(`${BASE}/sessions/${sessionId}/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_message: userMessage }),
    signal: controller.signal,
  }).then(async (response) => {
    if (!response.ok) {
      callbacks.onError?.(`HTTP ${response.status}`);
      return;
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop(); // keep incomplete line

      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        try {
          const event = JSON.parse(line.slice(6));
          if (event.type === "token")        callbacks.onToken?.(event.content);
          else if (event.type === "graph_action") callbacks.onGraphAction?.(event.action);
          else if (event.type === "done")    callbacks.onDone?.(event.message_id);
          else if (event.type === "error")   callbacks.onError?.(event.content);
        } catch { /* ignore parse errors */ }
      }
    }
  }).catch((err) => {
    if (err.name !== "AbortError") callbacks.onError?.(err.message);
  });

  return controller; // caller can call controller.abort() to cancel
}
