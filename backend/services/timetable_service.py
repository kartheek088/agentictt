from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.database import timetable_write_lock
from backend.models import (
    Allocation,
    AppContext,
    CustomConstraint,
    Meeting,
    Section,
    Timetable,
)
from backend.scheduler.constraints import ConstraintData
from backend.scheduler.feasibility import check_scheduling_feasibility
from backend.scheduler.solver import SolverResult, solve_timetable
from backend.scheduler.validator import validate_allocations
from backend.schemas import (
    AllocationOut,
    CustomConstraintCreate,
    TimetableOut,
    TimetableSummaryOut,
)


def _next_version(db: Session) -> int:
    last = db.query(Timetable).order_by(Timetable.version.desc()).first()
    return (last.version + 1) if last else 1


def generate_and_save_timetable(
    db: Session,
    section_ids: Optional[List[int]] = None,
    preserve_existing: bool = True,
    preserve_placement: bool = True,
    time_limit_seconds: Optional[int] = None,
    notes: str = "",
    extra_constraints: Optional[List[ConstraintData]] = None,
    persist_constraint: Optional[CustomConstraintCreate] = None,
    base_timetable_id: Optional[int] = None,
    optimization_profile: str = "balanced_workload",
    generation_mode: str = "repair",
) -> Dict[str, Any]:
    """Run preliminary feasibility, solve via OR-Tools, validate independently, and save atomically if valid."""
    with timetable_write_lock:
        if not section_ids:
            all_secs = db.query(Section).all()
            target_section_ids = [s.id for s in all_secs]
        else:
            target_section_ids = list(dict.fromkeys(section_ids))

        prelim = check_scheduling_feasibility(
            db=db,
            section_ids=target_section_ids,
            extra_constraints=extra_constraints,
        )
        if not prelim["is_preliminary_feasible"]:
            return {
                "success": False,
                "status": "INFEASIBLE",
                "duration_ms": 0.0,
                "conflicts": [i["message"] for i in prelim["issues"]],
                "preliminary_feasibility": prelim,
                "timetable": None,
                "validation_report": None,
            }

        solver_res: SolverResult = solve_timetable(
            db=db,
            section_ids=target_section_ids,
            extra_constraints=extra_constraints,
            preserve_existing=preserve_existing,
            preserve_placement=preserve_placement,
            time_limit_seconds=time_limit_seconds,
            base_timetable_id=base_timetable_id,
            optimization_profile=optimization_profile,
            generation_mode=generation_mode,
        )

        if solver_res.status not in ("OPTIMAL", "FEASIBLE"):
            return {
                "success": False,
                "status": solver_res.status,
                "duration_ms": solver_res.duration_ms,
                "conflicts": solver_res.conflicts,
                "timetable": None,
                "validation_report": None,
            }

        all_checked_sections = sorted({a["section_id"] for a in solver_res.allocations})
        val_report = validate_allocations(
            db=db,
            allocations=solver_res.allocations,
            checked_section_ids=all_checked_sections,
            extra_constraints=extra_constraints,
        )

        if not val_report.is_valid:
            return {
                "success": False,
                "status": solver_res.status,
                "duration_ms": solver_res.duration_ms,
                "conflicts": [v.description for v in val_report.violations],
                "timetable": None,
                "validation_report": val_report.model_dump(),
            }

        try:
            if persist_constraint is not None:
                c_obj = CustomConstraint(
                    constraint_type=persist_constraint.constraint_type,
                    section_id=persist_constraint.section_id,
                    subject_id=persist_constraint.subject_id,
                    faculty_id=persist_constraint.faculty_id,
                    room_id=persist_constraint.room_id,
                    day=persist_constraint.day,
                    date_str=persist_constraint.date_str,
                    periods=persist_constraint.periods,
                    hardness=persist_constraint.hardness,
                    is_recurring=persist_constraint.is_recurring,
                    is_active=persist_constraint.is_active,
                    description=persist_constraint.description,
                )
                db.add(c_obj)
                db.flush()

            db.query(Timetable).filter(Timetable.is_active == True).update({"is_active": False})

            ctx = db.query(AppContext).first()
            active_constraints_snap = [
                {
                    "id": c.id,
                    "type": c.constraint_type,
                    "hardness": c.hardness,
                    "day": c.day,
                    "description": c.description,
                }
                for c in db.query(CustomConstraint)
                .filter(CustomConstraint.is_active == True, CustomConstraint.is_recurring == True)
                .all()
            ]
            active_meetings_snap = [
                {"id": m.id, "title": m.title, "day": m.day, "start_period": m.start_period}
                for m in db.query(Meeting).filter(Meeting.status == "scheduled", Meeting.is_recurring == True).all()
            ]
            gen_ctx = {
                "generation_mode": generation_mode,
                "optimization_profile": optimization_profile,
                "preserve_existing": preserve_existing and generation_mode != "fresh",
                "context_version": ctx.context_version if ctx else 1,
                "applied_constraints": active_constraints_snap,
                "scheduled_meetings": active_meetings_snap,
                "assumptions": val_report.assumptions,
            }

            tt = Timetable(
                version=_next_version(db),
                status=solver_res.status,
                solver_duration_ms=solver_res.duration_ms,
                objective_value=solver_res.objective_value,
                is_active=True,
                is_baseline_imported=False,
                validation_status="valid" if val_report.is_valid else "invalid",
                validation_report=val_report.model_dump(),
                section_ids=all_checked_sections,
                notes=notes or f"Generated ({generation_mode}, {optimization_profile}) for sections {target_section_ids}",
                generation_context=gen_ctx,
            )
            db.add(tt)
            db.flush()

            for a in solver_res.allocations:
                db.add(
                    Allocation(
                        timetable_id=tt.id,
                        section_id=a["section_id"],
                        subject_id=a["subject_id"],
                        faculty_id=a["faculty_id"],
                        room_id=a["room_id"],
                        day=a["day"],
                        start_period=a["start_period"],
                        duration=a["duration"],
                        subgroup=a.get("subgroup", "ALL"),
                        is_locked=a.get("is_locked", False),
                    )
                )

            ctx = db.query(AppContext).first()
            if ctx:
                ctx.active_timetable_id = tt.id
                if target_section_ids:
                    ctx.active_section_ids = target_section_ids

            db.commit()
            db.refresh(tt)

            return {
                "success": True,
                "status": tt.status,
                "duration_ms": tt.solver_duration_ms,
                "objective_value": tt.objective_value,
                "conflicts": [],
                "timetable": format_timetable_out(tt),
                "validation_report": val_report.model_dump(),
            }
        except Exception as exc:
            db.rollback()
            return {
                "success": False,
                "status": "ERROR",
                "duration_ms": solver_res.duration_ms,
                "conflicts": [f"Database save failed: {str(exc)}"],
                "timetable": None,
                "validation_report": val_report.model_dump(),
            }


def format_timetable_out(tt: Timetable) -> TimetableOut:
    allocs_out = [
        AllocationOut(
            id=a.id,
            section_id=a.section_id,
            section_name=a.section.name if a.section else str(a.section_id),
            subject_id=a.subject_id,
            subject_code=a.subject.code if a.subject else str(a.subject_id),
            subject_short_code=(a.subject.short_code or a.subject.code) if a.subject else str(a.subject_id),
            subject_name=a.subject.name if a.subject else str(a.subject_id),
            subject_type=a.subject.subject_type if a.subject else "theory",
            activity_type=(a.subject.activity_type or "academic") if a.subject else "academic",
            faculty_id=a.faculty_id,
            faculty_name=a.faculty.name if a.faculty else str(a.faculty_id),
            room_id=a.room_id,
            room_name=a.room.name if a.room else str(a.room_id),
            day=a.day,
            start_period=a.start_period,
            duration=a.duration,
            subgroup=a.subgroup or "ALL",
            is_locked=a.is_locked,
        )
        for a in tt.allocations
    ]
    return TimetableOut(
        id=tt.id,
        version=tt.version,
        created_at=tt.created_at,
        status=tt.status,
        solver_duration_ms=tt.solver_duration_ms,
        objective_value=tt.objective_value,
        is_active=tt.is_active,
        is_baseline_imported=tt.is_baseline_imported,
        validation_status=tt.validation_status,
        validation_report=tt.validation_report or {},
        section_ids=tt.section_ids or [],
        notes=tt.notes or "",
        generation_context=tt.generation_context or {},
        allocations=allocs_out,
    )


def format_timetable_summary(tt: Timetable) -> TimetableSummaryOut:
    vr = tt.validation_report or {}
    return TimetableSummaryOut(
        id=tt.id,
        version=tt.version,
        created_at=tt.created_at,
        status=tt.status,
        solver_duration_ms=tt.solver_duration_ms,
        objective_value=tt.objective_value,
        is_active=tt.is_active,
        is_baseline_imported=tt.is_baseline_imported,
        validation_status=tt.validation_status,
        violation_count=vr.get("violation_count", 0),
        section_ids=tt.section_ids or [],
        allocation_count=len(tt.allocations) if tt.allocations is not None else 0,
        notes=tt.notes or "",
        generation_context=tt.generation_context or {},
    )
