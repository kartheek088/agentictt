"""Central Supervisor Orchestrator for routing and bounded multi-agent coordination."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Literal, Optional

from sqlalchemy.orm import Session

from backend.agent.orchestrator import run_chat_turn
from backend.config import settings
from backend.orchestrator.registry import AgentRegistry, default_registry
from backend.placement.agent import run_placement_chat_turn
from backend.placement.database import PlacementSessionLocal
from backend.schemas import ChatRequest

OrchestratorMode = Literal["auto", "timetable", "placement"]

# Lightweight routing session state (isolated from domain contexts)
_ROUTING_SESSIONS: Dict[str, Dict[str, Any]] = {}

_TIMETABLE_CONCEPTS = (
    "timetable", "schedule", "period", "slot", "faculty workload", "meeting",
    "classroom", "lab", "laboratory", "room", "subject", "monday", "tuesday",
    "wednesday", "thursday", "friday", "sem iii", "sem v", "sem vii", "clash",
    "unavailable", "reschedule", "repair",
)
_PLACEMENT_CONCEPTS = (
    "placement", "student", "students", "cgpa", "arrear", "arrears", "percentage",
    "resume", "github", "linkedin", "company", "jd", "job description", "ctc",
    "lpa", "package", "upgrade", "offer", "offers", "unplaced", "placed",
    "shortlist", "internship", "stipend", "hiring", "recruit",
)


def _get_routing_state(session_id: str, owner_scope: str = "local_dev") -> Dict[str, Any]:
    if len(_ROUTING_SESSIONS) > 1000:
        _ROUTING_SESSIONS.clear()
    existing = _ROUTING_SESSIONS.get(session_id)
    if existing:
        if existing.get("owner_scope") and owner_scope and existing["owner_scope"] != owner_scope:
            raise PermissionError("Access denied: routing session belongs to another user.")
        return existing
    _ROUTING_SESSIONS[session_id] = {"last_agent": None, "turns": 0, "owner_scope": owner_scope}
    return _ROUTING_SESSIONS[session_id]


def reset_routing_state(session_id: str, owner_scope: str = "local_dev") -> None:
    existing = _ROUTING_SESSIONS.get(session_id)
    if existing and existing.get("owner_scope") and owner_scope and existing["owner_scope"] != owner_scope:
        raise PermissionError("Access denied: cannot reset another user's session.")
    _ROUTING_SESSIONS.pop(session_id, None)


def _deterministic_intent(message: str, last_agent: Optional[str]) -> Dict[str, Any]:
    low = (message or "").strip().lower()
    tt_hits = sum(1 for c in _TIMETABLE_CONCEPTS if re.search(r"\b" + re.escape(c) + r"\b", low))
    pl_hits = sum(1 for c in _PLACEMENT_CONCEPTS if re.search(r"\b" + re.escape(c) + r"\b", low))

    has_student_retrieval = any(w in low for w in ("student", "students", "eligible", "cgpa", "arrear", "resume", "shortlist", "offer", "ctc", "lpa"))
    has_slot_scheduling = any(w in low for w in ("slot", "timetable", "schedule", "free room", "available room", "meeting"))

    if tt_hits > 0 and pl_hits > 0:
        # Only cross-domain when BOTH student retrieval AND timetable slot scheduling are explicitly requested
        if has_student_retrieval and has_slot_scheduling:
            return {"target": "cross_domain", "reason": "Request spans both placement student eligibility and timetable slot availability."}
        # e.g. "Find a free slot for placement training" -> timetable only (no student DB needed)
        if has_slot_scheduling and not has_student_retrieval:
            return {"target": "timetable", "reason": "Scheduling/slot availability request handled by Timetable Agent."}
        return {
            "target": "placement" if pl_hits > tt_hits else "timetable",
            "reason": "Determined primary domain from request concepts.",
        }
    if pl_hits > 0:
        return {"target": "placement", "reason": "Matched placement/student/company capabilities."}
    if tt_hits > 0:
        return {"target": "timetable", "reason": "Matched timetable/scheduling/faculty capabilities."}

    # Follow-up preservation when unambiguous
    if last_agent and any(w in low for w in ("only ", "exclude ", "add ", "export", "also ", "them", "that", "filter", "sort")):
        return {"target": last_agent, "reason": f"Follow-up continuation for active {last_agent} context."}

    return {"target": "ambiguous", "reason": "Intent does not clearly specify Timetable or Placement."}


def _classify_intent(
    message: str,
    last_agent: Optional[str],
    registry: AgentRegistry,
) -> Dict[str, Any]:
    """Use structured LLM classification when available, with deterministic capability fallback."""
    det = _deterministic_intent(message, last_agent)
    if det["target"] != "ambiguous" or not settings.is_ai_configured:
        return det

    # Structured LLM routing only on ambiguous cases (never sends institutional data)
    try:
        agents_desc = json.dumps(
            [{"id": a["agent_id"], "description": a["description"]} for a in registry.list_agents()]
        )
        prompt = (
            f"Registered agents: {agents_desc}\n"
            f"Previous active agent: {last_agent or 'none'}\n"
            f"User message: {message[:400]}\n"
            'Respond ONLY with JSON: {"target": "timetable"|"placement"|"cross_domain"|"ambiguous", "reason": "..."}'
        )
        if settings.active_llm_provider == "openrouter":
            from langchain_openai import ChatOpenAI

            llm = ChatOpenAI(
                model=settings.OPENROUTER_MODEL,
                api_key=settings.OPENROUTER_API_KEY,
                base_url=settings.OPENROUTER_BASE_URL,
                temperature=0.0,
                max_tokens=120,
                timeout=15,
            )
        else:
            from langchain_google_genai import ChatGoogleGenerativeAI

            llm = ChatGoogleGenerativeAI(
                model=settings.GEMINI_MODEL,
                google_api_key=settings.GOOGLE_API_KEY,
                temperature=0.0,
                timeout=15,
            )
        resp = llm.invoke(prompt)
        raw = resp.content if isinstance(resp.content, str) else str(resp.content)
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            parsed = json.loads(m.group(0))
            if parsed.get("target") in ("timetable", "placement", "cross_domain", "ambiguous"):
                return {"target": parsed["target"], "reason": str(parsed.get("reason") or "LLM intent classification")}
    except Exception:
        pass
    return det


def orchestrate_chat(
    *,
    timetable_db: Session,
    session_id: str,
    message: str,
    mode: OrchestratorMode = "auto",
    user_permissions: Optional[List[str]] = None,
    owner_scope: str = "local_dev",
    active_department_id: Optional[int] = None,
    active_section_ids: Optional[List[int]] = None,
    active_faculty_id: Optional[int] = None,
    selected_session: Optional[Any] = None,
    registry: AgentRegistry = default_registry,
    allow_synthetic: bool = False,
) -> Dict[str, Any]:
    """Central supervisor routing with domain authorization, fault isolation, and bounded execution."""
    state = _get_routing_state(session_id, owner_scope=owner_scope)
    state["turns"] += 1

    intent = _classify_intent(message, state.get("last_agent"), registry)
    target = intent["target"]

    # Explicit mode handling + mismatch detection
    if mode in ("timetable", "placement"):
        if target in ("timetable", "placement") and target != mode:
            other_spec = registry.get(target)
            cur_spec = registry.get(mode)
            return {
                "session_id": session_id,
                "mode": mode,
                "handled_by_agent": "orchestrator",
                "handled_by_name": "Central Orchestrator",
                "routing_reason": f"Mode mismatch: '{mode}' selected but request appears to belong to '{target}'.",
                "reply": (
                    f"You currently have **{cur_spec.name if cur_spec else mode}** selected, "
                    f"but this request belongs to **{other_spec.name if other_spec else target}**. "
                    f"Switch the selector to **Auto** or **{other_spec.name if other_spec else target}** to proceed."
                ),
                "tool_executions": [],
                "clarification_needed": True,
                "suggested_agent": target,
            }
        target = mode
        intent["reason"] = f"Explicitly routed to {mode} mode."

    # Ambiguity clarification (never guesses or runs unrelated agents)
    if target == "ambiguous":
        return {
            "session_id": session_id,
            "mode": mode,
            "handled_by_agent": "orchestrator",
            "handled_by_name": "Central Orchestrator",
            "routing_reason": intent["reason"],
            "reply": (
                "Could you clarify whether this request is for the **Timetable Agent** "
                "(class schedules, faculty workload, rooms, meetings) or the **Placement Agent** "
                "(student eligibility, resumes, company JDs, offers, exports)?"
            ),
            "tool_executions": [],
            "clarification_needed": True,
        }

    # Bounded cross-domain coordination (Placement summary -> Timetable slot check, no DB sharing)
    if target == "cross_domain":
        for req_agent in ("placement", "timetable"):
            if not registry.is_authorized(req_agent, user_permissions):
                return {
                    "session_id": session_id,
                    "mode": mode,
                    "handled_by_agent": "orchestrator",
                    "handled_by_name": "Central Orchestrator",
                    "routing_reason": f"Authorization denied for '{req_agent}'.",
                    "reply": f"Access denied: your permissions do not include the **{req_agent}** domain.",
                    "tool_executions": [],
                    "error": f"unauthorized:{req_agent}",
                }
        pl_spec = registry.get("placement")
        tt_spec = registry.get("timetable")
        pl_ok, pl_note = pl_spec.availability_fn() if (pl_spec and pl_spec.availability_fn) else (True, "ready")
        if not pl_ok:
            return {
                "session_id": session_id,
                "mode": mode,
                "handled_by_agent": "orchestrator",
                "handled_by_name": "Central Orchestrator",
                "routing_reason": "Placement agent unavailable for cross-domain step.",
                "reply": f"Placement Agent is unavailable ({pl_note}). Timetable Agent remains operational.",
                "tool_executions": [],
                "error": pl_note,
            }

        pl_db = PlacementSessionLocal()
        try:
            pl_res = run_placement_chat_turn(
                pl_db,
                session_id=session_id,
                message=message,
                owner_scope=owner_scope,
                active_department_id=active_department_id,
                active_section_ids=active_section_ids,
                allow_synthetic=allow_synthetic,
            )
        finally:
            pl_db.close()

        matched_cnt = len((pl_res.get("dataset") or {}).get("rows") or [])
        tt_prompt = (
            f"Coordinated scheduling check: Placement Agent identified {matched_cnt} eligible student(s). "
            f"Find available scheduling/meeting slots matching this request without modifying any timetable: {message}"
        )
        tt_res = run_chat_turn(
            timetable_db,
            ChatRequest(
                conversation_id=f"orch-tt-{session_id}",
                message=tt_prompt,
                active_department_id=active_department_id,
                active_section_ids=active_section_ids or [],
                active_faculty_id=active_faculty_id,
                selected_session=selected_session,
            ),
        )
        state["last_agent"] = "placement"
        return {
            "session_id": session_id,
            "mode": mode,
            "handled_by_agent": "cross_domain",
            "handled_by_name": f"{pl_spec.name if pl_spec else 'Placement'} + {tt_spec.name if tt_spec else 'Timetable'}",
            "routing_reason": intent["reason"],
            "reply": f"### Placement Result ({matched_cnt} eligible)\n{pl_res.get('reply', '')}\n\n### Timetable Slot Availability\n{tt_res.reply}",
            "tool_executions": (pl_res.get("tool_executions") or []) + [t.model_dump() for t in tt_res.tool_executions],
            "placement_dataset": pl_res.get("dataset"),
            "timetable_changed": tt_res.timetable_changed,
        }

    # Single-agent delegation
    if not registry.is_authorized(target, user_permissions):
        return {
            "session_id": session_id,
            "mode": mode,
            "handled_by_agent": "orchestrator",
            "handled_by_name": "Central Orchestrator",
            "routing_reason": f"Authorization denied for '{target}'.",
            "reply": f"Access denied: your permissions do not allow invoking the **{target}** agent.",
            "tool_executions": [],
            "error": f"unauthorized:{target}",
        }

    spec = registry.get(target)
    if not spec:
        return {
            "session_id": session_id,
            "mode": mode,
            "handled_by_agent": "orchestrator",
            "handled_by_name": "Central Orchestrator",
            "routing_reason": f"Unknown agent '{target}'.",
            "reply": f"Agent '{target}' is not registered.",
            "tool_executions": [],
            "error": f"unknown_agent:{target}",
        }

    available, status_note = spec.availability_fn() if spec.availability_fn else (True, "ready")
    if not available:
        return {
            "session_id": session_id,
            "mode": mode,
            "handled_by_agent": spec.agent_id,
            "handled_by_name": spec.name,
            "routing_reason": intent["reason"],
            "reply": f"**{spec.name}** is currently unavailable: {status_note}",
            "tool_executions": [],
            "error": status_note,
        }

    state["last_agent"] = target

    if target == "timetable":
        tt_res = run_chat_turn(
            timetable_db,
            ChatRequest(
                conversation_id=f"tt-{session_id}",
                message=message,
                active_department_id=active_department_id,
                active_section_ids=active_section_ids or [],
                active_faculty_id=active_faculty_id,
                selected_session=selected_session,
            ),
        )
        return {
            "session_id": session_id,
            "mode": mode,
            "handled_by_agent": "timetable",
            "handled_by_name": spec.name,
            "routing_reason": intent["reason"],
            "reply": tt_res.reply,
            "tool_executions": [t.model_dump() for t in tt_res.tool_executions],
            "timetable_changed": tt_res.timetable_changed,
            "timetable_id": tt_res.timetable_id,
            "timetable_version": tt_res.timetable_version,
            "error": tt_res.error,
        }

    # target == "placement"
    pl_db = PlacementSessionLocal()
    try:
        pl_res = run_placement_chat_turn(
            pl_db,
            session_id=session_id,
            message=message,
            owner_scope=owner_scope,
            active_department_id=active_department_id,
            active_section_ids=active_section_ids,
            allow_synthetic=allow_synthetic,
        )
    finally:
        pl_db.close()

    return {
        "session_id": session_id,
        "mode": mode,
        "handled_by_agent": "placement",
        "handled_by_name": spec.name,
        "routing_reason": intent["reason"],
        "reply": pl_res.get("reply", ""),
        "tool_executions": pl_res.get("tool_executions") or [],
        "placement_dataset": pl_res.get("dataset"),
        "error": pl_res.get("error"),
    }
