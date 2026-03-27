"""
TeamOrchestrator — runs 5 Pi agents in the correct order.

Flow:
  Manager (decompose) → parallel(Chercheur + Architecte)
  → [debate if conflict] → Développeur → Reviewer → Manager (summarize)

SSE fan-out: every subscriber gets a Queue that receives every event.
"""
import asyncio
import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from backend.services.pi_service import PiProcess

log = logging.getLogger(__name__)

AGENTS_DIR = Path(__file__).parent.parent / "agents"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Orchestrator ──────────────────────────────────────────────────────────────

class TeamOrchestrator:
    def __init__(self, team_run_id: str, db_path: str, pi_config: dict):
        self.team_run_id = team_run_id
        self.db_path = db_path
        self.pi_config = pi_config          # {manager: {provider, model}, worker: {provider, model}}
        self._subscribers: list[asyncio.Queue] = []
        self._agent_procs: dict[str, PiProcess] = {}  # role → process (for steering/abort)
        self._aborted = False
        self._task: asyncio.Task | None = None

    # ── Public ────────────────────────────────────────────────────────────────

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q) if hasattr(self._subscribers, 'discard') else None
        if q in self._subscribers:
            self._subscribers.remove(q)

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    def abort(self) -> None:
        self._aborted = True
        for proc in self._agent_procs.values():
            asyncio.create_task(proc.abort())

    async def steer_agent(self, agent_run_id: str, message: str) -> bool:
        """Send a steering message to the currently-active Pi process for this agent_run."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT role FROM agent_runs WHERE id=?", (agent_run_id,))
            row = await cur.fetchone()
        if not row:
            return False
        role = row["role"]
        proc = self._agent_procs.get(role)
        if proc and proc.is_running:
            await proc.steer(message)
            return True
        return False

    # ── Internal ──────────────────────────────────────────────────────────────

    async def _run(self) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                db.row_factory = aiosqlite.Row
                await db.execute("PRAGMA foreign_keys=ON")

                # Load team_run
                cur = await db.execute(
                    "SELECT * FROM team_runs WHERE id=?", (self.team_run_id,))
                team_run = await cur.fetchone()
                if not team_run:
                    log.error("team_run %s not found", self.team_run_id)
                    return

                workspace = team_run["workspace"]
                plan = team_run["plan"] or "(no plan provided)"
                os.makedirs(workspace, exist_ok=True)
                os.makedirs(os.path.join(workspace, "tasks"), exist_ok=True)
                os.makedirs(os.path.join(workspace, "src"), exist_ok=True)

                # Write plan to workspace
                with open(os.path.join(workspace, "plan.md"), "w") as f:
                    f.write(plan)

                await self._set_run_status(db, "running")
                await db.commit()

            # ── Step 1: Manager decomposes ─────────────────────────────────
            manager_decompose_id = await self._create_agent_run("manager", [])
            await self._run_agent(
                agent_run_id=manager_decompose_id,
                role="manager",
                task_prompt=(
                    f"Voici le plan du projet à réaliser :\n\n{plan}\n\n"
                    "Tu dois :\n"
                    "1. Créer le dossier `tasks/` avec un fichier par rôle :\n"
                    "   - `tasks/chercheur.md` : ce que le Chercheur doit investiguer\n"
                    "   - `tasks/architecte.md` : ce que l'Architecte doit concevoir\n"
                    "   - `tasks/developpeur.md` : ce que le Développeur doit implémenter\n"
                    "   - `tasks/reviewer.md` : ce que le Reviewer doit évaluer\n"
                    "2. Chaque fichier doit contenir des instructions précises et actionnables.\n"
                    "Écris les fichiers tasks/ maintenant."
                ),
            )
            if self._aborted:
                return

            # ── Step 2: Chercheur + Architecte in parallel ─────────────────
            chercheur_id = await self._create_agent_run("chercheur", [manager_decompose_id])
            architecte_id = await self._create_agent_run("architecte", [manager_decompose_id])

            await asyncio.gather(
                self._run_agent(
                    chercheur_id, "chercheur",
                    "Lis `tasks/chercheur.md`, effectue tes recherches et écris `research.md`.",
                ),
                self._run_agent(
                    architecte_id, "architecte",
                    "Lis `tasks/architecte.md` et `research.md` si disponible, "
                    "puis écris l'architecture dans `architecture.md`.",
                ),
            )
            if self._aborted:
                return

            # ── Step 3: Debate if Manager detects conflict ─────────────────
            has_conflict = await self._check_conflict(workspace)
            if has_conflict:
                debate_id = await self._create_agent_run("manager", [chercheur_id, architecte_id])
                await self._run_agent(
                    debate_id, "manager",
                    "Tu as détecté un conflit entre `research.md` et `architecture.md`.\n"
                    "Lis les deux fichiers, identifie les points de désaccord, et écris "
                    "`consensus.md` avec la décision finale argumentée.",
                )
                if self._aborted:
                    return

            # ── Step 4: Développeur ────────────────────────────────────────
            dev_depends = [architecte_id, chercheur_id]
            dev_id = await self._create_agent_run("developpeur", dev_depends)
            await self._run_agent(
                dev_id, "developpeur",
                "Lis `tasks/developpeur.md`, `architecture.md` et `research.md`, "
                "puis implémente le code dans `src/`.",
            )
            if self._aborted:
                return

            # ── Step 5: Reviewer ───────────────────────────────────────────
            reviewer_id = await self._create_agent_run("reviewer", [dev_id])
            await self._run_agent(
                reviewer_id, "reviewer",
                "Lis `tasks/reviewer.md` et tout le code dans `src/`, "
                "puis écris ton rapport dans `review.md`.",
            )
            if self._aborted:
                return

            # ── Step 6: Manager summarizes ─────────────────────────────────
            summary_id = await self._create_agent_run("manager", [reviewer_id])
            await self._run_agent(
                summary_id, "manager",
                "Lis tous les fichiers produits (research.md, architecture.md, src/, review.md) "
                "et compile la synthèse finale dans `summary.md`.\n"
                "La synthèse doit contenir : décisions clés, état du code, issues critiques, prochaines étapes.",
            )

            # Save summary
            summary_path = os.path.join(workspace, "summary.md")
            summary = ""
            if os.path.exists(summary_path):
                with open(summary_path) as f:
                    summary = f.read()

            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE team_runs SET status='completed', summary=?, completed_at=? WHERE id=?",
                    (summary, _now(), self.team_run_id))
                await db.commit()

            await self._broadcast({"type": "team_end", "status": "completed", "summary": summary})

        except Exception as e:
            log.error("TeamOrchestrator error: %s", e, exc_info=True)
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "UPDATE team_runs SET status='failed', completed_at=? WHERE id=?",
                    (_now(), self.team_run_id))
                await db.commit()
            await self._broadcast({"type": "team_end", "status": "failed", "error": str(e)})
        finally:
            # Signal all subscribers that the stream is done
            await self._broadcast(None)

    async def _run_agent(self, agent_run_id: str, role: str, task_prompt: str) -> None:
        """Spawn a Pi process for one agent, stream its events to DB + subscribers."""
        workspace = await self._get_workspace()
        system_file = str(AGENTS_DIR / f"{role.upper()}.md")
        provider = self.pi_config["manager" if role == "manager" else "worker"]["provider"]
        model    = self.pi_config["manager" if role == "manager" else "worker"]["model"]

        # Update agent_run status
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE agent_runs SET status='running', task=?, started_at=? WHERE id=?",
                (task_prompt, _now(), agent_run_id))
            await db.commit()

        await self._broadcast({
            "type": "agent_status",
            "agent_run_id": agent_run_id,
            "role": role,
            "status": "running",
        })

        proc = await PiProcess.start(
            workspace=workspace,
            provider=provider,
            model=model,
            system_prompt_file=system_file if os.path.exists(system_file) else None,
        )
        self._agent_procs[role] = proc

        try:
            await proc.send_prompt(task_prompt)
            final_output = ""

            async for event in proc.iter_events():
                if self._aborted:
                    await proc.abort()
                    break

                ev_type = event.get("type")

                if ev_type == "message_update":
                    ae = event.get("assistantMessageEvent", {})
                    ae_type = ae.get("type")
                    if ae_type == "text_delta":
                        delta = ae.get("delta", "")
                        final_output += delta
                        await self._log(agent_run_id, "token", delta)
                        await self._broadcast({
                            "type": "token",
                            "agent_run_id": agent_run_id,
                            "role": role,
                            "delta": delta,
                        })

                elif ev_type == "tool_execution_start":
                    tool = event.get("tool", {})
                    await self._log(agent_run_id, "tool_start", json.dumps(tool))
                    await self._broadcast({
                        "type": "tool_start",
                        "agent_run_id": agent_run_id,
                        "role": role,
                        "tool": tool,
                    })

                elif ev_type == "tool_execution_end":
                    tool = event.get("tool", {})
                    await self._log(agent_run_id, "tool_end", json.dumps(tool))
                    await self._broadcast({
                        "type": "tool_end",
                        "agent_run_id": agent_run_id,
                        "role": role,
                        "tool": tool,
                    })

                elif ev_type == "agent_end":
                    break

        finally:
            await proc.stop()
            if role in self._agent_procs:
                del self._agent_procs[role]

        status = "aborted" if self._aborted else "completed"
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE agent_runs SET status=?, output=?, completed_at=? WHERE id=?",
                (status, final_output[:4000] if final_output else None, _now(), agent_run_id))
            await db.commit()

        await self._broadcast({
            "type": "agent_status",
            "agent_run_id": agent_run_id,
            "role": role,
            "status": status,
        })

    async def _check_conflict(self, workspace: str) -> bool:
        """Read Manager's last output to detect [CONFLIT] marker."""
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT output FROM agent_runs WHERE team_run_id=? AND role='manager' "
                "ORDER BY rowid DESC LIMIT 1",
                (self.team_run_id,))
            row = await cur.fetchone()
        if row and row["output"] and "[CONFLIT]" in row["output"]:
            return True
        # Also check consensus.md doesn't already exist
        return False

    async def _create_agent_run(self, role: str, depends_on: list[str]) -> str:
        run_id = str(uuid.uuid4())
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO agent_runs (id, team_run_id, role, depends_on) VALUES (?,?,?,?)",
                (run_id, self.team_run_id, role, json.dumps(depends_on)))
            await db.commit()
        await self._broadcast({
            "type": "agent_created",
            "agent_run_id": run_id,
            "role": role,
        })
        return run_id

    async def _set_run_status(self, db, status: str) -> None:
        await db.execute(
            "UPDATE team_runs SET status=? WHERE id=?",
            (status, self.team_run_id))

    async def _get_workspace(self) -> str:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT workspace FROM team_runs WHERE id=?", (self.team_run_id,))
            row = await cur.fetchone()
        return row["workspace"]

    async def _log(self, agent_run_id: str, log_type: str, content: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO agent_logs (agent_run_id, type, content, created_at) VALUES (?,?,?,?)",
                (agent_run_id, log_type, content, _now()))
            await db.commit()

    async def _broadcast(self, event: dict | None) -> None:
        for q in list(self._subscribers):
            await q.put(event)


# ── Registry: active orchestrators per team_run_id ───────────────────────────

_active: dict[str, TeamOrchestrator] = {}


def get_orchestrator(team_run_id: str) -> TeamOrchestrator | None:
    return _active.get(team_run_id)


def register_orchestrator(team_run_id: str, orch: TeamOrchestrator) -> None:
    _active[team_run_id] = orch


def unregister_orchestrator(team_run_id: str) -> None:
    _active.pop(team_run_id, None)
