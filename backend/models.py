from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from backend.database import Base


faculty_subjects = Table(
    "faculty_subjects",
    Base.metadata,
    Column("faculty_id", Integer, ForeignKey("faculty.id", ondelete="CASCADE"), primary_key=True),
    Column("subject_id", Integer, ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True),
)

room_compatible_subjects = Table(
    "room_compatible_subjects",
    Base.metadata,
    Column("room_id", Integer, ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True),
    Column("subject_id", Integer, ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True),
)


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    code = Column(String(30), unique=True, nullable=False, index=True)

    faculty = relationship("Faculty", back_populates="department", cascade="all, delete-orphan")
    subjects = relationship("Subject", back_populates="department", cascade="all, delete-orphan")
    sections = relationship("Section", back_populates="department", cascade="all, delete-orphan")


class Faculty(Base):
    __tablename__ = "faculty"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    max_periods_per_day = Column(Integer, nullable=False, default=5)
    max_periods_per_week = Column(Integer, nullable=False, default=20)
    # Extended faculty policy & workload fields
    designation = Column(String(80), nullable=False, default="Assistant Professor")
    is_hod = Column(Boolean, nullable=False, default=False)
    responsibilities = Column(Text, nullable=False, default="")
    declared_workload_hours = Column(Integer, nullable=False, default=0)
    max_consecutive_theory = Column(Integer, nullable=False, default=2)
    max_consecutive_lab = Column(Integer, nullable=False, default=4)
    min_non_teaching_periods = Column(Integer, nullable=False, default=2)
    preferred_timings = Column(JSON, nullable=False, default=dict)
    restricted_timings = Column(JSON, nullable=False, default=dict)
    external_commitments = Column(JSON, nullable=False, default=list)
    # Dict mapping day name -> list of available 1-based period numbers
    availability = Column(JSON, nullable=False, default=dict)

    department = relationship("Department", back_populates="faculty")
    eligible_subjects = relationship("Subject", secondary=faculty_subjects, back_populates="eligible_faculty")
    teaching_assignments = relationship("TeachingAssignment", back_populates="faculty", cascade="all, delete-orphan")


class Subject(Base):
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    code = Column(String(30), unique=True, nullable=False, index=True)
    short_code = Column(String(30), nullable=False, default="")
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    semester = Column(Integer, nullable=False, default=5)
    subject_type = Column(String(20), nullable=False, default="theory")  # "theory" or "laboratory"
    is_integrated = Column(Boolean, nullable=False, default=False)
    activity_type = Column(String(30), nullable=False, default="academic")  # academic, placement, internship, library, nptel, aptitude, skill

    department = relationship("Department", back_populates="subjects")
    eligible_faculty = relationship("Faculty", secondary=faculty_subjects, back_populates="eligible_subjects")
    compatible_rooms = relationship("Room", secondary=room_compatible_subjects, back_populates="compatible_subjects")
    teaching_assignments = relationship("TeachingAssignment", back_populates="subject", cascade="all, delete-orphan")


class Section(Base):
    __tablename__ = "sections"

    id = Column(Integer, primary_key=True, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    academic_year = Column(Integer, nullable=False, default=3)
    semester = Column(Integer, nullable=False, default=5)
    name = Column(String(50), unique=True, nullable=False, index=True)
    student_count = Column(Integer, nullable=False, default=60)
    batch = Column(String(20), nullable=False, default="")
    programme = Column(String(120), nullable=False, default="B.E. CSE(Cyber Security)")
    periods_per_day = Column(Integer, nullable=False, default=8)
    class_advisor = Column(String(120), nullable=False, default="")
    dataset_source = Column(String(50), nullable=False, default="velammal_26_27_odd")

    department = relationship("Department", back_populates="sections")
    teaching_assignments = relationship("TeachingAssignment", back_populates="section", cascade="all, delete-orphan")


class Room(Base):
    __tablename__ = "rooms"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(60), unique=True, nullable=False, index=True)
    room_type = Column(String(20), nullable=False, default="classroom")  # "classroom" or "laboratory"
    capacity = Column(Integer, nullable=False, default=65)
    availability = Column(JSON, nullable=False, default=dict)
    is_assumed = Column(Boolean, nullable=False, default=False)

    compatible_subjects = relationship("Subject", secondary=room_compatible_subjects, back_populates="compatible_rooms")


class TeachingAssignment(Base):
    __tablename__ = "teaching_assignments"
    __table_args__ = (
        UniqueConstraint("section_id", "subject_id", "subgroup", name="uq_section_subject_subgroup"),
    )

    id = Column(Integer, primary_key=True, index=True)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="CASCADE"), nullable=False)
    periods_per_week = Column(Integer, nullable=False)
    num_sessions = Column(Integer, nullable=False)
    session_duration = Column(Integer, nullable=False, default=1)
    subgroup = Column(String(30), nullable=False, default="ALL")  # "ALL", "Batch 1", "Batch 2"
    assignment_role = Column(String(30), nullable=False, default="primary")  # primary, rotating, alternative
    alt_faculty_names = Column(JSON, nullable=False, default=list)
    source_workload_expr = Column(String(40), nullable=False, default="")

    section = relationship("Section", back_populates="teaching_assignments")
    subject = relationship("Subject", back_populates="teaching_assignments")
    faculty = relationship("Faculty", back_populates="teaching_assignments")


class AcademicConfig(Base):
    __tablename__ = "academic_config"

    id = Column(Integer, primary_key=True, index=True)
    college_name = Column(String(180), nullable=False, default="VELAMMAL ENGINEERING COLLEGE")
    academic_year_label = Column(String(30), nullable=False, default="2026-2027")
    term = Column(String(20), nullable=False, default="Odd")
    timezone = Column(String(50), nullable=False, default="Asia/Kolkata")
    working_days = Column(JSON, nullable=False)
    periods_per_day = Column(Integer, nullable=False, default=10)
    period_timings = Column(JSON, nullable=False)  # [{period, start, end}]
    breaks = Column(JSON, nullable=False, default=list)  # [{after_period, label, start, end}]
    lunch_after_period = Column(Integer, nullable=False, default=4)
    lunch_start = Column(String(10), nullable=False, default="12:10")
    lunch_end = Column(String(10), nullable=False, default="12:50")
    default_max_periods_per_day = Column(Integer, nullable=False, default=5)
    default_max_periods_per_week = Column(Integer, nullable=False, default=20)
    default_max_consecutive_theory = Column(Integer, nullable=False, default=2)


class CustomConstraint(Base):
    __tablename__ = "custom_constraints"

    id = Column(Integer, primary_key=True, index=True)
    constraint_type = Column(String(50), nullable=False)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=True)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=True)
    faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="CASCADE"), nullable=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=True)
    day = Column(String(20), nullable=True)
    date_str = Column(String(20), nullable=True)
    periods = Column(JSON, nullable=True)  # List of 1-based period ints
    hardness = Column(String(10), nullable=False, default="hard")  # "hard" or "soft"
    is_recurring = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True)
    description = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class Timetable(Base):
    __tablename__ = "timetables"

    id = Column(Integer, primary_key=True, index=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    status = Column(String(30), nullable=False)  # OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, MODEL_INVALID, IMPORTED_BASELINE
    solver_duration_ms = Column(Float, nullable=False, default=0.0)
    objective_value = Column(Float, nullable=True)
    is_active = Column(Boolean, nullable=False, default=False)
    is_baseline_imported = Column(Boolean, nullable=False, default=False)
    validation_status = Column(String(20), nullable=False, default="invalid")  # "valid" or "invalid"
    validation_report = Column(JSON, nullable=False, default=dict)
    section_ids = Column(JSON, nullable=False, default=list)
    notes = Column(Text, nullable=False, default="")
    generation_context = Column(JSON, nullable=False, default=dict)

    allocations = relationship("Allocation", back_populates="timetable", cascade="all, delete-orphan")


class Allocation(Base):
    __tablename__ = "allocations"

    id = Column(Integer, primary_key=True, index=True)
    timetable_id = Column(Integer, ForeignKey("timetables.id", ondelete="CASCADE"), nullable=False, index=True)
    section_id = Column(Integer, ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    subject_id = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="CASCADE"), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False)
    day = Column(String(20), nullable=False)
    start_period = Column(Integer, nullable=False)
    duration = Column(Integer, nullable=False, default=1)
    subgroup = Column(String(30), nullable=False, default="ALL")
    is_locked = Column(Boolean, nullable=False, default=False)

    timetable = relationship("Timetable", back_populates="allocations")
    section = relationship("Section")
    subject = relationship("Subject")
    faculty = relationship("Faculty")
    room = relationship("Room")


class Meeting(Base):
    __tablename__ = "meetings"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(150), nullable=False)
    meeting_type = Column(String(50), nullable=False, default="faculty_meeting")
    organizer_id = Column(Integer, ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True)
    required_attendee_ids = Column(JSON, nullable=False, default=list)
    optional_attendee_ids = Column(JSON, nullable=False, default=list)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    day = Column(String(20), nullable=False)
    date_str = Column(String(20), nullable=True)
    start_period = Column(Integer, nullable=False)
    duration_periods = Column(Integer, nullable=False, default=1)
    duration_minutes = Column(Integer, nullable=False, default=50)
    is_fixed = Column(Boolean, nullable=False, default=True)
    is_recurring = Column(Boolean, nullable=False, default=True)
    room_id = Column(Integer, ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True)
    priority = Column(String(20), nullable=False, default="normal")
    status = Column(String(20), nullable=False, default="scheduled")  # scheduled, cancelled
    notes = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class DataDiscrepancy(Base):
    __tablename__ = "data_discrepancies"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(60), nullable=False)
    classification = Column(String(40), nullable=False)  # Verified, Missing information, Requires confirmation, Conflicting information, Configurable assumption
    entity_ref = Column(String(120), nullable=False)
    source_value = Column(Text, nullable=False, default="")
    normalized_value = Column(Text, nullable=False, default="")
    notes = Column(Text, nullable=False, default="")


class AppContext(Base):
    __tablename__ = "app_context"

    id = Column(Integer, primary_key=True, default=1)
    active_department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True)
    active_section_ids = Column(JSON, nullable=False, default=list)
    active_timetable_id = Column(Integer, ForeignKey("timetables.id", ondelete="SET NULL"), nullable=True)
    active_faculty_id = Column(Integer, ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True)
    context_version = Column(Integer, nullable=False, default=1)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class ConversationMemory(Base):
    __tablename__ = "conversation_memory"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(String(120), unique=True, nullable=False, index=True)
    summary = Column(Text, nullable=False, default="")
    decision_state = Column(JSON, nullable=False, default=dict)
    messages = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
