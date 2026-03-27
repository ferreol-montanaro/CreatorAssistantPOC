import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from aiosqlite import Connection

from backend.database import get_db
from backend.models import MessageCreate

router = APIRouter(tags=["messages"])

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

@router.get("/sessions/{session_id}/messages")
async def get_messages(session_id: str, db: Connection = Depends(get_db)):
    async with db.execute(
        "SELECT * FROM messages WHERE session_id=? ORDER BY created_at ASC",
        (session_id,),
    ) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]

@router.post("/sessions/{session_id}/messages", status_code=201)
async def add_message(session_id: str, body: MessageCreate, db: Connection = Depends(get_db)):
    mid = str(uuid.uuid4())
    now = _now()
    await db.execute(
        "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (?,?,?,?,?)",
        (mid, session_id, body.role, body.content, now),
    )
    await db.commit()
    async with db.execute("SELECT * FROM messages WHERE id=?", (mid,)) as cur:
        row = await cur.fetchone()
    return dict(row)

async def save_message(db: Connection, session_id: str, role: str, content: str) -> str:
    """Helper for internal use (called from llm router)."""
    mid = str(uuid.uuid4())
    now = _now()
    await db.execute(
        "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (?,?,?,?,?)",
        (mid, session_id, role, content, now),
    )
    await db.commit()
    return mid
