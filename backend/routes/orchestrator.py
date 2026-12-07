"""API routes for the Central Multi-Agent Orchestrator."""

from __future__ import annotations

from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.orchestrator.registry import default_registry
from backend.orchestrator.router import orchestrate_chat, reset_routing_state

router = APIRouter(prefix="/api/orchestrator", tags=["orchestrator"])


class OrchestratorChatRequest(BaseModel):
    session_id: str = "default"
    message: str
    mode: Literal["auto", "timetable", "placement"] = "auto"
    active_department_id: Optional[int] = None
    active_section_ids: List[int] = Field(default_factory=list)
    active_faculty_id: Optional[int] = None
    selected_session: Optional[Any] = None


@router.get("/agents")
def list_registered_agents(request: Request):
    perms = getattr(request.state, "permissions", None)
    return {"agents": default_registry.list_agents(user_permissions=perms)}


@router.post("/chat")
def orchestrator_chat_endpoint(
    payload: OrchestratorChatRequest,
    request: Request,
    timetable_db: Session = Depends(get_db),
):
    # Permissions and user_scope are strictly server-derived (never trusted from client headers)
    perms = getattr(request.state, "permissions", None)
    owner_scope = getattr(request.state, "user_scope", "local_dev")
    try:
        return orchestrate_chat(
            timetable_db=timetable_db,
            session_id=payload.session_id,
            message=payload.message,
            mode=payload.mode,
            user_permissions=perms,
            owner_scope=owner_scope,
            active_department_id=payload.active_department_id,
            active_section_ids=payload.active_section_ids,
            active_faculty_id=payload.active_faculty_id,
            selected_session=payload.selected_session,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/reset")
def orchestrator_reset(request: Request, session_id: str = "default"):
    owner_scope = getattr(request.state, "user_scope", "local_dev")
    try:
        reset_routing_state(session_id, owner_scope=owner_scope)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {"reset": True, "session_id": session_id}
