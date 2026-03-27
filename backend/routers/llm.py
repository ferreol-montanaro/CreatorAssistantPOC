"""SSE streaming endpoint + plan generation."""
import json
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from aiosqlite import Connection

from backend.database import get_db
from backend.models import StreamRequest
from backend.services import llm_service, prompt_service, graph_service

router = APIRouter(tags=["llm"])

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _sse(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"

@router.post("/sessions/{session_id}/stream")
async def stream_message(session_id: str, body: StreamRequest, db: Connection = Depends(get_db)):
    async with db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)) as cur:
        session = await cur.fetchone()
    if not session:
        raise HTTPException(404, "Session not found")

    # Load history
    async with db.execute(
        "SELECT role, content FROM messages WHERE session_id=? ORDER BY created_at ASC",
        (session_id,),
    ) as cur:
        history = [dict(r) for r in await cur.fetchall()]

    messages = prompt_service.build_messages(history, body.user_message)

    # Save user message
    uid = str(uuid.uuid4())
    await db.execute(
        "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (?,?,?,?,?)",
        (uid, session_id, "user", body.user_message, _now()),
    )
    await db.commit()

    async def generate():
        full_response = []
        try:
            async for token in llm_service.stream("chat", messages):
                full_response.append(token)
                yield _sse({"type": "token", "content": token})
        except Exception as e:
            yield _sse({"type": "error", "content": str(e)})
            return

        complete_text = "".join(full_response)
        clean_text, actions = prompt_service.parse_graph_actions(complete_text)

        # Save clean assistant message
        mid = str(uuid.uuid4())
        await db.execute(
            "INSERT INTO messages (id, session_id, role, content, created_at) VALUES (?,?,?,?,?)",
            (mid, session_id, "assistant", clean_text, _now()),
        )
        await db.commit()

        # Apply graph actions to DB and emit events
        if actions:
            results = await graph_service.apply_actions(db, session_id, actions)
            for result in results:
                yield _sse({"type": "graph_action", "action": result})

        yield _sse({"type": "done", "message_id": mid})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )

@router.post("/sessions/{session_id}/plan/generate")
async def generate_plan(session_id: str, db: Connection = Depends(get_db)):
    async with db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)) as cur:
        session = await cur.fetchone()
    if not session:
        raise HTTPException(404, "Session not found")

    async with db.execute(
        "SELECT role, content FROM messages WHERE session_id=? ORDER BY created_at ASC",
        (session_id,),
    ) as cur:
        history = [dict(r) for r in await cur.fetchall()]

    messages = prompt_service.build_plan_messages(history)

    try:
        plan = await llm_service.complete("final_plan_generation", messages)
    except Exception as e:
        raise HTTPException(500, f"LLM error: {e}")

    # Remove GRAPH_ACTIONS from plan if any
    clean_plan, _ = prompt_service.parse_graph_actions(plan)

    await db.execute(
        "UPDATE sessions SET final_plan=? WHERE id=?",
        (clean_plan, session_id),
    )
    await db.commit()

    return {"plan": clean_plan}
