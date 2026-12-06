export type NavPage =
  | 'overview'
  | 'workspace'
  | 'timetables'
  | 'workload'
  | 'meetings'
  | 'faculty'
  | 'subjects'
  | 'sections'
  | 'rooms'
  | 'constraints'
  | 'reconciliation'
  | 'settings';

export interface Department {
  id: number;
  name: string;
  code: string;
}

export interface Faculty {
  id: number;
  name: string;
  department_id: number;
  department_code?: string;
  max_periods_per_day: number;
  max_periods_per_week: number;
  designation: string;
  is_hod: boolean;
  responsibilities: string;
  declared_workload_hours: number;
  max_consecutive_theory: number;
  max_consecutive_lab: number;
  min_non_teaching_periods: number;
  external_commitments: Record<string, unknown>[];
  availability: Record<string, number[]>;
  eligible_subject_ids: number[];
  eligible_subject_codes: string[];
}

export interface Subject {
  id: number;
  name: string;
  code: string;
  short_code: string;
  department_id: number;
  department_code?: string;
  semester: number;
  subject_type: 'theory' | 'laboratory';
  is_integrated: boolean;
  activity_type: string;
}

export interface Section {
  id: number;
  department_id: number;
  department_code?: string;
  academic_year: number;
  semester: number;
  name: string;
  student_count: number;
  batch: string;
  programme: string;
  periods_per_day: number;
  class_advisor: string;
}

export interface Room {
  id: number;
  name: string;
  room_type: 'classroom' | 'laboratory';
  capacity: number;
  is_assumed: boolean;
  availability: Record<string, number[]>;
  compatible_subject_ids: number[];
  compatible_subject_codes: string[];
}

export interface TeachingAssignment {
  id: number;
  section_id: number;
  subject_id: number;
  faculty_id: number;
  periods_per_week: number;
  num_sessions: number;
  session_duration: number;
  subgroup: string;
  assignment_role: string;
  source_workload_expr: string;
  section_name?: string;
  subject_name?: string;
  subject_code?: string;
  subject_short_code?: string;
  subject_type?: string;
  faculty_name?: string;
}

export interface PeriodTiming {
  period: number;
  start: string;
  end: string;
}

export interface BreakTiming {
  after_period: number;
  label: string;
  start: string;
  end: string;
}

export interface AcademicConfig {
  id: number;
  college_name: string;
  academic_year_label: string;
  term: string;
  timezone: string;
  working_days: string[];
  periods_per_day: number;
  period_timings: PeriodTiming[];
  breaks: BreakTiming[];
  lunch_after_period: number;
  lunch_start: string;
  lunch_end: string;
  default_max_periods_per_day: number;
  default_max_periods_per_week: number;
  default_max_consecutive_theory: number;
}

export interface CustomConstraint {
  id: number;
  constraint_type: string;
  section_id?: number | null;
  subject_id?: number | null;
  faculty_id?: number | null;
  room_id?: number | null;
  day?: string | null;
  date_str?: string | null;
  periods?: number[] | null;
  hardness: 'hard' | 'soft';
  is_recurring: boolean;
  is_active: boolean;
  description: string;
  created_at: string;
  section_name?: string | null;
  subject_code?: string | null;
  faculty_name?: string | null;
  room_name?: string | null;
}

export interface Meeting {
  id: number;
  title: string;
  meeting_type: string;
  organizer_id?: number | null;
  required_attendee_ids: number[];
  optional_attendee_ids: number[];
  day: string;
  date_str?: string | null;
  start_period: number;
  duration_periods: number;
  duration_minutes: number;
  is_fixed: boolean;
  is_recurring: boolean;
  room_id?: number | null;
  priority: string;
  status: string;
  notes: string;
  created_at: string;
  organizer_name?: string | null;
  required_attendee_names: string[];
  room_name?: string | null;
}

export interface DataDiscrepancy {
  id: number;
  category: string;
  classification: string;
  entity_ref: string;
  source_value: string;
  normalized_value: string;
  notes: string;
}

export interface FacultyWorkloadItem {
  faculty_id: number;
  name: string;
  designation: string;
  is_hod: boolean;
  responsibilities: string;
  declared_workload_hours: number;
  allocated_periods: number;
  lab_periods: number;
  max_periods_per_day: number;
  max_periods_per_week: number;
  max_consecutive_theory_limit: number;
  max_consecutive_theory_observed: number;
  excessive_consecutive_days: { day: string; consecutive_theory: number }[];
  daily_distribution: Record<string, number>;
  remaining_weekly_capacity: number;
  meetings: { id: number; title: string; day: string; start_period: number; duration_periods: number }[];
  external_commitments: { department: string; semester: string; subject: string; hours: number }[];
}

export interface Allocation {
  id?: number;
  section_id: number;
  section_name: string;
  subject_id: number;
  subject_code: string;
  subject_short_code: string;
  subject_name: string;
  subject_type: string;
  activity_type: string;
  faculty_id: number;
  faculty_name: string;
  room_id: number;
  room_name: string;
  day: string;
  start_period: number;
  duration: number;
  subgroup: string;
  is_locked: boolean;
}

export interface ValidationViolation {
  category: string;
  severity: 'hard' | 'soft' | 'warning';
  description: string;
  affected_allocations: Record<string, unknown>[];
}

export interface ValidationReport {
  is_valid: boolean;
  violation_count: number;
  hard_violation_count: number;
  soft_violation_count: number;
  warning_count?: number;
  violations: ValidationViolation[];
  assumptions?: string[];
  checked_at: string;
}

export interface GenerationContext {
  generation_mode?: string;
  optimization_profile?: string;
  preserve_existing?: boolean;
  context_version?: number;
  applied_constraints?: { id?: number; type?: string; hardness?: string; day?: string | null; description?: string }[];
  scheduled_meetings?: { id?: number; title?: string; day?: string; start_period?: number }[];
  assumptions?: string[];
  is_mandatory?: boolean;
}

export interface Timetable {
  id: number;
  version: number;
  created_at: string;
  status: string;
  solver_duration_ms: number;
  objective_value?: number | null;
  is_active: boolean;
  is_baseline_imported: boolean;
  validation_status: string;
  validation_report: ValidationReport;
  section_ids: number[];
  notes: string;
  generation_context?: GenerationContext;
  allocations: Allocation[];
}

export interface TimetableSummary {
  id: number;
  version: number;
  created_at: string;
  status: string;
  solver_duration_ms: number;
  objective_value?: number | null;
  is_active: boolean;
  is_baseline_imported: boolean;
  validation_status: string;
  violation_count: number;
  section_ids: number[];
  allocation_count: number;
  notes: string;
  generation_context?: GenerationContext;
}

export interface AppContextData {
  active_department_id?: number | null;
  active_department_name?: string | null;
  active_section_ids: number[];
  active_timetable_id?: number | null;
  active_timetable_version?: number | null;
  active_faculty_id?: number | null;
  ai_available: boolean;
  gemini_model: string;
}

export interface DashboardStats {
  departments_count: number;
  faculty_count: number;
  sections_count: number;
  subjects_count: number;
  classrooms_count: number;
  laboratories_count: number;
  teaching_assignments_count: number;
  active_constraints_count: number;
  meetings_count: number;
  discrepancies_count: number;
  timetables_count: number;
  active_timetable?: TimetableSummary | null;
  ai_available: boolean;
}

export interface ToolExecutionSummary {
  tool_name: string;
  status: 'success' | 'error';
  summary: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  tool_executions?: ToolExecutionSummary[];
  error?: string | null;
  timestamp: string;
}

export interface ChatResponse {
  conversation_id: string;
  reply: string;
  tool_executions: ToolExecutionSummary[];
  timetable_changed: boolean;
  timetable_id?: number | null;
  timetable_version?: number | null;
  validation_summary?: ValidationReport | null;
  generation_context?: GenerationContext | null;
  error?: string | null;
}
