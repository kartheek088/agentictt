import threading
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, declarative_base

from backend.config import settings

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False},
    echo=False,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Global lock to serialize timetable generation/modification transactions
timetable_write_lock = threading.Lock()


def ensure_schema_migrations() -> None:
    """Backward-compatible SQLite column additions for existing databases."""
    Base.metadata.create_all(bind=engine)
    additions = {
        "faculty": [
            ("designation", "VARCHAR(80) NOT NULL DEFAULT 'Assistant Professor'"),
            ("is_hod", "BOOLEAN NOT NULL DEFAULT 0"),
            ("responsibilities", "TEXT NOT NULL DEFAULT ''"),
            ("declared_workload_hours", "INTEGER NOT NULL DEFAULT 0"),
            ("max_consecutive_theory", "INTEGER NOT NULL DEFAULT 2"),
            ("max_consecutive_lab", "INTEGER NOT NULL DEFAULT 4"),
            ("min_non_teaching_periods", "INTEGER NOT NULL DEFAULT 2"),
            ("preferred_timings", "JSON NOT NULL DEFAULT '{}'"),
            ("restricted_timings", "JSON NOT NULL DEFAULT '{}'"),
            ("external_commitments", "JSON NOT NULL DEFAULT '[]'"),
        ],
        "subjects": [
            ("short_code", "VARCHAR(30) NOT NULL DEFAULT ''"),
            ("is_integrated", "BOOLEAN NOT NULL DEFAULT 0"),
            ("activity_type", "VARCHAR(30) NOT NULL DEFAULT 'academic'"),
        ],
        "sections": [
            ("batch", "VARCHAR(20) NOT NULL DEFAULT ''"),
            ("programme", "VARCHAR(120) NOT NULL DEFAULT 'B.E. CSE(Cyber Security)'"),
            ("periods_per_day", "INTEGER NOT NULL DEFAULT 8"),
            ("class_advisor", "VARCHAR(120) NOT NULL DEFAULT ''"),
            ("dataset_source", "VARCHAR(50) NOT NULL DEFAULT 'velammal_26_27_odd'"),
        ],
        "rooms": [
            ("is_assumed", "BOOLEAN NOT NULL DEFAULT 0"),
        ],
        "teaching_assignments": [
            ("subgroup", "VARCHAR(30) NOT NULL DEFAULT 'ALL'"),
            ("assignment_role", "VARCHAR(30) NOT NULL DEFAULT 'primary'"),
            ("alt_faculty_names", "JSON NOT NULL DEFAULT '[]'"),
            ("source_workload_expr", "VARCHAR(40) NOT NULL DEFAULT ''"),
        ],
        "academic_config": [
            ("college_name", "VARCHAR(180) NOT NULL DEFAULT 'VELAMMAL ENGINEERING COLLEGE'"),
            ("academic_year_label", "VARCHAR(30) NOT NULL DEFAULT '2026-2027'"),
            ("term", "VARCHAR(20) NOT NULL DEFAULT 'Odd'"),
            ("timezone", "VARCHAR(50) NOT NULL DEFAULT 'Asia/Kolkata'"),
            ("breaks", "JSON NOT NULL DEFAULT '[]'"),
            ("default_max_consecutive_theory", "INTEGER NOT NULL DEFAULT 2"),
        ],
        "custom_constraints": [
            ("date_str", "VARCHAR(20)"),
            ("is_recurring", "BOOLEAN NOT NULL DEFAULT 1"),
        ],
        "timetables": [
            ("is_baseline_imported", "BOOLEAN NOT NULL DEFAULT 0"),
            ("generation_context", "JSON NOT NULL DEFAULT '{}'"),
        ],
        "allocations": [
            ("subgroup", "VARCHAR(30) NOT NULL DEFAULT 'ALL'"),
        ],
        "app_context": [
            ("active_faculty_id", "INTEGER"),
            ("context_version", "INTEGER NOT NULL DEFAULT 1"),
        ],
    }

    with engine.begin() as conn:
        for table, cols in additions.items():
            existing = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
