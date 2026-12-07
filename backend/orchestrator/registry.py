"""Lightweight Agent Registry for the multi-agent institutional assistant."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional


@dataclass
class AgentSpec:
    agent_id: str
    name: str
    description: str
    capabilities: List[str]
    operations: List[str]
    required_permissions: List[str]
    supported_input_types: List[str]
    context_requirements: List[str]
    availability_fn: Optional[Callable[[], tuple[bool, str]]] = None


class AgentRegistry:
    """Central registry of specialized institutional agents."""

    def __init__(self) -> None:
        self._agents: Dict[str, AgentSpec] = {}

    def register(self, spec: AgentSpec) -> None:
        self._agents[spec.agent_id] = spec

    def get(self, agent_id: str) -> Optional[AgentSpec]:
        return self._agents.get(agent_id)

    def list_agents(self, user_permissions: Optional[List[str]] = None) -> List[Dict[str, object]]:
        from backend.config import settings

        out: List[Dict[str, object]] = []
        for spec in self._agents.values():
            available, status_note = (spec.availability_fn() if spec.availability_fn else (True, "ready"))
            authorized = self.is_authorized(spec.agent_id, user_permissions)
            if not available:
                op_status = "disabled" if "disabled" in status_note.lower() else "database_unavailable"
            elif not authorized:
                op_status = "unauthorized"
                status_note = "Insufficient permissions"
            elif not settings.is_ai_configured:
                op_status = "ai_unavailable"
                status_note = "Deterministic mode (AI key not configured)"
            else:
                op_status = "ready"
            out.append({
                "agent_id": spec.agent_id,
                "name": spec.name,
                "description": spec.description,
                "capabilities": spec.capabilities,
                "operations": spec.operations,
                "required_permissions": spec.required_permissions,
                "supported_input_types": spec.supported_input_types,
                "available": available and authorized,
                "authorized": authorized,
                "ai_configured": settings.is_ai_configured,
                "operational_status": op_status,
                "status_note": status_note,
            })
        return out

    def is_authorized(self, agent_id: str, user_permissions: Optional[List[str]]) -> bool:
        spec = self.get(agent_id)
        if not spec:
            return False
        if user_permissions is None:
            return True
        perms = {p.strip().lower() for p in user_permissions}
        return all(req.lower() in perms for req in spec.required_permissions)


def build_default_registry() -> AgentRegistry:
    from backend.config import settings
    from backend.placement.database import check_placement_db_health

    def _timetable_avail() -> tuple[bool, str]:
        return True, "ready"

    def _placement_avail() -> tuple[bool, str]:
        if not settings.PLACEMENT_AGENT_ENABLED:
            return False, "Placement Agent is disabled by configuration (PLACEMENT_AGENT_ENABLED=false)."
        db_status = check_placement_db_health()
        if db_status != "connected":
            return False, "Placement database is currently unavailable."
        return True, "ready"

    reg = AgentRegistry()
    reg.register(
        AgentSpec(
            agent_id="timetable",
            name="Timetable Agent",
            description="Handles academic timetable generation, CP-SAT scheduling, faculty workload, meetings, rooms, and scheduling constraints.",
            capabilities=[
                "timetable_generation",
                "conflict_detection_and_repair",
                "faculty_workload_and_availability",
                "meeting_slot_finder",
                "scheduling_constraints",
                "college_excel_export",
            ],
            operations=["generate", "modify", "validate", "query_schedule", "find_meeting_slots", "export"],
            required_permissions=["timetable"],
            supported_input_types=["text"],
            context_requirements=["active_department_id", "active_section_ids", "active_faculty_id"],
            availability_fn=_timetable_avail,
        )
    )
    reg.register(
        AgentSpec(
            agent_id="placement",
            name="Placement Agent",
            description="Handles student placement records, dynamic eligibility filtering, resume/GitHub/LinkedIn evidence, company JDs/WhatsApp messages, offers, package upgrades, and Excel/CSV dataset exports.",
            capabilities=[
                "student_academic_filtering",
                "resume_and_project_evidence",
                "company_jd_and_message_analysis",
                "placement_offers_and_package_upgrades",
                "dynamic_classification",
                "placement_dataset_export",
            ],
            operations=["query_students", "analyze_jd", "evaluate_offers", "classify", "validate", "export"],
            required_permissions=["placement"],
            supported_input_types=["text", "pdf", "docx", "csv", "xlsx", "image"],
            context_requirements=["session_id", "active_department_id"],
            availability_fn=_placement_avail,
        )
    )
    return reg


default_registry = build_default_registry()
