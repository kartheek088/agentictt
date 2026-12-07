"""Independent SQLAlchemy ORM models for the Placement database."""

from __future__ import annotations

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
    Text,
)

from backend.placement.database import PlacementBase


class Student(PlacementBase):
    __tablename__ = "students"

    id = Column(Integer, primary_key=True, index=True)
    register_number = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(160), nullable=False, index=True)
    # Plain institutional scope identifiers (no cross-DB foreign keys to timetable.db)
    department_id = Column(Integer, nullable=True, index=True)
    department_code = Column(String(30), nullable=False, default="")
    section_id = Column(Integer, nullable=True, index=True)
    section_name = Column(String(60), nullable=False, default="")
    academic_year = Column(String(30), nullable=False, default="")
    graduation_batch = Column(String(30), nullable=False, default="", index=True)
    semester = Column(Integer, nullable=True)

    # Deterministic academic metrics (None = missing/unknown, never fabricated)
    cgpa = Column(Float, nullable=True)
    academic_percentage = Column(Float, nullable=True)
    tenth_percentage = Column(Float, nullable=True)
    twelfth_percentage = Column(Float, nullable=True)
    standing_arrears = Column(Integer, nullable=True)
    history_of_arrears = Column(Integer, nullable=True)
    placement_status = Column(String(40), nullable=False, default="unplaced", index=True)
    placed_company = Column(String(160), nullable=False, default="")

    # Restricted contact / external profile identifiers
    email = Column(String(160), nullable=False, default="")
    phone = Column(String(40), nullable=False, default="")
    linkedin_url = Column(String(300), nullable=False, default="")
    github_username = Column(String(120), nullable=False, default="")
    portfolio_url = Column(String(300), nullable=False, default="")

    # Evidence-backed technical & professional fields
    technical_skills = Column(JSON, nullable=False, default=list)
    programming_languages = Column(JSON, nullable=False, default=list)
    frameworks = Column(JSON, nullable=False, default=list)
    tools_technologies = Column(JSON, nullable=False, default=list)
    projects = Column(JSON, nullable=False, default=list)
    internships = Column(JSON, nullable=False, default=list)
    certifications = Column(JSON, nullable=False, default=list)
    achievements = Column(JSON, nullable=False, default=list)
    semester_marks = Column(JSON, nullable=False, default=dict)
    assessment_results = Column(JSON, nullable=False, default=dict)
    external_profile_data = Column(JSON, nullable=False, default=dict)
    extra_fields = Column(JSON, nullable=False, default=dict)

    # Provenance & integrity metadata
    source_metadata = Column(JSON, nullable=False, default=dict)
    verification_status = Column(String(40), nullable=False, default="imported")
    conflict_status = Column(String(30), nullable=False, default="clean")
    is_synthetic = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class StudentDocument(PlacementBase):
    __tablename__ = "student_documents"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    doc_type = Column(String(40), nullable=False, default="resume")
    filename = Column(String(255), nullable=False)
    file_type = Column(String(20), nullable=False, default="pdf")
    content_hash = Column(String(64), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    is_latest = Column(Boolean, nullable=False, default=True)
    storage_path = Column(String(500), nullable=False, default="")
    raw_text = Column(Text, nullable=False, default="")
    extracted_data = Column(JSON, nullable=False, default=dict)
    evidence_snippets = Column(JSON, nullable=False, default=list)
    parse_status = Column(String(30), nullable=False, default="parsed")
    parse_error = Column(Text, nullable=False, default="")
    source_ref = Column(String(200), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class StudentConflict(PlacementBase):
    __tablename__ = "student_conflicts"

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=True, index=True)
    register_number = Column(String(50), nullable=False, default="", index=True)
    conflict_type = Column(String(50), nullable=False)
    field_name = Column(String(80), nullable=False, default="")
    existing_value = Column(Text, nullable=False, default="")
    incoming_value = Column(Text, nullable=False, default="")
    existing_source = Column(String(200), nullable=False, default="")
    incoming_source = Column(String(200), nullable=False, default="")
    status = Column(String(20), nullable=False, default="open", index=True)
    resolution_note = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    resolved_at = Column(DateTime, nullable=True)


class PlacementPolicy(PlacementBase):
    __tablename__ = "placement_policies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(160), nullable=False, unique=True)
    department_id = Column(Integer, nullable=True)
    cgpa_to_percentage_multiplier = Column(Float, nullable=True)
    cgpa_to_percentage_offset = Column(Float, nullable=True)
    eligible_batches = Column(JSON, nullable=False, default=list)
    allow_placed_students = Column(Boolean, nullable=True)
    allow_package_upgrade = Column(Boolean, nullable=True)
    require_strictly_higher_package = Column(Boolean, nullable=True)
    min_absolute_upgrade_lpa = Column(Float, nullable=True)
    min_percentage_upgrade = Column(Float, nullable=True)
    max_offers_per_student = Column(Integer, nullable=True)
    counted_offer_statuses = Column(JSON, nullable=False, default=lambda: ["received", "accepted"])
    count_withdrawn_declined_revoked = Column(Boolean, nullable=False, default=False)
    separate_internship_and_fulltime = Column(Boolean, nullable=False, default=True)
    comparison_reference = Column(String(40), nullable=False, default="highest_active")
    require_faculty_approval_for_exceptions = Column(Boolean, nullable=False, default=True)
    rules = Column(JSON, nullable=False, default=dict)
    source_ref = Column(String(200), nullable=False, default="institutional_config")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class PlacementOffer(PlacementBase):
    __tablename__ = "placement_offers"

    id = Column(Integer, primary_key=True, index=True)
    offer_uid = Column(String(120), unique=True, nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    company_name = Column(String(160), nullable=False, index=True)
    job_role = Column(String(160), nullable=False, default="")
    drive_id = Column(String(100), nullable=False, default="")
    offer_date = Column(String(40), nullable=False, default="")
    offer_type = Column(String(30), nullable=False, default="full_time")
    total_annual_ctc = Column(Float, nullable=True)
    fixed_compensation = Column(Float, nullable=True)
    variable_compensation = Column(Float, nullable=True)
    internship_stipend = Column(Float, nullable=True)
    currency = Column(String(16), nullable=False, default="INR")
    compensation_period = Column(String(30), nullable=False, default="annual_lpa")
    offer_status = Column(String(30), nullable=False, default="received", index=True)
    source_ref = Column(String(200), nullable=False, default="manual")
    verification_status = Column(String(30), nullable=False, default="verified")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class CompanyRequirement(PlacementBase):
    __tablename__ = "company_requirements"

    id = Column(Integer, primary_key=True, index=True)
    company_name = Column(String(160), nullable=False, default="")
    role = Column(String(160), nullable=False, default="")
    source_filename = Column(String(255), nullable=False, default="")
    communication_type = Column(String(40), nullable=False, default="jd")
    raw_text = Column(Text, nullable=False, default="")
    eligible_departments = Column(JSON, nullable=False, default=list)
    graduation_batch = Column(String(30), nullable=False, default="")
    min_cgpa = Column(Float, nullable=True)
    min_percentage = Column(Float, nullable=True)
    max_standing_arrears = Column(Integer, nullable=True)
    allow_history_of_arrears = Column(Boolean, nullable=True)
    mandatory_skills = Column(JSON, nullable=False, default=list)
    preferred_skills = Column(JSON, nullable=False, default=list)
    project_requirements = Column(JSON, nullable=False, default=list)
    internship_requirements = Column(String(200), nullable=False, default="")
    opportunity_type = Column(String(30), nullable=False, default="unknown")
    compensation_raw = Column(String(200), nullable=False, default="")
    compensation_min_lpa = Column(Float, nullable=True)
    compensation_max_lpa = Column(Float, nullable=True)
    compensation_currency = Column(String(16), nullable=False, default="INR")
    compensation_period = Column(String(30), nullable=False, default="unknown")
    stipend_monthly = Column(Float, nullable=True)
    placed_students_allowed = Column(Boolean, nullable=True)
    upgrade_allowed = Column(Boolean, nullable=True)
    administrative_notes = Column(JSON, nullable=False, default=list)
    ambiguities = Column(JSON, nullable=False, default=list)
    conflicts = Column(JSON, nullable=False, default=list)
    requested_output_fields = Column(JSON, nullable=False, default=list)
    other_conditions = Column(JSON, nullable=False, default=dict)
    extraction_notes = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class PlacementContext(PlacementBase):
    __tablename__ = "placement_contexts"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(120), unique=True, nullable=False, index=True)
    user_scope = Column(String(120), nullable=False, default="default")
    active_department_id = Column(Integer, nullable=True)
    active_section_ids = Column(JSON, nullable=False, default=list)
    active_company_requirement_id = Column(Integer, ForeignKey("company_requirements.id", ondelete="SET NULL"), nullable=True)
    mandatory_conditions = Column(JSON, nullable=False, default=list)
    preferred_conditions = Column(JSON, nullable=False, default=list)
    requested_columns = Column(JSON, nullable=False, default=list)
    classification_spec = Column(JSON, nullable=False, default=dict)
    sort_spec = Column(JSON, nullable=False, default=dict)
    group_by = Column(String(80), nullable=False, default="")
    last_result_student_ids = Column(JSON, nullable=False, default=list)
    last_result_snapshot = Column(JSON, nullable=False, default=list)
    dataset_version_hash = Column(String(64), nullable=False, default="")
    execution_history = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class PlacementReport(PlacementBase):
    __tablename__ = "placement_reports"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(120), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    prompt = Column(Text, nullable=False, default="")
    interpreted_constraints = Column(JSON, nullable=False, default=dict)
    columns = Column(JSON, nullable=False, default=list)
    row_count = Column(Integer, nullable=False, default=0)
    export_format = Column(String(20), nullable=False, default="preview")
    dataset_version_hash = Column(String(64), nullable=False, default="")
    result_snapshot = Column(JSON, nullable=False, default=list)
    validation_report = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class PlacementAuditLog(PlacementBase):
    __tablename__ = "placement_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor = Column(String(120), nullable=False, default="faculty")
    action = Column(String(80), nullable=False, index=True)
    target_type = Column(String(60), nullable=False, default="")
    target_id = Column(String(120), nullable=False, default="")
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
