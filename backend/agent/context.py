from typing import Optional
from sqlalchemy.orm import Session

from backend.models import (
    AppContext,
    ConversationMemory,
    CustomConstraint,
    Department,
    Faculty,
    Meeting,
    Section,
    Timetable,
)
from backend.schemas import SelectedSessionContext


def build_turn_context_prefix(
    db: Session,
    active_department_id: Optional[int] = None,
    active_section_ids: Optional[list[int]] = None,
    active_faculty_id: Optional[int] = None,
    selected_session: Optional[SelectedSessionContext] = None,
    conversation_id: Optional[str] = None,
) -> str:
    """Build a concise, factual context block from SQLite + UI state + decision memory for the agent."""
    ctx = db.query(AppContext).first()
    dept_id = active_department_id or (ctx.active_department_id if ctx else None)
    sec_ids = active_section_ids if active_section_ids is not None else (ctx.active_section_ids if ctx else [])
    fac_id = active_faculty_id or (ctx.active_faculty_id if ctx else None)

    dept = db.query(Department).filter(Department.id == dept_id).first() if dept_id else None
    secs = db.query(Section).filter(Section.id.in_(sec_ids)).all() if sec_ids else []
    fac = db.query(Faculty).filter(Faculty.id == fac_id).first() if fac_id else None
    active_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    baseline_tt = db.query(Timetable).filter(Timetable.is_baseline_imported == True).first()
    sched_meetings = db.query(Meeting).filter(Meeting.status == "scheduled").count()
    recurring_constraints = (
        db.query(CustomConstraint)
        .filter(CustomConstraint.is_active == True, CustomConstraint.is_recurring == True)
        .count()
    )

    lines = [
        f"[Current Application Context (Timezone: Asia/Kolkata, ContextVersion: {ctx.context_version if ctx else 1})]"
    ]
    if dept:
        lines.append(f"- Active Department: {dept.code} ({dept.name}, id={dept.id})")
    if secs:
        sec_str = ", ".join(f"{s.name} (id={s.id}, Sem {s.semester}, {s.periods_per_day}p/day)" for s in secs)
        lines.append(f"- Active Batches/Sections: {sec_str}")
    if fac:
        lines.append(f"- Active Faculty Context: {fac.name} (id={fac.id})")
    if active_tt:
        gen_ctx = active_tt.generation_context or {}
        prof = gen_ctx.get("optimization_profile", "n/a")
        mode = gen_ctx.get("generation_mode", "n/a")
        lines.append(
            f"- Active Timetable: id={active_tt.id}, version=v{active_tt.version}, "
            f"status={active_tt.status}, baseline={active_tt.is_baseline_imported}, "
            f"mode={mode}, profile={prof}, validation={active_tt.validation_status}"
        )
    if baseline_tt:
        lines.append(
            f"- Historical Baseline Reference: id={baseline_tt.id}, version=v{baseline_tt.version} (non-mandatory)"
        )
    lines.append(f"- Active Recurring Constraints: {recurring_constraints} | Scheduled Meetings: {sched_meetings}")

    if selected_session:
        lines.append(
            f"- User Selected Session in UI: section={selected_session.section_name} (id={selected_session.section_id}), "
            f"subject={selected_session.subject_code} (id={selected_session.subject_id}), "
            f"faculty={selected_session.faculty_name} (id={selected_session.faculty_id}), "
            f"room={selected_session.room_name} (id={selected_session.room_id}), "
            f"day={selected_session.day}, period=P{selected_session.start_period} (dur={selected_session.duration})"
        )

    if conversation_id:
        mem = db.query(ConversationMemory).filter(ConversationMemory.conversation_id == conversation_id).first()
        if mem and (mem.summary or mem.decision_state):
            if mem.decision_state:
                lines.append(f"- Conversation Decision State: {mem.decision_state}")
            if mem.summary:
                lines.append(f"- Prior Conversation Summary: {mem.summary[:400]}")

    return "\n".join(lines)
