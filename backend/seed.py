from sqlalchemy.orm import Session

from backend.models import AcademicConfig, AppContext, Department, Faculty, Section
from backend.reference_importer import import_velammal_reference_data


def seed_database(db: Session) -> bool:
    """Populate Velammal Engineering College CSE(CS) Odd Sem 2026-27 reference dataset if DB is empty.

    Returns True if seeding was performed, False if data already existed.
    """
    if db.query(Department).first() is not None:
        _ensure_context(db)
        _ensure_hod_metadata(db)
        return False
    return import_velammal_reference_data(db, force_replace=False)


def _ensure_hod_metadata(db: Session) -> None:
    """Ensure Dr. Rajalakshmi S is marked as HOD of the CSE(CS) department."""
    hod = (
        db.query(Faculty)
        .filter(Faculty.name.ilike("%Rajalakshmi%"))
        .first()
    )
    if hod is not None and (not hod.is_hod or hod.designation != "HOD"):
        hod.is_hod = True
        hod.designation = "HOD"
        db.commit()


def _ensure_context(db: Session) -> None:
    if db.query(AppContext).first() is None:
        dept = db.query(Department).first()
        secs = db.query(Section).all()
        db.add(
            AppContext(
                id=1,
                active_department_id=dept.id if dept else None,
                active_section_ids=[s.id for s in secs],
                active_timetable_id=None,
            )
        )
        db.commit()
