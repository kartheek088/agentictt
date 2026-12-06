from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from backend.models import (
    AcademicConfig,
    Allocation,
    Faculty,
    Meeting,
    Room,
    Section,
    Subject,
    Timetable,
)
from backend.scheduler.constraints import occupied_periods, spans_lunch_or_day_boundary


def _period_duration_minutes(start_str: str, end_str: str) -> int:
    try:
        sh, sm = map(int, start_str.split(":"))
        eh, em = map(int, end_str.split(":"))
        return (eh * 60 + em) - (sh * 60 + sm)
    except Exception:
        return 50


def find_available_slots_for_query(
    db: Session,
    timetable_id: Optional[int] = None,
    faculty_id: Optional[int] = None,
    section_id: Optional[int] = None,
    room_id: Optional[int] = None,
    duration: int = 1,
) -> Dict[str, Any]:
    """Find free periods for a faculty member, section, and/or room in a timetable."""
    config = db.query(AcademicConfig).first()
    if not config:
        return {"error": "Academic configuration missing.", "slots": []}

    if timetable_id is not None:
        tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    else:
        tt = db.query(Timetable).filter(Timetable.is_active == True).first()

    allocs = tt.allocations if tt else []
    meetings = db.query(Meeting).filter(Meeting.status == "scheduled").all()

    fac_busy = set()
    sec_busy = set()
    room_busy = set()

    for a in allocs:
        for p in occupied_periods(a.start_period, a.duration):
            fac_busy.add((a.faculty_id, a.day, p))
            sec_busy.add((a.section_id, a.day, p))
            room_busy.add((a.room_id, a.day, p))

    for mt in meetings:
        for p in occupied_periods(mt.start_period, mt.duration_periods):
            for fid in (mt.required_attendee_ids or []):
                fac_busy.add((fid, mt.day, p))
            if mt.room_id:
                room_busy.add((mt.room_id, mt.day, p))

    fac = db.query(Faculty).filter(Faculty.id == faculty_id).first() if faculty_id else None
    sec = db.query(Section).filter(Section.id == section_id).first() if section_id else None
    room = db.query(Room).filter(Room.id == room_id).first() if room_id else None
    max_p = sec.periods_per_day if sec else config.periods_per_day

    free_slots: List[Dict[str, Any]] = []
    for day in config.working_days:
        day_free_periods = []
        for sp in range(1, max_p + 1):
            if spans_lunch_or_day_boundary(sp, duration, max_p, config.lunch_after_period, gap_after_period=8):
                continue
            occ = occupied_periods(sp, duration)

            if fac:
                fac_av = set((fac.availability or {}).get(day, list(range(1, config.periods_per_day + 1))))
                fac_restr = set((fac.restricted_timings or {}).get(day, []))
                if not all(p in fac_av and p not in fac_restr for p in occ):
                    continue
                if any((fac.id, day, p) in fac_busy for p in occ):
                    continue
            if sec and any((sec.id, day, p) in sec_busy for p in occ):
                continue
            if room:
                room_av = set((room.availability or {}).get(day, list(range(1, config.periods_per_day + 1))))
                if not all(p in room_av for p in occ):
                    continue
                if any((room.id, day, p) in room_busy for p in occ):
                    continue

            day_free_periods.append(sp if duration == 1 else occ)

        if day_free_periods:
            free_slots.append({"day": day, "periods": day_free_periods})

    return {
        "timetable_id": tt.id if tt else None,
        "timetable_version": tt.version if tt else None,
        "faculty": fac.name if fac else None,
        "section": sec.name if sec else None,
        "room": room.name if room else None,
        "duration": duration,
        "free_slots": free_slots,
    }


def find_common_meeting_slots(
    db: Session,
    attendee_ids: List[int],
    day: Optional[str] = None,
    duration_minutes: int = 60,
    room_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Find common clock-time slots across multiple faculty members."""
    config = db.query(AcademicConfig).first()
    if not config:
        return {"error": "Academic configuration missing.", "matching_slots": []}

    tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    allocs = tt.allocations if tt else []
    meetings = db.query(Meeting).filter(Meeting.status == "scheduled").all()

    fac_map = {f.id: f for f in db.query(Faculty).filter(Faculty.id.in_(attendee_ids)).all()}
    if not fac_map:
        return {"error": "No valid attendees found.", "matching_slots": []}

    timings = {t["period"]: t for t in (config.period_timings or [])}
    # Use periods 1..8 (regular college hours 08:40-16:00) for general dept meetings
    search_max_p = min(8, config.periods_per_day)

    busy_reasons: Dict[Tuple[int, str, int], str] = {}
    room_busy: set = set()
    for a in allocs:
        if a.faculty_id in fac_map:
            subj_lbl = a.subject.short_code or a.subject.code if a.subject else str(a.subject_id)
            sec_lbl = a.section.name if a.section else str(a.section_id)
            for p in occupied_periods(a.start_period, a.duration):
                busy_reasons[(a.faculty_id, a.day, p)] = f"{subj_lbl} ({sec_lbl})"
        if room_id and a.room_id == room_id:
            for p in occupied_periods(a.start_period, a.duration):
                room_busy.add((a.day, p))

    for mt in meetings:
        for p in occupied_periods(mt.start_period, mt.duration_periods):
            for fid in (mt.required_attendee_ids or []):
                if fid in fac_map:
                    busy_reasons[(fid, mt.day, p)] = f"Meeting: {mt.title}"
            if room_id and mt.room_id == room_id:
                room_busy.add((mt.day, p))

    def _search_day(target_day: str) -> List[Dict[str, Any]]:
        found = []
        for sp in range(1, search_max_p + 1):
            # Find minimum consecutive periods starting at sp reaching duration_minutes without crossing lunch/break boundaries awkwardly
            total_min = 0
            dur_p = 0
            for p in range(sp, search_max_p + 1):
                if p > sp and (p - 1) == config.lunch_after_period:
                    break
                pt = timings.get(p)
                total_min += _period_duration_minutes(pt["start"], pt["end"]) if pt else 50
                dur_p += 1
                if total_min >= duration_minutes:
                    break

            if total_min < duration_minutes:
                continue
            occ = occupied_periods(sp, dur_p)
            if room_id and any((target_day, p) in room_busy for p in occ):
                continue

            all_free = True
            for fid, fac in fac_map.items():
                av = set((fac.availability or {}).get(target_day, list(range(1, config.periods_per_day + 1))))
                restr = set((fac.restricted_timings or {}).get(target_day, []))
                for p in occ:
                    if p not in av or p in restr or (fid, target_day, p) in busy_reasons:
                        all_free = False
                        break
                if not all_free:
                    break

            if all_free:
                start_t = timings.get(sp, {}).get("start", f"P{sp}")
                end_t = timings.get(sp + dur_p - 1, {}).get("end", f"P{sp + dur_p - 1}")
                found.append(
                    {
                        "day": target_day,
                        "start_period": sp,
                        "duration_periods": dur_p,
                        "duration_minutes": total_min,
                        "clock_time": f"{start_t}–{end_t}",
                    }
                )
        return found

    target_days = [day] if day else list(config.working_days)
    matches = []
    for d in target_days:
        matches.extend(_search_day(d))

    alternatives = []
    conflicts_summary = []
    if day and not matches:
        for other_d in config.working_days:
            if other_d != day:
                alternatives.extend(_search_day(other_d))
        # Summarize why requested day had conflicts
        for p in range(1, search_max_p + 1):
            busy_here = []
            for fid, fac in fac_map.items():
                if (fid, day, p) in busy_reasons:
                    busy_here.append(f"{fac.name}: {busy_reasons[(fid, day, p)]}")
            if busy_here:
                conflicts_summary.append({"period": p, "busy_count": len(busy_here), "details": busy_here[:4]})

    return {
        "requested_day": day,
        "requested_duration_minutes": duration_minutes,
        "attendee_count": len(fac_map),
        "timetable_version": tt.version if tt else None,
        "matching_slots": matches,
        "alternative_slots": alternatives[:6],
        "day_conflicts": conflicts_summary,
    }


def analyze_faculty_workload(
    db: Session,
    faculty_id: Optional[int] = None,
    timetable_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Compute consolidated cross-batch workload, daily distribution, consecutive theory runs, and meetings."""
    config = db.query(AcademicConfig).first()
    days = config.working_days if config else ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    max_p = config.periods_per_day if config else 10

    if timetable_id is not None:
        tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    else:
        tt = db.query(Timetable).filter(Timetable.is_active == True).first()

    fac_q = db.query(Faculty).order_by(Faculty.id)
    if faculty_id is not None:
        fac_q = fac_q.filter(Faculty.id == faculty_id)
    faculties = fac_q.all()

    allocs = tt.allocations if tt else []
    meetings = db.query(Meeting).filter(Meeting.status == "scheduled").all()

    report: List[Dict[str, Any]] = []
    for fac in faculties:
        fac_allocs = [a for a in allocs if a.faculty_id == fac.id]
        daily_periods = {d: 0 for d in days}
        theory_slots = set()
        lab_periods = 0
        total_allocated = 0

        for a in fac_allocs:
            daily_periods[a.day] = daily_periods.get(a.day, 0) + a.duration
            total_allocated += a.duration
            is_lab = a.subject and a.subject.subject_type == "laboratory"
            if is_lab:
                lab_periods += a.duration
            elif a.subject and (a.subject.activity_type or "academic") == "academic":
                for p in occupied_periods(a.start_period, a.duration):
                    theory_slots.add((a.day, p))

        max_consec_observed = 0
        consec_days = []
        for d in days:
            run = 0
            best_d = 0
            for p in range(1, max_p + 1):
                if (d, p) in theory_slots:
                    run += 1
                    best_d = max(best_d, run)
                else:
                    run = 0
            max_consec_observed = max(max_consec_observed, best_d)
            if best_d > fac.max_consecutive_theory:
                consec_days.append({"day": d, "consecutive_theory": best_d})

        fac_meetings = [
            {"id": m.id, "title": m.title, "day": m.day, "start_period": m.start_period, "duration_periods": m.duration_periods}
            for m in meetings
            if fac.id in (m.required_attendee_ids or [])
        ]

        report.append(
            {
                "faculty_id": fac.id,
                "name": fac.name,
                "designation": fac.designation,
                "is_hod": fac.is_hod,
                "responsibilities": fac.responsibilities,
                "declared_workload_hours": fac.declared_workload_hours,
                "allocated_periods": total_allocated,
                "lab_periods": lab_periods,
                "max_periods_per_day": fac.max_periods_per_day,
                "max_periods_per_week": fac.max_periods_per_week,
                "max_consecutive_theory_limit": fac.max_consecutive_theory,
                "max_consecutive_theory_observed": max_consec_observed,
                "excessive_consecutive_days": consec_days,
                "daily_distribution": daily_periods,
                "remaining_weekly_capacity": max(0, fac.max_periods_per_week - total_allocated),
                "meetings": fac_meetings,
                "external_commitments": fac.external_commitments or [],
            }
        )
    return report


def compare_timetable_versions(
    db: Session,
    current_timetable_id: int,
    previous_timetable_id: int,
) -> Dict[str, Any]:
    """Compare two timetable versions and return changed sessions."""
    curr_tt = db.query(Timetable).filter(Timetable.id == current_timetable_id).first()
    prev_tt = db.query(Timetable).filter(Timetable.id == previous_timetable_id).first()

    if not curr_tt or not prev_tt:
        return {"error": "One or both timetable versions were not found."}

    sec_map = {s.id: s.name for s in db.query(Section).all()}
    subj_map = {s.id: f"{s.short_code or s.code} ({s.code})" for s in db.query(Subject).all()}
    fac_map = {f.id: f.name for f in db.query(Faculty).all()}
    room_map = {r.id: r.name for r in db.query(Room).all()}

    def _sig(a: Allocation) -> Tuple:
        return (a.section_id, a.subject_id, a.faculty_id, a.room_id, a.day, a.start_period, a.duration, a.subgroup)

    def _fmt(a: Allocation) -> Dict[str, Any]:
        return {
            "section": sec_map.get(a.section_id, str(a.section_id)),
            "subject": subj_map.get(a.subject_id, str(a.subject_id)),
            "faculty": fac_map.get(a.faculty_id, str(a.faculty_id)),
            "room": room_map.get(a.room_id, str(a.room_id)),
            "day": a.day,
            "start_period": a.start_period,
            "duration": a.duration,
            "subgroup": a.subgroup or "ALL",
        }

    prev_sigs = {_sig(a): a for a in prev_tt.allocations}
    curr_sigs = {_sig(a): a for a in curr_tt.allocations}

    removed = [_fmt(a) for sig, a in prev_sigs.items() if sig not in curr_sigs]
    added = [_fmt(a) for sig, a in curr_sigs.items() if sig not in prev_sigs]
    unchanged_count = len(set(prev_sigs.keys()).intersection(set(curr_sigs.keys())))

    return {
        "previous_version": prev_tt.version,
        "current_version": curr_tt.version,
        "unchanged_sessions": unchanged_count,
        "removed_or_old_slots": removed,
        "added_or_new_slots": added,
        "total_changes": len(removed) + len(added),
    }


def find_meeting_conflicts_with_timetable(
    db: Session,
    meeting: Meeting,
    timetable_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Return active timetable allocations that conflict with a scheduled meeting."""
    if meeting.status != "scheduled":
        return []
    if timetable_id is not None:
        tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    else:
        tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    if not tt:
        return []

    mt_periods = set(occupied_periods(meeting.start_period, meeting.duration_periods))
    req_ids = set(meeting.required_attendee_ids or [])
    conflicts: List[Dict[str, Any]] = []
    for a in tt.allocations:
        if a.day != meeting.day:
            continue
        a_periods = set(occupied_periods(a.start_period, a.duration))
        overlap = sorted(mt_periods.intersection(a_periods))
        if not overlap:
            continue
        reasons = []
        if a.faculty_id in req_ids:
            reasons.append(f"Faculty {a.faculty.name if a.faculty else a.faculty_id} is teaching")
        if meeting.room_id and a.room_id == meeting.room_id:
            reasons.append(f"Room {a.room.name if a.room else a.room_id} is occupied")
        if reasons:
            conflicts.append(
                {
                    "meeting_id": meeting.id,
                    "meeting_title": meeting.title,
                    "day": a.day,
                    "periods": overlap,
                    "section": a.section.name if a.section else str(a.section_id),
                    "subject": (a.subject.short_code or a.subject.code) if a.subject else str(a.subject_id),
                    "faculty": a.faculty.name if a.faculty else str(a.faculty_id),
                    "reason": "; ".join(reasons),
                }
            )
    return conflicts
