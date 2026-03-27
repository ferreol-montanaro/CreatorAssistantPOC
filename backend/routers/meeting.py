"""Meeting router — POST /sessions/{id}/meeting/message → SSE stream."""
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.database import get_db_path
from backend.services import meeting_service

router = APIRouter()


class MeetingMessageRequest(BaseModel):
    message: str


@router.post("/sessions/{session_id}/meeting/message")
async def meeting_message(session_id: str, req: MeetingMessageRequest):
    if not req.message.strip():
        raise HTTPException(400, "Message cannot be empty")

    db_path = get_db_path()

    async def generate():
        async for event in meeting_service.stream_meeting(
            session_id, req.message, db_path
        ):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")
