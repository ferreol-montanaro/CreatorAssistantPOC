import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from aiosqlite import Connection

from backend.database import get_db
from backend.models import ProjectCreate, ProjectUpdate

router = APIRouter(tags=["projects"])

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

@router.get("/projects")
async def list_projects(db: Connection = Depends(get_db)):
    async with db.execute(
        "SELECT * FROM projects ORDER BY updated_at DESC"
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]

@router.post("/projects", status_code=201)
async def create_project(body: ProjectCreate, db: Connection = Depends(get_db)):
    pid = str(uuid.uuid4())
    now = _now()
    await db.execute(
        "INSERT INTO projects (id, name, description, created_at, updated_at) VALUES (?,?,?,?,?)",
        (pid, body.name, body.description, now, now),
    )
    await db.commit()
    async with db.execute("SELECT * FROM projects WHERE id=?", (pid,)) as cur:
        row = await cur.fetchone()
    return dict(row)

@router.get("/projects/{project_id}")
async def get_project(project_id: str, db: Connection = Depends(get_db)):
    async with db.execute("SELECT * FROM projects WHERE id=?", (project_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return dict(row)

@router.patch("/projects/{project_id}")
async def update_project(project_id: str, body: ProjectUpdate, db: Connection = Depends(get_db)):
    now = _now()
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(400, "Nothing to update")
    set_clause = ", ".join(f"{k}=?" for k in updates)
    await db.execute(
        f"UPDATE projects SET {set_clause}, updated_at=? WHERE id=?",
        (*updates.values(), now, project_id),
    )
    await db.commit()
    async with db.execute("SELECT * FROM projects WHERE id=?", (project_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return dict(row)

@router.delete("/projects/{project_id}", status_code=204)
async def delete_project(project_id: str, db: Connection = Depends(get_db)):
    await db.execute("DELETE FROM projects WHERE id=?", (project_id,))
    await db.commit()
