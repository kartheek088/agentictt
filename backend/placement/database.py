"""Independent SQLAlchemy database engine, session, and migrations for Placement."""

from __future__ import annotations

from pathlib import Path
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.config import settings


def verify_independent_database_paths() -> None:
    """Ensure Timetable and Placement databases never point to the same file."""
    tt_url = settings.database_url
    pl_url = settings.placement_database_url
    if tt_url == pl_url:
        raise RuntimeError("Placement database URL must be independent of Timetable database URL.")
    if tt_url.startswith("sqlite:///") and pl_url.startswith("sqlite:///"):
        tt_path = Path(tt_url.replace("sqlite:///", "", 1)).resolve()
        pl_path = Path(pl_url.replace("sqlite:///", "", 1)).resolve()
        if tt_path == pl_path:
            raise RuntimeError(f"Placement database path '{pl_path}' collides with Timetable database path.")

_db_url = settings.placement_database_url
_is_sqlite = _db_url.startswith("sqlite")

placement_engine = create_engine(
    _db_url,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    echo=False,
)

if _is_sqlite:
    @event.listens_for(placement_engine, "connect")
    def _set_placement_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


PlacementSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=placement_engine)
PlacementBase = declarative_base()


def ensure_placement_schema_migrations() -> None:
    """Create and migrate Placement tables exclusively on placement_engine."""
    verify_independent_database_paths()
    import backend.placement.models  # noqa: F401

    PlacementBase.metadata.create_all(bind=placement_engine)
    if not _is_sqlite:
        return

    additions = {
        "students": [
            ("department_code", "VARCHAR(30) NOT NULL DEFAULT ''"),
            ("section_name", "VARCHAR(60) NOT NULL DEFAULT ''"),
        ],
        "placement_policies": [
            ("allow_placed_students", "BOOLEAN"),
            ("allow_package_upgrade", "BOOLEAN"),
            ("require_strictly_higher_package", "BOOLEAN"),
            ("min_absolute_upgrade_lpa", "FLOAT"),
            ("min_percentage_upgrade", "FLOAT"),
            ("max_offers_per_student", "INTEGER"),
            ("counted_offer_statuses", "JSON NOT NULL DEFAULT '[\"received\", \"accepted\"]'"),
            ("count_withdrawn_declined_revoked", "BOOLEAN NOT NULL DEFAULT 0"),
            ("separate_internship_and_fulltime", "BOOLEAN NOT NULL DEFAULT 1"),
            ("comparison_reference", "VARCHAR(40) NOT NULL DEFAULT 'highest_active'"),
            ("require_faculty_approval_for_exceptions", "BOOLEAN NOT NULL DEFAULT 1"),
        ],
        "company_requirements": [
            ("communication_type", "VARCHAR(40) NOT NULL DEFAULT 'jd'"),
            ("opportunity_type", "VARCHAR(30) NOT NULL DEFAULT 'unknown'"),
            ("compensation_raw", "VARCHAR(200) NOT NULL DEFAULT ''"),
            ("compensation_min_lpa", "FLOAT"),
            ("compensation_max_lpa", "FLOAT"),
            ("compensation_currency", "VARCHAR(16) NOT NULL DEFAULT 'INR'"),
            ("compensation_period", "VARCHAR(30) NOT NULL DEFAULT 'unknown'"),
            ("stipend_monthly", "FLOAT"),
            ("placed_students_allowed", "BOOLEAN"),
            ("upgrade_allowed", "BOOLEAN"),
            ("administrative_notes", "JSON NOT NULL DEFAULT '[]'"),
            ("ambiguities", "JSON NOT NULL DEFAULT '[]'"),
            ("conflicts", "JSON NOT NULL DEFAULT '[]'"),
            ("requested_output_fields", "JSON NOT NULL DEFAULT '[]'"),
        ],
    }

    with placement_engine.begin() as conn:
        for table, cols in additions.items():
            existing = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))


def check_placement_db_health() -> str:
    """Return 'connected' or 'unavailable' without raising."""
    try:
        with placement_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return "connected"
    except Exception:
        return "unavailable"


def get_placement_db():
    db = PlacementSessionLocal()
    try:
        yield db
    finally:
        db.close()
