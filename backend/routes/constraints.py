from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import CustomConstraint, Faculty, Room, Section, Subject
from backend.schemas import (
    CustomConstraintCreate,
    CustomConstraintOut,
    CustomConstraintUpdate,
)

router = APIRouter(prefix="/api/constraints", tags=["constraints"])


def _to_out(c: CustomConstraint, db: Session) -> CustomConstraintOut:
    sec = db.query(Section).filter(Section.id == c.section_id).first() if c.section_id else None
    subj = db.query(Subject).filter(Subject.id == c.subject_id).first() if c.subject_id else None
    fac = db.query(Faculty).filter(Faculty.id == c.faculty_id).first() if c.faculty_id else None
    room = db.query(Room).filter(Room.id == c.room_id).first() if c.room_id else None
    return CustomConstraintOut(
        id=c.id,
        constraint_type=c.constraint_type,
        section_id=c.section_id,
        subject_id=c.subject_id,
        faculty_id=c.faculty_id,
        room_id=c.room_id,
        day=c.day,
        periods=c.periods,
        hardness=c.hardness,
        is_active=c.is_active,
        description=c.description,
        created_at=c.created_at,
        section_name=sec.name if sec else None,
        subject_code=subj.code if subj else None,
        faculty_name=fac.name if fac else None,
        room_name=room.name if room else None,
    )


@router.get("", response_model=List[CustomConstraintOut])
def list_constraints(db: Session = Depends(get_db)):
    items = db.query(CustomConstraint).order_by(CustomConstraint.id.desc()).all()
    return [_to_out(c, db) for c in items]


@router.post("", response_model=CustomConstraintOut, status_code=201)
def create_constraint(payload: CustomConstraintCreate, db: Session = Depends(get_db)):
    if payload.section_id and not db.query(Section).filter(Section.id == payload.section_id).first():
        raise HTTPException(status_code=400, detail="Invalid section_id")
    if payload.subject_id and not db.query(Subject).filter(Subject.id == payload.subject_id).first():
        raise HTTPException(status_code=400, detail="Invalid subject_id")
    if payload.faculty_id and not db.query(Faculty).filter(Faculty.id == payload.faculty_id).first():
        raise HTTPException(status_code=400, detail="Invalid faculty_id")
    if payload.room_id and not db.query(Room).filter(Room.id == payload.room_id).first():
        raise HTTPException(status_code=400, detail="Invalid room_id")

    c = CustomConstraint(**payload.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return _to_out(c, db)


@router.patch("/{constraint_id}", response_model=CustomConstraintOut)
def update_constraint(constraint_id: int, payload: CustomConstraintUpdate, db: Session = Depends(get_db)):
    c = db.query(CustomConstraint).filter(CustomConstraint.id == constraint_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Constraint not found")
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    db.commit()
    db.refresh(c)
    return _to_out(c, db)


@router.delete("/{constraint_id}")
def delete_constraint(constraint_id: int, db: Session = Depends(get_db)):
    c = db.query(CustomConstraint).filter(CustomConstraint.id == constraint_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Constraint not found")
    db.delete(c)
    db.commit()
    return {"deleted": True, "id": constraint_id}
