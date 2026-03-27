import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from aiosqlite import Connection

from backend.database import get_db
from backend.services.export_service import get_session_export
from backend.services import github_service

router = APIRouter(tags=["export"])

@router.get("/sessions/{session_id}/export/json")
async def export_json(session_id: str, db: Connection = Depends(get_db)):
    data = await get_session_export(db, session_id)
    content = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="forge-session-{session_id[:8]}.json"'},
    )

@router.get("/sessions/{session_id}/export/markdown")
async def export_markdown(session_id: str, db: Connection = Depends(get_db)):
    async with db.execute("SELECT final_plan FROM sessions WHERE id=?", (session_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Session not found")
    plan = row["final_plan"] or "# Plan not yet generated\n\nGenerate the plan first."
    return Response(
        content=plan,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="forge-plan-{session_id[:8]}.md"'},
    )

@router.post("/sessions/{session_id}/export/github")
async def push_to_github(session_id: str, db: Connection = Depends(get_db)):
    """Push plan files to the project's GitHub repo."""
    async with db.execute(
        "SELECT s.*, p.github_repo_url FROM sessions s JOIN projects p ON s.project_id=p.id WHERE s.id=?",
        (session_id,),
    ) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Session not found")
    repo_url = row["github_repo_url"]
    if not repo_url:
        raise HTTPException(400, "No GitHub repo linked to this project. Set github.token in config.yaml.")

    data = await get_session_export(db, session_id)
    try:
        commit_sha = await github_service.push_plan(repo_url, data)
    except Exception as e:
        raise HTTPException(500, f"GitHub push failed: {e}")

    return {"commit_sha": commit_sha, "repo_url": repo_url}
