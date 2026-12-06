from typing import Any, Dict, List, Optional
from langchain_core.tools import tool

from backend.database import SessionLocal
from backend.models import (
    AcademicConfig,
    AppContext,
    CustomConstraint,
    DataDiscrepancy,
    Department,
    Faculty,
    Meeting,
    Room,
    Section,
    Subject,
    TeachingAssignment,
    Timetable,
)
from backend.scheduler.constraints import ConstraintData
from backend.scheduler.feasibility import check_scheduling_feasibility
from backend.scheduler.repair import (
    analyze_faculty_workload,
    compare_timetable_versions,
    find_available_slots_for_query,
    find_common_meeting_slots,
    find_meeting_conflicts_with_timetable,
)
from backend.scheduler.validator import validate_timetable_model
from backend.schemas import (
    CustomConstraintCreate,
    MeetingCreate,
    MeetingUpdate,
    SUPPORTED_CONSTRAINT_TYPES,
)
from backend.services.context_service import assess_scheduling_context
from backend.services.export_service import export_timetable_to_excel
from backend.services.mutation_service import (
    cancel_meeting_tx,
    create_constraint_tx,
    create_meeting_tx,
    delete_constraint_tx,
    update_meeting_tx,
)
from backend.services.timetable_service import generate_and_save_timetable


@tool
def assess_scheduling_context_tool(
    operation: str = "assess",
    section_ids: Optional[List[int]] = None,
    faculty_ids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Assess current academic context: verified facts, historical baseline (non-mandatory), active constraints, meetings, faculty workloads, assumptions, missing info, preliminary feasibility, and recommended strategy."""
    db = SessionLocal()
    try:
        return assess_scheduling_context(
            db=db,
            operation=operation,
            section_ids=section_ids,
            faculty_ids=faculty_ids,
        )
    finally:
        db.close()


@tool
def check_feasibility_tool(section_ids: Optional[List[int]] = None) -> Dict[str, Any]:
    """Run lightweight deterministic feasibility checks (faculty capacity, section slots, room compatibility, contradictory constraints) before solving."""
    db = SessionLocal()
    try:
        return check_scheduling_feasibility(db=db, section_ids=section_ids)
    finally:
        db.close()


@tool
def get_college_context() -> Dict[str, Any]:
    """Retrieve departments, academic batches/sections, rooms, academic configuration, active constraints, meetings, and active/baseline timetable info."""
    db = SessionLocal()
    try:
        depts = [{"id": d.id, "code": d.code, "name": d.name} for d in db.query(Department).all()]
        secs = [
            {
                "id": s.id,
                "name": s.name,
                "batch": s.batch,
                "semester": s.semester,
                "academic_year": s.academic_year,
                "periods_per_day": s.periods_per_day,
                "class_advisor": s.class_advisor,
            }
            for s in db.query(Section).order_by(Section.semester).all()
        ]
        rooms = [
            {"id": r.id, "name": r.name, "type": r.room_type, "capacity": r.capacity, "is_assumed": r.is_assumed}
            for r in db.query(Room).order_by(Room.id).all()
        ]
        cfg = db.query(AcademicConfig).first()
        ctx = db.query(AppContext).first()
        active_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
        baseline_tt = db.query(Timetable).filter(Timetable.is_baseline_imported == True).first()
        constraints = [
            {
                "id": c.id,
                "type": c.constraint_type,
                "hardness": c.hardness,
                "day": c.day,
                "periods": c.periods,
                "is_recurring": c.is_recurring,
                "description": c.description,
            }
            for c in db.query(CustomConstraint).filter(CustomConstraint.is_active == True).all()
        ]
        meetings = [
            {"id": m.id, "title": m.title, "day": m.day, "start_period": m.start_period, "duration_periods": m.duration_periods, "status": m.status}
            for m in db.query(Meeting).filter(Meeting.status == "scheduled").all()
        ]
        return {
            "college": cfg.college_name if cfg else "Velammal Engineering College",
            "academic_year": cfg.academic_year_label if cfg else "2026-2027",
            "term": cfg.term if cfg else "Odd",
            "departments": depts,
            "sections": secs,
            "rooms": rooms,
            "working_days": cfg.working_days if cfg else [],
            "period_timings": cfg.period_timings if cfg else [],
            "active_section_ids": ctx.active_section_ids if ctx else [],
            "active_timetable": (
                {"id": active_tt.id, "version": active_tt.version, "status": active_tt.status, "is_baseline": active_tt.is_baseline_imported, "validation_status": active_tt.validation_status}
                if active_tt
                else None
            ),
            "baseline_timetable_id": baseline_tt.id if baseline_tt else None,
            "active_constraints": constraints,
            "scheduled_meetings": meetings,
        }
    finally:
        db.close()


@tool
def get_faculty(name_filter: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve registered faculty members, designation, responsibilities, workload policies, eligible subjects, and external commitments."""
    db = SessionLocal()
    try:
        q = db.query(Faculty).order_by(Faculty.id)
        if name_filter:
            q = q.filter(Faculty.name.ilike(f"%{name_filter}%"))
        items = [
            {
                "id": f.id,
                "name": f.name,
                "designation": f.designation,
                "is_hod": f.is_hod,
                "declared_workload_hours": f.declared_workload_hours,
                "max_periods_per_day": f.max_periods_per_day,
                "max_periods_per_week": f.max_periods_per_week,
                "max_consecutive_theory": f.max_consecutive_theory,
                "responsibilities": f.responsibilities,
                "external_commitments": f.external_commitments,
                "eligible_subjects": [{"id": s.id, "code": s.code, "short_code": s.short_code, "name": s.name} for s in f.eligible_subjects],
            }
            for f in q.all()
        ]
        return {"count": len(items), "faculty": items}
    finally:
        db.close()


@tool
def get_faculty_timetable(
    faculty_id: Optional[int] = None,
    faculty_name: Optional[str] = None,
    timetable_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Retrieve the complete consolidated timetable for a faculty member across all three semesters (III, V, VII) and scheduled meetings."""
    db = SessionLocal()
    try:
        fac = None
        if faculty_id is not None:
            fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
        elif faculty_name:
            fac = db.query(Faculty).filter(Faculty.name.ilike(f"%{faculty_name}%")).first()
        if not fac:
            return {"found": False, "error": "Faculty not found."}

        tt = db.query(Timetable).filter(Timetable.id == timetable_id).first() if timetable_id else db.query(Timetable).filter(Timetable.is_active == True).first()
        if not tt:
            return {"found": False, "error": "No active timetable found."}

        sessions = [
            {
                "day": a.day,
                "start_period": a.start_period,
                "duration": a.duration,
                "section": a.section.name if a.section else a.section_id,
                "semester": a.section.semester if a.section else None,
                "subject_code": a.subject.code if a.subject else a.subject_id,
                "short_code": a.subject.short_code if a.subject else "",
                "subject_name": a.subject.name if a.subject else "",
                "subject_type": a.subject.subject_type if a.subject else "theory",
                "subgroup": a.subgroup or "ALL",
                "room": a.room.name if a.room else a.room_id,
            }
            for a in tt.allocations
            if a.faculty_id == fac.id
        ]
        sessions.sort(key=lambda x: (["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"].index(x["day"]) if x["day"] in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"] else 9, x["start_period"]))

        meetings = [
            {"id": m.id, "title": m.title, "day": m.day, "start_period": m.start_period, "duration_periods": m.duration_periods}
            for m in db.query(Meeting).filter(Meeting.status == "scheduled").all()
            if fac.id in (m.required_attendee_ids or [])
        ]
        return {
            "found": True,
            "faculty": fac.name,
            "timetable_version": tt.version,
            "is_baseline": tt.is_baseline_imported,
            "total_periods": sum(s["duration"] for s in sessions),
            "sessions": sessions,
            "meetings": meetings,
        }
    finally:
        db.close()


@tool
def get_faculty_workload(
    faculty_id: Optional[int] = None,
    faculty_name: Optional[str] = None,
    timetable_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Retrieve consolidated faculty workload analysis (declared vs allocated periods, daily distribution, consecutive theory runs, remaining capacity)."""
    db = SessionLocal()
    try:
        if faculty_id is None and faculty_name:
            fac = db.query(Faculty).filter(Faculty.name.ilike(f"%{faculty_name}%")).first()
            if not fac:
                return {"error": f"Faculty '{faculty_name}' not found."}
            faculty_id = fac.id
        rows = analyze_faculty_workload(db, faculty_id=faculty_id, timetable_id=timetable_id)
        return {"count": len(rows), "workload": rows}
    finally:
        db.close()


@tool
def configure_faculty_policy(
    faculty_id: int,
    max_periods_per_day: Optional[int] = None,
    max_periods_per_week: Optional[int] = None,
    max_consecutive_theory: Optional[int] = None,
    max_consecutive_lab: Optional[int] = None,
    is_hod: Optional[bool] = None,
    designation: Optional[str] = None,
) -> Dict[str, Any]:
    """Update workload policy limits for an individual faculty member (e.g. max_periods_per_day, max_consecutive_theory, is_hod)."""
    db = SessionLocal()
    try:
        fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
        if not fac:
            return {"success": False, "error": f"Faculty id {faculty_id} not found."}
        if max_periods_per_day is not None:
            fac.max_periods_per_day = max_periods_per_day
        if max_periods_per_week is not None:
            fac.max_periods_per_week = max_periods_per_week
        if max_consecutive_theory is not None:
            fac.max_consecutive_theory = max_consecutive_theory
        if max_consecutive_lab is not None:
            fac.max_consecutive_lab = max_consecutive_lab
        if is_hod is not None:
            fac.is_hod = is_hod
        if designation is not None:
            fac.designation = designation
        db.commit()
        return {
            "success": True,
            "faculty": fac.name,
            "max_periods_per_day": fac.max_periods_per_day,
            "max_periods_per_week": fac.max_periods_per_week,
            "max_consecutive_theory": fac.max_consecutive_theory,
            "is_hod": fac.is_hod,
        }
    finally:
        db.close()


@tool
def get_subjects(section_id: Optional[int] = None, section_name: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve subjects and teaching assignments (periods/week, sessions, subgroup, faculty) for all or a specific batch/section."""
    db = SessionLocal()
    try:
        subjects = [
            {
                "id": s.id,
                "code": s.code,
                "short_code": s.short_code,
                "name": s.name,
                "type": s.subject_type,
                "is_integrated": s.is_integrated,
                "activity_type": s.activity_type,
                "semester": s.semester,
            }
            for s in db.query(Subject).order_by(Subject.semester, Subject.id).all()
        ]
        ta_q = db.query(TeachingAssignment)
        if section_id is not None:
            ta_q = ta_q.filter(TeachingAssignment.section_id == section_id)
        elif section_name:
            sec = db.query(Section).filter(Section.name.ilike(f"%{section_name}%")).first()
            if sec:
                ta_q = ta_q.filter(TeachingAssignment.section_id == sec.id)

        assignments = [
            {
                "id": ta.id,
                "section_id": ta.section_id,
                "section_name": ta.section.name if ta.section else None,
                "subject_id": ta.subject_id,
                "subject_code": ta.subject.code if ta.subject else None,
                "short_code": ta.subject.short_code if ta.subject else None,
                "subject_name": ta.subject.name if ta.subject else None,
                "faculty_id": ta.faculty_id,
                "faculty_name": ta.faculty.name if ta.faculty else None,
                "periods_per_week": ta.periods_per_week,
                "num_sessions": ta.num_sessions,
                "session_duration": ta.session_duration,
                "subgroup": ta.subgroup,
                "assignment_role": ta.assignment_role,
                "source_workload_expr": ta.source_workload_expr,
            }
            for ta in ta_q.all()
        ]
        return {"subjects": subjects, "teaching_assignments": assignments}
    finally:
        db.close()


@tool
def get_timetable(
    timetable_id: Optional[int] = None,
    section_id: Optional[int] = None,
    baseline_only: bool = False,
) -> Dict[str, Any]:
    """Retrieve the active timetable, a specific version, or the original imported baseline timetable (baseline_only=True), optionally filtered by section_id."""
    db = SessionLocal()
    try:
        if baseline_only:
            tt = db.query(Timetable).filter(Timetable.is_baseline_imported == True).first()
        elif timetable_id is not None:
            tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
        else:
            tt = db.query(Timetable).filter(Timetable.is_active == True).first()

        if not tt:
            return {"found": False, "message": "No timetable found."}

        allocs = tt.allocations
        if section_id is not None:
            allocs = [a for a in allocs if a.section_id == section_id]

        formatted = [
            {
                "section": a.section.name if a.section else a.section_id,
                "day": a.day,
                "start_period": a.start_period,
                "duration": a.duration,
                "subgroup": a.subgroup or "ALL",
                "short_code": a.subject.short_code if a.subject else "",
                "subject_code": a.subject.code if a.subject else a.subject_id,
                "subject_name": a.subject.name if a.subject else "",
                "faculty": a.faculty.name if a.faculty else a.faculty_id,
                "room": a.room.name if a.room else a.room_id,
            }
            for a in sorted(allocs, key=lambda x: (x.section_id, x.day, x.start_period))
        ]
        return {
            "found": True,
            "timetable_id": tt.id,
            "version": tt.version,
            "status": tt.status,
            "is_baseline": tt.is_baseline_imported,
            "validation_status": tt.validation_status,
            "section_ids": tt.section_ids,
            "allocation_count": len(formatted),
            "allocations": formatted,
        }
    finally:
        db.close()


@tool
def generate_timetable(
    section_ids: Optional[List[int]] = None,
    preserve_existing: bool = False,
    preserve_placement: bool = False,
    optimization_profile: str = "balanced_workload",
    generation_mode: str = "fresh",
    notes: str = "",
) -> Dict[str, Any]:
    """Generate a new timetable across all three batches (or specified section_ids) using OR-Tools CP-SAT, validate independently, and save.
    optimization_profile: balanced_workload, minimum_disruption, meeting_aware, resource_constrained, or student_compact.
    generation_mode: fresh (default, does not copy historical baseline), repair, or optimize."""
    db = SessionLocal()
    try:
        res = generate_and_save_timetable(
            db=db,
            section_ids=section_ids,
            preserve_existing=preserve_existing,
            preserve_placement=preserve_placement,
            notes=notes or f"Generated via AI Assistant ({generation_mode}, {optimization_profile})",
            optimization_profile=optimization_profile,
            generation_mode=generation_mode,
        )
        if not res["success"]:
            return {
                "operation": "generate_timetable",
                "success": False,
                "status": res["status"],
                "duration_ms": res["duration_ms"],
                "conflicts": res["conflicts"],
                "preliminary_feasibility": res.get("preliminary_feasibility"),
            }
        tt = res["timetable"]
        return {
            "operation": "generate_timetable",
            "success": True,
            "timetable_id": tt.id,
            "version": tt.version,
            "status": tt.status,
            "generation_mode": generation_mode,
            "optimization_profile": optimization_profile,
            "duration_ms": res["duration_ms"],
            "validation_status": tt.validation_status,
            "violation_count": res["validation_report"]["violation_count"],
            "hard_violation_count": res["validation_report"].get("hard_violation_count", 0),
            "soft_violation_count": res["validation_report"].get("soft_violation_count", 0),
            "assumptions": res["validation_report"].get("assumptions", []),
            "section_ids": tt.section_ids,
            "allocation_count": len(tt.allocations),
        }
    finally:
        db.close()


@tool
def add_constraint(
    constraint_type: str,
    hardness: str = "hard",
    section_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    faculty_id: Optional[int] = None,
    room_id: Optional[int] = None,
    day: Optional[str] = None,
    periods: Optional[List[int]] = None,
    is_recurring: bool = True,
    date_str: Optional[str] = None,
    description: str = "",
) -> Dict[str, Any]:
    """Create and persist a structured scheduling constraint via transactional service.
    Supported constraint_type: avoid_subject_slot, pin_subject_day, distribute_subject,
    faculty_unavailable, room_unavailable, lock_day, lock_labs, lock_session, lock_activity,
    max_consecutive_theory (periods=[N]), max_periods_per_day (periods=[N])."""
    db = SessionLocal()
    try:
        payload = CustomConstraintCreate(
            constraint_type=constraint_type,  # type: ignore
            section_id=section_id,
            subject_id=subject_id,
            faculty_id=faculty_id,
            room_id=room_id,
            day=day,
            date_str=date_str,
            periods=periods,
            hardness="soft" if hardness == "soft" else "hard",
            is_recurring=is_recurring,
            is_active=True,
            description=description or f"{constraint_type} ({hardness})",
        )
        res = create_constraint_tx(db, payload)
        if not res["success"]:
            return {"operation": "add_constraint", "success": False, "error": res["error"]}
        c = res["constraint"]
        return {
            "operation": "add_constraint",
            "success": True,
            "constraint_id": c.id,
            "is_recurring": c.is_recurring,
            "description": c.description,
        }
    except Exception as exc:
        return {"operation": "add_constraint", "success": False, "error": str(exc)}
    finally:
        db.close()


@tool
def remove_constraint(constraint_id: int) -> Dict[str, Any]:
    """Remove a user-defined custom constraint by its ID."""
    db = SessionLocal()
    try:
        res = delete_constraint_tx(db, constraint_id)
        return {"operation": "remove_constraint", **res}
    finally:
        db.close()


@tool
def update_faculty_availability(
    faculty_id: int,
    day: str,
    restricted_periods: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Update a faculty member's restricted/unavailable periods on a specific day (replaces any prior restricted_timings for that day; pass empty list [] to clear restrictions on that day)."""
    db = SessionLocal()
    try:
        fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
        if not fac:
            return {"operation": "update_faculty_availability", "success": False, "error": f"Faculty id {faculty_id} not found."}
        restr = dict(fac.restricted_timings or {})
        if restricted_periods:
            restr[day] = sorted(set(restricted_periods))
        else:
            restr.pop(day, None)
        fac.restricted_timings = restr
        # Also deactivate any active recurring faculty_unavailable constraints for this faculty+day so overrides take effect cleanly
        db.query(CustomConstraint).filter(
            CustomConstraint.constraint_type == "faculty_unavailable",
            CustomConstraint.faculty_id == faculty_id,
            CustomConstraint.day == day,
            CustomConstraint.is_active == True,
        ).update({"is_active": False})
        ctx = db.query(AppContext).first()
        if ctx:
            ctx.context_version = (ctx.context_version or 1) + 1
        db.commit()
        return {
            "operation": "update_faculty_availability",
            "success": True,
            "faculty": fac.name,
            "day": day,
            "restricted_periods": restr.get(day, []),
        }
    finally:
        db.close()


@tool
def modify_timetable(
    constraint_type: str,
    hardness: str = "hard",
    section_id: Optional[int] = None,
    subject_id: Optional[int] = None,
    faculty_id: Optional[int] = None,
    room_id: Optional[int] = None,
    day: Optional[str] = None,
    periods: Optional[List[int]] = None,
    description: str = "",
    preserve_existing: bool = True,
    preserve_placement: bool = True,
    persist_constraint: bool = True,
    optimization_profile: str = "minimum_disruption",
    generation_mode: str = "repair",
) -> Dict[str, Any]:
    """Modify the active timetable by applying a new constraint (or session move), re-solving across all batches, validating independently, and saving a new version only if valid."""
    if constraint_type not in SUPPORTED_CONSTRAINT_TYPES:
        return {"operation": "modify_timetable", "success": False, "error": f"Unsupported constraint_type '{constraint_type}'."}

    db = SessionLocal()
    try:
        active_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
        target_secs = active_tt.section_ids if active_tt and active_tt.section_ids else None

        c_data = ConstraintData(
            constraint_type=constraint_type,
            section_id=section_id,
            subject_id=subject_id,
            faculty_id=faculty_id,
            room_id=room_id,
            day=day,
            periods=periods,
            hardness="soft" if hardness == "soft" else "hard",
            description=description or f"{constraint_type} on {day or 'all days'}",
        )
        c_create = (
            CustomConstraintCreate(
                constraint_type=constraint_type,  # type: ignore
                section_id=section_id,
                subject_id=subject_id,
                faculty_id=faculty_id,
                room_id=room_id,
                day=day,
                periods=periods,
                hardness="soft" if hardness == "soft" else "hard",  # type: ignore
                is_active=True,
                description=c_data.description,
            )
            if persist_constraint
            else None
        )

        res = generate_and_save_timetable(
            db=db,
            section_ids=target_secs,
            preserve_existing=preserve_existing,
            preserve_placement=preserve_placement,
            notes=description or f"Modified via AI: {constraint_type}",
            extra_constraints=[c_data],
            persist_constraint=c_create,
            base_timetable_id=active_tt.id if active_tt else None,
            optimization_profile=optimization_profile,
            generation_mode=generation_mode,
        )

        if not res["success"]:
            return {
                "operation": "modify_timetable",
                "success": False,
                "status": res["status"],
                "conflicts": res["conflicts"],
                "preliminary_feasibility": res.get("preliminary_feasibility"),
                "message": "Modification could not be satisfied; previous timetable remains active and unchanged.",
            }

        tt = res["timetable"]
        return {
            "operation": "modify_timetable",
            "success": True,
            "timetable_id": tt.id,
            "version": tt.version,
            "status": tt.status,
            "optimization_profile": optimization_profile,
            "generation_mode": generation_mode,
            "validation_status": tt.validation_status,
            "violation_count": res["validation_report"]["violation_count"],
            "hard_violation_count": res["validation_report"].get("hard_violation_count", 0),
            "duration_ms": res["duration_ms"],
        }
    finally:
        db.close()


@tool
def analyze_consecutive_classes(timetable_id: Optional[int] = None) -> Dict[str, Any]:
    """Analyze which faculty members have consecutive theory classes exceeding their configured limit across all batches."""
    db = SessionLocal()
    try:
        rows = analyze_faculty_workload(db, timetable_id=timetable_id)
        flagged = [
            {
                "faculty": r["name"],
                "limit": r["max_consecutive_theory_limit"],
                "max_observed": r["max_consecutive_theory_observed"],
                "days": r["excessive_consecutive_days"],
            }
            for r in rows
            if r["excessive_consecutive_days"]
        ]
        return {"flagged_count": len(flagged), "flagged_faculty": flagged}
    finally:
        db.close()


@tool
def find_available_slots(
    faculty_id: Optional[int] = None,
    section_id: Optional[int] = None,
    room_id: Optional[int] = None,
    duration: int = 1,
) -> Dict[str, Any]:
    """Find free/available periods in the active timetable for a faculty member, section, and/or room."""
    db = SessionLocal()
    try:
        return find_available_slots_for_query(
            db=db,
            faculty_id=faculty_id,
            section_id=section_id,
            room_id=room_id,
            duration=duration,
        )
    finally:
        db.close()


@tool
def find_common_meeting_slots_tool(
    day: Optional[str] = None,
    duration_minutes: int = 60,
    attendee_ids: Optional[List[int]] = None,
    room_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Find common clock-time meeting slots across all department faculty (if attendee_ids omitted) or specific attendees, accounting for teaching and existing meetings."""
    db = SessionLocal()
    try:
        ids = attendee_ids or [f.id for f in db.query(Faculty).all()]
        return find_common_meeting_slots(
            db=db,
            attendee_ids=ids,
            day=day,
            duration_minutes=duration_minutes,
            room_id=room_id,
        )
    finally:
        db.close()


@tool
def create_meeting(
    title: str,
    day: str,
    start_period: int,
    duration_periods: int = 2,
    duration_minutes: int = 60,
    meeting_type: str = "hod_meeting",
    required_attendee_ids: Optional[List[int]] = None,
    room_id: Optional[int] = None,
    is_recurring: bool = True,
    date_str: Optional[str] = None,
) -> Dict[str, Any]:
    """Schedule a formal meeting via transactional service (blocks required attendees and room in future solver runs)."""
    db = SessionLocal()
    try:
        ids = required_attendee_ids or [f.id for f in db.query(Faculty).all()]
        payload = MeetingCreate(
            title=title,
            meeting_type=meeting_type,
            required_attendee_ids=ids,
            day=day,
            date_str=date_str,
            start_period=start_period,
            duration_periods=duration_periods,
            duration_minutes=duration_minutes,
            is_fixed=True,
            is_recurring=is_recurring,
            room_id=room_id,
        )
        res = create_meeting_tx(db, payload)
        if not res["success"]:
            return {"operation": "create_meeting", "success": False, "error": res["error"]}
        m = res["meeting"]
        return {
            "operation": "create_meeting",
            "success": True,
            "meeting_id": m.id,
            "title": m.title,
            "day": m.day,
            "start_period": m.start_period,
            "duration_periods": m.duration_periods,
            "is_recurring": m.is_recurring,
            "attendee_count": len(ids),
            "conflicts_with_active_timetable": res["conflicts"],
            "requires_timetable_regeneration": res["requires_timetable_regeneration"],
        }
    finally:
        db.close()


@tool
def reschedule_meeting(
    meeting_id: int,
    day: str,
    start_period: int,
    duration_periods: Optional[int] = None,
) -> Dict[str, Any]:
    """Reschedule an existing meeting to a new day and start_period."""
    db = SessionLocal()
    try:
        payload = MeetingUpdate(day=day, start_period=start_period, duration_periods=duration_periods)
        res = update_meeting_tx(db, meeting_id, payload)
        if not res["success"]:
            return {"operation": "reschedule_meeting", "success": False, "error": res["error"]}
        m = res["meeting"]
        return {
            "operation": "reschedule_meeting",
            "success": True,
            "meeting_id": m.id,
            "day": m.day,
            "start_period": m.start_period,
            "conflicts_with_active_timetable": res["conflicts"],
        }
    finally:
        db.close()


@tool
def cancel_meeting(meeting_id: int) -> Dict[str, Any]:
    """Cancel an existing meeting by ID."""
    db = SessionLocal()
    try:
        res = cancel_meeting_tx(db, meeting_id)
        if not res["success"]:
            return {"operation": "cancel_meeting", "success": False, "error": res["error"]}
        m = res["meeting"]
        return {"operation": "cancel_meeting", "success": True, "cancelled_meeting_id": m.id, "title": m.title}
    finally:
        db.close()


@tool
def handle_faculty_unavailability(
    faculty_id: int,
    day: str,
    periods: Optional[List[int]] = None,
    apply_recurring: bool = True,
) -> Dict[str, Any]:
    """Handle faculty unavailability on a given day (and optional periods). Identifies affected sessions across all batches and reschedules if apply_recurring=True."""
    db = SessionLocal()
    try:
        fac = db.query(Faculty).filter(Faculty.id == faculty_id).first()
        if not fac:
            return {"success": False, "error": f"Faculty id {faculty_id} not found."}

        active_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
        affected = []
        if active_tt:
            for a in active_tt.allocations:
                if a.faculty_id == faculty_id and a.day == day:
                    if not periods or set(range(a.start_period, a.start_period + a.duration)).intersection(set(periods)):
                        affected.append(
                            {
                                "section": a.section.name if a.section else a.section_id,
                                "subject": a.subject.code if a.subject else a.subject_id,
                                "start_period": a.start_period,
                                "duration": a.duration,
                            }
                        )

        if not apply_recurring:
            return {
                "success": True,
                "faculty": fac.name,
                "day": day,
                "affected_sessions": affected,
                "note": "Date-specific one-day repair is not applied to the permanent weekly timetable.",
            }

        c_data = ConstraintData(
            constraint_type="faculty_unavailable",
            faculty_id=faculty_id,
            day=day,
            periods=periods,
            hardness="hard",
            description=f"{fac.name} unavailable on {day}" + (f" periods {periods}" if periods else ""),
        )
        c_create = CustomConstraintCreate(
            constraint_type="faculty_unavailable",
            faculty_id=faculty_id,
            day=day,
            periods=periods,
            hardness="hard",
            is_active=True,
            description=c_data.description,
        )

        res = generate_and_save_timetable(
            db=db,
            section_ids=active_tt.section_ids if active_tt else None,
            preserve_existing=True,
            notes=c_data.description,
            extra_constraints=[c_data],
            persist_constraint=c_create,
            base_timetable_id=active_tt.id if active_tt else None,
        )
        if not res["success"]:
            return {
                "success": False,
                "faculty": fac.name,
                "day": day,
                "affected_sessions": affected,
                "status": res["status"],
                "conflicts": res["conflicts"],
            }

        tt = res["timetable"]
        return {
            "success": True,
            "faculty": fac.name,
            "day": day,
            "affected_sessions_moved": affected,
            "new_timetable_id": tt.id,
            "new_version": tt.version,
            "validation_status": tt.validation_status,
        }
    finally:
        db.close()


@tool
def validate_timetable(timetable_id: Optional[int] = None) -> Dict[str, Any]:
    """Run the independent deterministic validator on the active or specified timetable."""
    db = SessionLocal()
    try:
        if timetable_id is None:
            tt = db.query(Timetable).filter(Timetable.is_active == True).first()
            if not tt:
                return {"found": False, "error": "No active timetable found."}
            timetable_id = tt.id
        report = validate_timetable_model(db, timetable_id)
        return {"timetable_id": timetable_id, **report.model_dump()}
    finally:
        db.close()


@tool
def compare_timetables(
    current_timetable_id: Optional[int] = None,
    previous_timetable_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Compare two timetable versions (defaults to current active vs original baseline or previous version)."""
    db = SessionLocal()
    try:
        if current_timetable_id is None or previous_timetable_id is None:
            tts = db.query(Timetable).order_by(Timetable.version.desc()).limit(2).all()
            if len(tts) < 2:
                return {"error": "Need at least two timetable versions to compare."}
            current_timetable_id = current_timetable_id or tts[0].id
            previous_timetable_id = previous_timetable_id or tts[1].id
        return compare_timetable_versions(db, current_timetable_id, previous_timetable_id)
    finally:
        db.close()


@tool
def get_data_discrepancies() -> Dict[str, Any]:
    """Retrieve discrepancies between the Excel workload sheet and timetable PDFs, plus demonstration assumptions."""
    db = SessionLocal()
    try:
        items = [
            {
                "id": d.id,
                "category": d.category,
                "classification": d.classification,
                "entity": d.entity_ref,
                "source_value": d.source_value,
                "normalized_value": d.normalized_value,
                "notes": d.notes,
            }
            for d in db.query(DataDiscrepancy).order_by(DataDiscrepancy.id).all()
        ]
        return {"count": len(items), "discrepancies": items}
    finally:
        db.close()


@tool
def export_timetable(
    timetable_id: Optional[int] = None,
    section_id: Optional[int] = None,
    section_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate a downloadable college-format Excel (.xlsx) file for all classes or a particular class/section."""
    db = SessionLocal()
    try:
        if timetable_id is None:
            tt = db.query(Timetable).filter(Timetable.is_active == True).first()
            if not tt:
                return {"success": False, "error": "No active timetable to export."}
            timetable_id = tt.id
        else:
            tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
            if not tt:
                return {"success": False, "error": f"Timetable id {timetable_id} not found."}

        resolved_sec_id = section_id
        resolved_sec_name = None
        if resolved_sec_id is None and section_name:
            sec = db.query(Section).filter(Section.name.ilike(f"%{section_name}%")).first()
            if sec:
                resolved_sec_id = sec.id
                resolved_sec_name = sec.name
        elif resolved_sec_id is not None:
            sec = db.query(Section).filter(Section.id == resolved_sec_id).first()
            resolved_sec_name = sec.name if sec else None

        excel_bytes = export_timetable_to_excel(db, timetable_id, section_id=resolved_sec_id)
        if resolved_sec_id is not None:
            safe_name = (resolved_sec_name or f"section_{resolved_sec_id}").replace(" ", "_").replace("(", "").replace(")", "")
            dl_url = f"/api/timetables/{tt.id}/export?section_id={resolved_sec_id}"
            fname = f"{safe_name}_v{tt.version}.xlsx"
        else:
            dl_url = f"/api/timetables/{tt.id}/export"
            fname = f"timetable_v{tt.version}.xlsx"
        return {
            "success": True,
            "timetable_id": tt.id,
            "version": tt.version,
            "section_id": resolved_sec_id,
            "section_name": resolved_sec_name,
            "file_size_bytes": len(excel_bytes),
            "download_url": dl_url,
            "filename": fname,
        }
    finally:
        db.close()


ALL_AGENT_TOOLS = [
    assess_scheduling_context_tool,
    check_feasibility_tool,
    get_college_context,
    get_faculty,
    get_faculty_timetable,
    get_faculty_workload,
    configure_faculty_policy,
    update_faculty_availability,
    get_subjects,
    get_timetable,
    generate_timetable,
    add_constraint,
    remove_constraint,
    modify_timetable,
    analyze_consecutive_classes,
    find_available_slots,
    find_common_meeting_slots_tool,
    create_meeting,
    reschedule_meeting,
    cancel_meeting,
    handle_faculty_unavailability,
    validate_timetable,
    compare_timetables,
    get_data_discrepancies,
    export_timetable,
]
