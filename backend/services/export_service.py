"""Assemble export documents from session data."""
import json
from aiosqlite import Connection

async def get_session_export(db: Connection, session_id: str) -> dict:
    async with db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)) as cur:
        session = dict(await cur.fetchone())
    async with db.execute(
        "SELECT * FROM messages WHERE session_id=? ORDER BY created_at ASC", (session_id,)
    ) as cur:
        messages = [dict(r) for r in await cur.fetchall()]
    async with db.execute(
        "SELECT * FROM graph_nodes WHERE session_id=?", (session_id,)
    ) as cur:
        nodes = [dict(r) for r in await cur.fetchall()]
    for n in nodes:
        if n.get("data"):
            n["data"] = json.loads(n["data"])
    async with db.execute(
        "SELECT * FROM graph_edges WHERE session_id=?", (session_id,)
    ) as cur:
        edges = [dict(r) for r in await cur.fetchall()]
    return {
        "session": session,
        "messages": messages,
        "graph": {"nodes": nodes, "edges": edges},
    }
