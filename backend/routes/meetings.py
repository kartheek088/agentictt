from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Faculty, Meeting, Room
from backend.scheduler.repair import find_common_meeting_slots, find_meeting_conflicts_with_timetable
from backend.schemas import MeetingCreate, MeetingOut, MeetingUpdate
from backend.services.mutation_service import (
    cancel_meeting_tx,
    create_meeting_tx,
    update_meeting_tx,
)

router = APIRouter(prefix="/api/meetings", tags=["meetings"])


def _to_out(m: Meeting, db: Session) -> MeetingOut:
    org = db.query(Faculty).filter(Faculty.id == m.organizer_id).first() if m.organizer_id else None
    room = db.query(Room).filter(Room.id == m.room_id).first() if m.room_id else None
    req_names = [
        f.name
        for f in db.query(Faculty).filter(Faculty.id.in_(m.required_attendee_ids or [])).all()
    ]
    return MeetingOut(
        id=m.id,
        title=m.title,
        meeting_type=m.meeting_type,
        organizer_id=m.organizer_id,
        required_attendee_ids=m.required_attendee_ids or [],
        optional_attendee_ids=m.optional_attendee_ids or [],
        department_id=m.department_id,
        day=m.day,
        date_str=m.date_str,
        start_period=m.start_period,
        duration_periods=m.duration_periods,
        duration_minutes=m.duration_minutes,
        is_fixed=m.is_fixed,
        is_recurring=m.is_recurring,
        room_id=m.room_id,
        priority=m.priority,
        status=m.status,
        notes=m.notes,
        created_at=m.created_at,
        organizer_name=org.name if org else None,
        required_attendee_names=req_names,
        room_name=room.name if room else None,
    )


@router.get("", response_model=List[MeetingOut])
def list_meetings(db: Session = Depends(get_db)):
    return [_to_out(m, db) for m in db.query(Meeting).order_by(Meeting.id.desc()).all()]


@router.get("/conflicts")
def get_meeting_conflicts(db: Session = Depends(get_db)):
    """Check all scheduled meetings against the active timetable."""
    meetings = db.query(Meeting).filter(Meeting.status == "scheduled").order_by(Meeting.id.desc()).all()
    all_conflicts = []
    for m in meetings:
        all_conflicts.extend(find_meeting_conflicts_with_timetable(db, m))
    return {"conflict_count": len(all_conflicts), "conflicts": all_conflicts}


@router.post("/common-slots")
def search_common_slots(payload: dict, db: Session = Depends(get_db)):
    attendee_ids = payload.get("attendee_ids") or [f.id for f in db.query(Faculty).all()]
    day = payload.get("day")
    duration_minutes = int(payload.get("duration_minutes", 60))
    room_id = payload.get("room_id")
    return find_common_meeting_slots(
        db=db,
        attendee_ids=attendee_ids,
        day=day,
        duration_minutes=duration_minutes,
        room_id=room_id,
    )


@router.post("", response_model=MeetingOut, status_code=201)
def create_meeting(payload: MeetingCreate, db: Session = Depends(get_db)):
    res = create_meeting_tx(db, payload)
    if not res["success"]:
        raise HTTPException(status_code=400, detail=res["error"])
    return _to_out(res["meeting"], db)


@router.patch("/{meeting_id}", response_model=MeetingOut)
def update_meeting(meeting_id: int, payload: MeetingUpdate, db: Session = Depends(get_db)):
    res = update_meeting_tx(db, meeting_id, payload)
    if not res["success"]:
        code = 404 if "not found" in res["error"].lower() else 400
        raise HTTPException(status_code=code, detail=res["error"])
    return _to_out(res["meeting"], db)


@router.delete("/{meeting_id}")
def cancel_meeting(meeting_id: int, db: Session = Depends(get_db)):
    res = cancel_meeting_tx(db, meeting_id)
    if not res["success"]:
        raise HTTPException(status_code=404, detail=res["error"])
    return {"cancelled": True, "id": meeting_id}
