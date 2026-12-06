from datetime import datetime, timezone
import json
from typing import Any, Dict, List
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.orm import Session

from backend.agent.context import build_turn_context_prefix
from backend.agent.prompts import SYSTEM_PROMPT
from backend.agent.tools import ALL_AGENT_TOOLS
from backend.config import settings
from backend.models import ConversationMemory, Timetable
from backend.schemas import ChatRequest, ChatResponse, ToolExecutionSummary

_checkpointer = InMemorySaver()
_agent_cache: Dict[str, Any] = {"key": None, "agent": None}


def is_ai_configured() -> bool:
    return settings.is_ai_configured


def get_agent():
    provider = settings.active_llm_provider
    if provider == "openrouter":
        cache_key = f"openrouter:{settings.OPENROUTER_MODEL}:{settings.OPENROUTER_API_KEY}"
    elif provider == "gemini":
        cache_key = f"gemini:{settings.GEMINI_MODEL}:{settings.GOOGLE_API_KEY}"
    else:
        raise RuntimeError("No LLM provider API key configured.")

    if _agent_cache["agent"] is not None and _agent_cache["key"] == cache_key:
        return _agent_cache["agent"]

    if provider == "openrouter":
        llm = ChatOpenAI(
            model=settings.OPENROUTER_MODEL,
            api_key=settings.OPENROUTER_API_KEY,
            base_url=settings.OPENROUTER_BASE_URL,
            temperature=0.1,
            max_tokens=1536,
            timeout=45,
            max_retries=1,
            default_headers={
                "HTTP-Referer": "http://localhost:5173",
                "X-Title": "Chronos Academic Timetable System",
            },
        )
    else:
        llm = ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GOOGLE_API_KEY,
            temperature=0.1,
            timeout=45,
            max_retries=1,
        )

    agent = create_agent(
        model=llm,
        tools=ALL_AGENT_TOOLS,
        system_prompt=SYSTEM_PROMPT,
        checkpointer=_checkpointer,
    )
    _agent_cache["key"] = cache_key
    _agent_cache["agent"] = agent
    return agent


def _summarize_tool_output(tool_name: str, content: Any) -> tuple[str, str]:
    """Return (status, concise_summary) from a ToolMessage content."""
    text = content if isinstance(content, str) else json.dumps(content)
    status = "success"
    try:
        data = json.loads(text) if isinstance(text, str) else content
        if isinstance(data, dict):
            if data.get("success") is False or data.get("error"):
                status = "error"
            if tool_name in ("generate_timetable", "modify_timetable"):
                if data.get("success"):
                    return "success", f"Saved timetable v{data.get('version')} ({data.get('status')}, validation: {data.get('validation_status')})"
                return "error", f"Solver status: {data.get('status')} — {', '.join(data.get('conflicts', []))[:140]}"
            if tool_name == "validate_timetable":
                return status, f"Valid: {data.get('is_valid')}, violations: {data.get('violation_count', 0)}"
            if tool_name == "export_timetable" and data.get("success"):
                return "success", f"Prepared {data.get('filename')} ({data.get('file_size_bytes')} bytes)"
            if tool_name == "get_college_context":
                return "success", f"Loaded {len(data.get('sections', []))} sections, {len(data.get('rooms', []))} rooms"
            if tool_name == "get_faculty":
                return "success", f"Retrieved {data.get('count', 0)} faculty members"
            if tool_name == "get_subjects":
                return "success", f"Retrieved {len(data.get('subjects', []))} subjects, {len(data.get('teaching_assignments', []))} assignments"
            if tool_name == "get_timetable":
                if data.get("found"):
                    return "success", f"Loaded timetable v{data.get('version')} ({data.get('allocation_count')} sessions)"
                return "success", "No active timetable found"
            if tool_name == "assess_scheduling_context_tool":
                feas = data.get("preliminary_feasibility", {}).get("is_preliminary_feasible", True)
                return "success", f"Assessed context ({len(data.get('scope', {}).get('section_names', []))} batches, preliminary_feasible={feas})"
            if tool_name == "check_feasibility_tool":
                feas = data.get("is_preliminary_feasible", False)
                return ("success" if feas else "error"), f"Preliminary feasible: {feas} ({len(data.get('issues', []))} issues)"
            if tool_name == "update_faculty_availability":
                return ("success" if data.get("success") else "error"), f"Updated availability for {data.get('faculty')} on {data.get('day')}"
            if tool_name == "handle_faculty_unavailability":
                if data.get("success"):
                    return "success", f"Processed unavailability for {data.get('faculty')} on {data.get('day')}"
                return "error", f"Could not reschedule: {', '.join(data.get('conflicts', []))[:120]}"
    except Exception:
        pass
    return status, text[:140] + ("..." if len(text) > 140 else "")


def run_chat_turn(db: Session, req: ChatRequest) -> ChatResponse:
    if not is_ai_configured():
        return ChatResponse(
            conversation_id=req.conversation_id,
            reply="AI Assistant is unavailable because no API key (OPENROUTER_API_KEY or GOOGLE_API_KEY) is configured. You can still generate, inspect, validate, and export timetables manually from the UI.",
            error="AI API key not configured",
        )

    before_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    before_tt_id = before_tt.id if before_tt else None

    ctx_prefix = build_turn_context_prefix(
        db=db,
        active_department_id=req.active_department_id,
        active_section_ids=req.active_section_ids,
        active_faculty_id=req.active_faculty_id,
        selected_session=req.selected_session,
        conversation_id=req.conversation_id,
    )
    augmented_message = f"{ctx_prefix}\n\n[User Request]\n{req.message}"

    try:
        agent = get_agent()
        result = agent.invoke(
            {"messages": [{"role": "user", "content": augmented_message}]},
            config={
                "configurable": {"thread_id": req.conversation_id},
                "recursion_limit": max(4, int(settings.AGENT_MAX_ITERATIONS)),
            },
        )
    except Exception as exc:
        err_msg = str(exc)
        for secret in (settings.GOOGLE_API_KEY, settings.OPENROUTER_API_KEY):
            if secret and secret in err_msg:
                err_msg = err_msg.replace(secret, "[REDACTED]")
        return ChatResponse(
            conversation_id=req.conversation_id,
            reply="I encountered an error communicating with the AI service. Please check your configuration or try again.",
            error=err_msg[:300],
        )

    messages = result.get("messages", [])
    last_human_idx = 0
    for idx, m in enumerate(messages):
        if isinstance(m, HumanMessage):
            last_human_idx = idx
    turn_messages = messages[last_human_idx + 1 :]

    tool_executions: List[ToolExecutionSummary] = []
    final_reply = ""

    for m in turn_messages:
        if isinstance(m, ToolMessage):
            t_name = getattr(m, "name", None) or "tool"
            status, summary = _summarize_tool_output(t_name, m.content)
            tool_executions.append(
                ToolExecutionSummary(tool_name=t_name, status=status, summary=summary)
            )
        elif isinstance(m, AIMessage) and m.content:
            if isinstance(m.content, str):
                final_reply = m.content
            elif isinstance(m.content, list):
                parts = [
                    p.get("text", "") if isinstance(p, dict) else str(p)
                    for p in m.content
                ]
                final_reply = "\n".join(p for p in parts if p)

    db.expire_all()
    after_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    after_tt_id = after_tt.id if after_tt else None

    # Persist conversational & decision memory in SQLite (isolated by conversation_id)
    try:
        mem = db.query(ConversationMemory).filter(ConversationMemory.conversation_id == req.conversation_id).first()
        if not mem:
            mem = ConversationMemory(
                conversation_id=req.conversation_id,
                summary="",
                decision_state={},
                messages=[],
            )
            db.add(mem)
        hist = list(mem.messages or [])
        hist.append({"role": "user", "content": req.message[:500]})
        hist.append({"role": "assistant", "content": (final_reply or "Completed.")[:500]})
        max_hist = max(4, int(settings.AGENT_MAX_HISTORY_MESSAGES))
        mem.messages = hist[-max_hist:]
        dec = dict(mem.decision_state or {})
        if after_tt:
            dec["last_timetable_version"] = after_tt.version
            dec["last_generation_context"] = after_tt.generation_context or {}
        if tool_executions:
            dec["last_tools"] = [te.tool_name for te in tool_executions[-5:]]
        mem.decision_state = dec
        mem.summary = f"Last request: {req.message[:180]} | Tools: {', '.join(te.tool_name for te in tool_executions) or 'none'}"
        mem.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()

    return ChatResponse(
        conversation_id=req.conversation_id,
        reply=final_reply or "Completed.",
        tool_executions=tool_executions,
        timetable_changed=(after_tt_id is not None and after_tt_id != before_tt_id),
        timetable_id=after_tt.id if after_tt else None,
        timetable_version=after_tt.version if after_tt else None,
        validation_summary=after_tt.validation_report if after_tt else None,
        generation_context=after_tt.generation_context if after_tt else None,
    )
