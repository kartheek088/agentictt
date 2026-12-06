from typing import Any, Dict, List, Optional, Set, Tuple
from sqlalchemy.orm import Session

from backend.models import (
    AcademicConfig,
    CustomConstraint,
    Faculty,
    Meeting,
    Room,
    Section,
    Subject,
    TeachingAssignment,
)
from backend.scheduler.constraints import (
    ConstraintData,
    occupied_periods,
    spans_lunch_or_day_boundary,
)


def check_scheduling_feasibility(
    db: Session,
    section_ids: Optional[List[int]] = None,
    extra_constraints: Optional[List[ConstraintData]] = None,
) -> Dict[str, Any]:
    """Run lightweight deterministic feasibility checks before invoking CP-SAT.

    Identifies obvious resource shortages, missing data, or contradictory constraints.
    Does not replace full CP-SAT mathematical proof.
    """
    issues: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    config = db.query(AcademicConfig).first()
    if not config:
        return {
            "is_preliminary_feasible": False,
            "issues": [{"category": "missing_information", "message": "Academic configuration is missing."}],
            "warnings": [],
            "faculty_summary": [],
            "section_summary": [],
        }

    working_days = list(config.working_days or [])
    all_sections = db.query(Section).all()
    if not all_sections:
        return {
            "is_preliminary_feasible": False,
            "issues": [{"category": "missing_information", "message": "No academic batches/sections configured."}],
            "warnings": [],
            "faculty_summary": [],
            "section_summary": [],
        }

    target_section_ids = (
        list(dict.fromkeys(section_ids))
        if section_ids
        else [s.id for s in all_sections]
    )
    section_map = {s.id: s for s in all_sections}
    faculty_map = {f.id: f for f in db.query(Faculty).all()}
    subject_map = {s.id: s for s in db.query(Subject).all()}
    rooms = db.query(Room).all()

    assignments = (
        db.query(TeachingAssignment)
        .filter(TeachingAssignment.section_id.in_(target_section_ids))
        .all()
    )
    if not assignments:
        issues.append(
            {
                "category": "missing_information",
                "message": "No teaching assignments found for the selected sections.",
            }
        )

    db_constraints = (
        db.query(CustomConstraint)
        .filter(CustomConstraint.is_active == True, CustomConstraint.is_recurring == True)
        .all()
    )
    all_constraints: List[ConstraintData] = [
        ConstraintData(
            constraint_type=c.constraint_type,
            section_id=c.section_id,
            subject_id=c.subject_id,
            faculty_id=c.faculty_id,
            room_id=c.room_id,
            day=c.day,
            periods=list(c.periods) if c.periods else None,
            hardness=c.hardness,
            description=c.description,
        )
        for c in db_constraints
    ]
    if extra_constraints:
        all_constraints.extend(extra_constraints)

    hard_constraints = [c for c in all_constraints if c.hardness == "hard"]
    meetings = db.query(Meeting).filter(Meeting.status == "scheduled", Meeting.is_recurring == True).all()

    # Check faculty workload vs available capacity
    fac_required: Dict[int, int] = {}
    sec_required: Dict[Tuple[int, str], int] = {}

    for ta in assignments:
        sec = section_map.get(ta.section_id)
        subj = subject_map.get(ta.subject_id)
        fac = faculty_map.get(ta.faculty_id)
        if not sec or not subj or not fac:
            issues.append(
                {
                    "category": "missing_information",
                    "message": f"Incomplete teaching assignment id={ta.id} (missing section, subject, or faculty).",
                }
            )
            continue

        eligible_ids = {s.id for s in fac.eligible_subjects}
        if subj.id not in eligible_ids:
            issues.append(
                {
                    "category": "contradictory_requirements",
                    "message": f"Faculty {fac.name} is not marked eligible for {subj.code} ({subj.name}).",
                }
            )

        fac_required[fac.id] = fac_required.get(fac.id, 0) + ta.periods_per_week
        subg = ta.subgroup or "ALL"
        sec_required[(sec.id, subg)] = sec_required.get((sec.id, subg), 0) + ta.periods_per_week

        # Check compatible rooms exist
        needed_cap = sec.student_count if subg == "ALL" else max(1, sec.student_count // 2)
        comp_rooms = []
        for r in rooms:
            if r.capacity < needed_cap:
                continue
            if subj.subject_type == "theory" and r.room_type != "classroom":
                continue
            if subj.subject_type == "laboratory":
                if r.room_type != "laboratory":
                    continue
                if subj.id not in {cs.id for cs in r.compatible_subjects}:
                    continue
            comp_rooms.append(r)

        if not comp_rooms:
            issues.append(
                {
                    "category": "resource_shortage",
                    "message": f"No compatible {subj.subject_type} room (capacity >= {needed_cap}) for {sec.name} ({subg}) - {subj.code}.",
                }
            )
        else:
            # Check if at least one valid (day, start_period, room) exists for the session duration
            sec_pcount = sec.periods_per_day or config.periods_per_day
            valid_windows = 0
            for d in working_days:
                for sp in range(1, sec_pcount + 1):
                    if not spans_lunch_or_day_boundary(sp, ta.session_duration, sec_pcount, config.lunch_after_period, gap_after_period=8):
                        valid_windows += 1
                        break
            if valid_windows == 0:
                issues.append(
                    {
                        "category": "contradictory_requirements",
                        "message": f"No valid contiguous time window for {subj.code} (duration {ta.session_duration}) in {sec.name}.",
                    }
                )

    # Faculty available slots & weekly limit check
    fac_summary: List[Dict[str, Any]] = []
    daily_override: Dict[Optional[int], int] = {}
    for c in hard_constraints:
        if c.constraint_type == "max_periods_per_day" and c.periods:
            daily_override[c.faculty_id] = c.periods[0]

    for fac_id, req_hrs in sorted(fac_required.items()):
        fac = faculty_map[fac_id]
        eff_day_max = daily_override.get(fac_id, daily_override.get(None, fac.max_periods_per_day))
        # Count available periods across working days after restricted_timings, meetings, and faculty_unavailable
        blocked_slots: Set[Tuple[str, int]] = set()
        for mt in meetings:
            if fac_id in (mt.required_attendee_ids or []):
                for p in occupied_periods(mt.start_period, mt.duration_periods):
                    blocked_slots.add((mt.day, p))
        for c in hard_constraints:
            if c.constraint_type == "faculty_unavailable" and (c.faculty_id is None or c.faculty_id == fac_id):
                days_c = [c.day] if c.day else working_days
                for d in days_c:
                    ps = c.periods if c.periods else list(range(1, config.periods_per_day + 1))
                    for p in ps:
                        blocked_slots.add((d, p))

        avail_count = 0
        for d in working_days:
            av_day = set((fac.availability or {}).get(d, list(range(1, config.periods_per_day + 1))))
            restr_day = set((fac.restricted_timings or {}).get(d, []))
            free_day = [p for p in av_day if p not in restr_day and (d, p) not in blocked_slots]
            avail_count += min(len(free_day), eff_day_max)

        if req_hrs > fac.max_periods_per_week:
            issues.append(
                {
                    "category": "resource_shortage",
                    "message": f"Faculty {fac.name} requires {req_hrs} periods/week, exceeding weekly limit ({fac.max_periods_per_week}).",
                }
            )
        if req_hrs > avail_count:
            issues.append(
                {
                    "category": "resource_shortage",
                    "message": f"Faculty {fac.name} requires {req_hrs} periods/week, but only {avail_count} effective slots remain after availability/meeting/daily restrictions.",
                }
            )
        elif req_hrs >= avail_count - 1 and avail_count > 0:
            warnings.append(
                {
                    "category": "tight_capacity",
                    "message": f"Faculty {fac.name} is near capacity ({req_hrs}/{avail_count} effective slots).",
                }
            )

        fac_summary.append(
            {
                "faculty_id": fac.id,
                "name": fac.name,
                "required_periods": req_hrs,
                "max_weekly": fac.max_periods_per_week,
                "effective_available_slots": avail_count,
            }
        )

    # Section capacity check
    sec_summary: List[Dict[str, Any]] = []
    for sec_id in target_section_ids:
        sec = section_map.get(sec_id)
        if not sec:
            continue
        all_hrs = sec_required.get((sec_id, "ALL"), 0)
        b1_hrs = sec_required.get((sec_id, "Batch 1"), 0)
        b2_hrs = sec_required.get((sec_id, "Batch 2"), 0)
        total_needed = all_hrs + max(b1_hrs, b2_hrs)
        total_slots = len(working_days) * (sec.periods_per_day or config.periods_per_day)
        if total_needed > total_slots:
            issues.append(
                {
                    "category": "resource_shortage",
                    "message": f"Section {sec.name} requires {total_needed} periods/week, exceeding {total_slots} available section slots.",
                }
            )
        sec_summary.append(
            {
                "section_id": sec.id,
                "name": sec.name,
                "required_periods": total_needed,
                "available_slots": total_slots,
            }
        )

    # Check if any room is completely unavailable on all days or blocks all labs
    for c in hard_constraints:
        if c.constraint_type == "pin_subject_day" and c.subject_id and c.day:
            for c2 in hard_constraints:
                if (
                    c2.constraint_type == "avoid_subject_slot"
                    and c2.subject_id == c.subject_id
                    and (c2.day is None or c2.day == c.day)
                    and (not c2.periods or (c.periods and set(c.periods).issubset(set(c2.periods))))
                ):
                    issues.append(
                        {
                            "category": "contradictory_requirements",
                            "message": f"Contradictory constraints on subject_id={c.subject_id} ({c.day}): pinned and avoided simultaneously.",
                        }
                    )

    return {
        "is_preliminary_feasible": len(issues) == 0,
        "issues": issues,
        "warnings": warnings,
        "faculty_summary": fac_summary,
        "section_summary": sec_summary,
    }
