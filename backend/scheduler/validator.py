from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from backend.models import (
    AcademicConfig,
    Allocation,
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
    SessionSpec,
    is_slot_blocked_by_hard_constraints,
    occupied_periods,
    spans_lunch_or_day_boundary,
)
from backend.schemas import ValidationReport, ValidationViolation


def validate_allocations(
    db: Session,
    allocations: List[Dict[str, Any]],
    checked_section_ids: Optional[List[int]] = None,
    extra_constraints: Optional[List[ConstraintData]] = None,
    locked_allocations: Optional[List[Dict[str, Any]]] = None,
) -> ValidationReport:
    """Independently validate a list of allocation dicts against the database state."""
    violations: List[ValidationViolation] = []

    config = db.query(AcademicConfig).first()
    if not config:
        violations.append(
            ValidationViolation(
                category="academic_config",
                severity="hard",
                description="Academic configuration is missing.",
            )
        )
        return _build_report(violations, [])

    working_days = set(config.working_days)
    global_periods = config.periods_per_day
    lunch_after = config.lunch_after_period

    faculty_map = {f.id: f for f in db.query(Faculty).all()}
    subject_map = {s.id: s for s in db.query(Subject).all()}
    section_map = {s.id: s for s in db.query(Section).all()}
    room_map = {r.id: r for r in db.query(Room).all()}
    assignments = db.query(TeachingAssignment).all()
    meetings = db.query(Meeting).filter(Meeting.status == "scheduled", Meeting.is_recurring == True).all()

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
    consec_override: Dict[Optional[int], int] = {}
    daily_override: Dict[Optional[int], int] = {}
    for c in hard_constraints:
        if c.constraint_type == "max_consecutive_theory" and c.periods:
            consec_override[c.faculty_id] = c.periods[0]
        elif c.constraint_type == "max_periods_per_day" and c.periods:
            daily_override[c.faculty_id] = c.periods[0]

    fac_slots: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = {}
    sec_subg_slots: Dict[Tuple[int, str, str, int], List[Dict[str, Any]]] = {}
    room_slots: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = {}
    fac_theory_slots: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = {}

    fac_day_hours: Dict[Tuple[int, str], int] = {}
    fac_week_hours: Dict[int, int] = {}
    sec_subj_hours: Dict[Tuple[int, int, str], int] = {}
    sec_subj_day_sessions: Dict[Tuple[int, int, str], int] = {}

    for alloc in allocations:
        sec_id = alloc["section_id"]
        subj_id = alloc["subject_id"]
        fac_id = alloc["faculty_id"]
        room_id = alloc["room_id"]
        day = alloc["day"]
        sp = alloc["start_period"]
        dur = alloc["duration"]
        subg = alloc.get("subgroup") or "ALL"

        sec = section_map.get(sec_id)
        subj = subject_map.get(subj_id)
        fac = faculty_map.get(fac_id)
        room = room_map.get(room_id)

        if not sec or not subj or not fac or not room:
            violations.append(
                ValidationViolation(
                    category="invalid_reference",
                    severity="hard",
                    description=f"Allocation references unknown entity: {alloc}",
                    affected_allocations=[alloc],
                )
            )
            continue

        sec_pcount = sec.periods_per_day or global_periods
        if day not in working_days or spans_lunch_or_day_boundary(sp, dur, sec_pcount, lunch_after, gap_after_period=8):
            violations.append(
                ValidationViolation(
                    category="invalid_working_hours",
                    severity="hard",
                    description=f"{sec.name} {subj.code} on {day} P{sp} (dur {dur}) is outside working hours or crosses lunch/gap.",
                    affected_allocations=[alloc],
                )
            )

        occ = occupied_periods(sp, dur)

        if subj.subject_type == "laboratory" and dur < 2:
            violations.append(
                ValidationViolation(
                    category="invalid_lab_duration",
                    severity="hard",
                    description=f"Laboratory {subj.code} for {sec.name} has duration {dur} (< 2).",
                    affected_allocations=[alloc],
                )
            )

        eligible_ids = {s.id for s in fac.eligible_subjects}
        if subj_id not in eligible_ids:
            violations.append(
                ValidationViolation(
                    category="invalid_faculty_assignment",
                    severity="hard",
                    description=f"Faculty {fac.name} is not eligible for {subj.code}.",
                    affected_allocations=[alloc],
                )
            )

        fac_avail_day = set((fac.availability or {}).get(day, list(range(1, global_periods + 1))))
        fac_restr_day = set((fac.restricted_timings or {}).get(day, []))
        if not all(p in fac_avail_day and p not in fac_restr_day for p in occ):
            violations.append(
                ValidationViolation(
                    category="faculty_availability_violation",
                    severity="hard",
                    description=f"Faculty {fac.name} is unavailable/restricted on {day} periods {occ}.",
                    affected_allocations=[alloc],
                )
            )

        needed_cap = sec.student_count if subg == "ALL" else max(1, sec.student_count // 2)
        if room.capacity < needed_cap:
            violations.append(
                ValidationViolation(
                    category="room_capacity_violation",
                    severity="hard",
                    description=f"Room {room.name} (cap {room.capacity}) cannot fit {sec.name} ({subg}: {needed_cap}).",
                    affected_allocations=[alloc],
                )
            )
        if subj.subject_type == "theory" and room.room_type != "classroom":
            violations.append(
                ValidationViolation(
                    category="room_type_violation",
                    severity="hard",
                    description=f"Theory {subj.code} assigned to non-classroom {room.name}.",
                    affected_allocations=[alloc],
                )
            )
        if subj.subject_type == "laboratory":
            comp_ids = {s.id for s in room.compatible_subjects}
            if room.room_type != "laboratory" or subj_id not in comp_ids:
                violations.append(
                    ValidationViolation(
                        category="room_compatibility_violation",
                        severity="hard",
                        description=f"Lab {subj.code} assigned to incompatible room {room.name}.",
                        affected_allocations=[alloc],
                    )
                )

        room_avail_day = set((room.availability or {}).get(day, list(range(1, global_periods + 1))))
        if not all(p in room_avail_day for p in occ):
            violations.append(
                ValidationViolation(
                    category="room_availability_violation",
                    severity="hard",
                    description=f"Room {room.name} is unavailable on {day} periods {occ}.",
                    affected_allocations=[alloc],
                )
            )

        dummy_spec = SessionSpec(
            session_idx=0,
            assignment_id=0,
            section_id=sec_id,
            section_name=sec.name,
            section_periods_per_day=sec_pcount,
            student_count=sec.student_count,
            subject_id=subj_id,
            subject_code=subj.code,
            subject_short_code=subj.short_code or subj.code,
            subject_name=subj.name,
            subject_type=subj.subject_type,
            activity_type=subj.activity_type or "academic",
            faculty_id=fac_id,
            faculty_name=fac.name,
            duration=dur,
            subgroup=subg,
        )
        if is_slot_blocked_by_hard_constraints(dummy_spec, day, sp, room_id, hard_constraints):
            violations.append(
                ValidationViolation(
                    category="custom_constraint_violation",
                    severity="hard",
                    description=f"{sec.name} {subj.code} on {day} P{sp} violates an active hard constraint.",
                    affected_allocations=[alloc],
                )
            )

        for p in occ:
            fac_slots.setdefault((fac_id, day, p), []).append(alloc)
            room_slots.setdefault((room_id, day, p), []).append(alloc)
            if subg == "ALL":
                sec_subg_slots.setdefault((sec_id, "Batch 1", day, p), []).append(alloc)
                sec_subg_slots.setdefault((sec_id, "Batch 2", day, p), []).append(alloc)
            else:
                sec_subg_slots.setdefault((sec_id, subg, day, p), []).append(alloc)
            if subj.subject_type == "theory" and (subj.activity_type or "academic") == "academic":
                fac_theory_slots.setdefault((fac_id, day, p), []).append(alloc)

        fac_day_hours[(fac_id, day)] = fac_day_hours.get((fac_id, day), 0) + dur
        fac_week_hours[fac_id] = fac_week_hours.get(fac_id, 0) + dur
        sec_subj_hours[(sec_id, subj_id, subg)] = sec_subj_hours.get((sec_id, subj_id, subg), 0) + dur
        sec_subj_day_sessions[(sec_id, subj_id, day)] = sec_subj_day_sessions.get((sec_id, subj_id, day), 0) + 1

    # Clashes
    for (fac_id, day, p), items in fac_slots.items():
        if len(items) > 1:
            fac = faculty_map[fac_id]
            violations.append(
                ValidationViolation(
                    category="faculty_clash",
                    severity="hard",
                    description=f"Faculty {fac.name} double-booked on {day} P{p} ({len(items)} sessions).",
                    affected_allocations=items,
                )
            )

    for (sec_id, subg, day, p), items in sec_subg_slots.items():
        if len(items) > 1:
            sec = section_map[sec_id]
            violations.append(
                ValidationViolation(
                    category="section_clash",
                    severity="hard",
                    description=f"Section {sec.name} ({subg}) has {len(items)} overlapping classes on {day} P{p}.",
                    affected_allocations=items,
                )
            )

    for (room_id, day, p), items in room_slots.items():
        if len(items) > 1:
            room = room_map[room_id]
            violations.append(
                ValidationViolation(
                    category="room_clash",
                    severity="hard",
                    description=f"Room {room.name} double-booked on {day} P{p} ({len(items)} sessions).",
                    affected_allocations=items,
                )
            )

    # Meeting conflicts
    for mt in meetings:
        for p in occupied_periods(mt.start_period, mt.duration_periods):
            for fid in (mt.required_attendee_ids or []):
                if (fid, mt.day, p) in fac_slots:
                    fac = faculty_map.get(fid)
                    violations.append(
                        ValidationViolation(
                            category="meeting_conflict",
                            severity="hard",
                            description=f"Meeting '{mt.title}' conflicts with teaching for {fac.name if fac else fid} on {mt.day} P{p}.",
                            affected_allocations=fac_slots[(fid, mt.day, p)],
                        )
                    )
            if mt.room_id and (mt.room_id, mt.day, p) in room_slots:
                violations.append(
                    ValidationViolation(
                        category="meeting_room_conflict",
                        severity="hard",
                        description=f"Meeting '{mt.title}' room conflict on {mt.day} P{p}.",
                        affected_allocations=room_slots[(mt.room_id, mt.day, p)],
                    )
                )

    # Faculty workload & consecutive theory limits
    for (fac_id, day), hrs in fac_day_hours.items():
        fac = faculty_map[fac_id]
        max_day = daily_override.get(fac_id, daily_override.get(None, fac.max_periods_per_day))
        if hrs > max_day:
            violations.append(
                ValidationViolation(
                    category="faculty_workload_violation",
                    severity="hard",
                    description=f"Faculty {fac.name} has {hrs} periods on {day} (max {max_day}).",
                )
            )

    for fac_id, hrs in fac_week_hours.items():
        fac = faculty_map[fac_id]
        if hrs > fac.max_periods_per_week:
            violations.append(
                ValidationViolation(
                    category="faculty_workload_violation",
                    severity="hard",
                    description=f"Faculty {fac.name} has {hrs} weekly periods (max {fac.max_periods_per_week}).",
                )
            )

    for fac_id, fac in faculty_map.items():
        max_consec = consec_override.get(fac_id, consec_override.get(None, fac.max_consecutive_theory))
        for day in working_days:
            run = 0
            for p in range(1, global_periods + 1):
                if (fac_id, day, p) in fac_theory_slots:
                    run += 1
                    if run > max_consec:
                        violations.append(
                            ValidationViolation(
                                category="consecutive_theory_violation",
                                severity="hard",
                                description=f"Faculty {fac.name} has {run} consecutive theory periods on {day} ending P{p} (max {max_consec}).",
                            )
                        )
                        break
                else:
                    run = 0

    # Required weekly subject periods
    sections_to_check = set(checked_section_ids) if checked_section_ids else {a["section_id"] for a in allocations}
    for ta in assignments:
        if ta.section_id not in sections_to_check:
            continue
        subg = ta.subgroup or "ALL"
        actual = sec_subj_hours.get((ta.section_id, ta.subject_id, subg), 0)
        sec = section_map[ta.section_id]
        subj = subject_map[ta.subject_id]
        if actual < ta.periods_per_week:
            violations.append(
                ValidationViolation(
                    category="missing_subject_periods",
                    severity="hard",
                    description=f"{sec.name} ({subg}) {subj.code} has {actual}/{ta.periods_per_week} periods.",
                )
            )
        elif actual > ta.periods_per_week:
            violations.append(
                ValidationViolation(
                    category="excess_subject_periods",
                    severity="hard",
                    description=f"{sec.name} ({subg}) {subj.code} has {actual}/{ta.periods_per_week} periods (excess).",
                )
            )

    # Locked session check
    if locked_allocations:
        current_set = {
            (a["section_id"], a["subject_id"], a["day"], a["start_period"], a["room_id"], a.get("subgroup", "ALL"))
            for a in allocations
        }
        for la in locked_allocations:
            key = (la["section_id"], la["subject_id"], la["day"], la["start_period"], la["room_id"], la.get("subgroup", "ALL"))
            if key not in current_set:
                violations.append(
                    ValidationViolation(
                        category="locked_session_violation",
                        severity="hard",
                        description=f"Locked session {la} was altered or removed.",
                        affected_allocations=[la],
                    )
                )

    # Soft preference metrics (do not affect is_valid, reported separately)
    for fac_id, fac in faculty_map.items():
        for day in working_days:
            run = 0
            for p in range(1, global_periods + 1):
                if (fac_id, day, p) in fac_theory_slots:
                    run += 1
                else:
                    if run == 2 and fac.max_consecutive_theory >= 2:
                        violations.append(
                            ValidationViolation(
                                category="soft_consecutive_theory",
                                severity="soft",
                                description=f"Faculty {fac.name} has 2 back-to-back theory periods on {day} ending P{p - 1}.",
                            )
                        )
                    run = 0

    assumptions = [
        "Room assignments (LH-II-CS, LH-III-CS, LH-IV-CS, CYBER-LAB-1/2) are demonstration assumptions (omitted in source PDFs).",
        "Sem III parallel lab student splits (Batch 1 / Batch 2) are demonstration assumptions.",
        "External departmental commitments (AIDS, EIE, CIVIL, Sem I) lack exact source timings and are excluded from cross-dept clash checks.",
    ]
    return _build_report(violations, assumptions)


def validate_timetable_model(db: Session, timetable_id: int) -> ValidationReport:
    allocs = db.query(Allocation).filter(Allocation.timetable_id == timetable_id).all()
    alloc_dicts = [
        {
            "id": a.id,
            "section_id": a.section_id,
            "subject_id": a.subject_id,
            "faculty_id": a.faculty_id,
            "room_id": a.room_id,
            "day": a.day,
            "start_period": a.start_period,
            "duration": a.duration,
            "subgroup": a.subgroup or "ALL",
            "is_locked": a.is_locked,
        }
        for a in allocs
    ]
    checked_secs = list({a["section_id"] for a in alloc_dicts})
    return validate_allocations(db, alloc_dicts, checked_section_ids=checked_secs)


def _build_report(violations: List[ValidationViolation], assumptions: List[str]) -> ValidationReport:
    hard_count = sum(1 for v in violations if v.severity == "hard")
    soft_count = sum(1 for v in violations if v.severity == "soft")
    warn_count = sum(1 for v in violations if v.severity == "warning")
    return ValidationReport(
        is_valid=(hard_count == 0),
        violation_count=len(violations),
        hard_violation_count=hard_count,
        soft_violation_count=soft_count,
        warning_count=warn_count,
        violations=violations,
        assumptions=assumptions,
        checked_at=datetime.now(timezone.utc).isoformat(),
    )
