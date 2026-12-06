from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class SessionSpec:
    """One atomic schedulable teaching session (theory, lab, or activity)."""
    session_idx: int
    assignment_id: int
    section_id: int
    section_name: str
    section_periods_per_day: int
    student_count: int
    subject_id: int
    subject_code: str
    subject_short_code: str
    subject_name: str
    subject_type: str  # "theory" or "laboratory"
    activity_type: str  # academic, placement, internship, library, nptel, aptitude, skill
    faculty_id: int
    faculty_name: str
    duration: int
    subgroup: str = "ALL"  # "ALL", "Batch 1", "Batch 2"
    valid_placements: List[Tuple[str, int, int]] = field(default_factory=list)
    previous_placement: Optional[Tuple[str, int, int]] = None
    is_locked: bool = False


@dataclass
class ConstraintData:
    constraint_type: str
    section_id: Optional[int] = None
    subject_id: Optional[int] = None
    faculty_id: Optional[int] = None
    room_id: Optional[int] = None
    day: Optional[str] = None
    periods: Optional[List[int]] = None
    hardness: str = "hard"
    description: str = ""


def spans_lunch_or_day_boundary(
    start_period: int,
    duration: int,
    periods_per_day: int,
    lunch_after_period: int,
    gap_after_period: int = 8,
) -> bool:
    """Return True if [start_period, start_period + duration - 1] crosses lunch, gap, or day end.

    Note: Short breaks (after P2 and P6) MAY be spanned by 4-period laboratory blocks
    and 4-period MOOC/placement blocks as observed in the reference college timetables.
    """
    end_period = start_period + duration - 1
    if start_period < 1 or end_period > periods_per_day:
        return True
    if duration > 1:
        if start_period <= lunch_after_period < end_period:
            return True
        if gap_after_period and start_period <= gap_after_period < end_period:
            return True
    return False


def occupied_periods(start_period: int, duration: int) -> List[int]:
    return list(range(start_period, start_period + duration))


def is_slot_blocked_by_hard_constraints(
    session: SessionSpec,
    day: str,
    start_period: int,
    room_id: int,
    hard_constraints: List[ConstraintData],
) -> bool:
    """Check whether a candidate (day, start_period, room_id) violates a user hard constraint."""
    occ = set(occupied_periods(start_period, session.duration))

    for c in hard_constraints:
        if c.hardness != "hard":
            continue

        if c.constraint_type == "avoid_subject_slot":
            if c.subject_id is not None and c.subject_id != session.subject_id:
                continue
            if c.section_id is not None and c.section_id != session.section_id:
                continue
            if c.day is not None and c.day != day:
                continue
            if c.periods:
                if occ.intersection(set(c.periods)):
                    return True
            else:
                return True

        elif c.constraint_type == "pin_subject_day":
            if c.subject_id is not None and c.subject_id != session.subject_id:
                continue
            if c.section_id is not None and c.section_id != session.section_id:
                continue
            if c.day is not None and c.day != day:
                return True
            if c.periods and not occ.intersection(set(c.periods)):
                return True

        elif c.constraint_type == "faculty_unavailable":
            if c.faculty_id is not None and c.faculty_id != session.faculty_id:
                continue
            if c.day is not None and c.day != day:
                continue
            if c.periods:
                if occ.intersection(set(c.periods)):
                    return True
            else:
                return True

        elif c.constraint_type == "room_unavailable":
            if c.room_id is not None and c.room_id != room_id:
                continue
            if c.day is not None and c.day != day:
                continue
            if c.periods:
                if occ.intersection(set(c.periods)):
                    return True
            else:
                return True

    return False
