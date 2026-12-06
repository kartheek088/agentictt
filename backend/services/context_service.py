from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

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
from backend.scheduler.feasibility import check_scheduling_feasibility
from backend.scheduler.repair import analyze_faculty_workload


def assess_scheduling_context(
    db: Session,
    operation: str = "assess",
    section_ids: Optional[List[int]] = None,
    faculty_ids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Build a structured, multi-layer academic context assessment from live DB state."""
    ctx = db.query(AppContext).first()
    cfg = db.query(AcademicConfig).first()
    dept = (
        db.query(Department).filter(Department.id == ctx.active_department_id).first()
        if ctx and ctx.active_department_id
        else db.query(Department).first()
    )

    all_sections = db.query(Section).order_by(Section.semester).all()
    target_sec_ids = (
        list(dict.fromkeys(section_ids))
        if section_ids
        else [s.id for s in all_sections]
    )
    target_sections = [s for s in all_sections if s.id in target_sec_ids]

    all_faculty = db.query(Faculty).order_by(Faculty.id).all()
    all_subjects = db.query(Subject).order_by(Subject.semester, Subject.id).all()
    all_rooms = db.query(Room).order_by(Room.id).all()
    assignments = (
        db.query(TeachingAssignment)
        .filter(TeachingAssignment.section_id.in_(target_sec_ids))
        .all()
        if target_sec_ids
        else []
    )

    # A. Verified academic facts
    verified_facts = {
        "department": {"id": dept.id, "code": dept.code, "name": dept.name} if dept else None,
        "academic_year": cfg.academic_year_label if cfg else None,
        "term": cfg.term if cfg else None,
        "working_days": list(cfg.working_days) if cfg else [],
        "lunch_after_period": cfg.lunch_after_period if cfg else 4,
        "sections": [
            {
                "id": s.id,
                "name": s.name,
                "batch": s.batch,
                "semester": s.semester,
                "periods_per_day": s.periods_per_day,
                "student_count": s.student_count,
            }
            for s in target_sections
        ],
        "subject_count": len(all_subjects),
        "faculty_count": len(all_faculty),
        "teaching_assignments_count": len(assignments),
        "total_required_periods": sum(a.periods_per_week for a in assignments),
    }

    # B. Historical observations (non-mandatory reference)
    baseline_tt = db.query(Timetable).filter(Timetable.is_baseline_imported == True).first()
    historical_observations = {
        "baseline_timetable_id": baseline_tt.id if baseline_tt else None,
        "baseline_version": baseline_tt.version if baseline_tt else None,
        "baseline_validation_status": baseline_tt.validation_status if baseline_tt else None,
        "baseline_allocation_count": len(baseline_tt.allocations) if baseline_tt else 0,
        "is_mandatory": False,
        "note": "Historical baseline is a comparison reference only; fresh generation does not copy it unless explicitly locked.",
    }

    # C. Current operational context
    active_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    recurring_constraints = (
        db.query(CustomConstraint)
        .filter(CustomConstraint.is_active == True, CustomConstraint.is_recurring == True)
        .order_by(CustomConstraint.id)
        .all()
    )
    temporary_constraints = (
        db.query(CustomConstraint)
        .filter(CustomConstraint.is_active == True, CustomConstraint.is_recurring == False)
        .order_by(CustomConstraint.id)
        .all()
    )
    scheduled_meetings = (
        db.query(Meeting)
        .filter(Meeting.status == "scheduled")
        .order_by(Meeting.id)
        .all()
    )

    workload_rows = analyze_faculty_workload(db, timetable_id=active_tt.id if active_tt else None)
    if faculty_ids:
        fac_set = set(faculty_ids)
        workload_rows = [w for w in workload_rows if w["faculty_id"] in fac_set]

    locked_count = (
        sum(1 for a in active_tt.allocations if a.is_locked)
        if active_tt
        else 0
    )

    current_conditions = {
        "context_version": ctx.context_version if ctx else 1,
        "active_timetable": (
            {
                "id": active_tt.id,
                "version": active_tt.version,
                "status": active_tt.status,
                "is_baseline": active_tt.is_baseline_imported,
                "validation_status": active_tt.validation_status,
                "generation_context": active_tt.generation_context or {},
                "locked_allocations_count": locked_count,
            }
            if active_tt
            else None
        ),
        "active_recurring_constraints": [
            {
                "id": c.id,
                "type": c.constraint_type,
                "hardness": c.hardness,
                "section_id": c.section_id,
                "subject_id": c.subject_id,
                "faculty_id": c.faculty_id,
                "room_id": c.room_id,
                "day": c.day,
                "periods": c.periods,
                "description": c.description,
            }
            for c in recurring_constraints
        ],
        "temporary_non_recurring_events": [
            {
                "id": c.id,
                "type": c.constraint_type,
                "day": c.day,
                "date_str": c.date_str,
                "description": c.description,
            }
            for c in temporary_constraints
        ],
        "scheduled_meetings": [
            {
                "id": m.id,
                "title": m.title,
                "day": m.day,
                "start_period": m.start_period,
                "duration_periods": m.duration_periods,
                "is_recurring": m.is_recurring,
                "attendee_count": len(m.required_attendee_ids or []),
            }
            for m in scheduled_meetings
        ],
        "rooms_summary": [
            {
                "id": r.id,
                "name": r.name,
                "type": r.room_type,
                "capacity": r.capacity,
                "is_assumed": r.is_assumed,
            }
            for r in all_rooms
        ],
        "faculty_workload_snapshot": [
            {
                "faculty_id": w["faculty_id"],
                "name": w["name"],
                "allocated": w["allocated_periods"],
                "max_week": w["max_periods_per_week"],
                "max_day": w["max_periods_per_day"],
                "max_consec_observed": w["max_consecutive_theory_observed"],
                "max_consec_limit": w["max_consecutive_theory_limit"],
            }
            for w in workload_rows
        ],
    }

    # D. Assumptions & missing/unresolved information
    discrepancies = db.query(DataDiscrepancy).all()
    assumptions = [
        {
            "id": f"disc_{d.id}",
            "category": d.category,
            "classification": d.classification,
            "entity": d.entity_ref,
            "description": d.normalized_value,
            "source_value": d.source_value,
            "notes": d.notes,
        }
        for d in discrepancies
        if d.classification in ("Missing information", "Configurable assumption", "Requires confirmation", "Conflicting information")
    ]
    missing_info = [
        {
            "entity": d.entity_ref,
            "category": d.category,
            "notes": d.notes,
        }
        for d in discrepancies
        if d.classification == "Missing information"
    ]

    # E. Preliminary feasibility
    feasibility = check_scheduling_feasibility(db, section_ids=target_sec_ids)

    # Strategy recommendation
    if operation in ("fresh_generate", "generate_timetable"):
        recommended_strategy = {
            "generation_mode": "fresh",
            "optimization_profile": "meeting_aware" if scheduled_meetings else "balanced_workload",
            "preserve_existing": False,
        }
    elif operation in ("repair", "modify_timetable"):
        recommended_strategy = {
            "generation_mode": "repair",
            "optimization_profile": "minimum_disruption",
            "preserve_existing": bool(active_tt and not active_tt.is_baseline_imported),
        }
    else:
        recommended_strategy = {
            "generation_mode": "fresh" if (not active_tt or active_tt.is_baseline_imported) else "repair",
            "optimization_profile": "balanced_workload",
            "preserve_existing": bool(active_tt and not active_tt.is_baseline_imported),
        }

    return {
        "operation": operation,
        "scope": {
            "department": dept.code if dept else None,
            "section_ids": target_sec_ids,
            "section_names": [s.name for s in target_sections],
        },
        "verified_academic_facts": verified_facts,
        "historical_observations": historical_observations,
        "current_operational_context": current_conditions,
        "assumptions": assumptions,
        "missing_information": missing_info,
        "preliminary_feasibility": feasibility,
        "recommended_strategy": recommended_strategy,
    }
