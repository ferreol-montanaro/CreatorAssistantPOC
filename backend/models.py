from pydantic import BaseModel
from typing import Optional, Any

# --- Projects ---

class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = None

class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None

# --- Sessions ---

class SessionCreate(BaseModel):
    pass  # project_id comes from path param

# --- Messages ---

class MessageCreate(BaseModel):
    role: str
    content: str

# --- Graph Nodes ---

class NodeCreate(BaseModel):
    type: str           # idea | technology | task | decision
    label: str
    data: Optional[dict] = None
    x: float = 0.0
    y: float = 0.0
    created_by: str = "user"

class NodeUpdate(BaseModel):
    label: Optional[str] = None
    data: Optional[dict] = None
    x: Optional[float] = None
    y: Optional[float] = None
    type: Optional[str] = None

# --- Graph Edges ---

class EdgeCreate(BaseModel):
    source_id: str
    target_id: str
    type: str           # depends_on | related_to | parent_child | implements
    label: Optional[str] = None

# --- LLM ---

class StreamRequest(BaseModel):
    user_message: str

class PlanGenerateRequest(BaseModel):
    pass  # uses session history

# --- Team / Pi Agents ---

class TeamStartRequest(BaseModel):
    pass  # uses session's final_plan

class SteerRequest(BaseModel):
    message: str

# --- Config ---

class ConfigUpdate(BaseModel):
    primary_model: Optional[str] = None
    secondary_model: Optional[str] = None
    primary_api_key: Optional[str] = None
    secondary_api_key: Optional[str] = None
    github_token: Optional[str] = None
