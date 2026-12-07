"""API routes for the Central Multi-Agent Orchestrator."""

from __future__ import annotations

from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, Header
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
def list_registered_agents():
    return {"agents": default_registry.list_agents()}


@router.post("/chat")
def orchestrator_chat_endpoint(
    payload: OrchestratorChatRequest,
    x_agent_permissions: Optional[str] = Header(default=None),
    timetable_db: Session = Depends(get_db),
):
    perms = (
        [p.strip() for p in x_agent_permissions.split(",") if p.strip()]
        if x_agent_permissions is not None
        else None
    )
    return orchestrate_chat(
        timetable_db=timetable_db,
        session_id=payload.session_id,
        message=payload.message,
        mode=payload.mode,
        user_permissions=perms,
        active_department_id=payload.active_department_id,
        active_section_ids=payload.active_section_ids,
        active_faculty_id=payload.active_faculty_id,
        selected_session=payload.selected_session,
    )


@router.post("/reset")
def orchestrator_reset(session_id: str = "default"):
    reset_routing_state(session_id)
    return {"reset": True, "session_id": session_id}
