import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from ortools.sat.python import cp_model
from sqlalchemy.orm import Session

from backend.config import settings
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
    Timetable,
)
from backend.scheduler.constraints import (
    ConstraintData,
    SessionSpec,
    is_slot_blocked_by_hard_constraints,
    occupied_periods,
    spans_lunch_or_day_boundary,
)
from backend.scheduler.objectives import build_soft_objective


STATUS_MAP = {
    cp_model.OPTIMAL: "OPTIMAL",
    cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE",
    cp_model.UNKNOWN: "UNKNOWN",
    cp_model.MODEL_INVALID: "MODEL_INVALID",
}


@dataclass
class SolverResult:
    status: str  # OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, MODEL_INVALID
    allocations: List[Dict[str, Any]] = field(default_factory=list)
    duration_ms: float = 0.0
    objective_value: Optional[float] = None
    conflicts: List[str] = field(default_factory=list)


def solve_timetable(
    db: Session,
    section_ids: Optional[List[int]] = None,
    extra_constraints: Optional[List[ConstraintData]] = None,
    preserve_existing: bool = True,
    preserve_placement: bool = True,
    time_limit_seconds: Optional[float] = None,
    base_timetable_id: Optional[int] = None,
    optimization_profile: str = "balanced_workload",
    generation_mode: str = "repair",
) -> SolverResult:
    """Run OR-Tools CP-SAT solver across selected sections/batches globally."""
    t0 = time.perf_counter()

    config = db.query(AcademicConfig).first()
    if not config:
        return SolverResult(status="MODEL_INVALID", conflicts=["Academic configuration is missing."])

    working_days: List[str] = list(config.working_days)
    global_max_periods: int = config.periods_per_day
    lunch_after_period: int = config.lunch_after_period

    all_sections = db.query(Section).all()
    if not all_sections:
        return SolverResult(status="MODEL_INVALID", conflicts=["No sections configured."])

    if section_ids is None or len(section_ids) == 0:
        target_section_ids = [s.id for s in all_sections]
    else:
        valid_ids = {s.id for s in all_sections}
        invalid = [sid for sid in section_ids if sid not in valid_ids]
        if invalid:
            return SolverResult(status="MODEL_INVALID", conflicts=[f"Invalid section IDs: {invalid}"])
        target_section_ids = list(dict.fromkeys(section_ids))

    target_section_set = set(target_section_ids)

    assignments = (
        db.query(TeachingAssignment)
        .filter(TeachingAssignment.section_id.in_(target_section_ids))
        .all()
    )
    if not assignments:
        return SolverResult(
            status="MODEL_INVALID",
            conflicts=["No teaching assignments found for the selected sections."],
        )

    faculty_map: Dict[int, Faculty] = {f.id: f for f in db.query(Faculty).all()}
    subject_map: Dict[int, Subject] = {s.id: s for s in db.query(Subject).all()}
    section_map: Dict[int, Section] = {s.id: s for s in all_sections}
    room_map: Dict[int, Room] = {r.id: r for r in db.query(Room).all()}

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
    soft_constraints = [c for c in all_constraints if c.hardness == "soft"]

    # Mandatory recurring scheduled meetings block attendees & rooms
    meetings = db.query(Meeting).filter(Meeting.status == "scheduled", Meeting.is_recurring == True).all()
    meeting_fac_blocked: Set[Tuple[int, str, int]] = set()
    meeting_room_blocked: Set[Tuple[int, str, int]] = set()
    for mt in meetings:
        for p in occupied_periods(mt.start_period, mt.duration_periods):
            for fid in (mt.required_attendee_ids or []):
                meeting_fac_blocked.add((fid, mt.day, p))
            if mt.room_id:
                meeting_room_blocked.add((mt.room_id, mt.day, p))

    # Load base/active timetable allocations
    if base_timetable_id is not None:
        base_tt = db.query(Timetable).filter(Timetable.id == base_timetable_id).first()
    else:
        base_tt = db.query(Timetable).filter(Timetable.is_active == True).first()

    # Fresh generation must not copy historical baseline allocations as previous_placement hints
    effective_preserve_existing = preserve_existing and generation_mode != "fresh"
    if base_tt is not None and base_tt.is_baseline_imported and generation_mode == "fresh":
        effective_preserve_existing = False

    fixed_other_allocations: List[Allocation] = []
    prev_target_allocations: List[Allocation] = []
    if base_tt is not None:
        for alloc in base_tt.allocations:
            if alloc.section_id in target_section_set:
                if effective_preserve_existing or preserve_placement or alloc.is_locked:
                    prev_target_allocations.append(alloc)
            else:
                fixed_other_allocations.append(alloc)

    other_fac_occupied: Set[Tuple[int, str, int]] = set()
    other_room_occupied: Set[Tuple[int, str, int]] = set()
    other_fac_day_count: Dict[Tuple[int, str], int] = {}
    other_fac_week_count: Dict[int, int] = {}

    for alloc in fixed_other_allocations:
        for p in occupied_periods(alloc.start_period, alloc.duration):
            other_fac_occupied.add((alloc.faculty_id, alloc.day, p))
            other_room_occupied.add((alloc.room_id, alloc.day, p))
            other_fac_day_count[(alloc.faculty_id, alloc.day)] = (
                other_fac_day_count.get((alloc.faculty_id, alloc.day), 0) + 1
            )
            other_fac_week_count[alloc.faculty_id] = (
                other_fac_week_count.get(alloc.faculty_id, 0) + 1
            )

    prev_queue: Dict[Tuple[int, int, int, str], List[Allocation]] = {}
    for alloc in prev_target_allocations:
        prev_queue.setdefault(
            (alloc.section_id, alloc.subject_id, alloc.duration, alloc.subgroup or "ALL"), []
        ).append(alloc)

    locked_days = {
        (c.section_id, c.day)
        for c in hard_constraints
        if c.constraint_type == "lock_day" and c.day is not None
    }
    lock_all_labs = any(c.constraint_type == "lock_labs" for c in hard_constraints)
    lock_placement = preserve_placement or any(
        c.constraint_type == "lock_activity" for c in hard_constraints
    )
    locked_sessions_keys = {
        (c.section_id, c.subject_id, c.day)
        for c in hard_constraints
        if c.constraint_type == "lock_session"
    }

    # Check global/faculty overrides for max_consecutive_theory and max_periods_per_day
    consec_override: Dict[Optional[int], int] = {}
    daily_limit_override: Dict[Optional[int], int] = {}
    for c in hard_constraints:
        if c.constraint_type == "max_consecutive_theory" and c.periods:
            consec_override[c.faculty_id] = c.periods[0]
        elif c.constraint_type == "max_periods_per_day" and c.periods:
            daily_limit_override[c.faculty_id] = c.periods[0]

    sessions: List[SessionSpec] = []
    static_conflicts: List[str] = []

    for ta in assignments:
        sec = section_map[ta.section_id]
        subj = subject_map[ta.subject_id]
        fac = faculty_map[ta.faculty_id]
        sec_pcount = sec.periods_per_day or global_max_periods
        subg = ta.subgroup or "ALL"

        eligible_ids = {s.id for s in fac.eligible_subjects}
        if subj.id not in eligible_ids:
            static_conflicts.append(
                f"Faculty {fac.name} is not eligible to teach {subj.code} ({subj.name})."
            )
            continue

        needed_cap = sec.student_count if subg == "ALL" else max(1, sec.student_count // 2)
        compatible_rooms: List[Room] = []
        for r in room_map.values():
            if r.capacity < needed_cap:
                continue
            if subj.subject_type == "theory" and r.room_type != "classroom":
                continue
            if subj.subject_type == "laboratory":
                if r.room_type != "laboratory":
                    continue
                comp_ids = {cs.id for cs in r.compatible_subjects}
                if subj.id not in comp_ids:
                    continue
            compatible_rooms.append(r)

        if not compatible_rooms:
            static_conflicts.append(
                f"No compatible {subj.subject_type} room with capacity >= {needed_cap} "
                f"for {sec.name} ({subg}) - {subj.code}."
            )
            continue

        prev_list = prev_queue.get((ta.section_id, ta.subject_id, ta.session_duration, subg), [])

        for i in range(ta.num_sessions):
            prev_alloc = prev_list[i] if i < len(prev_list) else None
            prev_place = (
                (prev_alloc.day, prev_alloc.start_period, prev_alloc.room_id)
                if prev_alloc is not None
                else None
            )
            must_lock = False
            if prev_alloc is not None:
                if prev_alloc.is_locked:
                    must_lock = True
                elif (None, prev_alloc.day) in locked_days or (sec.id, prev_alloc.day) in locked_days:
                    must_lock = True
                elif lock_all_labs and subj.subject_type == "laboratory":
                    must_lock = True
                elif lock_placement and subj.activity_type == "placement":
                    must_lock = True
                elif (sec.id, subj.id, prev_alloc.day) in locked_sessions_keys:
                    must_lock = True

            spec = SessionSpec(
                session_idx=len(sessions),
                assignment_id=ta.id,
                section_id=sec.id,
                section_name=sec.name,
                section_periods_per_day=sec_pcount,
                student_count=sec.student_count,
                subject_id=subj.id,
                subject_code=subj.code,
                subject_short_code=subj.short_code or subj.code,
                subject_name=subj.name,
                subject_type=subj.subject_type,
                activity_type=subj.activity_type or "academic",
                faculty_id=fac.id,
                faculty_name=fac.name,
                duration=ta.session_duration,
                subgroup=subg,
                previous_placement=prev_place,
                is_locked=must_lock,
            )

            fac_avail = fac.availability or {}
            fac_restr = fac.restricted_timings or {}
            for day in working_days:
                fac_day_periods = set(fac_avail.get(day, list(range(1, global_max_periods + 1))))
                fac_day_blocked = set(fac_restr.get(day, []))
                for sp in range(1, sec_pcount + 1):
                    if spans_lunch_or_day_boundary(sp, spec.duration, sec_pcount, lunch_after_period, gap_after_period=8):
                        continue
                    occ = occupied_periods(sp, spec.duration)

                    if not all(p in fac_day_periods and p not in fac_day_blocked for p in occ):
                        continue
                    if any((fac.id, day, p) in other_fac_occupied or (fac.id, day, p) in meeting_fac_blocked for p in occ):
                        continue

                    for r in compatible_rooms:
                        r_avail = set((r.availability or {}).get(day, list(range(1, global_max_periods + 1))))
                        if not all(p in r_avail for p in occ):
                            continue
                        if any((r.id, day, p) in other_room_occupied or (r.id, day, p) in meeting_room_blocked for p in occ):
                            continue
                        if is_slot_blocked_by_hard_constraints(spec, day, sp, r.id, hard_constraints):
                            continue
                        if spec.is_locked and spec.previous_placement is not None:
                            # If locked (e.g. placement), keep exact day & start_period (allow room match if same)
                            if (day, sp, r.id) != spec.previous_placement:
                                continue
                        spec.valid_placements.append((day, sp, r.id))

            if not spec.valid_placements:
                static_conflicts.append(
                    f"No valid time/room slots for {sec.name} ({subg}) - {subj.code} "
                    f"(faculty {fac.name}, duration {spec.duration})."
                )
            sessions.append(spec)

    if static_conflicts:
        elapsed = (time.perf_counter() - t0) * 1000.0
        return SolverResult(status="INFEASIBLE", duration_ms=elapsed, conflicts=static_conflicts)

    model = cp_model.CpModel()
    x: Dict[Tuple[int, str, int, int], cp_model.IntVar] = {}
    day_to_idx = {d: i for i, d in enumerate(working_days)}
    session_slot_exprs: Dict[int, cp_model.LinearExpr] = {}

    for sess in sessions:
        sess_vars = []
        slot_terms = []
        for day, sp, room_id in sess.valid_placements:
            var = model.NewBoolVar(f"x_{sess.session_idx}_{day}_{sp}_{room_id}")
            x[(sess.session_idx, day, sp, room_id)] = var
            sess_vars.append(var)
            slot_id = day_to_idx[day] * (global_max_periods + 1) + sp
            slot_terms.append(slot_id * var)
        model.AddExactlyOne(sess_vars)
        session_slot_exprs[sess.session_idx] = sum(slot_terms)

    # Symmetry breaking for identical sessions within the same (section, subject, subgroup, duration)
    # when not individually locked
    sym_groups: Dict[Tuple[int, int, str, int], List[int]] = {}
    for sess in sessions:
        if not sess.is_locked:
            sym_groups.setdefault(
                (sess.section_id, sess.subject_id, sess.subgroup, sess.duration), []
            ).append(sess.session_idx)
    for idxs in sym_groups.values():
        for i in range(len(idxs) - 1):
            model.Add(session_slot_exprs[idxs[i]] <= session_slot_exprs[idxs[i + 1]])

    fac_slot_vars: Dict[Tuple[int, str, int], List[cp_model.IntVar]] = {}
    sec_subg_slot_vars: Dict[Tuple[int, str, str, int], List[cp_model.IntVar]] = {}
    room_slot_vars: Dict[Tuple[int, str, int], List[cp_model.IntVar]] = {}
    fac_day_vars: Dict[Tuple[int, str], List[Tuple[int, cp_model.IntVar]]] = {}
    fac_week_vars: Dict[int, List[Tuple[int, cp_model.IntVar]]] = {}
    fac_theory_slot_vars: Dict[Tuple[int, str, int], List[cp_model.IntVar]] = {}
    sec_subj_day_vars: Dict[Tuple[int, int, str], List[cp_model.IntVar]] = {}

    for (s_idx, day, sp, room_id), var in x.items():
        sess = sessions[s_idx]
        for p in occupied_periods(sp, sess.duration):
            fac_slot_vars.setdefault((sess.faculty_id, day, p), []).append(var)
            room_slot_vars.setdefault((room_id, day, p), []).append(var)
            if sess.subgroup == "ALL":
                sec_subg_slot_vars.setdefault((sess.section_id, "Batch 1", day, p), []).append(var)
                sec_subg_slot_vars.setdefault((sess.section_id, "Batch 2", day, p), []).append(var)
            else:
                sec_subg_slot_vars.setdefault((sess.section_id, sess.subgroup, day, p), []).append(var)

            if sess.subject_type == "theory" and sess.activity_type == "academic":
                fac_theory_slot_vars.setdefault((sess.faculty_id, day, p), []).append(var)

        fac_day_vars.setdefault((sess.faculty_id, day), []).append((sess.duration, var))
        fac_week_vars.setdefault(sess.faculty_id, []).append((sess.duration, var))
        sec_subj_day_vars.setdefault((sess.section_id, sess.subject_id, day), []).append(var)

    # 1. Faculty no overlap across ALL batches
    for vlist in fac_slot_vars.values():
        if len(vlist) > 1:
            model.AddAtMostOne(vlist)

    # 2. Section + Subgroup no overlap (allows Batch 1 & Batch 2 parallel labs, blocks full-section overlap)
    for vlist in sec_subg_slot_vars.values():
        if len(vlist) > 1:
            model.AddAtMostOne(vlist)

    # 3. Room no overlap
    for vlist in room_slot_vars.values():
        if len(vlist) > 1:
            model.AddAtMostOne(vlist)

    # 4. Faculty daily and weekly workload limits (with policy & override support)
    for (fac_id, day), items in fac_day_vars.items():
        fac = faculty_map[fac_id]
        already = other_fac_day_count.get((fac_id, day), 0)
        eff_max_day = daily_limit_override.get(fac_id, daily_limit_override.get(None, fac.max_periods_per_day))
        limit = eff_max_day - already
        if limit < 0:
            elapsed = (time.perf_counter() - t0) * 1000.0
            return SolverResult(
                status="INFEASIBLE",
                duration_ms=elapsed,
                conflicts=[f"Faculty {fac.name} already exceeds daily limit ({eff_max_day}) on {day}."],
            )
        model.Add(sum(dur * var for dur, var in items) <= limit)

    for fac_id, items in fac_week_vars.items():
        fac = faculty_map[fac_id]
        already = other_fac_week_count.get(fac_id, 0)
        limit = fac.max_periods_per_week - already
        if limit < 0:
            elapsed = (time.perf_counter() - t0) * 1000.0
            return SolverResult(
                status="INFEASIBLE",
                duration_ms=elapsed,
                conflicts=[f"Faculty {fac.name} already exceeds weekly limit ({fac.max_periods_per_week})."],
            )
        model.Add(sum(dur * var for dur, var in items) <= limit)

    # 5. Hard max_consecutive_theory across consolidated faculty timetable (labs excluded!)
    involved_faculty_ids = sorted({s.faculty_id for s in sessions})
    for fac_id in involved_faculty_ids:
        fac = faculty_map[fac_id]
        max_consec = consec_override.get(fac_id, consec_override.get(None, fac.max_consecutive_theory))
        if max_consec < global_max_periods:
            window = max_consec + 1
            for day in working_days:
                for start_p in range(1, global_max_periods - window + 2):
                    w_vars = []
                    for p in range(start_p, start_p + window):
                        w_vars.extend(fac_theory_slot_vars.get((fac_id, day, p), []))
                    if len(w_vars) > max_consec:
                        model.Add(sum(w_vars) <= max_consec)

    # 6. Hard distribute_subject constraints
    hard_dist_subjects = {
        (c.section_id, c.subject_id)
        for c in hard_constraints
        if c.constraint_type == "distribute_subject" and c.subject_id is not None
    }
    if hard_dist_subjects:
        for (sec_id, subj_id, _day), vlist in sec_subj_day_vars.items():
            if len(vlist) > 1 and ((sec_id, subj_id) in hard_dist_subjects or (None, subj_id) in hard_dist_subjects):
                model.AddAtMostOne(vlist)

    # Soft objective
    fac_pref_map = {
        fid: (faculty_map[fid].preferred_timings or {})
        for fid in involved_faculty_ids
        if faculty_map[fid].preferred_timings
    }
    obj_expr = build_soft_objective(
        model=model,
        sessions=sessions,
        x=x,
        working_days=working_days,
        max_periods_per_day=global_max_periods,
        section_ids=target_section_ids,
        faculty_ids=involved_faculty_ids,
        soft_constraints=soft_constraints,
        preserve_existing=effective_preserve_existing,
        faculty_preferred_timings=fac_pref_map,
        optimization_profile=optimization_profile,
    )
    if not isinstance(obj_expr, int):
        model.Minimize(obj_expr)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit_seconds or settings.SOLVER_TIME_LIMIT_SECONDS)
    solver.parameters.num_search_workers = max(1, int(settings.SOLVER_NUM_WORKERS))

    raw_status = solver.Solve(model)
    status_str = STATUS_MAP.get(raw_status, "UNKNOWN")
    elapsed = (time.perf_counter() - t0) * 1000.0

    if raw_status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        conflicts = []
        if status_str == "INFEASIBLE":
            conflicts.append("No valid timetable exists that satisfies all hard constraints simultaneously.")
        elif status_str == "UNKNOWN":
            conflicts.append("Solver timed out before finding a feasible solution (status UNKNOWN).")
        else:
            conflicts.append(f"Solver ended with status {status_str}.")
        return SolverResult(status=status_str, duration_ms=elapsed, conflicts=conflicts)

    result_allocations: List[Dict[str, Any]] = []
    for (s_idx, day, sp, room_id), var in x.items():
        if solver.Value(var) == 1:
            sess = sessions[s_idx]
            result_allocations.append(
                {
                    "section_id": sess.section_id,
                    "subject_id": sess.subject_id,
                    "faculty_id": sess.faculty_id,
                    "room_id": room_id,
                    "day": day,
                    "start_period": sp,
                    "duration": sess.duration,
                    "subgroup": sess.subgroup,
                    "is_locked": sess.is_locked,
                }
            )

    for alloc in fixed_other_allocations:
        result_allocations.append(
            {
                "section_id": alloc.section_id,
                "subject_id": alloc.subject_id,
                "faculty_id": alloc.faculty_id,
                "room_id": alloc.room_id,
                "day": alloc.day,
                "start_period": alloc.start_period,
                "duration": alloc.duration,
                "subgroup": alloc.subgroup or "ALL",
                "is_locked": alloc.is_locked,
            }
        )

    obj_val = float(solver.ObjectiveValue()) if not isinstance(obj_expr, int) else 0.0
    return SolverResult(
        status=status_str,
        allocations=result_allocations,
        duration_ms=round(elapsed, 2),
        objective_value=obj_val,
        conflicts=[],
    )
