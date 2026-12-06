from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
import io

from backend.database import get_db
from backend.models import AppContext, Section, Timetable
from backend.scheduler.constraints import ConstraintData
from backend.scheduler.repair import compare_timetable_versions
from backend.scheduler.validator import validate_timetable_model
from backend.schemas import (
    GenerateTimetableRequest,
    ModifyTimetableRequest,
    TimetableOut,
    TimetableSummaryOut,
    ValidationReport,
)
from backend.services.export_service import export_timetable_to_excel
from backend.services.timetable_service import (
    format_timetable_out,
    format_timetable_summary,
    generate_and_save_timetable,
)

router = APIRouter(prefix="/api/timetables", tags=["timetables"])


@router.post("/generate")
def generate_timetable_endpoint(payload: GenerateTimetableRequest, db: Session = Depends(get_db)):
    res = generate_and_save_timetable(
        db=db,
        section_ids=payload.section_ids,
        preserve_existing=payload.preserve_existing,
        preserve_placement=payload.preserve_placement,
        time_limit_seconds=payload.time_limit_seconds,
        notes=payload.notes,
        optimization_profile=payload.optimization_profile,
        generation_mode=payload.generation_mode,
    )
    if not res["success"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Timetable generation failed",
                "status": res["status"],
                "conflicts": res["conflicts"],
                "duration_ms": res["duration_ms"],
            },
        )
    return res


@router.get("", response_model=List[TimetableSummaryOut])
def list_timetables(db: Session = Depends(get_db)):
    tts = db.query(Timetable).order_by(Timetable.version.desc()).all()
    return [format_timetable_summary(tt) for tt in tts]


@router.get("/compare")
def compare_timetables_endpoint(
    current_id: Optional[int] = None,
    previous_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    if current_id is None or previous_id is None:
        tts = db.query(Timetable).order_by(Timetable.version.desc()).limit(2).all()
        if len(tts) < 2:
            raise HTTPException(status_code=400, detail="Need at least two timetable versions to compare.")
        current_id = current_id or tts[0].id
        previous_id = previous_id or tts[1].id
    return compare_timetable_versions(db, current_id, previous_id)


@router.get("/{timetable_id}", response_model=TimetableOut)
def get_timetable(timetable_id: int, db: Session = Depends(get_db)):
    tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not tt:
        raise HTTPException(status_code=404, detail="Timetable not found")
    return format_timetable_out(tt)


@router.post("/{timetable_id}/activate", response_model=TimetableOut)
def activate_timetable(timetable_id: int, db: Session = Depends(get_db)):
    tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not tt:
        raise HTTPException(status_code=404, detail="Timetable not found")
    db.query(Timetable).filter(Timetable.is_active == True).update({"is_active": False})
    tt.is_active = True
    ctx = db.query(AppContext).first()
    if ctx:
        ctx.active_timetable_id = tt.id
    db.commit()
    db.refresh(tt)
    return format_timetable_out(tt)


@router.post("/{timetable_id}/validate", response_model=ValidationReport)
def validate_timetable_endpoint(timetable_id: int, db: Session = Depends(get_db)):
    tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not tt:
        raise HTTPException(status_code=404, detail="Timetable not found")
    report = validate_timetable_model(db, timetable_id)
    tt.validation_status = "valid" if report.is_valid else "invalid"
    tt.validation_report = report.model_dump()
    db.commit()
    return report


@router.post("/{timetable_id}/modify")
def modify_timetable_endpoint(
    timetable_id: int,
    payload: ModifyTimetableRequest,
    db: Session = Depends(get_db),
):
    tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not tt:
        raise HTTPException(status_code=404, detail="Timetable not found")

    extra: List[ConstraintData] = []
    if payload.constraint is not None:
        c = payload.constraint
        extra.append(
            ConstraintData(
                constraint_type=c.constraint_type,
                section_id=c.section_id,
                subject_id=c.subject_id,
                faculty_id=c.faculty_id,
                room_id=c.room_id,
                day=c.day,
                periods=c.periods,
                hardness=c.hardness,
                description=c.description,
            )
        )
    if payload.move_session is not None:
        ms = payload.move_session
        extra.append(
            ConstraintData(
                constraint_type="pin_subject_day",
                section_id=ms.get("section_id"),
                subject_id=ms.get("subject_id"),
                day=ms.get("day"),
                periods=[ms["start_period"]] if ms.get("start_period") else None,
                hardness="hard",
                description=payload.notes,
            )
        )

    res = generate_and_save_timetable(
        db=db,
        section_ids=tt.section_ids,
        preserve_existing=payload.preserve_existing,
        time_limit_seconds=payload.time_limit_seconds,
        notes=payload.notes,
        extra_constraints=extra,
        persist_constraint=payload.constraint,
        base_timetable_id=tt.id,
        optimization_profile=payload.optimization_profile,
        generation_mode=payload.generation_mode,
    )
    if not res["success"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Modification failed; previous timetable preserved.",
                "status": res["status"],
                "conflicts": res["conflicts"],
                "duration_ms": res["duration_ms"],
            },
        )
    return res


@router.get("/{timetable_id}/export")
def export_timetable_endpoint(
    timetable_id: int,
    section_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    tt = db.query(Timetable).filter(Timetable.id == timetable_id).first()
    if not tt:
        raise HTTPException(status_code=404, detail="Timetable not found")
    if section_id is not None:
        sec = db.query(Section).filter(Section.id == section_id).first()
        if not sec:
            raise HTTPException(status_code=404, detail="Section not found")
        safe_name = sec.name.replace(" ", "_").replace("(", "").replace(")", "")
        filename = f"{safe_name}_v{tt.version}.xlsx"
    else:
        filename = f"timetable_v{tt.version}.xlsx"
    excel_bytes = export_timetable_to_excel(db, timetable_id, section_id=section_id)
    return StreamingResponse(
        io.BytesIO(excel_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
