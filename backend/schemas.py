from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


# ---------- Department ----------
class DepartmentBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    code: str = Field(..., min_length=2, max_length=30)


class DepartmentCreate(DepartmentBase):
    pass


class DepartmentOut(DepartmentBase):
    model_config = ConfigDict(from_attributes=True)
    id: int


# ---------- Faculty ----------
class FacultyBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    department_id: int
    max_periods_per_day: int = Field(5, ge=1, le=10)
    max_periods_per_week: int = Field(20, ge=1, le=50)
    designation: str = "Assistant Professor"
    is_hod: bool = False
    responsibilities: str = ""
    declared_workload_hours: int = 0
    max_consecutive_theory: int = Field(2, ge=1, le=8)
    max_consecutive_lab: int = Field(4, ge=1, le=8)
    min_non_teaching_periods: int = Field(2, ge=0, le=8)
    preferred_timings: Dict[str, List[int]] = Field(default_factory=dict)
    restricted_timings: Dict[str, List[int]] = Field(default_factory=dict)
    external_commitments: List[Dict[str, Any]] = Field(default_factory=list)
    availability: Dict[str, List[int]] = Field(default_factory=dict)
    eligible_subject_ids: List[int] = Field(default_factory=list)


class FacultyCreate(FacultyBase):
    pass


class FacultyUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    department_id: Optional[int] = None
    max_periods_per_day: Optional[int] = Field(None, ge=1, le=10)
    max_periods_per_week: Optional[int] = Field(None, ge=1, le=50)
    designation: Optional[str] = None
    is_hod: Optional[bool] = None
    responsibilities: Optional[str] = None
    max_consecutive_theory: Optional[int] = Field(None, ge=1, le=8)
    max_consecutive_lab: Optional[int] = Field(None, ge=1, le=8)
    min_non_teaching_periods: Optional[int] = Field(None, ge=0, le=8)
    preferred_timings: Optional[Dict[str, List[int]]] = None
    restricted_timings: Optional[Dict[str, List[int]]] = None
    availability: Optional[Dict[str, List[int]]] = None
    eligible_subject_ids: Optional[List[int]] = None


class FacultyOut(BaseModel):
    id: int
    name: str
    department_id: int
    department_code: Optional[str] = None
    max_periods_per_day: int
    max_periods_per_week: int
    designation: str = "Assistant Professor"
    is_hod: bool = False
    responsibilities: str = ""
    declared_workload_hours: int = 0
    max_consecutive_theory: int = 2
    max_consecutive_lab: int = 4
    min_non_teaching_periods: int = 2
    preferred_timings: Dict[str, List[int]] = Field(default_factory=dict)
    restricted_timings: Dict[str, List[int]] = Field(default_factory=dict)
    external_commitments: List[Dict[str, Any]] = Field(default_factory=list)
    availability: Dict[str, List[int]]
    eligible_subject_ids: List[int] = Field(default_factory=list)
    eligible_subject_codes: List[str] = Field(default_factory=list)


# ---------- Subject ----------
class SubjectBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    code: str = Field(..., min_length=2, max_length=30)
    short_code: str = ""
    department_id: int
    semester: int = Field(5, ge=1, le=10)
    subject_type: Literal["theory", "laboratory"] = "theory"
    is_integrated: bool = False
    activity_type: str = "academic"


class SubjectCreate(SubjectBase):
    pass


class SubjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    code: Optional[str] = Field(None, min_length=2, max_length=30)
    short_code: Optional[str] = None
    department_id: Optional[int] = None
    semester: Optional[int] = Field(None, ge=1, le=10)
    subject_type: Optional[Literal["theory", "laboratory"]] = None
    is_integrated: Optional[bool] = None
    activity_type: Optional[str] = None


class SubjectOut(SubjectBase):
    id: int
    department_code: Optional[str] = None


# ---------- Section ----------
class SectionBase(BaseModel):
    department_id: int
    academic_year: int = Field(3, ge=1, le=5)
    semester: int = Field(5, ge=1, le=10)
    name: str = Field(..., min_length=2, max_length=50)
    student_count: int = Field(60, ge=1, le=300)
    batch: str = ""
    programme: str = "B.E. CSE(Cyber Security)"
    periods_per_day: int = Field(8, ge=4, le=12)
    class_advisor: str = ""
    dataset_source: str = "velammal_26_27_odd"


class SectionCreate(SectionBase):
    pass


class SectionUpdate(BaseModel):
    department_id: Optional[int] = None
    academic_year: Optional[int] = Field(None, ge=1, le=5)
    semester: Optional[int] = Field(None, ge=1, le=10)
    name: Optional[str] = Field(None, min_length=2, max_length=50)
    student_count: Optional[int] = Field(None, ge=1, le=300)
    batch: Optional[str] = None
    programme: Optional[str] = None
    periods_per_day: Optional[int] = Field(None, ge=4, le=12)
    class_advisor: Optional[str] = None


class SectionOut(SectionBase):
    id: int
    department_code: Optional[str] = None


# ---------- Room ----------
class RoomBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    room_type: Literal["classroom", "laboratory"] = "classroom"
    capacity: int = Field(65, ge=1, le=500)
    availability: Dict[str, List[int]] = Field(default_factory=dict)
    is_assumed: bool = False
    compatible_subject_ids: List[int] = Field(default_factory=list)


class RoomCreate(RoomBase):
    pass


class RoomUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=60)
    room_type: Optional[Literal["classroom", "laboratory"]] = None
    capacity: Optional[int] = Field(None, ge=1, le=500)
    availability: Optional[Dict[str, List[int]]] = None
    compatible_subject_ids: Optional[List[int]] = None


class RoomOut(RoomBase):
    id: int
    compatible_subject_codes: List[str] = Field(default_factory=list)


# ---------- Teaching Assignment ----------
class TeachingAssignmentBase(BaseModel):
    section_id: int
    subject_id: int
    faculty_id: int
    periods_per_week: int = Field(..., ge=1, le=20)
    num_sessions: int = Field(..., ge=1, le=12)
    session_duration: int = Field(1, ge=1, le=6)
    subgroup: str = "ALL"
    assignment_role: str = "primary"
    alt_faculty_names: List[str] = Field(default_factory=list)
    source_workload_expr: str = ""

    @model_validator(mode="after")
    def validate_session_math(self):
        if self.num_sessions * self.session_duration != self.periods_per_week:
            raise ValueError(
                "num_sessions * session_duration must equal periods_per_week"
            )
        return self


class TeachingAssignmentCreate(TeachingAssignmentBase):
    pass


class TeachingAssignmentUpdate(BaseModel):
    faculty_id: Optional[int] = None
    periods_per_week: Optional[int] = Field(None, ge=1, le=20)
    num_sessions: Optional[int] = Field(None, ge=1, le=12)
    session_duration: Optional[int] = Field(None, ge=1, le=6)
    subgroup: Optional[str] = None


class TeachingAssignmentOut(TeachingAssignmentBase):
    id: int
    section_name: Optional[str] = None
    subject_name: Optional[str] = None
    subject_code: Optional[str] = None
    subject_short_code: Optional[str] = None
    subject_type: Optional[str] = None
    faculty_name: Optional[str] = None


# ---------- Academic Config ----------
class PeriodTiming(BaseModel):
    period: int = Field(..., ge=1, le=12)
    start: str
    end: str


class BreakTiming(BaseModel):
    after_period: int = Field(..., ge=1, le=11)
    label: str
    start: str
    end: str


class AcademicConfigOut(BaseModel):
    id: int
    college_name: str
    academic_year_label: str
    term: str
    timezone: str
    working_days: List[str]
    periods_per_day: int
    period_timings: List[PeriodTiming]
    breaks: List[BreakTiming] = Field(default_factory=list)
    lunch_after_period: int
    lunch_start: str
    lunch_end: str
    default_max_periods_per_day: int
    default_max_periods_per_week: int
    default_max_consecutive_theory: int = 2


class AcademicConfigUpdate(BaseModel):
    college_name: Optional[str] = None
    academic_year_label: Optional[str] = None
    term: Optional[str] = None
    working_days: Optional[List[str]] = None
    periods_per_day: Optional[int] = Field(None, ge=4, le=12)
    period_timings: Optional[List[PeriodTiming]] = None
    breaks: Optional[List[BreakTiming]] = None
    lunch_after_period: Optional[int] = Field(None, ge=1, le=11)
    lunch_start: Optional[str] = None
    lunch_end: Optional[str] = None
    default_max_periods_per_day: Optional[int] = Field(None, ge=1, le=10)
    default_max_periods_per_week: Optional[int] = Field(None, ge=1, le=50)
    default_max_consecutive_theory: Optional[int] = Field(None, ge=1, le=8)


# ---------- Custom Constraint ----------
SUPPORTED_CONSTRAINT_TYPES = {
    "avoid_subject_slot",
    "pin_subject_day",
    "distribute_subject",
    "faculty_unavailable",
    "room_unavailable",
    "lock_day",
    "lock_labs",
    "lock_session",
    "lock_activity",
    "max_consecutive_theory",
    "max_periods_per_day",
}


class CustomConstraintCreate(BaseModel):
    constraint_type: Literal[
        "avoid_subject_slot",
        "pin_subject_day",
        "distribute_subject",
        "faculty_unavailable",
        "room_unavailable",
        "lock_day",
        "lock_labs",
        "lock_session",
        "lock_activity",
        "max_consecutive_theory",
        "max_periods_per_day",
    ]
    section_id: Optional[int] = None
    subject_id: Optional[int] = None
    faculty_id: Optional[int] = None
    room_id: Optional[int] = None
    day: Optional[str] = None
    date_str: Optional[str] = None
    periods: Optional[List[int]] = None
    hardness: Literal["hard", "soft"] = "hard"
    is_recurring: bool = True
    is_active: bool = True
    description: str = ""

    @model_validator(mode="after")
    def validate_constraint_fields(self):
        valid_days = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"}
        if self.day is not None and self.day not in valid_days:
            raise ValueError(f"Invalid day '{self.day}'. Must be one of {sorted(valid_days)}")
        if self.periods is not None:
            for p in self.periods:
                if p < 1 or p > 12:
                    raise ValueError(f"Period {p} out of valid range 1..12")
        return self


class CustomConstraintUpdate(BaseModel):
    is_active: Optional[bool] = None
    hardness: Optional[Literal["hard", "soft"]] = None
    description: Optional[str] = None


class CustomConstraintOut(CustomConstraintCreate):
    id: int
    created_at: datetime
    section_name: Optional[str] = None
    subject_code: Optional[str] = None
    faculty_name: Optional[str] = None
    room_name: Optional[str] = None


# ---------- Meetings ----------
class MeetingCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=150)
    meeting_type: str = "faculty_meeting"
    organizer_id: Optional[int] = None
    required_attendee_ids: List[int] = Field(default_factory=list)
    optional_attendee_ids: List[int] = Field(default_factory=list)
    department_id: Optional[int] = None
    day: str
    date_str: Optional[str] = None
    start_period: int = Field(..., ge=1, le=10)
    duration_periods: int = Field(1, ge=1, le=4)
    duration_minutes: int = Field(50, ge=15, le=240)
    is_fixed: bool = True
    is_recurring: bool = True
    room_id: Optional[int] = None
    priority: str = "normal"
    notes: str = ""


class MeetingUpdate(BaseModel):
    title: Optional[str] = None
    day: Optional[str] = None
    date_str: Optional[str] = None
    start_period: Optional[int] = Field(None, ge=1, le=10)
    duration_periods: Optional[int] = Field(None, ge=1, le=4)
    duration_minutes: Optional[int] = Field(None, ge=15, le=240)
    room_id: Optional[int] = None
    status: Optional[Literal["scheduled", "cancelled"]] = None
    notes: Optional[str] = None


class MeetingOut(MeetingCreate):
    id: int
    status: str
    created_at: datetime
    organizer_name: Optional[str] = None
    required_attendee_names: List[str] = Field(default_factory=list)
    room_name: Optional[str] = None


# ---------- Data Discrepancy ----------
class DataDiscrepancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    category: str
    classification: str
    entity_ref: str
    source_value: str
    normalized_value: str
    notes: str


# ---------- Validation & Timetable ----------
class ValidationViolation(BaseModel):
    category: str
    severity: Literal["hard", "soft", "warning"] = "hard"
    description: str
    affected_allocations: List[Dict[str, Any]] = Field(default_factory=list)


class ValidationReport(BaseModel):
    is_valid: bool
    violation_count: int
    hard_violation_count: int = 0
    soft_violation_count: int = 0
    warning_count: int = 0
    violations: List[ValidationViolation] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)
    checked_at: str


class AllocationOut(BaseModel):
    id: Optional[int] = None
    section_id: int
    section_name: str
    subject_id: int
    subject_code: str
    subject_short_code: str = ""
    subject_name: str
    subject_type: str
    activity_type: str = "academic"
    faculty_id: int
    faculty_name: str
    room_id: int
    room_name: str
    day: str
    start_period: int
    duration: int
    subgroup: str = "ALL"
    is_locked: bool = False


class TimetableOut(BaseModel):
    id: int
    version: int
    created_at: datetime
    status: str
    solver_duration_ms: float
    objective_value: Optional[float] = None
    is_active: bool
    is_baseline_imported: bool = False
    validation_status: str
    validation_report: Dict[str, Any]
    section_ids: List[int]
    notes: str
    generation_context: Dict[str, Any] = Field(default_factory=dict)
    allocations: List[AllocationOut] = Field(default_factory=list)


class TimetableSummaryOut(BaseModel):
    id: int
    version: int
    created_at: datetime
    status: str
    solver_duration_ms: float
    objective_value: Optional[float] = None
    is_active: bool
    is_baseline_imported: bool = False
    validation_status: str
    violation_count: int = 0
    section_ids: List[int]
    allocation_count: int = 0
    notes: str
    generation_context: Dict[str, Any] = Field(default_factory=dict)


OptimizationProfile = Literal[
    "balanced_workload",
    "minimum_disruption",
    "meeting_aware",
    "resource_constrained",
    "student_compact",
]
GenerationMode = Literal["fresh", "repair", "optimize"]


class GenerateTimetableRequest(BaseModel):
    section_ids: Optional[List[int]] = None
    preserve_existing: bool = False
    preserve_placement: bool = False
    optimization_profile: OptimizationProfile = "balanced_workload"
    generation_mode: GenerationMode = "fresh"
    time_limit_seconds: Optional[int] = Field(None, ge=1, le=60)
    notes: str = ""


class ModifyTimetableRequest(BaseModel):
    constraint: Optional[CustomConstraintCreate] = None
    move_session: Optional[Dict[str, Any]] = None
    preserve_existing: bool = True
    optimization_profile: OptimizationProfile = "minimum_disruption"
    generation_mode: GenerationMode = "repair"
    time_limit_seconds: Optional[int] = Field(None, ge=1, le=60)
    notes: str = "Timetable modification"


# ---------- Context & Dashboard ----------
class AppContextOut(BaseModel):
    active_department_id: Optional[int] = None
    active_department_name: Optional[str] = None
    active_section_ids: List[int] = Field(default_factory=list)
    active_timetable_id: Optional[int] = None
    active_timetable_version: Optional[int] = None
    active_faculty_id: Optional[int] = None
    ai_available: bool = False
    gemini_model: str = ""


class DashboardStatsOut(BaseModel):
    departments_count: int
    faculty_count: int
    sections_count: int
    subjects_count: int
    classrooms_count: int
    laboratories_count: int
    teaching_assignments_count: int
    active_constraints_count: int
    meetings_count: int = 0
    discrepancies_count: int = 0
    timetables_count: int
    active_timetable: Optional[TimetableSummaryOut] = None
    ai_available: bool = False


# ---------- Chat ----------
class SelectedSessionContext(BaseModel):
    allocation_id: Optional[int] = None
    section_id: Optional[int] = None
    section_name: Optional[str] = None
    subject_id: Optional[int] = None
    subject_code: Optional[str] = None
    faculty_id: Optional[int] = None
    faculty_name: Optional[str] = None
    room_id: Optional[int] = None
    room_name: Optional[str] = None
    day: Optional[str] = None
    start_period: Optional[int] = None
    duration: Optional[int] = None


class ChatRequest(BaseModel):
    conversation_id: str = Field(..., min_length=1, max_length=100)
    message: str = Field(..., min_length=1, max_length=4000)
    active_department_id: Optional[int] = None
    active_section_ids: Optional[List[int]] = None
    active_faculty_id: Optional[int] = None
    selected_session: Optional[SelectedSessionContext] = None


class ToolExecutionSummary(BaseModel):
    tool_name: str
    status: Literal["success", "error"]
    summary: str


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str
    tool_executions: List[ToolExecutionSummary] = Field(default_factory=list)
    timetable_changed: bool = False
    timetable_id: Optional[int] = None
    timetable_version: Optional[int] = None
    validation_summary: Optional[Dict[str, Any]] = None
    generation_context: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
