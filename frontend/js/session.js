/** Session and project lifecycle management. */
import * as api from "./api.js";
import * as chat from "./chat.js";
import * as graph from "./graph.js";
import * as exp from "./export.js";
import { setSession as setTeamSession } from "./team.js";
import { setSession as setMeetingSession } from "./meeting.js";

let _currentSession = null;

export async function open(project) {
  // Get or create a session for this project
  const sessions = await api.listSessions(project.id);
  let session = sessions.find(s => s.status === "active");
  if (!session) {
    session = await api.createSession(project.id);
  }
  _currentSession = session;

  // Update header
  document.getElementById("session-project-name").textContent = project.name;
  document.getElementById("session-layout").classList.remove("hidden");
  document.getElementById("empty-state").classList.add("hidden");

  // Init export buttons
  exp.initExportButtons(session.id);

  // Wire "complete" button
  const cBtn = document.getElementById("btn-complete-session");
  if (cBtn) cBtn.onclick = _completeSession;

  // Load chat history
  const messages = await api.getMessages(session.id);
  chat.loadHistory(messages);

  // Wire team and meeting modules
  setTeamSession(session.id);
  setMeetingSession(session.id);

  // Load graph
  await graph.load(session.id);

  // If brand new session, trigger AI greeting
  if (messages.length === 0) {
    await _sendMessage("Bonjour ! Je suis prêt à travailler sur ce projet.");
  }
}

export async function sendMessage(text) {
  if (!_currentSession) return;
  await _sendMessage(text);
}

async function _sendMessage(userText) {
  chat.setStreaming(true);
  chat.appendMessage("user", userText);

  const thinking = chat.appendThinking();
  const bubble = { appendToken: null, finalize: null };
  let bubbleStarted = false;

  api.streamMessage(_currentSession.id, userText, {
    onToken(token) {
      chat.removeThinking(thinking);
      if (!bubbleStarted) {
        const b = chat.startStreamBubble();
        bubble.appendToken = b.appendToken;
        bubble.finalize = b.finalize;
        bubbleStarted = true;
      }
      bubble.appendToken(token);
    },
    onGraphAction(action) {
      graph.applyAction(action);
    },
    onDone() {
      bubble.finalize?.();
      chat.setStreaming(false);
    },
    onError(msg) {
      chat.removeThinking(thinking);
      chat.appendMessage("system", `Erreur : ${msg}`);
      chat.setStreaming(false);
    },
  });
}

async function _completeSession() {
  if (!_currentSession) return;
  const btn = document.getElementById("btn-complete-session");
  btn.disabled = true;
  btn.textContent = "Génération en cours...";

  try {
    const result = await api.generatePlan(_currentSession.id);
    await api.completeSession(_currentSession.id);
    exp.showPlan(result.plan);
  } catch (e) {
    alert(`Erreur : ${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = "Terminer & générer le plan";
  }
}
