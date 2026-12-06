from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.models import (
    AcademicConfig,
    AppContext,
    CustomConstraint,
    Faculty,
    Meeting,
    Room,
    Section,
    Subject,
)
from backend.scheduler.repair import find_meeting_conflicts_with_timetable
from backend.schemas import (
    CustomConstraintCreate,
    CustomConstraintUpdate,
    MeetingCreate,
    MeetingUpdate,
    SUPPORTED_CONSTRAINT_TYPES,
)


def _bump_context_version(db: Session) -> None:
    ctx = db.query(AppContext).first()
    if ctx:
        ctx.context_version = (ctx.context_version or 1) + 1


def create_constraint_tx(db: Session, payload: CustomConstraintCreate) -> Dict[str, Any]:
    """Validate and atomically persist a CustomConstraint."""
    if payload.constraint_type not in SUPPORTED_CONSTRAINT_TYPES:
        return {"success": False, "error": f"Unsupported constraint_type '{payload.constraint_type}'."}

    if payload.section_id and not db.query(Section).filter(Section.id == payload.section_id).first():
        return {"success": False, "error": f"Section id {payload.section_id} not found."}
    if payload.subject_id and not db.query(Subject).filter(Subject.id == payload.subject_id).first():
        return {"success": False, "error": f"Subject id {payload.subject_id} not found."}
    if payload.faculty_id and not db.query(Faculty).filter(Faculty.id == payload.faculty_id).first():
        return {"success": False, "error": f"Faculty id {payload.faculty_id} not found."}
    if payload.room_id and not db.query(Room).filter(Room.id == payload.room_id).first():
        return {"success": False, "error": f"Room id {payload.room_id} not found."}

    try:
        c = CustomConstraint(**payload.model_dump())
        db.add(c)
        _bump_context_version(db)
        db.commit()
        db.refresh(c)
        return {"success": True, "constraint": c}
    except Exception as exc:
        db.rollback()
        return {"success": False, "error": str(exc)}


def update_constraint_tx(db: Session, constraint_id: int, payload: CustomConstraintUpdate) -> Dict[str, Any]:
    c = db.query(CustomConstraint).filter(CustomConstraint.id == constraint_id).first()
    if not c:
        return {"success": False, "error": f"Constraint id {constraint_id} not found."}
    try:
        for k, v in payload.model_dump(exclude_none=True).items():
            setattr(c, k, v)
        _bump_context_version(db)
        db.commit()
        db.refresh(c)
        return {"success": True, "constraint": c}
    except Exception as exc:
        db.rollback()
        return {"success": False, "error": str(exc)}


def delete_constraint_tx(db: Session, constraint_id: int) -> Dict[str, Any]:
    c = db.query(CustomConstraint).filter(CustomConstraint.id == constraint_id).first()
    if not c:
        return {"success": False, "error": f"Constraint id {constraint_id} not found."}
    desc = c.description
    try:
        db.delete(c)
        _bump_context_version(db)
        db.commit()
        return {"success": True, "removed_id": constraint_id, "description": desc}
    except Exception as exc:
        db.rollback()
        return {"success": False, "error": str(exc)}


def create_meeting_tx(db: Session, payload: MeetingCreate) -> Dict[str, Any]:
    """Validate and atomically create a Meeting, returning timetable conflict diagnostics."""
    cfg = db.query(AcademicConfig).first()
    valid_days = set(cfg.working_days) if cfg else {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday"}
    if payload.day not in valid_days:
        return {"success": False, "error": f"Invalid day '{payload.day}'. Valid days: {sorted(valid_days)}"}

    if payload.room_id and not db.query(Room).filter(Room.id == payload.room_id).first():
        return {"success": False, "error": f"Room id {payload.room_id} not found."}

    attendee_ids = payload.required_attendee_ids
    if attendee_ids:
        existing_ids = {f.id for f in db.query(Faculty.id).filter(Faculty.id.in_(attendee_ids)).all()}
        missing = [fid for fid in attendee_ids if fid not in existing_ids]
        if missing:
            return {"success": False, "error": f"Invalid attendee faculty IDs: {missing}"}

    try:
        m = Meeting(**payload.model_dump(), status="scheduled")
        db.add(m)
        _bump_context_version(db)
        db.commit()
        db.refresh(m)
        conflicts = find_meeting_conflicts_with_timetable(db, m)
        return {
            "success": True,
            "meeting": m,
            "conflicts": conflicts,
            "requires_timetable_regeneration": len(conflicts) > 0,
        }
    except Exception as exc:
        db.rollback()
        return {"success": False, "error": str(exc)}


def update_meeting_tx(db: Session, meeting_id: int, payload: MeetingUpdate) -> Dict[str, Any]:
    m = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not m:
        return {"success": False, "error": f"Meeting {meeting_id} not found."}
    if payload.room_id is not None and not db.query(Room).filter(Room.id == payload.room_id).first():
        return {"success": False, "error": f"Room id {payload.room_id} not found."}
    try:
        for k, v in payload.model_dump(exclude_none=True).items():
            setattr(m, k, v)
        _bump_context_version(db)
        db.commit()
        db.refresh(m)
        conflicts = find_meeting_conflicts_with_timetable(db, m) if m.status == "scheduled" else []
        return {
            "success": True,
            "meeting": m,
            "conflicts": conflicts,
            "requires_timetable_regeneration": len(conflicts) > 0,
        }
    except Exception as exc:
        db.rollback()
        return {"success": False, "error": str(exc)}


def cancel_meeting_tx(db: Session, meeting_id: int) -> Dict[str, Any]:
    m = db.query(Meeting).filter(Meeting.id == meeting_id).first()
    if not m:
        return {"success": False, "error": f"Meeting {meeting_id} not found."}
    try:
        m.status = "cancelled"
        _bump_context_version(db)
        db.commit()
        db.refresh(m)
        return {"success": True, "meeting": m}
    except Exception as exc:
        db.rollback()
        return {"success": False, "error": str(exc)}
