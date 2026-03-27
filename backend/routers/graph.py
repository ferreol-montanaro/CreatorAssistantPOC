import uuid
import json
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from aiosqlite import Connection

from backend.database import get_db
from backend.models import NodeCreate, NodeUpdate, EdgeCreate

router = APIRouter(tags=["graph"])

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

# --- Nodes ---

@router.get("/sessions/{session_id}/graph")
async def get_graph(session_id: str, db: Connection = Depends(get_db)):
    async with db.execute(
        "SELECT * FROM graph_nodes WHERE session_id=?", (session_id,)
    ) as cur:
        nodes = [dict(r) for r in await cur.fetchall()]
    async with db.execute(
        "SELECT * FROM graph_edges WHERE session_id=?", (session_id,)
    ) as cur:
        edges = [dict(r) for r in await cur.fetchall()]
    for n in nodes:
        if n.get("data"):
            n["data"] = json.loads(n["data"])
    return {"nodes": nodes, "edges": edges}

@router.post("/sessions/{session_id}/nodes", status_code=201)
async def create_node(session_id: str, body: NodeCreate, db: Connection = Depends(get_db)):
    nid = str(uuid.uuid4())
    now = _now()
    data_json = json.dumps(body.data) if body.data else None
    await db.execute(
        "INSERT INTO graph_nodes (id, session_id, type, label, data, x, y, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (nid, session_id, body.type, body.label, data_json, body.x, body.y, body.created_by, now),
    )
    await db.commit()
    async with db.execute("SELECT * FROM graph_nodes WHERE id=?", (nid,)) as cur:
        row = dict(await cur.fetchone())
    if row.get("data"):
        row["data"] = json.loads(row["data"])
    return row

@router.patch("/nodes/{node_id}")
async def update_node(node_id: str, body: NodeUpdate, db: Connection = Depends(get_db)):
    updates = body.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(400, "Nothing to update")
    if "data" in updates:
        updates["data"] = json.dumps(updates["data"])
    set_clause = ", ".join(f"{k}=?" for k in updates)
    await db.execute(
        f"UPDATE graph_nodes SET {set_clause} WHERE id=?",
        (*updates.values(), node_id),
    )
    await db.commit()
    async with db.execute("SELECT * FROM graph_nodes WHERE id=?", (node_id,)) as cur:
        row = await cur.fetchone()
    if not row:
        raise HTTPException(404, "Node not found")
    row = dict(row)
    if row.get("data"):
        row["data"] = json.loads(row["data"])
    return row

@router.delete("/nodes/{node_id}", status_code=204)
async def delete_node(node_id: str, db: Connection = Depends(get_db)):
    await db.execute("DELETE FROM graph_nodes WHERE id=?", (node_id,))
    await db.commit()

# --- Edges ---

@router.post("/sessions/{session_id}/edges", status_code=201)
async def create_edge(session_id: str, body: EdgeCreate, db: Connection = Depends(get_db)):
    eid = str(uuid.uuid4())
    now = _now()
    await db.execute(
        "INSERT INTO graph_edges (id, session_id, source_id, target_id, type, label, created_at) VALUES (?,?,?,?,?,?,?)",
        (eid, session_id, body.source_id, body.target_id, body.type, body.label, now),
    )
    await db.commit()
    async with db.execute("SELECT * FROM graph_edges WHERE id=?", (eid,)) as cur:
        row = await cur.fetchone()
    return dict(row)

@router.delete("/edges/{edge_id}", status_code=204)
async def delete_edge(edge_id: str, db: Connection = Depends(get_db)):
    await db.execute("DELETE FROM graph_edges WHERE id=?", (edge_id,))
    await db.commit()

# --- Batch (AI bulk apply) ---

@router.post("/sessions/{session_id}/graph/batch")
async def batch_graph(session_id: str, actions: list[dict], db: Connection = Depends(get_db)):
    results = []
    for action in actions:
        op = action.get("op")
        if op == "add_node":
            nid = str(uuid.uuid4())
            now = _now()
            data_json = json.dumps(action.get("data")) if action.get("data") else None
            await db.execute(
                "INSERT INTO graph_nodes (id, session_id, type, label, data, x, y, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (nid, session_id, action.get("type","idea"), action.get("label",""), data_json,
                 action.get("x", 0.0), action.get("y", 0.0), "ai", _now()),
            )
            results.append({"op": "add_node", "id": nid, "label": action.get("label")})
        elif op == "add_edge":
            # Resolve source/target by label if string given
            src_id = await _resolve_node(db, session_id, action.get("source_id") or action.get("source"))
            tgt_id = await _resolve_node(db, session_id, action.get("target_id") or action.get("target"))
            if src_id and tgt_id:
                eid = str(uuid.uuid4())
                await db.execute(
                    "INSERT INTO graph_edges (id, session_id, source_id, target_id, type, label, created_at) VALUES (?,?,?,?,?,?,?)",
                    (eid, session_id, src_id, tgt_id, action.get("type","related_to"), action.get("label"), _now()),
                )
                results.append({"op": "add_edge", "id": eid})
    await db.commit()
    return results

async def _resolve_node(db, session_id: str, ref: str) -> str | None:
    if not ref:
        return None
    # Try as UUID first
    async with db.execute(
        "SELECT id FROM graph_nodes WHERE id=? AND session_id=?", (ref, session_id)
    ) as cur:
        row = await cur.fetchone()
    if row:
        return row[0]
    # Try by label
    async with db.execute(
        "SELECT id FROM graph_nodes WHERE label=? AND session_id=? LIMIT 1", (ref, session_id)
    ) as cur:
        row = await cur.fetchone()
    return row[0] if row else None
