from typing import Dict, List, Optional, Tuple
from ortools.sat.python import cp_model

from backend.scheduler.constraints import ConstraintData, SessionSpec, occupied_periods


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
) -> cp_model.LinearExpr:
    """Build weighted minimization objective for soft scheduling preferences."""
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

    # 1. Distribute subject sessions across different days (weight 15, or 35 if requested)
    distributed_subject_ids = {
        c.subject_id for c in soft_constraints
        if c.constraint_type == "distribute_subject" and c.subject_id is not None
    }
    for (sec_id, subj_id, day), vars_list in sec_subj_day_vars.items():
        if len(vars_list) > 1:
            excess = model.NewIntVar(0, len(vars_list), f"dist_{sec_id}_{subj_id}_{day}")
            model.Add(excess >= sum(vars_list) - 1)
            weight = 35 if subj_id in distributed_subject_ids else 15
            penalties.append(weight * excess)

    # 2. Avoid consecutive independent theory classes for a faculty across ALL batches (weight 18)
    for fac_id in faculty_ids:
        for day in working_days:
            for p in range(1, max_periods_per_day):
                v1 = fac_day_theory_vars.get((fac_id, day, p), [])
                v2 = fac_day_theory_vars.get((fac_id, day, p + 1), [])
                if v1 and v2:
                    consec = model.NewBoolVar(f"fac_consec_th_{fac_id}_{day}_{p}")
                    model.Add(sum(v1) + sum(v2) - 1 <= consec)
                    penalties.append(18 * consec)

    # 3. Avoid consecutive theory periods of the same subject in a section (weight 20)
    for (sec_id, subj_id, day, p), vars_p in sec_subj_day_period_vars.items():
        vars_next = sec_subj_day_period_vars.get((sec_id, subj_id, day, p + 1))
        if vars_next:
            consec = model.NewBoolVar(f"consec_subj_{sec_id}_{subj_id}_{day}_{p}")
            model.Add(sum(vars_p) + sum(vars_next) - 1 <= consec)
            penalties.append(20 * consec)

    # 4. Balance faculty daily teaching workload across the week (minimize peak daily load) (weight 10)
    for fac_id in faculty_ids:
        peak = model.NewIntVar(0, max_periods_per_day, f"fac_peak_{fac_id}")
        for day in working_days:
            items = fac_day_load_terms.get((fac_id, day), [])
            if items:
                day_sum = sum(dur * v for dur, v in items)
                model.Add(peak >= day_sum)
        penalties.append(10 * peak)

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
                penalties.append(25 * var)
        elif c.constraint_type == "pin_subject_day":
            for (s_idx, day, sp, _room_id), var in x.items():
                sess = sessions[s_idx]
                if c.subject_id is not None and c.subject_id != sess.subject_id:
                    continue
                if c.section_id is not None and c.section_id != sess.section_id:
                    continue
                if c.day is not None and c.day != day:
                    penalties.append(25 * var)

    # 5b. Faculty preferred timings (soft preference, weight 12 if outside preferred periods)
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
                penalties.append(12 * var)

    # 6. Preserve existing allocations during modifications (weight 45 if moved)
    if preserve_existing:
        for s_idx, sess in enumerate(sessions):
            if sess.previous_placement is not None:
                prev_day, prev_sp, prev_room = sess.previous_placement
                prev_var = x.get((s_idx, prev_day, prev_sp, prev_room))
                if prev_var is not None:
                    penalties.append(45 * (1 - prev_var))
                else:
                    same_slot_vars = [
                        v for (si, d, sp, _r), v in x.items()
                        if si == s_idx and d == prev_day and sp == prev_sp
                    ]
                    if same_slot_vars:
                        penalties.append(20 * (1 - sum(same_slot_vars)))

    if not penalties:
        return 0
    return sum(penalties)
