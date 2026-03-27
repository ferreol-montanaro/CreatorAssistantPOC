import aiosqlite
import yaml
from pathlib import Path

_ROOT = Path(__file__).parent.parent

def _load_config():
    with open(_ROOT / "config.yaml") as f:
        return yaml.safe_load(f)

def get_db_path() -> str:
    return str(_ROOT / _load_config()["app"]["db_path"])

async def get_db():
    db = await aiosqlite.connect(get_db_path())
    db.row_factory = aiosqlite.Row
    try:
        yield db
    finally:
        await db.close()

async def init_db():
    async with aiosqlite.connect(get_db_path()) as db:
        await db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;

            CREATE TABLE IF NOT EXISTS projects (
                id          TEXT PRIMARY KEY,
                name        TEXT NOT NULL,
                description TEXT,
                github_repo_url TEXT,
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id           TEXT PRIMARY KEY,
                project_id   TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                status       TEXT NOT NULL DEFAULT 'active',
                final_plan   TEXT,
                created_at   TEXT NOT NULL,
                completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS messages (
                id         TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                role       TEXT NOT NULL,
                content    TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS graph_nodes (
                id         TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                type       TEXT NOT NULL,
                label      TEXT NOT NULL,
                data       TEXT,
                x          REAL NOT NULL DEFAULT 0,
                y          REAL NOT NULL DEFAULT 0,
                created_by TEXT NOT NULL DEFAULT 'ai',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS graph_edges (
                id         TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                source_id  TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
                target_id  TEXT NOT NULL REFERENCES graph_nodes(id) ON DELETE CASCADE,
                type       TEXT NOT NULL,
                label      TEXT,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_nodes_session    ON graph_nodes(session_id);
            CREATE INDEX IF NOT EXISTS idx_edges_session    ON graph_edges(session_id);
            CREATE INDEX IF NOT EXISTS idx_edges_source     ON graph_edges(source_id);
            CREATE INDEX IF NOT EXISTS idx_edges_target     ON graph_edges(target_id);

            -- V4: Pi R&D team tables
            CREATE TABLE IF NOT EXISTS team_runs (
                id           TEXT PRIMARY KEY,
                session_id   TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                project_id   TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                workspace    TEXT NOT NULL,
                status       TEXT NOT NULL DEFAULT 'pending',
                plan         TEXT,
                summary      TEXT,
                created_at   TEXT NOT NULL,
                completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS agent_runs (
                id           TEXT PRIMARY KEY,
                team_run_id  TEXT NOT NULL REFERENCES team_runs(id) ON DELETE CASCADE,
                role         TEXT NOT NULL,
                status       TEXT NOT NULL DEFAULT 'pending',
                task         TEXT,
                output       TEXT,
                depends_on   TEXT NOT NULL DEFAULT '[]',
                started_at   TEXT,
                completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS agent_logs (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
                type         TEXT NOT NULL,
                content      TEXT NOT NULL,
                created_at   TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_team_runs_session  ON team_runs(session_id);
            CREATE INDEX IF NOT EXISTS idx_agent_runs_team    ON agent_runs(team_run_id);
            CREATE INDEX IF NOT EXISTS idx_agent_logs_run     ON agent_logs(agent_run_id, id);
        """)
        await db.commit()
