from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from backend.database import init_db
from backend.routers import projects, sessions, messages, graph, llm, export, config as config_router, team, meeting

_FRONTEND = Path(__file__).parent.parent / "frontend"

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield

app = FastAPI(title="Forge", lifespan=lifespan)

# API routes (registered before static mount so they take priority)
app.include_router(projects.router, prefix="/api")
app.include_router(sessions.router, prefix="/api")
app.include_router(messages.router, prefix="/api")
app.include_router(graph.router, prefix="/api")
app.include_router(llm.router, prefix="/api")
app.include_router(export.router, prefix="/api")
app.include_router(config_router.router, prefix="/api")
app.include_router(team.router, prefix="/api")
app.include_router(meeting.router, prefix="/api")

# Static frontend — serves index.html for all unmatched routes
app.mount("/", StaticFiles(directory=str(_FRONTEND), html=True), name="frontend")
