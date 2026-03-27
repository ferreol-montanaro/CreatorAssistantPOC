"""GitHub integration — create repos and push plan files via API."""
import base64
import json
import yaml
from pathlib import Path
import httpx

_ROOT = Path(__file__).parent.parent.parent

def _cfg():
    with open(_ROOT / "config.yaml") as f:
        return yaml.safe_load(f)

def _headers() -> dict:
    token = _cfg()["github"]["token"]
    if not token:
        raise ValueError("GitHub token not configured in config.yaml")
    return {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

async def create_repo(project_name: str) -> str:
    """Create a private GitHub repo. Returns the repo URL."""
    cfg = _cfg()
    visibility = cfg["github"].get("default_visibility", "private")
    slug = project_name.lower().replace(" ", "-").replace("_", "-")

    async with httpx.AsyncClient() as client:
        r = await client.post(
            "https://api.github.com/user/repos",
            headers=_headers(),
            json={
                "name": f"forge-{slug}",
                "private": visibility == "private",
                "description": f"Forge project: {project_name}",
                "auto_init": True,
            },
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
    return data["html_url"]

async def push_plan(repo_url: str, session_data: dict) -> str:
    """Push plan files to the repo. Returns the commit SHA."""
    # Extract owner/repo from URL
    parts = repo_url.rstrip("/").split("/")
    owner, repo = parts[-2], parts[-1]

    plan_md = session_data["session"].get("final_plan", "# Plan not yet generated")
    graph_json = json.dumps(session_data["graph"], indent=2, ensure_ascii=False)
    session_json = json.dumps(session_data, indent=2, ensure_ascii=False, default=str)

    files = {
        "plan.md": plan_md,
        "graph.json": graph_json,
        "session.json": session_json,
    }

    async with httpx.AsyncClient() as client:
        for filename, content in files.items():
            encoded = base64.b64encode(content.encode()).decode()
            # Check if file exists to get its SHA (needed for updates)
            sha = await _get_file_sha(client, owner, repo, filename)
            payload = {
                "message": f"forge: update {filename}",
                "content": encoded,
            }
            if sha:
                payload["sha"] = sha
            r = await client.put(
                f"https://api.github.com/repos/{owner}/{repo}/contents/{filename}",
                headers=_headers(),
                json=payload,
                timeout=15,
            )
            r.raise_for_status()
            commit_sha = r.json()["commit"]["sha"]

    return commit_sha

async def _get_file_sha(client: httpx.AsyncClient, owner: str, repo: str, filename: str) -> str | None:
    r = await client.get(
        f"https://api.github.com/repos/{owner}/{repo}/contents/{filename}",
        headers=_headers(),
        timeout=10,
    )
    if r.status_code == 200:
        return r.json().get("sha")
    return None
