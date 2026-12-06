from typing import Dict, List, Optional, Tuple
from ortools.sat.python import cp_model

from backend.scheduler.constraints import ConstraintData, SessionSpec, occupied_periods


# Typed, normalized optimization profiles (bounded weights; cannot override hard constraints)
OPTIMIZATION_PROFILES: Dict[str, Dict[str, int]] = {
    "balanced_workload": {
        "distribute_subject": 18,
        "distribute_requested": 40,
        "faculty_consecutive_theory": 24,
        "section_consecutive_subject": 20,
        "faculty_daily_peak": 22,
        "soft_custom_constraint": 25,
        "faculty_preferred_timing": 14,
        "preserve_slot": 15,
        "preserve_slot_partial": 8,
        "student_idle_gap": 6,
    },
    "minimum_disruption": {
        "distribute_subject": 10,
        "distribute_requested": 30,
        "faculty_consecutive_theory": 14,
        "section_consecutive_subject": 15,
        "faculty_daily_peak": 10,
        "soft_custom_constraint": 25,
        "faculty_preferred_timing": 10,
        "preserve_slot": 65,
        "preserve_slot_partial": 35,
        "student_idle_gap": 4,
    },
    "meeting_aware": {
        "distribute_subject": 14,
        "distribute_requested": 35,
        "faculty_consecutive_theory": 18,
        "section_consecutive_subject": 18,
        "faculty_daily_peak": 16,
        "soft_custom_constraint": 25,
        "faculty_preferred_timing": 16,
        "preserve_slot": 40,
        "preserve_slot_partial": 20,
        "student_idle_gap": 5,
    },
    "resource_constrained": {
        "distribute_subject": 12,
        "distribute_requested": 30,
        "faculty_consecutive_theory": 12,
        "section_consecutive_subject": 14,
        "faculty_daily_peak": 12,
        "soft_custom_constraint": 20,
        "faculty_preferred_timing": 8,
        "preserve_slot": 25,
        "preserve_slot_partial": 12,
        "student_idle_gap": 4,
    },
    "student_compact": {
        "distribute_subject": 14,
        "distribute_requested": 35,
        "faculty_consecutive_theory": 14,
        "section_consecutive_subject": 16,
        "faculty_daily_peak": 10,
        "soft_custom_constraint": 25,
        "faculty_preferred_timing": 10,
        "preserve_slot": 12,
        "preserve_slot_partial": 6,
        "student_idle_gap": 32,
    },
}


def get_profile_weights(profile: str) -> Dict[str, int]:
    return OPTIMIZATION_PROFILES.get(profile, OPTIMIZATION_PROFILES["balanced_workload"])


def build_soft_objective(
    model: cp_model.CpModel,
    sessions: List[SessionSpec],
    x: Dict[Tuple[int, str, int, int], cp_model.IntVar],
    working_days: List[str],
    max_periods_per_day: int,
    section_ids: List[int],
    faculty_ids: List[int],
    soft_constraints: List[ConstraintData],
    preserve_existing: bool = False,
    faculty_preferred_timings: Optional[Dict[int, Dict[str, List[int]]]] = None,
    optimization_profile: str = "balanced_workload",
) -> cp_model.LinearExpr:
    """Build weighted minimization objective for soft scheduling preferences using a typed profile."""
    w = get_profile_weights(optimization_profile)
    penalties: List[cp_model.LinearExpr] = []

    sec_subj_day_vars: Dict[Tuple[int, int, str], List[cp_model.IntVar]] = {}
    sec_day_period_vars: Dict[Tuple[int, str, int], List[cp_model.IntVar]] = {}
    fac_day_theory_vars: Dict[Tuple[int, str, int], List[cp_model.IntVar]] = {}
    fac_day_load_terms: Dict[Tuple[int, str], List[Tuple[int, cp_model.IntVar]]] = {}
    sec_subj_day_period_vars: Dict[Tuple[int, int, str, int], List[cp_model.IntVar]] = {}

    for (s_idx, day, sp, _room_id), var in x.items():
        sess = sessions[s_idx]
        sec_subj_day_vars.setdefault((sess.section_id, sess.subject_id, day), []).append(var)
        fac_day_load_terms.setdefault((sess.faculty_id, day), []).append((sess.duration, var))
        for p in occupied_periods(sp, sess.duration):
            sec_day_period_vars.setdefault((sess.section_id, day, p), []).append(var)
            if sess.subject_type == "theory" and sess.activity_type == "academic":
                fac_day_theory_vars.setdefault((sess.faculty_id, day, p), []).append(var)
                sec_subj_day_period_vars.setdefault((sess.section_id, sess.subject_id, day, p), []).append(var)

    # 1. Distribute subject sessions across different days
    distributed_subject_ids = {
        c.subject_id for c in soft_constraints
        if c.constraint_type == "distribute_subject" and c.subject_id is not None
    }
    for (sec_id, subj_id, day), vars_list in sec_subj_day_vars.items():
        if len(vars_list) > 1:
            excess = model.NewIntVar(0, len(vars_list), f"dist_{sec_id}_{subj_id}_{day}")
            model.Add(excess >= sum(vars_list) - 1)
            weight = w["distribute_requested"] if subj_id in distributed_subject_ids else w["distribute_subject"]
            penalties.append(weight * excess)

    # 2. Avoid consecutive independent theory classes for a faculty across ALL batches
    for fac_id in faculty_ids:
        for day in working_days:
            for p in range(1, max_periods_per_day):
                v1 = fac_day_theory_vars.get((fac_id, day, p), [])
                v2 = fac_day_theory_vars.get((fac_id, day, p + 1), [])
                if v1 and v2:
                    consec = model.NewBoolVar(f"fac_consec_th_{fac_id}_{day}_{p}")
                    model.Add(sum(v1) + sum(v2) - 1 <= consec)
                    penalties.append(w["faculty_consecutive_theory"] * consec)

    # 3. Avoid consecutive theory periods of the same subject in a section
    for (sec_id, subj_id, day, p), vars_p in sec_subj_day_period_vars.items():
        vars_next = sec_subj_day_period_vars.get((sec_id, subj_id, day, p + 1))
        if vars_next:
            consec = model.NewBoolVar(f"consec_subj_{sec_id}_{subj_id}_{day}_{p}")
            model.Add(sum(vars_p) + sum(vars_next) - 1 <= consec)
            penalties.append(w["section_consecutive_subject"] * consec)

    # 4. Balance faculty daily teaching workload across the week (minimize peak daily load)
    for fac_id in faculty_ids:
        peak = model.NewIntVar(0, max_periods_per_day, f"fac_peak_{fac_id}")
        for day in working_days:
            items = fac_day_load_terms.get((fac_id, day), [])
            if items:
                day_sum = sum(dur * v for dur, v in items)
                model.Add(peak >= day_sum)
        penalties.append(w["faculty_daily_peak"] * peak)

    # 5. Soft custom constraints (avoid_subject_slot, pin_subject_day)
    for c in soft_constraints:
        if c.constraint_type == "avoid_subject_slot":
            for (s_idx, day, sp, _room_id), var in x.items():
                sess = sessions[s_idx]
                if c.subject_id is not None and c.subject_id != sess.subject_id:
                    continue
                if c.section_id is not None and c.section_id != sess.section_id:
                    continue
                if c.day is not None and c.day != day:
                    continue
                if c.periods and not set(occupied_periods(sp, sess.duration)).intersection(set(c.periods)):
                    continue
                penalties.append(w["soft_custom_constraint"] * var)
        elif c.constraint_type == "pin_subject_day":
            for (s_idx, day, sp, _room_id), var in x.items():
                sess = sessions[s_idx]
                if c.subject_id is not None and c.subject_id != sess.subject_id:
                    continue
                if c.section_id is not None and c.section_id != sess.section_id:
                    continue
                if c.day is not None and c.day != day:
                    penalties.append(w["soft_custom_constraint"] * var)

    # 5b. Faculty preferred timings (soft preference)
    if faculty_preferred_timings:
        for (s_idx, day, sp, _room_id), var in x.items():
            sess = sessions[s_idx]
            pref_map = faculty_preferred_timings.get(sess.faculty_id)
            if not pref_map:
                continue
            pref_periods = pref_map.get(day)
            if not pref_periods:
                continue
            pref_set = set(pref_periods)
            occ = occupied_periods(sp, sess.duration)
            if not all(p in pref_set for p in occ):
                penalties.append(w["faculty_preferred_timing"] * var)

    # 5c. Student idle-gap minimization (penalize isolated free periods surrounded by occupied periods)
    gap_weight = w.get("student_idle_gap", 0)
    if gap_weight > 0:
        for sec_id in section_ids:
            for day in working_days:
                for p in range(2, max_periods_per_day):
                    prev_v = sec_day_period_vars.get((sec_id, day, p - 1), [])
                    curr_v = sec_day_period_vars.get((sec_id, day, p), [])
                    next_v = sec_day_period_vars.get((sec_id, day, p + 1), [])
                    if prev_v and next_v:
                        idle = model.NewBoolVar(f"sec_idle_{sec_id}_{day}_{p}")
                        prev_occ = model.NewBoolVar(f"sec_occ_{sec_id}_{day}_{p-1}")
                        next_occ = model.NewBoolVar(f"sec_occ_{sec_id}_{day}_{p+1}")
                        curr_occ = model.NewBoolVar(f"sec_occ_{sec_id}_{day}_{p}")
                        model.Add(sum(prev_v) >= prev_occ)
                        model.Add(sum(next_v) >= next_occ)
                        if curr_v:
                            model.Add(sum(curr_v) <= len(curr_v) * curr_occ)
                        else:
                            model.Add(curr_occ == 0)
                        model.Add(prev_occ + next_occ - curr_occ - 1 <= idle)
                        penalties.append(gap_weight * idle)

    # 6. Preserve existing allocations during modifications
    if preserve_existing:
        for s_idx, sess in enumerate(sessions):
            if sess.previous_placement is not None:
                prev_day, prev_sp, prev_room = sess.previous_placement
                prev_var = x.get((s_idx, prev_day, prev_sp, prev_room))
                if prev_var is not None:
                    penalties.append(w["preserve_slot"] * (1 - prev_var))
                else:
                    same_slot_vars = [
                        v for (si, d, sp, _r), v in x.items()
                        if si == s_idx and d == prev_day and sp == prev_sp
                    ]
                    if same_slot_vars:
                        penalties.append(w["preserve_slot_partial"] * (1 - sum(same_slot_vars)))

    if not penalties:
        return 0
    return sum(penalties)
