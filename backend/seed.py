from sqlalchemy.orm import Session

from backend.models import AcademicConfig, AppContext, Department, Section
from backend.reference_importer import import_velammal_reference_data


def seed_database(db: Session) -> bool:
    """Populate Velammal Engineering College CSE(CS) Odd Sem 2026-27 reference dataset if DB is empty.

    Returns True if seeding was performed, False if data already existed.
    """
    if db.query(Department).first() is not None:
        _ensure_context(db)
        return False
    return import_velammal_reference_data(db, force_replace=False)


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
