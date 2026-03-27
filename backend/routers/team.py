"""
Team R&D API:
  POST /sessions/{id}/team/start    → create team_run, launch orchestrator
  GET  /team-runs/{id}              → team_run state + agent_runs
  GET  /team-runs/{id}/stream       → SSE: all events live
  GET  /agent-runs/{id}/logs        → paginated logs (after=<log_id>)
  POST /agent-runs/{id}/steer       → inject steering message
  POST /team-runs/{id}/abort        → abort all active agents
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from backend.database import get_db, get_db_path
from backend.models import TeamStartRequest, SteerRequest
from backend.services.orchestrator import (
    TeamOrchestrator, get_orchestrator,
    register_orchestrator, unregister_orchestrator,
)

import yaml

router = APIRouter()

_ROOT = Path(__file__).parent.parent.parent


def _load_config() -> dict:
    with open(_ROOT / "config.yaml") as f:
        return yaml.safe_load(f)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pi_config(config: dict) -> dict:
    """Extract Pi provider/model config for Manager and workers."""
    llm = config.get("llm", {})
    secondary = llm.get("secondary", {})
    primary = llm.get("primary", {})
    team_cfg = config.get("team", {})

    # Manager uses secondary (Claude) if available, else primary Ollama
    manager_provider = team_cfg.get("manager_provider") or (
        "anthropic" if secondary.get("api_key") else "ollama-remote"
    )
    manager_model = team_cfg.get("manager_model") or (
        secondary.get("model", "claude-sonnet-4-6") if secondary.get("api_key")
        else "llama3.2:3b"
    )

    # Workers use ollama-remote
    worker_provider = team_cfg.get("worker_provider", "ollama-remote")
    worker_model = team_cfg.get("worker_model", "qwen2.5-coder:32b")

    return {
        "manager": {"provider": manager_provider, "model": manager_model},
        "worker": {"provider": worker_provider, "model": worker_model},
    }


# ── POST /sessions/{session_id}/team/start ────────────────────────────────────

@router.post("/sessions/{session_id}/team/start")
async def team_start(session_id: str, db=Depends(get_db)):
    config = _load_config()

    # Load session
    cur = await db.execute("SELECT * FROM sessions WHERE id=?", (session_id,))
    session = await cur.fetchone()
    if not session:
        raise HTTPException(404, "Session not found")

    plan = session["final_plan"]
    if not plan:
        raise HTTPException(400, "Session has no final_plan. Generate a plan first.")

    # Workspace path
    workspaces_dir = _ROOT / config.get("team", {}).get("workspace_dir", "workspaces")
    team_run_id = str(uuid.uuid4())
    workspace = str(workspaces_dir / team_run_id)

    # Create team_run
    await db.execute(
        "INSERT INTO team_runs (id, session_id, project_id, workspace, plan, created_at) "
        "VALUES (?,?,?,?,?,?)",
        (team_run_id, session_id, session["project_id"], workspace, plan, _now()),
    )
    await db.commit()

    # Launch orchestrator
    pi_cfg = _pi_config(config)
    orch = TeamOrchestrator(
        team_run_id=team_run_id,
        db_path=get_db_path(),
        pi_config=pi_cfg,
    )
    register_orchestrator(team_run_id, orch)
    orch.start()

    return {"team_run_id": team_run_id, "workspace": workspace}


# ── GET /team-runs/{id} ───────────────────────────────────────────────────────

@router.get("/team-runs/{team_run_id}")
async def team_run_get(team_run_id: str, db=Depends(get_db)):
    cur = await db.execute("SELECT * FROM team_runs WHERE id=?", (team_run_id,))
    run = await cur.fetchone()
    if not run:
        raise HTTPException(404, "team_run not found")

    cur2 = await db.execute(
        "SELECT * FROM agent_runs WHERE team_run_id=? ORDER BY rowid",
        (team_run_id,))
    agents = await cur2.fetchall()

    return {
        "id": run["id"],
        "session_id": run["session_id"],
        "status": run["status"],
        "workspace": run["workspace"],
        "summary": run["summary"],
        "created_at": run["created_at"],
        "completed_at": run["completed_at"],
        "agents": [
            {
                "id": a["id"],
                "role": a["role"],
                "status": a["status"],
                "output": a["output"],
                "started_at": a["started_at"],
                "completed_at": a["completed_at"],
            }
            for a in agents
        ],
    }


# ── GET /team-runs/{id}/stream ────────────────────────────────────────────────

@router.get("/team-runs/{team_run_id}/stream")
async def team_run_stream(team_run_id: str):
    """SSE endpoint — streams all agent events in real time."""
    orch = get_orchestrator(team_run_id)

    async def event_generator():
        if orch is None:
            # Orchestrator already finished — send stored state
            yield f"data: {json.dumps({'type': 'team_already_done'})}\n\n"
            return

        q = orch.subscribe()
        try:
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=30.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue

                if event is None:  # sentinel — stream is done
                    yield f"data: {json.dumps({'type': 'stream_end'})}\n\n"
                    break

                yield f"data: {json.dumps(event)}\n\n"
        finally:
            orch.unsubscribe(q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ── GET /agent-runs/{id}/logs ─────────────────────────────────────────────────

@router.get("/agent-runs/{agent_run_id}/logs")
async def agent_logs(agent_run_id: str, after: int = 0, limit: int = 200, db=Depends(get_db)):
    cur = await db.execute(
        "SELECT id, type, content, created_at FROM agent_logs "
        "WHERE agent_run_id=? AND id>? ORDER BY id LIMIT ?",
        (agent_run_id, after, limit),
    )
    rows = await cur.fetchall()
    return [{"id": r["id"], "type": r["type"], "content": r["content"],
             "created_at": r["created_at"]} for r in rows]


# ── POST /agent-runs/{id}/steer ───────────────────────────────────────────────

@router.post("/agent-runs/{agent_run_id}/steer")
async def agent_steer(agent_run_id: str, body: SteerRequest, db=Depends(get_db)):
    cur = await db.execute(
        "SELECT team_run_id FROM agent_runs WHERE id=?", (agent_run_id,))
    row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "agent_run not found")

    orch = get_orchestrator(row["team_run_id"])
    if not orch:
        raise HTTPException(409, "No active orchestrator for this team_run")

    sent = await orch.steer_agent(agent_run_id, body.message)
    return {"sent": sent}


# ── POST /team-runs/{id}/abort ────────────────────────────────────────────────

@router.post("/team-runs/{team_run_id}/abort")
async def team_abort(team_run_id: str, db=Depends(get_db)):
    orch = get_orchestrator(team_run_id)
    if not orch:
        raise HTTPException(409, "No active orchestrator for this team_run")
    orch.abort()
    await db.execute(
        "UPDATE team_runs SET status='aborted', completed_at=? WHERE id=?",
        (_now(), team_run_id))
    await db.commit()
    unregister_orchestrator(team_run_id)
    return {"aborted": True}
