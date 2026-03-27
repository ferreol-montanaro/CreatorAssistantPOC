/** Entry point — bootstraps all modules and handles project list. */
import * as api from "./api.js";
import * as chat from "./chat.js";
import * as session from "./session.js";
import { initTeam } from "./team.js";
import { initMeeting } from "./meeting.js";

// --- State ---
let _projects = [];
let _activeProjectId = null;

// --- Init ---
chat.init((text) => session.sendMessage(text));
initTeam();
initMeeting();
await _loadProjects();

// --- New project modal ---
const $backdrop = document.getElementById("modal-backdrop");
const $name     = document.getElementById("modal-name");
const $desc     = document.getElementById("modal-desc");

document.getElementById("btn-new-project").onclick = () => {
  $name.value = "";
  $desc.value = "";
  $backdrop.classList.remove("hidden");
  setTimeout(() => $name.focus(), 50);
};

document.getElementById("btn-modal-cancel").onclick = () => $backdrop.classList.add("hidden");

document.getElementById("btn-modal-create").onclick = async () => {
  const name = $name.value.trim();
  if (!name) { $name.focus(); return; }
  $backdrop.classList.add("hidden");
  try {
    const project = await api.createProject(name, $desc.value.trim() || null);
    _projects.unshift(project);
    _renderList();
    await _openProject(project);
  } catch (e) {
    alert(`Erreur création projet : ${e.message}`);
  }
};

$name.addEventListener("keydown", (e) => {
  if (e.key === "Enter") document.getElementById("btn-modal-create").click();
});

$backdrop.addEventListener("click", (e) => {
  if (e.target === $backdrop) $backdrop.classList.add("hidden");
});

// --- Project list ---
async function _loadProjects() {
  try {
    _projects = await api.listProjects();
    _renderList();
  } catch (e) {
    console.error("Failed to load projects", e);
  }
}

function _renderList() {
  const $list = document.getElementById("project-list");
  $list.innerHTML = "";
  for (const p of _projects) {
    const div = document.createElement("div");
    div.className = "project-item" + (p.id === _activeProjectId ? " active" : "");
    div.textContent = p.name;
    div.title = p.description || p.name;
    div.onclick = () => _openProject(p);
    $list.appendChild(div);
  }
}

async function _openProject(project) {
  _activeProjectId = project.id;
  _renderList();
  await session.open(project);
}
