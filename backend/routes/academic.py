import base64
import tempfile
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.reference_importer import WORKLOAD_XLSX, parse_excel_workload
from backend.models import (
    AcademicConfig,
    AppContext,
    CustomConstraint,
    DataDiscrepancy,
    Department,
    Faculty,
    Meeting,
    Room,
    Section,
    Subject,
    TeachingAssignment,
    Timetable,
)
from backend.scheduler.repair import analyze_faculty_workload
from backend.schemas import (
    AcademicConfigOut,
    AcademicConfigUpdate,
    AppContextOut,
    DashboardStatsOut,
    DataDiscrepancyOut,
    DepartmentOut,
    FacultyCreate,
    FacultyOut,
    FacultyUpdate,
    RoomCreate,
    RoomOut,
    RoomUpdate,
    SectionCreate,
    SectionOut,
    SectionUpdate,
    SubjectCreate,
    SubjectOut,
    SubjectUpdate,
    TeachingAssignmentCreate,
    TeachingAssignmentOut,
    TeachingAssignmentUpdate,
)
from backend.services.timetable_service import format_timetable_summary

router = APIRouter(prefix="/api", tags=["academic"])


def _ai_available() -> bool:
    return settings.is_ai_configured


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    from backend.placement.database import check_placement_db_health

    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    pl_db_status = check_placement_db_health() if settings.PLACEMENT_AGENT_ENABLED else "disabled"
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "placement_database": pl_db_status,
        "placement_agent_enabled": settings.PLACEMENT_AGENT_ENABLED,
        "orchestrator_available": True,
        "ai_available": _ai_available(),
        "gemini_model": settings.active_model_name,
        "llm_provider": settings.active_llm_provider,
    }


@router.get("/context", response_model=AppContextOut)
def get_context(db: Session = Depends(get_db)):
    ctx = db.query(AppContext).first()
    dept = db.query(Department).filter(Department.id == ctx.active_department_id).first() if ctx and ctx.active_department_id else None
    tt = db.query(Timetable).filter(Timetable.id == ctx.active_timetable_id).first() if ctx and ctx.active_timetable_id else None
    if tt is None:
        tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    return AppContextOut(
        active_department_id=ctx.active_department_id if ctx else None,
        active_department_name=dept.name if dept else None,
        active_section_ids=ctx.active_section_ids if ctx else [],
        active_timetable_id=tt.id if tt else None,
        active_timetable_version=tt.version if tt else None,
        active_faculty_id=ctx.active_faculty_id if ctx else None,
        ai_available=_ai_available(),
        gemini_model=settings.active_model_name,
    )


@router.put("/context", response_model=AppContextOut)
def update_context(payload: dict, db: Session = Depends(get_db)):
    ctx = db.query(AppContext).first()
    if not ctx:
        ctx = AppContext(id=1)
        db.add(ctx)
    if "active_department_id" in payload:
        ctx.active_department_id = payload["active_department_id"]
    if "active_section_ids" in payload and isinstance(payload["active_section_ids"], list):
        ctx.active_section_ids = payload["active_section_ids"]
    if "active_faculty_id" in payload:
        ctx.active_faculty_id = payload["active_faculty_id"]
    db.commit()
    return get_context(db)


@router.get("/dashboard", response_model=DashboardStatsOut)
def get_dashboard(db: Session = Depends(get_db)):
    active_tt = db.query(Timetable).filter(Timetable.is_active == True).first()
    return DashboardStatsOut(
        departments_count=db.query(Department).count(),
        faculty_count=db.query(Faculty).count(),
        sections_count=db.query(Section).count(),
        subjects_count=db.query(Subject).count(),
        classrooms_count=db.query(Room).filter(Room.room_type == "classroom").count(),
        laboratories_count=db.query(Room).filter(Room.room_type == "laboratory").count(),
        teaching_assignments_count=db.query(TeachingAssignment).count(),
        active_constraints_count=db.query(CustomConstraint).filter(CustomConstraint.is_active == True).count(),
        meetings_count=db.query(Meeting).filter(Meeting.status == "scheduled").count(),
        discrepancies_count=db.query(DataDiscrepancy).count(),
        timetables_count=db.query(Timetable).count(),
        active_timetable=format_timetable_summary(active_tt) if active_tt else None,
        ai_available=_ai_available(),
    )


@router.get("/discrepancies", response_model=List[DataDiscrepancyOut])
def list_discrepancies(db: Session = Depends(get_db)):
    return db.query(DataDiscrepancy).order_by(DataDiscrepancy.id).all()


class WorkloadUploadPayload(BaseModel):
    filename: str
    content_base64: str


@router.get("/reference/workload-preview")
def get_reference_workload_preview():
    """Parse and return the built-in ODD SEM 26-27 WORKLOAD.xlsx rows."""
    data = parse_excel_workload(WORKLOAD_XLSX)
    return {
        "source_file": WORKLOAD_XLSX.name,
        "exists": WORKLOAD_XLSX.exists(),
        "odd_count": len(data["odd_rows"]),
        "even_count": len(data["even_rows"]),
        "odd_rows": data["odd_rows"],
        "even_rows": data["even_rows"],
    }


@router.post("/reference/parse-workload")
def parse_uploaded_workload(payload: WorkloadUploadPayload):
    """Parse an uploaded .xlsx workload file (base64) without altering existing DB data."""
    if not payload.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only .xlsx Excel files are supported.")
    try:
        raw_bytes = base64.b64decode(payload.content_base64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid base64 payload: {exc}")
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=True) as tmp:
        tmp.write(raw_bytes)
        tmp.flush()
        data = parse_excel_workload(Path(tmp.name))
    return {
        "source_file": payload.filename,
        "odd_count": len(data["odd_rows"]),
        "even_count": len(data["even_rows"]),
        "odd_rows": data["odd_rows"],
        "even_rows": data["even_rows"],
    }


@router.get("/faculty/workload")
def get_faculty_workload_endpoint(timetable_id: int | None = None, db: Session = Depends(get_db)):
    return analyze_faculty_workload(db, timetable_id=timetable_id)


@router.get("/departments", response_model=List[DepartmentOut])
def list_departments(db: Session = Depends(get_db)):
    return db.query(Department).order_by(Department.id).all()


# ---------- Faculty CRUD ----------
def _faculty_to_out(f: Faculty) -> FacultyOut:
    return FacultyOut(
        id=f.id,
        name=f.name,
        department_id=f.department_id,
        department_code=f.department.code if f.department else None,
        max_periods_per_day=f.max_periods_per_day,
        max_periods_per_week=f.max_periods_per_week,
        designation=f.designation,
        is_hod=f.is_hod,
        responsibilities=f.responsibilities,
        declared_workload_hours=f.declared_workload_hours,
        max_consecutive_theory=f.max_consecutive_theory,
        max_consecutive_lab=f.max_consecutive_lab,
        min_non_teaching_periods=f.min_non_teaching_periods,
        preferred_timings=f.preferred_timings or {},
        restricted_timings=f.restricted_timings or {},
        external_commitments=f.external_commitments or [],
        availability=f.availability or {},
        eligible_subject_ids=[s.id for s in f.eligible_subjects],
        eligible_subject_codes=[s.code for s in f.eligible_subjects],
    )


@router.get("/faculty", response_model=List[FacultyOut])
def list_faculty(db: Session = Depends(get_db)):
    return [_faculty_to_out(f) for f in db.query(Faculty).order_by(Faculty.id).all()]


@router.post("/faculty", response_model=FacultyOut, status_code=201)
def create_faculty(payload: FacultyCreate, db: Session = Depends(get_db)):
    if not db.query(Department).filter(Department.id == payload.department_id).first():
        raise HTTPException(status_code=400, detail="Invalid department_id")
    subjects = db.query(Subject).filter(Subject.id.in_(payload.eligible_subject_ids)).all() if payload.eligible_subject_ids else []
    avail = payload.availability
    if not avail:
        cfg = db.query(AcademicConfig).first()
        days = cfg.working_days if cfg else ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        pcount = cfg.periods_per_day if cfg else 7
        avail = {d: list(range(1, pcount + 1)) for d in days}

    f = Faculty(
        name=payload.name,
        department_id=payload.department_id,
        max_periods_per_day=payload.max_periods_per_day,
        max_periods_per_week=payload.max_periods_per_week,
        availability=avail,
        eligible_subjects=subjects,
    )
    db.add(f)
    db.commit()
    db.refresh(f)
    return _faculty_to_out(f)


@router.put("/faculty/{faculty_id}", response_model=FacultyOut)
def update_faculty(faculty_id: int, payload: FacultyUpdate, db: Session = Depends(get_db)):
    f = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if not f:
        raise HTTPException(status_code=404, detail="Faculty not found")
    if payload.name is not None:
        f.name = payload.name
    if payload.department_id is not None:
        f.department_id = payload.department_id
    if payload.max_periods_per_day is not None:
        f.max_periods_per_day = payload.max_periods_per_day
    if payload.max_periods_per_week is not None:
        f.max_periods_per_week = payload.max_periods_per_week
    if payload.availability is not None:
        f.availability = payload.availability
    if payload.eligible_subject_ids is not None:
        f.eligible_subjects = db.query(Subject).filter(Subject.id.in_(payload.eligible_subject_ids)).all()
    db.commit()
    db.refresh(f)
    return _faculty_to_out(f)


@router.delete("/faculty/{faculty_id}")
def delete_faculty(faculty_id: int, db: Session = Depends(get_db)):
    f = db.query(Faculty).filter(Faculty.id == faculty_id).first()
    if not f:
        raise HTTPException(status_code=404, detail="Faculty not found")
    db.delete(f)
    db.commit()
    return {"deleted": True, "id": faculty_id}


# ---------- Subject CRUD ----------
def _subject_to_out(s: Subject) -> SubjectOut:
    return SubjectOut(
        id=s.id,
        name=s.name,
        code=s.code,
        department_id=s.department_id,
        department_code=s.department.code if s.department else None,
        semester=s.semester,
        subject_type=s.subject_type,
    )


@router.get("/subjects", response_model=List[SubjectOut])
def list_subjects(db: Session = Depends(get_db)):
    return [_subject_to_out(s) for s in db.query(Subject).order_by(Subject.id).all()]


@router.post("/subjects", response_model=SubjectOut, status_code=201)
def create_subject(payload: SubjectCreate, db: Session = Depends(get_db)):
    if db.query(Subject).filter(Subject.code == payload.code).first():
        raise HTTPException(status_code=400, detail=f"Subject code {payload.code} already exists")
    s = Subject(**payload.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return _subject_to_out(s)


@router.put("/subjects/{subject_id}", response_model=SubjectOut)
def update_subject(subject_id: int, payload: SubjectUpdate, db: Session = Depends(get_db)):
    s = db.query(Subject).filter(Subject.id == subject_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Subject not found")
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    return _subject_to_out(s)


@router.delete("/subjects/{subject_id}")
def delete_subject(subject_id: int, db: Session = Depends(get_db)):
    s = db.query(Subject).filter(Subject.id == subject_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Subject not found")
    db.delete(s)
    db.commit()
    return {"deleted": True, "id": subject_id}


# ---------- Section CRUD ----------
def _section_to_out(s: Section) -> SectionOut:
    return SectionOut(
        id=s.id,
        department_id=s.department_id,
        department_code=s.department.code if s.department else None,
        academic_year=s.academic_year,
        semester=s.semester,
        name=s.name,
        student_count=s.student_count,
    )


@router.get("/sections", response_model=List[SectionOut])
def list_sections(db: Session = Depends(get_db)):
    return [_section_to_out(s) for s in db.query(Section).order_by(Section.id).all()]


@router.post("/sections", response_model=SectionOut, status_code=201)
def create_section(payload: SectionCreate, db: Session = Depends(get_db)):
    if db.query(Section).filter(Section.name == payload.name).first():
        raise HTTPException(status_code=400, detail=f"Section {payload.name} already exists")
    s = Section(**payload.model_dump())
    db.add(s)
    db.commit()
    db.refresh(s)
    return _section_to_out(s)


@router.put("/sections/{section_id}", response_model=SectionOut)
def update_section(section_id: int, payload: SectionUpdate, db: Session = Depends(get_db)):
    s = db.query(Section).filter(Section.id == section_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Section not found")
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    return _section_to_out(s)


@router.delete("/sections/{section_id}")
def delete_section(section_id: int, db: Session = Depends(get_db)):
    s = db.query(Section).filter(Section.id == section_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Section not found")
    db.delete(s)
    db.commit()
    return {"deleted": True, "id": section_id}


# ---------- Room CRUD ----------
def _room_to_out(r: Room) -> RoomOut:
    return RoomOut(
        id=r.id,
        name=r.name,
        room_type=r.room_type,
        capacity=r.capacity,
        availability=r.availability or {},
        compatible_subject_ids=[s.id for s in r.compatible_subjects],
        compatible_subject_codes=[s.code for s in r.compatible_subjects],
    )


@router.get("/rooms", response_model=List[RoomOut])
def list_rooms(db: Session = Depends(get_db)):
    return [_room_to_out(r) for r in db.query(Room).order_by(Room.id).all()]


@router.post("/rooms", response_model=RoomOut, status_code=201)
def create_room(payload: RoomCreate, db: Session = Depends(get_db)):
    if db.query(Room).filter(Room.name == payload.name).first():
        raise HTTPException(status_code=400, detail=f"Room {payload.name} already exists")
    avail = payload.availability
    if not avail:
        cfg = db.query(AcademicConfig).first()
        days = cfg.working_days if cfg else ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
        pcount = cfg.periods_per_day if cfg else 7
        avail = {d: list(range(1, pcount + 1)) for d in days}
    comp_subjects = db.query(Subject).filter(Subject.id.in_(payload.compatible_subject_ids)).all() if payload.compatible_subject_ids else []
    r = Room(
        name=payload.name,
        room_type=payload.room_type,
        capacity=payload.capacity,
        availability=avail,
        compatible_subjects=comp_subjects,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return _room_to_out(r)


@router.put("/rooms/{room_id}", response_model=RoomOut)
def update_room(room_id: int, payload: RoomUpdate, db: Session = Depends(get_db)):
    r = db.query(Room).filter(Room.id == room_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Room not found")
    if payload.name is not None:
        r.name = payload.name
    if payload.room_type is not None:
        r.room_type = payload.room_type
    if payload.capacity is not None:
        r.capacity = payload.capacity
    if payload.availability is not None:
        r.availability = payload.availability
    if payload.compatible_subject_ids is not None:
        r.compatible_subjects = db.query(Subject).filter(Subject.id.in_(payload.compatible_subject_ids)).all()
    db.commit()
    db.refresh(r)
    return _room_to_out(r)


@router.delete("/rooms/{room_id}")
def delete_room(room_id: int, db: Session = Depends(get_db)):
    r = db.query(Room).filter(Room.id == room_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Room not found")
    db.delete(r)
    db.commit()
    return {"deleted": True, "id": room_id}


# ---------- Teaching Assignment CRUD ----------
def _ta_to_out(ta: TeachingAssignment) -> TeachingAssignmentOut:
    return TeachingAssignmentOut(
        id=ta.id,
        section_id=ta.section_id,
        subject_id=ta.subject_id,
        faculty_id=ta.faculty_id,
        periods_per_week=ta.periods_per_week,
        num_sessions=ta.num_sessions,
        session_duration=ta.session_duration,
        section_name=ta.section.name if ta.section else None,
        subject_name=ta.subject.name if ta.subject else None,
        subject_code=ta.subject.code if ta.subject else None,
        subject_type=ta.subject.subject_type if ta.subject else None,
        faculty_name=ta.faculty.name if ta.faculty else None,
    )


@router.get("/teaching-assignments", response_model=List[TeachingAssignmentOut])
def list_teaching_assignments(db: Session = Depends(get_db)):
    return [_ta_to_out(ta) for ta in db.query(TeachingAssignment).order_by(TeachingAssignment.id).all()]


@router.post("/teaching-assignments", response_model=TeachingAssignmentOut, status_code=201)
def create_teaching_assignment(payload: TeachingAssignmentCreate, db: Session = Depends(get_db)):
    fac = db.query(Faculty).filter(Faculty.id == payload.faculty_id).first()
    subj = db.query(Subject).filter(Subject.id == payload.subject_id).first()
    sec = db.query(Section).filter(Section.id == payload.section_id).first()
    if not fac or not subj or not sec:
        raise HTTPException(status_code=400, detail="Invalid section_id, subject_id, or faculty_id")
    if subj.id not in {s.id for s in fac.eligible_subjects}:
        raise HTTPException(status_code=400, detail=f"{fac.name} is not eligible to teach {subj.code}")
    ta = TeachingAssignment(**payload.model_dump())
    db.add(ta)
    db.commit()
    db.refresh(ta)
    return _ta_to_out(ta)


@router.put("/teaching-assignments/{ta_id}", response_model=TeachingAssignmentOut)
def update_teaching_assignment(ta_id: int, payload: TeachingAssignmentUpdate, db: Session = Depends(get_db)):
    ta = db.query(TeachingAssignment).filter(TeachingAssignment.id == ta_id).first()
    if not ta:
        raise HTTPException(status_code=404, detail="Teaching assignment not found")
    for k, v in payload.model_dump(exclude_none=True).items():
        setattr(ta, k, v)
    if ta.num_sessions * ta.session_duration != ta.periods_per_week:
        raise HTTPException(status_code=400, detail="num_sessions * session_duration must equal periods_per_week")
    db.commit()
    db.refresh(ta)
    return _ta_to_out(ta)


@router.delete("/teaching-assignments/{ta_id}")
def delete_teaching_assignment(ta_id: int, db: Session = Depends(get_db)):
    ta = db.query(TeachingAssignment).filter(TeachingAssignment.id == ta_id).first()
    if not ta:
        raise HTTPException(status_code=404, detail="Teaching assignment not found")
    db.delete(ta)
    db.commit()
    return {"deleted": True, "id": ta_id}


# ---------- Settings (AcademicConfig) ----------
@router.get("/settings", response_model=AcademicConfigOut)
def get_settings(db: Session = Depends(get_db)):
    cfg = db.query(AcademicConfig).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Academic configuration not found")
    return AcademicConfigOut(
        id=cfg.id,
        college_name=cfg.college_name,
        academic_year_label=cfg.academic_year_label,
        term=cfg.term,
        timezone=cfg.timezone,
        working_days=cfg.working_days,
        periods_per_day=cfg.periods_per_day,
        period_timings=cfg.period_timings,
        breaks=cfg.breaks or [],
        lunch_after_period=cfg.lunch_after_period,
        lunch_start=cfg.lunch_start,
        lunch_end=cfg.lunch_end,
        default_max_periods_per_day=cfg.default_max_periods_per_day,
        default_max_periods_per_week=cfg.default_max_periods_per_week,
        default_max_consecutive_theory=cfg.default_max_consecutive_theory,
    )


@router.put("/settings", response_model=AcademicConfigOut)
def update_settings(payload: AcademicConfigUpdate, db: Session = Depends(get_db)):
    cfg = db.query(AcademicConfig).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Academic configuration not found")

    new_days = payload.working_days if payload.working_days is not None else cfg.working_days
    new_periods = payload.periods_per_day if payload.periods_per_day is not None else cfg.periods_per_day
    new_lunch = payload.lunch_after_period if payload.lunch_after_period is not None else cfg.lunch_after_period

    if new_lunch >= new_periods:
        raise HTTPException(status_code=400, detail="lunch_after_period must be less than periods_per_day")

    # Validate against existing teaching assignments weekly capacity
    total_slots = len(new_days) * new_periods
    for sec in db.query(Section).all():
        sec_hours = sum(ta.periods_per_week for ta in sec.teaching_assignments)
        if sec_hours > total_slots:
            raise HTTPException(
                status_code=400,
                detail=f"Section {sec.name} requires {sec_hours} periods/week, exceeding configured {total_slots} slots.",
            )

    for k, v in payload.model_dump(exclude_none=True).items():
        if k == "period_timings":
            setattr(cfg, k, [pt.model_dump() if hasattr(pt, "model_dump") else pt for pt in v])
        else:
            setattr(cfg, k, v)

    db.commit()
    db.refresh(cfg)
    return get_settings(db)
