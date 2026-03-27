import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from aiosqlite import Connection

from backend.database import get_db

router = APIRouter(tags=["sessions"])

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

@router.post("/projects/{project_id}/sessions", status_code=201)
async def create_session(project_id: str, db: Connection = Depends(get_db)):
    async with db.execute("SELECT id FROM projects WHERE id=?", (project_id,)) as cur:
        if not await cur.fetchone():
            raise HTTPException(404, "Project not found")
    sid = str(uuid.uuid4())
    now = _now()
    await db.execute(
        "INSERT INTO sessions (id, project_id, status, created_at) VALUES (?,?,?,?)",
        (sid, project_id, "active", now),
    )
    await db.commit()
    async with db.execute("SELECT * FROM sessions WHERE id=?", (sid,)) as cur:
        row = await cur.fetchone()
    return dict(row)

@router.get("/sessions/{session_id}")
async def get_session(session_id: str, db: Connection = Depends(get_db)):
    async with db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Session not found")
    return dict(row)

@router.patch("/sessions/{session_id}/complete")
async def complete_session(session_id: str, db: Connection = Depends(get_db)):
    now = _now()
    await db.execute(
        "UPDATE sessions SET status='complete', completed_at=? WHERE id=?",
        (now, session_id),
    )
    await db.commit()
    async with db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Session not found")
    return dict(row)

@router.get("/projects/{project_id}/sessions")
async def list_sessions(project_id: str, db: Connection = Depends(get_db)):
    async with db.execute(
        "SELECT * FROM sessions WHERE project_id=? ORDER BY created_at DESC",
        (project_id,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]
