import yaml
from pathlib import Path
from fastapi import APIRouter, HTTPException
from backend.models import ConfigUpdate
from backend.services import llm_service

router = APIRouter(tags=["config"])
_ROOT = Path(__file__).parent.parent.parent

@router.get("/config")
async def get_config():
    with open(_ROOT / "config.yaml") as f:
        cfg = yaml.safe_load(f)
    # Never expose API keys
    cfg["llm"]["primary"].pop("api_key", None)
    cfg["llm"]["secondary"].pop("api_key", None)
    cfg["github"].pop("token", None)
    return cfg

@router.patch("/config")
async def update_config(body: ConfigUpdate):
    with open(_ROOT / "config.yaml") as f:
        cfg = yaml.safe_load(f)

    if body.primary_model:
        cfg["llm"]["primary"]["model"] = body.primary_model
    if body.secondary_model:
        cfg["llm"]["secondary"]["model"] = body.secondary_model
    if body.primary_api_key:
        cfg["llm"]["primary"]["api_key"] = body.primary_api_key
    if body.secondary_api_key:
        cfg["llm"]["secondary"]["api_key"] = body.secondary_api_key
    if body.github_token:
        cfg["github"]["token"] = body.github_token

    with open(_ROOT / "config.yaml", "w") as f:
        yaml.dump(cfg, f, allow_unicode=True)

    llm_service.reload_config()
    return {"status": "updated"}
